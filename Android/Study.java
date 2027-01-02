// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.AlertDialog;
import android.graphics.*;
import android.text.InputType;
import android.util.LruCache;
import android.view.*;
import android.widget.*;
import java.util.*;
import java.util.function.IntConsumer;
import static dev.filer.reader.Book.*;
import static dev.filer.reader.MainActivity.*;

/** Virtualized reading surface. Only visible pages run on the document worker. */
final class Study {
    final MainActivity a;
    Study(MainActivity owner){a=owner;}
    Book b;
    ListView list;
    TextView pageLabel;
    SeekBar progress;
    LinearLayout body;
    boolean flow,awake,serif,dragging,trim;
    int tone,size,spacing;
    volatile int generation;
    static final int[] PAPER={0xffffffff,0xfffff3d8,0xff101613};
    static final int[] TEXT_COLOR={0xff202622,0xff452f20,0xffe2ece5};
    static final int[] MUTED={0xff126745,0xff875326,0xff71d5a4};
    static final int[] DESK={0xffdce3e0,0xffdbccb2,0xff040705};
    final LruCache<Leaf,String> words=new LruCache<>(16);
    final LruCache<Leaf,Bitmap> pictures=new LruCache<Leaf,Bitmap>((int)Math.min(18L<<20,Runtime.getRuntime().maxMemory()/9)){
        protected int sizeOf(Leaf p,Bitmap im){return im.getAllocationByteCount();}
    };
    boolean active(){return b!=null;}
    int count(){return b.state.pages.size();}
    void open(){
        if(a.book==null||a.busy)return;
        if(a.paper!=null){
            a.book.zoom=a.paper.zoom;a.paper.ticket++;a.paper.removeCallbacks(a.paper.refresh);
            a.paper.base=null;a.paper=null;
        }
        b=a.book;
        a.focus=false;a.tool=HAND;a.gridMode=false;a.thumbs.evictAll();
        tone=clamp(a.prefs.getInt("pageTone",a.night?2:0),0,2);
        size=clamp(a.prefs.getInt("readSize",19),14,34);
        spacing=clamp(a.prefs.getInt("readSpacing",3),0,7);
        serif=a.prefs.getBoolean("serif",false);
        awake=a.prefs.getBoolean("awake",false);
        trim=a.prefs.getBoolean("trimWhite",false);
        flow=!b.locked&&a.prefs.getBoolean("reflow",false);
        build();
    }
    // Called on the render worker. Keep padding and limit any one edge, even on sparse pages.
    static Bitmap trimWhite(Bitmap image){
        int w=image.getWidth(),h=image.getHeight();
        if(w<32||h<32)return image;
        int left=w,top=h,right=-1,bottom=-1;
        int[] row=new int[w];
        for(int y=0;y<h;y++){
            image.getPixels(row,0,w,0,y,w,1);
            for(int x=0;x<w;x++){
                int c=row[x];
                if((c>>>24)==0||((c&255)>=244&&((c>>>8)&255)>=244&&((c>>>16)&255)>=244))continue;
                if(x<left)left=x;if(x>right)right=x;
                if(y<top)top=y;bottom=y;
            }
        }
        if(right<0)return image;
        int pad=Math.max(2,w/40);
        int x=clamp(left-pad,0,w*22/100),y=clamp(top-pad,0,h*22/100);
        int trimX=x+clamp(w-right-1-pad,0,w*22/100),trimY=y+clamp(h-bottom-1-pad,0,h*22/100);
        if(trimX<w/25&&trimY<h/25)return image;
        return Bitmap.createBitmap(image,x,y,w-trimX,h-trimY);
    }
    static int clamp(int n,int low,int high){return Math.min(high,Math.max(low,n));}
    void detach(){
        if(b==null)return;
        generation++;list.setOnScrollListener(null);list.setAdapter(null);
        body.setKeepScreenOn(false);body=null;b=null;list=null;progress=null;pageLabel=null;
        pictures.evictAll();words.evictAll();
    }
    void leave(){
        if(!active())return;
        a.remember();a.reader();a.workspace.save();
    }
    void resize(){
        if(!active())return;
        pictures.evictAll();int page=b.state.index;
        list.post(()->{if(active()){b.state.index=page;build();}});
    }
    void mode(boolean useText){
        if(!active()||b.locked||flow==useText)return;
        flow=useText;a.prefs.edit().putBoolean("reflow",flow).apply();
        build();
    }
    View tab(String label,boolean useText){
        boolean checked=useText==flow;
        TextView v=a.label(label,13,checked?a.green:a.muted,true);v.setGravity(Gravity.CENTER);
        v.setSelected(checked);a.tap(v,checked?a.tint:0,12,()->mode(useText));return v;
    }
    void build(){
        int start=b.state.index;
        generation++;dragging=false;
        if(list!=null){list.setOnScrollListener(null);list.setAdapter(null);body.setKeepScreenOn(false);}
        a.root.removeAllViews();body=a.col();body.setBackgroundColor(a.card);a.root.addView(body);
        body.setKeepScreenOn(awake);
        LinearLayout head=a.row();a.pad(head,4,0);body.addView(head,a.lp(MATCH,a.dp(52)));
        a.addIcon(head,"back","Back to editor",this::leave);
        if(b.locked){
            TextView title=a.label("Continuous",16,a.ink,true);a.single(title);head.addView(title,a.expand());
        }else{
            head.addView(tab("Pages",false),new LinearLayout.LayoutParams(0,a.dp(38),1));
            head.addView(tab("Text",true),new LinearLayout.LayoutParams(0,a.dp(38),1));
            a.gap(head,4);a.addIcon(head,"contents","Table of contents",a.review::contents);
        }
        a.addIcon(head,"tune","Reading settings",this::settings);
        a.line(body);
        list=new ListView(a);
        list.setContentDescription(flow?"Selectable page text":"Continuous PDF pages");
        list.setBackgroundColor(flow?PAPER[tone]:DESK[tone]);list.setCacheColorHint(0);
        list.setDivider(null);list.setDividerHeight(0);list.setOverScrollMode(View.OVER_SCROLL_IF_CONTENT_SCROLLS);
        list.setItemsCanFocus(true);list.setScrollingCacheEnabled(false);
        list.setRecyclerListener(row->{
            if(row instanceof Cell){
                Cell old=(Cell)row;old.stamp++;old.page=null;
                if(!flow)old.picture.setImageBitmap(null);
            }
        });
        list.setAdapter(new Pages());
        body.addView(list,new LinearLayout.LayoutParams(MATCH,0,1));
        a.line(body);
        LinearLayout foot=a.row();a.pad(foot,9,0);body.addView(foot,a.lp(MATCH,a.dp(50)));
        pageLabel=a.label("",13,a.green,true);a.pad(pageLabel,10,0);pageLabel.setGravity(Gravity.CENTER);
        a.tap(pageLabel,a.tint,11,this::jump);foot.addView(pageLabel,a.lp(WRAP,a.dp(36)));
        progress=new SeekBar(a);progress.setMax(count()-1);progress.setContentDescription("Page position");
        progress.setThumbTintList(android.content.res.ColorStateList.valueOf(a.green));
        progress.setProgressTintList(android.content.res.ColorStateList.valueOf(a.green));
        progress.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onStartTrackingTouch(SeekBar s){dragging=true;}
            public void onStopTrackingTouch(SeekBar s){dragging=false;go(s.getProgress());}
            public void onProgressChanged(SeekBar s,int p,boolean user){
                if(user&&active()){pageLabel.setText((p+1)+" / "+count());if(!dragging)go(p);}
            }
        });
        foot.addView(progress,a.expand());
        if(!b.locked){
            a.addIcon(foot,"audio","Read current page aloud",a.reading::aloud);
            a.addIcon(foot,"pen","Edit current page",this::leave);
        }
        list.setOnScrollListener(new AbsListView.OnScrollListener(){
            public void onScrollStateChanged(AbsListView view,int state){
                if(view==list&&state==SCROLL_STATE_IDLE){a.remember();a.workspace.save();}
            }
            public void onScroll(AbsListView v,int first,int visible,int total){
                if(v!=list||visible<1||dragging||total<1)return;
                // Choose the page crossing the upper third. At the end, prefer the last page.
                int page=first;
                if(first+visible==total&&first+visible>1&&v.canScrollVertically(-1)&&!v.canScrollVertically(1))page=total-1;
                else for(int k=0;k<visible;k++){
                    View row=v.getChildAt(k);
                    if(row==null||row.getTop()>v.getHeight()*.34f)break;
                    page=first+k;
                }
                update(page);
            }
        });
        go(start);
    }
    void update(int page){
        if(!active()||page<0||page>=count())return;
        b.state.index=page;progress.setProgress(page);
        pageLabel.setText((page+1)+" / "+count());
        pageLabel.setContentDescription("Page "+(page+1)+" of "+count()+". Go to page");
    }
    void go(int index){
        if(!active())return;
        int page=clamp(index,0,count()-1);
        if(a.touch.rail!=null&&a.touch.rail.view==list)a.touch.rail.finish();
        list.setSelectionFromTop(page,0);update(page);
    }
    void jump(){
        EditText t=a.entry(""+(b.state.index+1));t.setInputType(InputType.TYPE_CLASS_NUMBER);
        a.ask("Go to page",t,"Go",s->{
            int p=Integer.parseInt(s.trim());
            if(p<1||p>count())throw new IllegalArgumentException("Choose a page from 1 to "+count());
            go(p-1);
        });
    }
    static String setting(String label,int n){
        return label+"    "+(label.equals("Line spacing")?(100+8*n)+"%":Integer.toString(n));
    }
    void slider(LinearLayout parent,String label,int start,int min,int max,IntConsumer set){
        TextView value=a.label("",14,a.ink,true);parent.addView(value);
        SeekBar bar=new SeekBar(a);bar.setMax(max-min);bar.setProgress(start-min);
        bar.setContentDescription(label);
        bar.setThumbTintList(android.content.res.ColorStateList.valueOf(a.green));
        bar.setProgressTintList(android.content.res.ColorStateList.valueOf(a.green));
        bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onStartTrackingTouch(SeekBar s){}
            public void onStopTrackingTouch(SeekBar s){}
            public void onProgressChanged(SeekBar s,int p,boolean user){
                if(user){value.setText(setting(label,p+min));set.accept(p+min);}
            }
        });
        value.setText(setting(label,start));parent.addView(bar,a.lp(MATCH,a.dp(42)));
    }
    void settings(){
        AlertDialog d=a.dialog(null).create();
        LinearLayout panel=a.col();a.pad(panel,20,12);panel.setBackgroundColor(a.card);
        LinearLayout header=a.row();header.addView(a.label("Reading settings",18,a.ink,true),a.expand());
        a.addIcon(header,"check","Done",d::dismiss);panel.addView(header);a.gap(panel,8);
        LinearLayout tones=a.row();panel.addView(tones);
        String[] names={"White","Sepia","Night"};
        TextView example=a.label("A quiet page.\nRoom to read.",size,TEXT_COLOR[tone],false);
        Runnable preview=()->{
            for(int j=0;j<tones.getChildCount();j++){
                TextView v=(TextView)tones.getChildAt(j);v.setSelected(tone==j);
                v.setText((tone==j?"✓ ":"")+names[j]);
            }
            example.setTextSize(size);example.setTextColor(TEXT_COLOR[tone]);example.setBackground(a.shape(PAPER[tone],12));
            example.setTypeface(serif?Typeface.SERIF:Typeface.SANS_SERIF);example.setLineSpacing(0,1+spacing*.08f);
        };
        for(int j=0;j<3;j++){
            final int n=j;TextView btn=a.label(names[n],13,TEXT_COLOR[n],true);btn.setGravity(Gravity.CENTER);
            a.tap(btn,PAPER[n],12,()->{tone=n;preview.run();});
            LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(0,a.dp(42),1);params.setMargins(a.dp(2),0,a.dp(2),0);
            tones.addView(btn,params);
        }
        a.gap(panel,14);
        android.content.res.ColorStateList checkTint=new android.content.res.ColorStateList(
            new int[][]{new int[]{android.R.attr.state_checked},new int[0]},new int[]{a.green,a.muted});
        CheckBox edges=new CheckBox(a);edges.setChecked(trim);
        if(flow){
            a.pad(example,10,4);example.setMaxLines(2);example.setEllipsize(android.text.TextUtils.TruncateAt.END);
            panel.addView(example,a.lp(MATCH,a.dp(112)));a.gap(panel,13);
            slider(panel,"Text size",size,14,34,v->{size=v;preview.run();});
            slider(panel,"Line spacing",spacing,0,7,v->{spacing=v;preview.run();});
            CheckBox font=new CheckBox(a);font.setText("Serif typeface");font.setTextColor(a.ink);font.setButtonTintList(checkTint);font.setMinHeight(a.dp(44));font.setChecked(serif);
            font.setOnCheckedChangeListener((box,value)->{serif=value;preview.run();});panel.addView(font);
        }else{
            edges.setText("Trim white margins");edges.setTextColor(a.ink);edges.setButtonTintList(checkTint);edges.setMinHeight(a.dp(44));
            panel.addView(edges);
            panel.addView(a.label("Applies only in Pages view. The PDF stays unchanged.",13,a.muted,false));a.gap(panel,9);
            panel.addView(a.label(b.locked?"Tap a page to return to the reader.":"Tap a page to zoom or edit. Choose Text for adjustable type and spacing.",14,a.muted,false));
        }
        CheckBox screen=new CheckBox(a);screen.setText("Keep screen on while reading");screen.setTextColor(a.ink);screen.setButtonTintList(checkTint);screen.setMinHeight(a.dp(44));screen.setChecked(awake);
        screen.setOnCheckedChangeListener((box,v)->awake=v);panel.addView(screen);
        preview.run();
        ScrollView scroll=new ScrollView(a);scroll.addView(panel);d.setView(scroll);
        d.setOnDismissListener(ignored->{
            if(!active()||!a.alive)return;
            if(trim!=edges.isChecked()){trim=edges.isChecked();pictures.evictAll();}
            a.prefs.edit().putBoolean("trimWhite",trim).putInt("pageTone",tone).putInt("readSize",size).putInt("readSpacing",spacing)
                    .putBoolean("serif",serif).putBoolean("awake",awake).apply();
            build();
        });
        d.show();d.getWindow().setGravity(Gravity.BOTTOM);
    }
    static String reflow(String text){
        // Keep paragraph, heading and list boundaries. Join wrapped prose without altering spelling.
        StringBuilder s=new StringBuilder();
        String previous="";
        for(String raw:text.replace("\r\n","\n").replace('\r','\n').split("\n")){
            String line=raw.trim().replaceAll("[\\t ]+"," ");
            if(line.isEmpty()){previous="";continue;}
            if(s.length()>0){
                boolean list=line.matches("^(?:[-•◦▪*]|[0-9]{1,3}[.)])\\s+.*");
                boolean wrap=!list&&previous.length()>=36&&
                    (!previous.matches(".*[.!?:…]$")||Character.isLowerCase(line.codePointAt(0)));
                s.append(previous.isEmpty()?"\n\n":wrap?" ":"\n");
            }
            s.append(line);previous=line;
        }
        return s.toString();
    }
    final class Pages extends BaseAdapter {
        public int getCount(){return active()?count():0;}
        public Object getItem(int n){return b.state.pages.get(n);}
        public long getItemId(int n){return n;}
        public View getView(int n,View old,ViewGroup parent){
            Cell row=old instanceof Cell?(Cell)old:new Cell();
            row.bind(n,Math.max(1,parent.getWidth()));
            return row;
        }
    }
    final class Cell extends LinearLayout {
        final ImageView picture;
        final TextView caption,copy;
        volatile int stamp;
        Leaf page;int number,width;
        Cell(){
            super(a);setOrientation(VERTICAL);
            caption=a.label("",12,MUTED[tone],true);a.pad(caption,18,10);
            copy=a.label("",size,TEXT_COLOR[tone],false);a.pad(copy,18,4);
            picture=new ImageView(a);picture.setScaleType(ImageView.ScaleType.FIT_CENTER);
            if(flow){
                setBackgroundColor(PAPER[tone]);addView(caption,a.lp(MATCH,a.dp(46)));
                a.tap(caption,PAPER[tone],0,this::editor);
                copy.setTypeface(serif?Typeface.SERIF:Typeface.SANS_SERIF);copy.setLineSpacing(0,1+spacing*.08f);
                copy.setTextIsSelectable(true);copy.setGravity(Gravity.START|Gravity.TOP);
                addView(copy,a.lp(MATCH,WRAP));a.gap(this,16);
                View line=new View(a);line.setBackgroundColor(0x30859289);addView(line,a.lp(MATCH,1));
            }else{
                setPadding(0,a.dp(4),0,a.dp(4));
                if(tone==2)picture.setColorFilter(new ColorMatrixColorFilter(new float[]{
                    -.85f,0,0,0,247,0,-.84f,0,0,248,0,0,-.84f,0,246,0,0,0,1,0}));
                if(tone==1)picture.setColorFilter(new ColorMatrixColorFilter(new float[]{
                    .88f,0,0,0,30,0,.82f,0,0,34,0,0,.75f,0,25,0,0,0,1,0}));
                addView(picture);picture.setOnClickListener(v->editor());
                caption.setGravity(Gravity.CENTER);addView(caption);caption.setOnClickListener(v->editor());
            }
        }
        void editor(){if(active()&&!a.busy){update(number);leave();}}
        void display(Bitmap bitmap){
            if(trim){
                int h=clamp(Math.round((float)width*bitmap.getHeight()/bitmap.getWidth()),a.dp(62),a.dp(3500));
                if(picture.getLayoutParams().height!=h)picture.setLayoutParams(a.lp(MATCH,h));
            }
            picture.setImageBitmap(bitmap);
        }
        void bind(int index,int pixels){
            Leaf leaf=b.state.pages.get(index);
            if(page==leaf&&width==pixels&&number==index)return;
            int request=++stamp,job=generation;
            page=leaf;number=index;width=pixels;
            String name="Page "+(index+1);
            if(flow){
                caption.setText(name+"    ·    Open page");
                String cached=words.get(leaf);
                if(cached!=null){text(cached);return;}
                copy.setMinHeight(a.dp(180));copy.setText("Reading…");
            }else{
                int height=Math.max(a.dp(62),Math.min(a.dp(3500),Math.round(pixels*leaf.viewHeight()/leaf.viewWidth())));
                picture.setLayoutParams(a.lp(MATCH,height));picture.setVisibility(VISIBLE);
                picture.setContentDescription(name+". Open in editor");
                picture.setBackgroundColor(PAPER[tone]);caption.setVisibility(GONE);
                Bitmap cached=pictures.get(leaf);
                if(cached!=null){display(cached);return;}
                picture.setImageBitmap(null);
            }
            Book doc=b;boolean reading=flow,clip=trim;
            // Posting skips obsolete rows from a fast fling before scheduling expensive work.
            post(()->{
                if(job!=generation||request!=stamp||!a.alive)return;
                a.worker.execute(()->{
                    if(job!=generation||request!=stamp||!a.alive)return;
                    Bitmap image=null;String content=null;
                    try{
                        if(reading){
                            if(leaf.redacted())content="Text is hidden on pages with pending redactions.";
                            else{
                                String raw=doc.text(leaf);
                                content=raw.length()>48000?"Open the original page to read this much text.":reflow(raw);
                            }
                        }else{
                            int cap=Math.min(2700,Math.max(600,(int)(pixels*Math.max(1,leaf.viewHeight()/leaf.viewWidth()))));
                            int budget=(int)Math.min(2100000L,Runtime.getRuntime().maxMemory()/92);
                            image=Book.render(leaf,cap,budget,true);
                            if(clip&&image!=null){
                                Bitmap original=image;image=trimWhite(original);
                                if(original!=image)original.recycle();
                            }
                        }
                    }catch(Exception|LinkageError|OutOfMemoryError ex){content="Open the original page to view it.";}
                    Bitmap result=image;String value=content;
                    a.runOnUiThread(()->{
                        if(job!=generation||!a.alive){if(result!=null)result.recycle();return;}
                        if(result!=null)pictures.put(leaf,result);
                        if(reading&&value!=null)words.put(leaf,value);
                        if(request!=stamp)return;
                        if(reading)text(value);
                        else if(result!=null)display(result);
                        else{picture.setVisibility(GONE);caption.setText(name+"    ·    Open in editor");caption.setVisibility(VISIBLE);}
                    });
                });
            });
        }
        void text(String value){
            copy.setMinHeight(0);
            copy.setText(value==null||value.isEmpty()?"No selectable text. Open this page and use Scan & OCR.":value);
        }
    }
}
