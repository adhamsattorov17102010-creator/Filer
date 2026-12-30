// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.AlertDialog;
import android.content.*;
import android.graphics.*;
import android.text.*;
import android.view.*;
import android.widget.*;
import java.util.*;
import static dev.filer.reader.Book.*;

/** OCR proofreading is staged entirely in memory until the user accepts a layer. */
final class Proof {
    final MainActivity a;
    final Book b;
    final int[] pages;
    final Map<Integer,Scan.Layer> layers;
    final ArrayList<Ref> all=new ArrayList<>();
    static final int THRESHOLD=85;
    static final class Ref {
        int page,index;Scan.Layer layer;
        Ref(int page,Scan.Layer layer,int n){this.page=page;this.layer=layer;index=n;}
        Scan.Word word(){return layer.words.get(index);}
        boolean unsure(){return !word().reviewed&&word().confidence<THRESHOLD;}
        void change(String value){layer.words.set(index,word().revise(value));}
    }
    Proof(MainActivity a,Book b,int[] pages,Map<Integer,Scan.Layer> results){
        this.a=a;this.b=b;this.pages=pages;layers=results;
        for(int page:pages){
            Scan.Layer layer=layers.get(page);
            if(layer!=null)for(int i=0;i<layer.words.size();i++)all.add(new Ref(page,layer,i));
        }
        all.sort(Comparator.comparingInt(r->r.word().confidence));
    }
    static String corrected(Scan.Layer layer){
        StringBuilder s=new StringBuilder();int position=0;
        for(Scan.Word w:layer.words)if(w.reviewed){
            if(w.offset<position||w.end<w.offset||w.end>layer.text.length()){
                StringJoiner j=new StringJoiner(" ");for(Scan.Word t:layer.words)j.add(t.value);return j.toString();
            }
            s.append(layer.text,position,w.offset).append(w.value);position=w.end;
        }
        return s.append(layer.text,position,layer.text.length()).toString();
    }
    String transcript(){
        StringBuilder words=new StringBuilder();
        for(int p:pages){
            Scan.Layer layer=layers.get(p);if(layer==null)continue;
            if(pages.length>1)words.append("Page ").append(p+1).append('\n');
            words.append(corrected(layer)).append("\n\n");
        }
        return words.toString().trim();
    }
    void summary(){
        if(a.book!=b||!a.alive)return;
        int uncertain=0,checked=0,confidence=0;
        for(Ref r:all){if(r.unsure())uncertain++;if(r.word().reviewed)checked++;}
        for(Scan.Layer l:layers.values())confidence+=l.confidence;
        LinearLayout view=a.col();a.pad(view,18,9);view.setBackgroundColor(a.card);
        view.addView(a.label(layers.size()+" of "+pages.length+" pages   ·   "+confidence/Math.max(1,layers.size())+"% mean confidence",13,a.green,true));
        a.gap(view,9);String result=transcript();
        ScrollView scroll=new ScrollView(a);
        String preview=result.length()>48000?result.substring(0,48000)+"\n\nPreview shortened. Review words or add the layer for the full result.":result;
        TextView content=a.label(preview,15,a.ink,false);content.setLineSpacing(0,1.17f);content.setTextIsSelectable(true);
        scroll.addView(content);view.addView(scroll,new LinearLayout.LayoutParams(-1,a.dp(155),1));
        a.gap(view,12);
        AlertDialog d=a.dialog("Recognized text").setView(view).setNegativeButton("Close",null)
            .setNeutralButton("Copy",(box,i)->{
                if(result.length()>200000){a.note("Select a shorter passage to copy.");return;}
                a.getSystemService(android.content.ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("OCR",result));a.note("Copied");
            }).setPositiveButton(all.isEmpty()?null:"Add layer",(box,i)->{
                Scan.apply(b,layers);a.update(false);a.note("OCR added. Save a copy to keep it.");
            }).create();
        if(all.isEmpty())view.addView(a.label("Already selectable. No new layer is needed.",13,a.muted,false));
        else{
            view.addView(a.label(uncertain+" uncertain   ·   "+checked+" reviewed   ·   "+all.size()+" new words",13,a.muted,false));
            a.gap(view,10);view.addView(a.pill("Review words",a.tint,a.green,()->{d.dismiss();review();}));
        }
        view.setMinimumHeight(Math.max(a.dp(122),Math.min(a.dp(380),a.getResources().getDisplayMetrics().heightPixels-a.dp(236))));
        d.show();
    }
    String query="";
    void review(){
        AlertDialog d=a.dialog(null).create();
        LinearLayout body=a.col();a.pad(body,14,8);body.setBackgroundColor(a.card);
        LinearLayout head=a.row();a.addIcon(head,"back","Back to results",()->{d.dismiss();summary();});
        head.addView(a.label("Review words",18,a.ink,true),a.expand());body.addView(head);
        EditText filter=a.entry(query);filter.setSingleLine(true);filter.setHint("Find a word");filter.setTextSize(15);body.addView(filter);
        TextView count=a.label("",13,a.muted,false);a.pad(count,4,9);body.addView(count);
        ArrayList<Ref> visible=new ArrayList<>();ListView list=new ListView(a);
        BaseAdapter adapter=new BaseAdapter(){
            public int getCount(){return visible.size();}
            public Ref getItem(int i){return visible.get(i);}
            public long getItemId(int i){return i;}
            public View getView(int n,View old,ViewGroup parent){
                Ref r=getItem(n);Scan.Word word=r.word();LinearLayout line=a.row();a.pad(line,5,11);
                LinearLayout labels=a.col();TextView term=a.label(word.value,16,a.ink,true);a.single(term);labels.addView(term);
                a.gap(labels,2);labels.addView(a.label("Page "+(r.page+1),12,a.muted,false));line.addView(labels,a.expand());
                TextView confidence=a.label(word.reviewed?"Checked":word.confidence+"%",13,
                    r.unsure()?(a.dark?0xffffcb80:0xff904c08):a.green,true);
                a.pad(confidence,9,6);confidence.setBackground(a.shape(r.unsure()?(a.dark?0xff473521:0xffffefdd):a.tint,9));
                line.addView(confidence);return line;
            }
        };
        Runnable refresh=()->{
            query=filter.getText().toString();String term=query.toLowerCase(Locale.ROOT).trim();visible.clear();
            for(Ref r:all)if(r.word().value.toLowerCase(Locale.ROOT).contains(term))visible.add(r);
            count.setText(visible.size()+" words   ·   Lowest confidence first");adapter.notifyDataSetChanged();
        };
        list.setAdapter(adapter);refresh.run();
        filter.addTextChangedListener(new TextWatcher(){
            public void onTextChanged(CharSequence s,int i,int j,int k){}
            public void beforeTextChanged(CharSequence s,int i,int j,int k){}
            public void afterTextChanged(Editable t){refresh.run();}
        });
        list.setOnItemClickListener((parent,row,n,id)->{
            Ref ref=visible.get(n);d.dismiss();
            a.task("Loading the scan…",()->preview(b.state.pages.get(ref.page),ref.word()),image->edit(ref,image),
              problem->{a.note("Preview unavailable. Check the original page.");edit(ref,null);},null);
        });
        body.addView(list,new LinearLayout.LayoutParams(-1,0,1));
        body.addView(a.pill("Return to results",a.tint,a.green,()->{d.dismiss();summary();}));
        body.setMinimumHeight(Math.min(a.dp(680),(int)(a.getResources().getDisplayMetrics().heightPixels*.80)));
        d.setView(body);d.setOnCancelListener(v->summary());d.show();
        d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN|WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
    }
    static Bitmap preview(Leaf leaf,Scan.Word w){
        if(leaf.redacted())throw new IllegalArgumentException("Redacted page");
        Bitmap src=Book.render(leaf,2180,(int)Math.min(3400000L,Runtime.getRuntime().maxMemory()/54),true);
        try{
            RectF t=new RectF(w.x,w.y,w.x+w.w,w.y+w.h);turnMatrix(leaf,w.turn,leaf.turn).mapRect(t);
            float sx=src.getWidth()/leaf.viewWidth(),sy=src.getHeight()/leaf.viewHeight();
            t.set(t.left*sx,t.top*sy,t.right*sx,t.bottom*sy);
            int gap=Math.max(8,Math.round(t.height()*.6f)),margin=Math.max(gap*2,Math.round(t.width()*.25f));
            int x=Math.max(0,(int)t.left-margin),y=Math.max(0,(int)t.top-gap);
            int end=Math.min(src.getWidth(),(int)t.right+margin),bottom=Math.min(src.getHeight(),(int)t.bottom+gap);
            Bitmap tile=Bitmap.createBitmap(end-x,bottom-y,Bitmap.Config.ARGB_8888);
            Canvas canvas=new Canvas(tile);canvas.drawBitmap(src,-x,-y,null);
            Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);p.setColor(0xff008253);p.setStrokeWidth(Math.max(2,gap*.12f));
            canvas.drawLine(t.left-x,t.bottom-y+3,t.right-x,t.bottom-y+3,p);
            return tile;
        }finally{src.recycle();}
    }
    void edit(Ref r,Bitmap image){
        LinearLayout body=a.col();a.pad(body,18,8);body.setBackgroundColor(a.card);
        if(image!=null){
            ImageView tile=new ImageView(a);tile.setImageBitmap(image);tile.setScaleType(ImageView.ScaleType.FIT_CENTER);
            tile.setBackgroundColor(Color.WHITE);tile.setContentDescription("Original scan, word underlined");
            body.addView(tile,a.lp(-1,a.dp(86)));a.gap(body,10);
        }
        EditText field=a.entry(r.word().value);field.setSingleLine(true);field.setFilters(new InputFilter[]{new InputFilter.LengthFilter(160)});
        body.addView(field);body.addView(a.label("Edit the searchable word. The page image stays the same.",13,a.muted,false));
        ScrollView scroll=new ScrollView(a);scroll.addView(body);
        AlertDialog d=a.dialog("Page "+(r.page+1)+"   ·   "+r.word().confidence+"%").setView(scroll)
            .setNegativeButton("Cancel",null).setPositiveButton("Confirm",null).create();
        d.setOnDismissListener(v->{if(a.alive&&a.book==b)review();});d.show();
        d.getButton(-1).setOnClickListener(v->{
            String value=field.getText().toString().trim();
            if(value.isEmpty()){field.setError("Enter the correct word.");return;}
            r.change(value);d.dismiss();
        });
        field.requestFocus();field.selectAll();d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE);
    }
}
