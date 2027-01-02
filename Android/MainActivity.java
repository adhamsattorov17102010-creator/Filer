// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.*;
import android.content.*;
import android.content.ClipboardManager;
import android.content.res.Configuration;
import android.graphics.*;
import android.graphics.drawable.*;
import android.net.Uri;
import android.os.*;
import android.print.*;
import android.text.*;
import android.text.method.ScrollingMovementMethod;
import android.util.TypedValue;
import android.view.*;
import android.view.inputmethod.*;
import android.widget.*;
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader;
import com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;
import org.json.*;
import static dev.filer.reader.Book.*;

public final class MainActivity extends Activity {
    static final int OPEN=11,APPEND=12,COMBINE=13,PHOTOS=14,PLACE=15,WRITE=16,ADD_PHOTOS=17,SPLIT=18;
    static final int MATCH=-1,WRAP=-2;
    final ExecutorService worker=Executors.newSingleThreadExecutor();
    SharedPreferences prefs;
    Touch touch;
    final Workbench workbench=new Workbench(this);
    final Output output=new Output(this);
    final Study study=new Study(this);
    final Drafts drafts=new Drafts(this);
    final Cards cards=new Cards(this);
    final Review review=new Review(this);
    final Reading reading=new Reading(this);
    final Workspace workspace=new Workspace(this);
    final Updates updates=new Updates(this);
    TextView statusText;
    void progress(String line){runOnUiThread(()->{if(alive&&busy&&statusText!=null)statusText.setText(line);});}
    static final class Back33 {
        static void install(MainActivity activity){
            activity.getOnBackInvokedDispatcher().registerOnBackInvokedCallback(android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT,activity::onBackPressed);
        }
    }
    FrameLayout root;
    Book book;
    Uri capture;
    final ArrayList<Book> tabs=new ArrayList<>();
    Paper paper;
    LinearLayout top,bottom,tools;
    TextView titleLabel,pageLabel,fitLabel,modeLabel;
    View undoBtn,redoBtn,prevBtn,nextBtn,saveBtn,formatRow;
    SeekBar position;
    int textHue,highlightHue,tool=HAND;
    float stroke=2.6f,highWidth=16f,fontSize=17f;
    int bg,card,ink,muted,green,tint,border,desk;
    boolean dark,night,focus,busy;volatile boolean alive=true,gridMode;
    int pageAtSearch=-1;
    String query="";
    static final int mint=0xff00ed88;
    final HashMap<Integer,View> toolButtons=new HashMap<>();
    interface Work<T>{T call()throws Exception;}
    interface Done<T>{void accept(T t)throws Exception;}
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        PDFBoxResourceLoader.init(getApplicationContext());
        prefs=getSharedPreferences("filer",MODE_PRIVATE);
        touch=new Touch(this);
        getWindow().setCallback(touch.new Hook(getWindow()));
        textHue=prefs.getInt("ink",0xff1261cd);highlightHue=prefs.getInt("high",0xffffcb13);
        night=prefs.getBoolean("night",false);
        dark=prefs.getBoolean("dark",(getResources().getConfiguration().uiMode&Configuration.UI_MODE_NIGHT_MASK)==Configuration.UI_MODE_NIGHT_YES);
        palette();
        root=new FrameLayout(this);root.setBackgroundColor(bg);setContentView(root);
        if(Build.VERSION.SDK_INT>=35)Insets35.attach(root);
        if(Build.VERSION.SDK_INT>=33)Back33.install(this);
        worker.execute(()->clean());
        home();
        updates.automatic();
        if(saved!=null&&saved.getString("capture")!=null)capture=Uri.parse(saved.getString("capture"));
        Intent i=getIntent();Uri uri=null;
        if(Intent.ACTION_VIEW.equals(i.getAction()))uri=i.getData();
        if(Intent.ACTION_SEND.equals(i.getAction())){
            Object stream=i.getParcelableExtra(Intent.EXTRA_STREAM);
            if(stream instanceof Uri)uri=(Uri)stream;
        }
        if(saved!=null&&workspace.enabled()&&prefs.contains("session2")&&capture==null)uri=null;
        else if(saved!=null&&saved.getString("open")!=null)uri=Uri.parse(saved.getString("open"));
        if(uri!=null&&"content".equals(uri.getScheme())){
            if(i.getType()!=null&&i.getType().startsWith("image/"))consume(PHOTOS,Collections.singletonList(uri));
            else open(uri,"");
        }else if(capture==null)workspace.restore();
    }
    static class Insets35{
        static void attach(FrameLayout r){
            r.setOnApplyWindowInsetsListener((v,in)->{
                Insets i=in.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                v.setPadding(i.left,i.top,i.right,i.bottom);return WindowInsets.CONSUMED;
            });r.requestApplyInsets();
        }
    }
    void clean(){
        drafts.clean();
        long now=System.currentTimeMillis();
        File[] oldPhotos=new File(getCacheDir(),"captures").listFiles();
        if(oldPhotos!=null)for(File f:oldPhotos)if(now-f.lastModified()>86400000L)f.delete();
        File update=Updates.packageFile(this);if(update.isFile()&&now-update.lastModified()>86400000L)update.delete();
        for(File dir:new File[]{getCacheDir(),new File(getCacheDir(),"shared")}){
            File[] files=dir.listFiles();if(files==null)continue;
            for(File f:files)if((f.getName().startsWith("job-")||f.getName().matches("[0-9a-f-]{36}\\.pdf"))&&now-f.lastModified()>86400000L)Book.removeTree(f);
        }
    }
    @Override public void onSaveInstanceState(Bundle out){
        if(capture!=null)out.putString("capture",capture.toString());
        super.onSaveInstanceState(out);if(book!=null&&book.original!=null)out.putString("open",book.original.toString());
    }
    @Override public void onWindowFocusChanged(boolean focus){
        super.onWindowFocusChanged(focus);
        if(focus&&root!=null)root.post(updates::showOnHome);
    }
    @Override public void onPause(){touch.clear();drafts.flush();if(workspace.pair!=null)workspace.pair.remember();remember();workspace.save();super.onPause();}
    @Override public void onDestroy(){
        alive=false;touch.clear();study.detach();reading.stop();if(workbench.running!=null)workbench.running.stop();if(paper!=null)paper.ticket++;
        for(Book b:tabs)worker.execute(b::close);worker.shutdown();super.onDestroy();
    }
    void palette(){
        bg=dark?0xff101513:0xfff4f7f5;card=dark?0xff19221e:Color.WHITE;ink=dark?0xffeff7f2:0xff14231d;
        muted=dark?0xffa5b7ae:0xff5c7066;green=dark?0xff53e4a0:0xff006d44;
        tint=dark?0xff193c2b:0xffdaf7e8;border=dark?0xff29342e:0xffdfe8e3;desk=dark?0xff080c0a:0xffdce3e0;
        if(root!=null)root.setBackgroundColor(bg);
        getWindow().setStatusBarColor(card);getWindow().setNavigationBarColor(card);
        getWindow().getDecorView().setSystemUiVisibility(dark?0:View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
    }
    void theme(){dark=!dark;prefs.edit().putBoolean("dark",dark).apply();palette();if(book==null)home();else reader();}
    int dp(float n){return Math.round(n*getResources().getDisplayMetrics().density);}
    LinearLayout row(){LinearLayout l=new LinearLayout(this);l.setGravity(Gravity.CENTER_VERTICAL);return l;}
    LinearLayout col(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);return l;}
    void pad(View v,int x,int y){v.setPadding(dp(x),dp(y),dp(x),dp(y));}
    LinearLayout.LayoutParams lp(int w,int h){return new LinearLayout.LayoutParams(w,h);}
    LinearLayout.LayoutParams expand(){return new LinearLayout.LayoutParams(0,WRAP,1);}
    void gap(LinearLayout group,int n){group.addView(new Space(this),lp(dp(n),dp(n)));}
    void line(LinearLayout parent){View l=new View(this);l.setBackgroundColor(border);parent.addView(l,lp(MATCH,Math.max(1,dp(.65f))));}
    TextView label(String text,float size,int color,boolean bold){
        TextView v=new TextView(this);v.setText(text);v.setTextSize(size);v.setTextColor(color);v.setIncludeFontPadding(false);
        v.setGravity(Gravity.CENTER_VERTICAL);if(bold)v.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        return v;
    }
    void single(TextView t){t.setSingleLine(true);t.setEllipsize(TextUtils.TruncateAt.END);}
    GradientDrawable shape(int c,int radius){GradientDrawable g=new GradientDrawable();g.setColor(c);g.setCornerRadius(dp(radius));return g;}
    void tap(View v,int c,int radius,Runnable click){
        touch.corners.put(v,radius);
        StateListDrawable states=new StateListDrawable();
        GradientDrawable focused=shape(c,radius);focused.setStroke(dp(2),green);
        states.addState(new int[]{android.R.attr.state_focused},focused);
        states.addState(new int[0],shape(c,radius));v.setBackground(states);
        v.setOnClickListener(b->{if(!busy)click.run();});v.setFocusable(true);v.setClickable(true);
    }
    Icons ico(String name,String hint,int color,Runnable click){
        Icons i=new Icons(this,name,color,21);i.setContentDescription(hint);i.setTooltipText(hint);tap(i,0,12,click);return i;
    }
    View addIcon(LinearLayout bar,String name,String hint,Runnable click){
        View i=ico(name,hint,ink,click);bar.addView(i,lp(dp(44),dp(48)));return i;
    }
    TextView pill(String text,int fill,int color,Runnable r){
        TextView v=label(text,14,color,true);v.setGravity(Gravity.CENTER);pad(v,14,11);v.setMinHeight(dp(44));tap(v,fill,14,r);return v;
    }
    void note(String s){Toast.makeText(this,s,Toast.LENGTH_SHORT).show();}
    AlertDialog.Builder dialog(String title){return touch.dialog(title,dark?android.R.style.Theme_Material_Dialog_Alert:android.R.style.Theme_Material_Light_Dialog_Alert);}
    void error(Throwable e){
        if(!alive||isFinishing())return;
        String s=e instanceof OutOfMemoryError?"This operation needs more memory. Try fewer pages or a smaller image.":
            e instanceof SecurityException?"Filer no longer has access. Open the document from Files again.":
            e.getMessage();
        if(s==null||s.isEmpty()||s.length()>250)s="This file could not be processed. Your original is unchanged.";
        dialog("Couldn’t finish").setMessage(s).setPositiveButton("OK",null).show();
    }
    void menu(String title,String[] choices,java.util.function.IntConsumer callback){
        dialog(title).setItems(choices,(d,i)->{try{callback.accept(i);}catch(Exception ex){error(ex);}}).setNegativeButton("Cancel",null).show();
    }
    <T>void task(String status,Work<T> job,Done<T> result){task(status,job,result,this::error,null);}
    <T>void task(String status,Work<T> job,Done<T> result,java.util.function.Consumer<Throwable> fail,AtomicBoolean cancel){
        if(busy)return;
        busy=true;
        LinearLayout content=col();content.setGravity(Gravity.CENTER);pad(content,22,22);content.setBackground(shape(card,20));
        ProgressBar wheel=new ProgressBar(this);wheel.getIndeterminateDrawable().setTint(green);content.addView(wheel,lp(dp(30),dp(30)));
        gap(content,16);statusText=label(status,15,ink,true);statusText.setGravity(Gravity.CENTER);content.addView(statusText);
        FrameLayout veil=new FrameLayout(this);veil.setBackgroundColor(0x55000000);veil.setClickable(true);
        if(cancel!=null){gap(content,10);content.addView(pill("Stop",tint,green,()->{}));View v=content.getChildAt(content.getChildCount()-1);v.setOnClickListener(b->{cancel.set(true);if(workbench.running!=null)workbench.running.stop();progress("Stopping…");v.setEnabled(false);});}
        int dialogWidth=Math.min(dp(292),Math.max(dp(180),getResources().getDisplayMetrics().widthPixels-dp(36)));
        veil.addView(content,new FrameLayout.LayoutParams(dialogWidth,WRAP,Gravity.CENTER));
        Runnable show=()->{if(alive&&busy)root.addView(veil,new FrameLayout.LayoutParams(MATCH,MATCH));};
        root.postDelayed(show,160);
        worker.execute(()->{
            try{T done=job.call();
                runOnUiThread(()->{root.removeCallbacks(show);root.removeView(veil);busy=false;
                    if(!alive){if(done instanceof Book)((Book)done).close();else if(done instanceof Workspace.Restored)((Workspace.Restored)done).close();return;}
                    try{result.accept(done);}catch(Exception|OutOfMemoryError err){fail.accept(err);}});
            }catch(Exception|LinkageError|OutOfMemoryError ex){runOnUiThread(()->{busy=false;root.removeCallbacks(show);root.removeView(veil);if(alive)fail.accept(ex);});}
        });
    }
    void home(){
        remember();if(book!=null&&paper!=null)book.zoom=paper.zoom;
        boolean leaving=book!=null;
        book=null;paper=null;gridMode=false;focus=false;
        if(leaving)workspace.save();
        root.removeAllViews();
        ScrollView sc=new ScrollView(this);sc.setFillViewport(true);sc.setClipToPadding(false);root.addView(sc);
        LinearLayout l=col();pad(l,20,16);sc.addView(l,new ScrollView.LayoutParams(MATCH,WRAP));
        LinearLayout head=row();ImageView logo=new ImageView(this);logo.setImageResource(R.drawable.brand);
        head.addView(logo,lp(dp(38),dp(38)));gap(head,10);
        TextView name=label("Filer",26,ink,true);name.setLetterSpacing(-.035f);head.addView(name,expand());
        addIcon(head,dark?"sun":"moon","Change theme",this::theme);addIcon(head,"more","Options",this::preferences);
        l.addView(head);gap(l,19);
        LinearLayout hero=col();hero.setBackground(shape(0xff092d20,24));pad(hero,21,21);
        LinearLayout banner=row();TextView h=label("Open PDF",25,Color.WHITE,true);h.setLetterSpacing(-.02f);banner.addView(h,expand());
        Icons folder=new Icons(this,"open",mint,29);banner.addView(folder,lp(dp(36),dp(36)));hero.addView(banner);
        gap(hero,6);hero.addView(label("Read, annotate and sign on this device.",14,0xffc1ded0,false));gap(hero,19);
        TextView pick=pill("Browse files",mint,0xff092d20,()->pick(OPEN));hero.addView(pick,lp(MATCH,dp(46)));
        tap(hero,0xff092d20,24,()->pick(OPEN));l.addView(hero,lp(MATCH,WRAP));
        gap(l,13);LinearLayout actions=row();
        action(actions,"new","New PDF",this::blankDoc);gap(actions,9);
        action(actions,"scan","Scan",this::camera);gap(actions,9);
        action(actions,"photo","Photos",()->pick(PHOTOS));gap(actions,9);
        action(actions,"merge","Merge",()->pick(COMBINE));l.addView(actions);
        if(!tabs.isEmpty()){
            gap(l,14);LinearLayout tabsHeader=row();tabsHeader.addView(label("Open documents",18,ink,true),expand());
            addIcon(tabsHeader,"search","Search text in open PDFs",reading::searchAll);l.addView(tabsHeader);gap(l,3);
            for(Book doc:tabs){
                fileRow(l,doc.title,(doc.dirty()?"Unsaved edits  ·  ":"")+"Page "+(doc.state.index+1)+" of "+doc.state.pages.size(),"close",()->activate(doc),()->{activate(doc);closeBook();});
            }
        }
        drafts.shelf(l);
        workspace.pins(l);
        LinearLayout heading=row();heading.addView(label("Recent",19,ink,true),expand());
        List<Recent> recents=recents();
        if(!recents.isEmpty()||!tabs.isEmpty()||!workspace.favorites().isEmpty())
            addIcon(heading,"search","Search open, pinned and recent PDFs",review::library);
        if(!recents.isEmpty())heading.addView(pill("Clear",0,green,()->dialog("Clear recent files?").setMessage("Only the list and saved positions will be cleared. Your PDFs stay where they are.").setPositiveButton("Clear",(d,i)->{for(Recent r:recents)forget(r.uri);prefs.edit().remove("recent").apply();home();}).setNegativeButton("Cancel",null).show()));
        gap(l,18);l.addView(heading,lp(MATCH,dp(46)));gap(l,5);
        if(recents.isEmpty()){
            LinearLayout empty=col();pad(empty,18,21);empty.setGravity(Gravity.CENTER_HORIZONTAL);
            GradientDrawable frame=shape(card,18);frame.setStroke(dp(1),border);empty.setBackground(frame);
            empty.addView(new Icons(this,"book",green,28),lp(dp(34),dp(34)));gap(empty,8);
            empty.addView(label("Your reading list starts here",16,ink,true));gap(empty,6);
            TextView intro=label("Open a PDF to return to the same page later.",13,muted,false);intro.setGravity(Gravity.CENTER);empty.addView(intro);
            gap(empty,14);empty.addView(pill("Try a sample PDF",tint,green,this::sample));l.addView(empty,lp(MATCH,WRAP));
        }else for(Recent r:recents){
            fileRow(l,r.name,"Page "+(r.page+1)+(r.pages>0?" of "+r.pages:""),"more",()->open(r.uri,""),()->workspace.options(r));
        }
        gap(l,25);root.post(updates::showOnHome);
    }
    void action(LinearLayout row,String key,String name,Runnable on){
        LinearLayout a=col();a.setGravity(Gravity.CENTER);tap(a,card,17,on);
        a.addView(new Icons(this,key,green,23),lp(dp(27),dp(27)));gap(a,7);
        TextView t=label(name,13,ink,true);t.setGravity(Gravity.CENTER);a.addView(t,lp(WRAP,WRAP));row.addView(a,new LinearLayout.LayoutParams(0,dp(86),1));
    }
    void fileRow(LinearLayout l,String name,String info,String icon,Runnable open,Runnable detail){
        LinearLayout r=row();r.setPadding(dp(13),dp(9),dp(3),dp(9));tap(r,card,15,open);
        Icons doc=new Icons(this,"file",green,21);doc.setBackground(shape(tint,10));r.addView(doc,lp(dp(39),dp(42)));gap(r,11);
        LinearLayout t=col();TextView title=label(name,15,ink,true);single(title);t.addView(title);gap(t,4);t.addView(label(info,12,muted,false));
        r.addView(t,expand());addIcon(r,icon,icon.equals("close")?"Close document":"File options",detail);
        l.addView(r,lp(MATCH,WRAP));gap(l,7);
    }
    void preferences(){
        menu("Filer for Android",new String[]{dark?"Use light theme":"Use dark theme","Open the sample PDF","Updates","Privacy","About and licenses",workspace.enabled()?"Reopen saved tabs  ·  On":"Reopen saved tabs  ·  Off","Draft recovery",touch.preferLess?"Reduce motion  ·  On":(touch.reduced()?"Reduce motion  ·  On in Android":"Reduce motion  ·  Follow Android")},i->{
            if(i==0)theme();if(i==1)sample();
            if(i==2)updates.options();
            if(i==3)try(Scanner in=new Scanner(getAssets().open("PRIVACY.md"),"UTF-8")){in.useDelimiter("\\A");readText("Privacy",in.next());}catch(IOException e){error(e);}
            if(i==4)about();if(i==5)workspace.configure();if(i==6)drafts.menu();if(i==7)touch.preference();
        });
    }
    void about(){
        dialog("Filer "+Updates.VERSION).setMessage("PDF reading, editing and recognition work offline. Try Scroll for continuous pages and adjustable text. Find chapters and comments in Tools. Use Save a copy to keep your work.\n\nThe Sign tool adds handwriting. Use PDF tools for certificate signatures and redaction. Check exported pages before sharing.")
            .setPositiveButton("Close",null).setNeutralButton("Licenses",(d,i)->{
                try(Scanner in=new Scanner(getAssets().open("NOTICE.txt"),"UTF-8")){in.useDelimiter("\\A");readText("Open source licenses",in.next());}catch(IOException e){error(e);}
            }).show();
    }

    static class Recent{
        Uri uri;String name;int page,pages;
        Recent(Uri uri,String title,int index,int count){this.uri=uri;name=title;page=index;pages=count;}
    }
    List<Recent> recents(){
        List<Recent> out=new ArrayList<>();
        try{
            JSONArray a=new JSONArray(prefs.getString("recent","[]"));
            for(int i=0;i<a.length();i++){JSONArray o=a.getJSONArray(i);out.add(new Recent(Uri.parse(o.getString(0)),o.getString(1),o.getInt(2),o.getInt(3)));}
        }catch(Exception ignored){}return out;
    }
    void remember(){
        if(book==null||book.original==null)return;
        remember(new Recent(book.original,book.title,book.state.index,book.state.pages.size()));
    }
    void remember(Recent r){
        List<Recent> out=recents();out.removeIf(v->v.uri.equals(r.uri));out.add(0,r);
        while(out.size()>22){
            Uri u=out.remove(out.size()-1).uri;
            boolean used=false;for(Book b:tabs)if(u.equals(b.original))used=true;
            if(!used&&!workspace.pinned(u))try{getContentResolver().releasePersistableUriPermission(u,Intent.FLAG_GRANT_READ_URI_PERMISSION);}catch(Exception ignore){}
        }
        storeList(out);
    }
    void storeList(List<Recent> out){
        JSONArray a=new JSONArray();for(Recent r:out)a.put(new JSONArray().put(r.uri.toString()).put(r.name).put(r.page).put(r.pages));
        prefs.edit().putString("recent",a.toString()).apply();
    }
    void forget(Uri u){
        List<Recent> list=recents();list.removeIf(r->r.uri.equals(u));storeList(list);
        workspace.releaseUnused(u);
    }
    int previousPage(Uri u){for(Recent r:recents())if(r.uri.equals(u))return r.page;return 0;}
    boolean room(){if(tabs.size()<6)return true;note("Close one of the six open documents first.");return false;}
    void activate(Book b){
        remember();if(book!=null&&paper!=null)book.zoom=paper.zoom;
        book=b;if(!tabs.contains(book))tabs.add(book);tool=HAND;focus=false;query="";pageAtSearch=-1;reader();workspace.save();
    }
    void blankDoc(){
        if(!room())return;
        menu("New PDF",new String[]{"A4 portrait","A4 landscape","US Letter","Square","Ruled notebook","Grid notebook"},choice->{
            try{
                if(choice>=4){template(choice==5,true);return;}
                Book b=new Book(this,"Untitled.pdf");Leaf p=Book.blank();
                if(choice==1)p=new Leaf(null,0,842,595);if(choice==2)p=new Leaf(null,0,612,792);if(choice==3)p=new Leaf(null,0,600,600);
                b.start(Collections.singletonList(p),true);activate(b);
            }catch(Exception ex){error(ex);}
        });
    }
    void template(boolean graph,boolean create){
        Book current=book;
        task("Preparing paper…",()->{
            Book b=create?new Book(this,graph?"Grid notebook.pdf":"Ruled notebook.pdf"):current;
            try{
                Leaf p=Book.blank();int step=graph?18:24;
                for(int y=74;y<814;y+=step)p.marks.add(rule(28,y,567,y,0xffc3d2dd));
                if(graph){
                    for(int x=28;x<568;x+=step)p.marks.add(rule(x,74,x,812,0xffc3d2dd));
                }else p.marks.add(rule(70,35,70,816,0xffe9a3a1));
                File f=b.export(Collections.singletonList(p));List<Leaf> sheets=b.readFile(f,null,"");
                if(create)b.start(sheets,true);else b.add(sheets,b.state.index+1);return b;
            }catch(Throwable e){if(create)b.close();throw e;}
        },b->{if(create)activate(b);else update(true);});
    }
    static Mark rule(float x,float y,float u,float v,int color){
        Mark line=new Mark(LINE,color,.6f);line.xy=new float[]{x,y,u,v};return line;
    }
    static Mark sampleLine(String s,float x,float y,float size,int color){
        Mark a=new Mark(TEXT,color,size);a.x=x;a.y=y;a.text=s;a.w=520;a.h=size*1.4f;return a;
    }
    void sample(){
        if(!room())return;
        task("Creating a sample…",()->{
            Book b=new Book(this,"A quick tour.pdf");ArrayList<Leaf> p=new ArrayList<>();
            for(int i=0;i<2;i++){
                Leaf l=Book.blank();p.add(l);
                l.marks.add(sampleLine("F I L E R      /      0"+(i+1),48,60,14,0xff007348));
                l.marks.add(sampleLine(i==0?"Make the page yours.":"Keep the original.",48,106,37,0xff12291f));
                String[][] rows=i==0?new String[][]{{"Read your way","Pinch to zoom or double-tap a page.","Tap once to hide the controls. Swipe for the next page."},{"Make a mark","Try the pen or drag the highlighter across this line.","Tap Text, then tap the page to start typing."},{"Sign here","Choose Sign and write on the line below.","You can move your signature or undo a stroke."}}:new String[][]{{"Organize pages","The grid button opens page thumbnails.","Hold one and drag it to a new position."},{"Find what matters","Search for a word or copy this page as text.","Text search needs a selectable text layer."},{"Save a copy","Use the download button and choose a new filename.","Keep the original until you have checked the result."}};
                for(int j=0;j<3;j++){
                    float y=220+154*j;l.marks.add(sampleLine(rows[j][0],50,y,22,0xff086043));
                    l.marks.add(sampleLine(rows[j][1],50,y+40,16,0xff253a32));l.marks.add(sampleLine(rows[j][2],50,y+70,16,0xff253a32));
                }
                Mark line=new Mark(LINE,0xff91ad9d,1);line.xy=new float[]{50,711,530,711};l.marks.add(line);
                l.marks.add(sampleLine("Filer for Android",50,757,13,0xff547166));
            }
            File pdf=b.export(p);b.start(b.readFile(pdf,null,""),false);return b;
        },this::activate);
    }
    void camera(){
        if(!room())return;
        try{
            capture=ShareProvider.createPhoto(this);
            Intent intent=new Intent(android.provider.MediaStore.ACTION_IMAGE_CAPTURE)
                .putExtra(android.provider.MediaStore.EXTRA_OUTPUT,capture)
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION|Intent.FLAG_GRANT_READ_URI_PERMISSION);
            intent.setClipData(ClipData.newRawUri("Scan",capture));startActivityForResult(intent,82);
        }catch(Exception e){
            File file=ShareProvider.photo(this,capture);if(file!=null)file.delete();capture=null;
            dialog("Camera unavailable").setMessage("You can create a PDF from existing photos and then use Scan & OCR.")
              .setNegativeButton("Close",null).setPositiveButton("Photos",(d,i)->pick(PHOTOS)).show();
        }
    }
    void captured(int result){
        Uri photo=capture;capture=null;if(photo==null)return;
        revokeUriPermission(photo,Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
        File file=ShareProvider.photo(this,photo);
        if(file==null)return;
        if(result!=RESULT_OK||file.length()==0){file.delete();if(result==RESULT_OK)note("The camera did not save a photo.");return;}
        task("Preparing scan…",()->{
            Book b=new Book(this,"Scan.pdf");
            try{b.start(b.photoPages(Collections.singletonList(photo)),true);return b;}
            catch(Throwable e){b.close();throw e;}
            finally{file.delete();}
        },b->{activate(b);note("Review your scan. Use Tools for offline OCR.");});
    }
    void pick(int request){
        if((request==OPEN||request==COMBINE||request==PHOTOS||request==SPLIT)&&!room())return;
        boolean image=request==PHOTOS||request==PLACE||request==ADD_PHOTOS;
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).setType(image?"image/*":"application/pdf").addCategory(Intent.CATEGORY_OPENABLE);
        if(request!=OPEN&&request!=SPLIT&&request!=PLACE)i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        try{startActivityForResult(i,request);}catch(ActivityNotFoundException ex){note("No file picker is available.");}
    }
    void persist(Uri u){try{getContentResolver().takePersistableUriPermission(u,Intent.FLAG_GRANT_READ_URI_PERMISSION);}catch(SecurityException ignored){}}
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==82){captured(result);return;}
        if(request==81){
            Updates.Release r=updates.waiting;updates.waiting=null;
            if(r!=null&&getPackageManager().canRequestPackageInstalls())updates.confirm(r);return;
        }
        if(result!=RESULT_OK||data==null){if(request==WRITE)clearExport();return;}
        if(request==WRITE){if(data.getData()!=null)writeTo(data.getData());else clearExport();return;}
        ArrayList<Uri> list=new ArrayList<>();ClipData choices=data.getClipData();
        if(choices!=null)for(int i=0;i<choices.getItemCount();i++){
            Uri u=choices.getItemAt(i).getUri();if(u!=null&&!list.contains(u))list.add(u);
        }
        if(list.isEmpty()&&data.getData()!=null)list.add(data.getData());
        if(!list.isEmpty())consume(request,list);
    }
    void open(Uri uri,String pwd){open(uri,pwd,false);}
    void open(Uri uri,String pwd,boolean beside){
        for(Book t:tabs)if(uri.equals(t.original)){if(beside)workspace.split(t);else activate(t);return;}
        if(!room())return;
        int start=previousPage(uri);
        task("Opening PDF…",()->{
            Book b=new Book(this,Book.name(this,uri));b.original=uri;
            try{b.start(b.read(uri,pwd),false);b.state.index=Math.min(b.state.pages.size()-1,Math.max(0,start));return b;}
            catch(Throwable e){b.close();throw e;}
        },b->{persist(uri);if(beside&&book!=null){remember(new Recent(uri,b.title,b.state.index,b.state.pages.size()));workspace.split(b);}else activate(b);remember();if(b.locked)note("Protected document · Read only");},e->{
            if(e instanceof InvalidPasswordException){
                EditText entry=entry("");entry.setHint("Document password");entry.setSingleLine(true);
                entry.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
                ask(pwd.isEmpty()?"Open protected PDF":"Try your password again",entry,"Open",v->open(uri,v,beside));
            }else error(e);
        },null);
    }
    void consume(int request,List<Uri> uris){
        if(request==OPEN||request==SPLIT){open(uris.get(0),"",request==SPLIT);return;}
        if(uris.size()>60){note("Choose up to 60 files at a time.");return;}
        if(request==PLACE&&book==null){note("Open the PDF again to insert your image.");return;}
        if(request==PLACE){
            Book b=book;Leaf p=b.state.page();
            if(b.locked)return;
            if(b.imageBytes()>Math.min(36000000L,Runtime.getRuntime().maxMemory()/5)){
                note("Save and reopen a copy before inserting more images.");return;
            }
            task("Adding image…",()->b.photo(uris.get(0),1500),bitmap->{
                float k=Math.min(p.viewWidth()*.55f/bitmap.getWidth(),p.viewHeight()*.5f/bitmap.getHeight());
                Mark m=new Mark(PHOTO,Color.BLACK,1);m.image=bitmap;m.turn=p.turn;m.w=k*bitmap.getWidth();m.h=k*bitmap.getHeight();
                m.x=(p.viewWidth()-m.w)/2;m.y=(p.viewHeight()-m.h)/2;mark(m,-1);select(MOVE);note("Drag the image to move it. Tap to resize.");
            });return;
        }
        boolean create=request==COMBINE||request==PHOTOS;
        if(!create&&book==null)return;
        boolean photos=request==PHOTOS||request==ADD_PHOTOS;
        Book current=book;
        task(photos?"Preparing photos…":"Reading pages…",()->{
            Book target=create?new Book(this,photos?"Photos.pdf":"Combined.pdf"):current;
            int n=target.sources.size();ArrayList<Leaf> pages=new ArrayList<>();
            try{
                if(photos)pages.addAll(target.photoPages(uris));
                else for(Uri uri:uris){
                    pages.addAll(target.read(uri,""));
                    if(target.locked)throw new IOException("Open a protected PDF separately for reading.");
                    if(pages.size()>MAX_PAGES)throw new IOException("Choose fewer pages.");
                }
                if(create)target.start(pages,true);else target.add(pages,target.state.index+1);
                return target;
            }catch(Throwable e){
                if(create)target.close();
                else while(target.sources.size()>n)target.sources.remove(target.sources.size()-1).close();
                throw e;
            }
        },target->{if(create)activate(target);else update(true);if(!photos||uris.size()>1)grid();});
    }
    void switchDoc(){
        String[] names=new String[tabs.size()+2];
        for(int i=0;i<tabs.size();i++){Book b=tabs.get(i);names[i]=(b==book?"✓  ":"")+(b.dirty()?"• ":"")+b.title;}
        names[tabs.size()]="Open another PDF";names[tabs.size()+1]="Home";
        menu("Open documents",names,i->{if(i<tabs.size())activate(tabs.get(i));else if(i==tabs.size())pick(OPEN);else home();});
    }
    void closeBook(){
        if(book==null)return;
        if(!book.dirty()){removeBook();return;}
        dialog("Save a copy before closing?").setMessage(book.title+" has unsaved changes.")
            .setPositiveButton("Save copy",(d,i)->save(null,true))
            .setNegativeButton("Cancel",null).setNeutralButton("Discard",(d,i)->removeBook()).show();
    }
    void removeBook(){
        drafts.remove(book);remember();reading.clear();Book old=book;tabs.remove(old);thumbs.evictAll();book=null;if(paper!=null)paper.ticket++;worker.execute(old::close);home();workspace.releaseUnused(old.original);workspace.save();
    }
    @Override public void onBackPressed(){
        if(busy)return;
        if(study.active()){study.leave();return;}
        if(workspace.pair!=null){workspace.close();return;}
        if(gridMode){reader();return;}
        if(book!=null){if(focus){toggleFocus();return;}if(tool!=HAND){select(HAND);return;}if(review.back())return;if(book.dirty())closeBook();else home();return;}
        for(Book t:tabs)if(t.dirty()){activate(t);closeBook();return;}
        finish();
    }

    void reader(){
        study.detach();
        gridMode=false;if(paper!=null){if(book.state.page()==paper.leaf)book.zoom=paper.zoom;paper.ticket++;}
        root.removeAllViews();LinearLayout body=col();root.addView(body);
        top=row();top.setBackgroundColor(card);pad(top,4,2);body.addView(top,lp(MATCH,dp(55)));
        addIcon(top,"back","Home and open tabs",this::home);
        titleLabel=label("",15,ink,true);single(titleLabel);tap(titleLabel,0,8,this::switchDoc);
        titleLabel.setTooltipText("Switch documents");top.addView(titleLabel,new LinearLayout.LayoutParams(0,MATCH,1));
        if(!book.locked)addIcon(top,"search","Search document",this::search);
        addIcon(top,"pages","Organize pages",this::grid);
        saveBtn=addIcon(top,"save","Save a copy",()->save(null,false));
        if(book.locked)saveBtn.setVisibility(View.GONE);
        addIcon(top,"more","Document options",this::more);
        paper=new Paper(this);paper.setBackgroundColor(night?0xff080b0a:desk);
        body.addView(paper,new LinearLayout.LayoutParams(MATCH,0,1));
        bottom=col();bottom.setBackgroundColor(card);body.addView(bottom,lp(MATCH,WRAP));
        LinearLayout nav=row();pad(nav,4,0);
        prevBtn=addIcon(nav,"prev","Previous page",()->step(-1));
        pageLabel=label("",14,ink,true);pageLabel.setGravity(Gravity.CENTER);pad(pageLabel,6,0);tap(pageLabel,tint,10,this::jump);
        nav.addView(pageLabel,lp(WRAP,dp(34)));
        nextBtn=addIcon(nav,"next","Next page",()->step(1));
        position=new SeekBar(this);position.setMax(book.state.pages.size()-1);
        position.setThumbTintList(android.content.res.ColorStateList.valueOf(green));position.setProgressTintList(android.content.res.ColorStateList.valueOf(green));
        position.setContentDescription("Navigate pages");
        position.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onStartTrackingTouch(SeekBar s){}
            public void onStopTrackingTouch(SeekBar s){go(s.getProgress());}
            public void onProgressChanged(SeekBar s,int value,boolean user){
                if(user)pageLabel.setText((value+1)+" / "+book.state.pages.size());
            }
        });nav.addView(position,expand());
        fitLabel=label("Fit",13,green,true);pad(fitLabel,9,0);tap(fitLabel,0,9,this::zoomOptions);nav.addView(fitLabel,lp(WRAP,dp(42)));
        if(!book.locked){
            undoBtn=addIcon(nav,"undo","Undo",()->{book.undo();update(false);});
            redoBtn=addIcon(nav,"redo","Redo",()->{book.redo();update(false);});
        }else undoBtn=redoBtn=null;
        bottom.addView(nav,lp(MATCH,dp(48)));
        if(!book.locked){
            boolean compact=prefs.getBoolean("compact",false);
            line(bottom);LinearLayout formats=row();formatRow=formats;pad(formats,9,1);
            modeLabel=label("",13,green,true);single(modeLabel);formats.addView(modeLabel,expand());
            TextView style=pill("Style",tint,green,this::style);pad(style,12,5);style.setMinHeight(0);
            formats.addView(style,lp(WRAP,dp(34)));addIcon(formats,"check","Return to reading",()->select(HAND));
            bottom.addView(formats,lp(MATCH,dp(44)));
            HorizontalScrollView rail=new HorizontalScrollView(this);rail.setHorizontalScrollBarEnabled(false);
            tools=row();pad(tools,3,4);rail.addView(tools);
            LinearLayout railBody=row();
            LinearLayout all=col();all.setGravity(Gravity.CENTER);all.setContentDescription("PDF tools");
            all.addView(new Icons(this,"all",dark?0xff062719:Color.WHITE,21),lp(dp(26),dp(25)));gap(all,2);
            if(!compact)all.addView(label("Tools",11,dark?0xff062719:Color.WHITE,true),lp(WRAP,WRAP));all.setTooltipText("PDF tools");tap(all,green,14,workbench::tools);
            gap(railBody,6);railBody.addView(all,lp(dp(compact?44:52),dp(compact?43:56)));gap(railBody,2);
            railBody.addView(rail,new LinearLayout.LayoutParams(0,dp(compact?51:68),1));bottom.addView(railBody,lp(MATCH,dp(compact?51:68)));
            toolButtons.clear();
            String[] names=TOOL_NAMES;
            String[] glyphs={"book","pen","highlight","text","box","sign","photo","move","erase","line","redact","field","tick","replace","scan","select","note","scroll"};
            for(int k:toolOrder()){
                LinearLayout item=col();item.setGravity(Gravity.CENTER);
                item.addView(new Icons(this,glyphs[k],ink,21),lp(dp(26),dp(25)));gap(item,2);
                item.addView(label(names[k],11,ink,true),lp(WRAP,WRAP));item.setContentDescription(names[k]);item.setTooltipText(names[k]);
                if(compact)item.getChildAt(2).setVisibility(View.GONE);
                tools.addView(item,lp(dp(compact?46:k==HILITE?74:k==REPLACE?66:57),dp(compact?43:57)));toolButtons.put(k,item);
                tap(item,0,13,()->pickTool(k));
            }
        }else formatRow=null;
        if(book.locked)tool=HAND;select(tool);
        top.setVisibility(focus?View.GONE:View.VISIBLE);bottom.setVisibility(focus?View.GONE:View.VISIBLE);
        update(true);paper.zoom=book.zoom;paper.updateMatrix();controls();
    }
    void toggleFocus(){if(tool!=HAND||busy||book==null||gridMode)return;focus=!focus;top.setVisibility(focus?View.GONE:View.VISIBLE);bottom.setVisibility(focus?View.GONE:View.VISIBLE);}
    void enable(View v,boolean value){if(v!=null){v.setEnabled(value);v.setAlpha(value?1f:.28f);}}
    void controls(){
        if(book==null||paper==null||gridMode)return;
        int page=book.state.index,n=book.state.pages.size();
        titleLabel.setText((book.dirty()?"•  ":"")+book.title);
        pageLabel.setText((page+1)+" / "+n);position.setMax(n-1);position.setProgress(page);
        fitLabel.setText(paper.zoom<1.01f?"Fit":Math.round(paper.zoom*100)+"%");
        enable(prevBtn,page>0);enable(nextBtn,page<n-1);
        enable(undoBtn,!book.undo.isEmpty());enable(redoBtn,!book.redo.isEmpty());
    }
    void update(boolean reset){
        if(book==null)return;
        drafts.track(book,false);if(gridMode){grid();return;}paper.show(book.state.page(),reset);controls();
    }
    void go(int n){
        if(book!=null&&!busy&&n>=0&&n<book.state.pages.size()){
            book.state.index=n;update(true);remember();
        }
    }
    void step(int delta){go(book.state.index+delta);}
    void zoomOptions(){
        menu("Zoom relative to page fit",new String[]{"Fit page","Fit width","150%","200%","300%","500%"},i->{
            float z=new float[]{1,Math.max(1,(paper.getWidth()-dp(18))*paper.zoom/(paper.factor*paper.leaf.viewWidth())),1.5f,2,3,5}[i];
            paper.glide.zoomTo(z,paper.getWidth()/2f,paper.getHeight()/2f);
        });
    }
    static final String[] TOOL_NAMES={"Read","Pen","Highlight","Text","Box","Sign","Image","Move","Erase","Line","Redact","Field","Check","Edit text","OCR","Select","Note","Scroll"};
    static final int[] DEFAULT_TOOLS={HAND,SCROLL,SELECT,PEN,HILITE,TEXT,NOTE,INK,MOVE,RUBBER,BOX,LINE,PHOTO,REPLACE,SCAN,FIELD,CHECK,REDACT};
    LinkedHashSet<Integer> toolOrder(){
        LinkedHashSet<Integer> order=new LinkedHashSet<>();order.add(HAND);
        for(String part:prefs.getString("priorityTools","").split(",")){
            try{int id=Integer.parseInt(part);if(id>0&&id<TOOL_NAMES.length)order.add(id);}catch(NumberFormatException ignored){}
        }
        for(int id:DEFAULT_TOOLS)order.add(id);return order;
    }
    void favorites(){
        ArrayList<Integer> choices=new ArrayList<>(toolOrder());choices.remove(Integer.valueOf(HAND));
        String[] items=new String[choices.size()];boolean[] set=new boolean[items.length];
        String priority=","+prefs.getString("priorityTools","")+",";
        for(int i=0;i<items.length;i++){items[i]=TOOL_NAMES[choices.get(i)];set[i]=priority.contains(","+choices.get(i)+",");}
        dialog("Move tools to the front").setMultiChoiceItems(items,set,(d,i,v)->set[i]=v)
          .setPositiveButton("Apply",(d,i)->{
              StringJoiner s=new StringJoiner(",");
              for(int j=0;j<set.length;j++)if(set[j])s.add(choices.get(j).toString());
              prefs.edit().putString("priorityTools",s.toString()).apply();tool=HAND;reader();
          }).setNeutralButton("Reset",(d,i)->{prefs.edit().remove("priorityTools").apply();tool=HAND;reader();})
          .setNegativeButton("Cancel",null).show();
    }
    void pickTool(int k){if(k==SCROLL){study.open();return;}if(k==REDACT)workbench.redact();else select(k);}
    void select(int k){
        if(k==NOTE&&PdfTools.hasRedaction(book.state.pages)){note("A redacted copy cannot save comments.");return;}
        if(k==PHOTO){pick(PLACE);return;}
        if(k==REPLACE){workbench.replace();return;}
        if(k==SCAN){workbench.scan();return;}
        if((k==FIELD||k==CHECK)&&PdfTools.hasRedaction(book.state.pages)){note("Redaction flattens fillable fields.");return;}
        tool=k;
        if(paper!=null){paper.glide.halt();paper.cancel();}
        if(formatRow==null)return;
        if(toolButtons.containsKey(k)){
            View chosen=toolButtons.get(k);
            chosen.post(()->{if(chosen.isAttachedToWindow())chosen.requestRectangleOnScreen(new Rect(0,0,chosen.getWidth(),chosen.getHeight()),true);});
        }
        for(int key:toolButtons.keySet()){
            LinearLayout item=(LinearLayout)toolButtons.get(key);boolean chosen=key==k;
            item.setSelected(chosen);tap(item,chosen?tint:0,13,()->pickTool(key));
            Icons icon=(Icons)item.getChildAt(0);icon.tint=chosen?green:muted;icon.invalidate();
            ((TextView)item.getChildAt(2)).setTextColor(chosen?green:muted);
        }
        String[] hints={"","Draw on the page","Drag over a line","Tap to type or edit","Drag to draw a box","Write your signature","","Drag a mark or tap to edit","Tap a mark to remove it","Drag to draw a line","Cover information to remove","Drag to add a text field","Drag to place a checkbox","","","Tap a word or drag across text","Tap to add or edit a note"};
        modeLabel.setText(hints[k]);formatRow.setVisibility(k==HAND?View.GONE:View.VISIBLE);
        ((LinearLayout)formatRow).getChildAt(1).setVisibility(k==MOVE||k==RUBBER||k>=REDACT?View.GONE:View.VISIBLE);
    }
    int markColor(){return tool==HILITE?highlightHue:textHue;}
    float thickness(){return tool==HILITE?highWidth:tool==TEXT?fontSize:stroke;}
    void style(){
        int k=tool;int[] palette=k==HILITE?new int[]{0xffffcb13,0xff08d685,0xff22bef8,0xfff879a7,0xffb882ff}:new int[]{0xff111915,0xff1261cd,0xff008259,0xffcf2447,0xff783bc4,0xffeb8417,Color.WHITE};
        LinearLayout panel=col();pad(panel,19,12);panel.setBackgroundColor(card);
        LinearLayout colors=row();colors.setGravity(Gravity.CENTER);
        int[] selected={markColor()};float[] width={thickness()};
        TextView size=label("",15,ink,true);
        Runnable paint=()->{
            for(int j=0;j<palette.length;j++){
                GradientDrawable bg=shape(palette[j],20);bg.setStroke(dp(palette[j]==selected[0]?3:1),palette[j]==selected[0]?green:border);
                colors.getChildAt(j).setBackground(bg);colors.getChildAt(j).setSelected(palette[j]==selected[0]);
            }
            size.setText((k==TEXT?"Text size":"Stroke width")+"    "+String.format(Locale.ROOT,"%.1f pt",width[0]));
        };
        for(int c:palette){
            View v=new View(this);v.setOnClickListener(x->{selected[0]=c;paint.run();});v.setContentDescription(String.format("#%06X",c&0xffffff));
            LinearLayout.LayoutParams q=new LinearLayout.LayoutParams(0,dp(34),1);q.setMargins(dp(3),0,dp(3),0);colors.addView(v,q);
        }
        panel.addView(colors);gap(panel,20);panel.addView(size);
        int min=k==TEXT?12:k==HILITE?10:1,max=k==TEXT?128:k==HILITE?92:28;
        SeekBar bar=new SeekBar(this);bar.setMax(max-min);bar.setProgress(Math.round(width[0]*2)-min);
        bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
          public void onProgressChanged(SeekBar b,int p,boolean u){width[0]=(p+min)/2f;paint.run();}
          public void onStartTrackingTouch(SeekBar b){}public void onStopTrackingTouch(SeekBar b){}
        });panel.addView(bar,lp(MATCH,dp(52)));paint.run();
        dialog("Style").setView(panel).setPositiveButton("Apply",(d,i)->{
            if(k==HILITE){highlightHue=selected[0];highWidth=width[0];}
            else{ textHue=selected[0];if(k==TEXT)fontSize=width[0];else stroke=width[0];}
            prefs.edit().putInt("ink",textHue).putInt("high",highlightHue).apply();
        }).setNegativeButton("Cancel",null).show();
    }
    void mark(Mark a,int replace){
        if(book==null||book.locked)return;
        Leaf copy=book.changedPage();
        if(replace<0)copy.marks.add(a);else copy.marks.set(replace,a);
        update(false);
    }
    void removeMark(int i){book.changedPage().marks.remove(i);update(false);}
    void addText(float x,float y){
        Mark a=new Mark(TEXT,textHue,fontSize);a.x=x;a.y=y;a.turn=book.state.page().turn;a.text="";editText(a,-1);
    }
    void editText(Mark old,int replace){
        Leaf p=book.state.page();Mark a=old.copy();
        if(replace>=0){paper.picked=replace;paper.preview=a;}
        LinearLayout panel=col();pad(panel,14,9);panel.setBackgroundColor(card);
        // A magnified view of the actual page stays visible even under the keyboard.
        View loupe=new View(this){
            @Override protected void onDraw(Canvas c){
                if(paper==null||paper.leaf!=p||paper.factor<=0)return;
                float[] q={a.x,a.y+a.width*.65f};
                if(a.text!=null){
                    String[] rows=a.text.split("\n",-1);
                    Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);paint.setTextSize(a.width);
                    float span=paint.measureText(rows[rows.length-1]);
                    float visible=getWidth()/Math.max(.001f,dp(19)/a.width);
                    q[0]+=Math.max(.36f*visible,span-.36f*visible);
                    q[1]+=1.24f*a.width*(rows.length-1);
                }
                turnMatrix(p,a.turn,p.turn).mapPoints(q);paper.screen.mapPoints(q);
                float zoom=Math.min(24f,dp(19)/(Math.max(.1f,a.width)*paper.factor));
                c.save();c.translate(getWidth()/2f,getHeight()/2f);c.scale(zoom,zoom);
                c.translate(-q[0],-q[1]);paper.onDraw(c);c.restore();
            }
        };
        loupe.setBackground(shape(desk,8));loupe.setClipToOutline(true);
        boolean compact=getResources().getConfiguration().screenHeightDp<480;
        if(!compact)panel.addView(loupe,lp(MATCH,dp(62)));
        EditText input=entry(a.text);input.setHint("Type on the page");input.setMinLines(1);input.setMaxLines(compact?1:3);
        input.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_MULTI_LINE|InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(1800)});
        panel.addView(input);
        Runnable live=()->{
            a.text=input.getText().toString().replace("\t","    ");
            Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);paint.setTextSize(a.width);
            String[] rows=a.text.split("\n",-1);float longest=1;
            for(String line:rows)longest=Math.max(longest,paint.measureText(line));
            float pw=(a.turn&1)==0?p.width:p.height,ph=(a.turn&1)==0?p.height:p.width;
            float shrink=Math.min(1,Math.min((pw-2)/longest,(ph-2)/(rows.length*a.width*1.24f)));
            a.width=Math.max(.1f,a.width*shrink);a.w=longest*shrink;a.h=a.width*1.24f*rows.length;
            a.x=Math.max(0,Math.min(old.x,pw-a.w-1));a.y=Math.max(0,Math.min(old.y,ph-a.h-1));
            paper.preview=a;paper.picked=replace;paper.invalidate();loupe.invalidate();
        };
        input.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int i,int n,int m){}public void onTextChanged(CharSequence s,int i,int n,int m){}
            public void afterTextChanged(Editable e){a.width=old.width;live.run();}
        });
        AlertDialog box=dialog(compact?null:replace<0?"Add text":"Edit text").setView(panel).setPositiveButton("Done",(d,i)->{
            live.run();if(!a.text.trim().isEmpty())mark(a,replace);else if(replace>=0)removeMark(replace);
        }).setNegativeButton("Cancel",null).create();
        box.setOnDismissListener(d->{if(paper!=null)paper.cancel();});
        box.show();Window w=box.getWindow();w.setGravity(Gravity.BOTTOM);w.setDimAmount(.12f);
        w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE|WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        input.requestFocus();input.setSelection(input.length());live.run();
    }
    void editMark(int i){
        Mark a=book.state.page().marks.get(i);boolean t=a.type==TEXT;
        if(a.type==NOTE){review.edit(i);return;}
        if(a.type==FIELD||a.type==CHECK){menu("Form field",new String[]{a.type==CHECK?"Toggle check":"Set value","Remove"},n->{if(n==0)workbench.configure(a,i);else removeMark(i);});return;}
        if(a.type==REDACT){menu("Redaction",new String[]{"Remove region"},n->removeMark(i));return;}
        menu("Selected mark",t?new String[]{"Edit text","Larger","Smaller","Remove"}:new String[]{"Larger","Smaller","Remove"},which->{
            if(t&&which==0){editText(a,i);return;}
            int action=which-(t?1:0);if(action==2){removeMark(i);return;}
            Mark v=a.copy();float m=action==0?1.25f:.8f;
            Leaf current=book.state.page();float maxw=v.turn%2==0?current.width:current.height,maxh=v.turn%2==0?current.height:current.width;
            if(v.type==PHOTO||v.type==BOX||v.type==TEXT){
                m=Math.min(m,Math.min(maxw/Math.max(v.w,1),maxh/Math.max(v.h,1)));
                v.w*=m;v.h*=m;v.x=Math.min(v.x,maxw-v.w);v.y=Math.min(v.y,maxh-v.h);
                if(v.type==TEXT)v.width*=m;
            }else v.width=Math.max(.5f,Math.min(v.width*m,64));
            mark(v,i);
        });
    }

    EditText entry(String value){
        EditText t=new EditText(this);t.setTextColor(ink);t.setHintTextColor(muted);t.setTextSize(17);t.setText(value);
        t.setBackgroundTintList(android.content.res.ColorStateList.valueOf(green));return t;
    }
    void ask(String caption,EditText t,String action,Done<String> ok){
        LinearLayout wrap=col();wrap.setBackgroundColor(card);pad(wrap,18,8);wrap.addView(t);
        AlertDialog d=dialog(caption).setView(wrap).setPositiveButton(action,null).setNegativeButton("Cancel",null).create();
        d.show();d.getButton(DialogInterface.BUTTON_POSITIVE).setOnClickListener(b->{
            try{ok.accept(t.getText().toString());d.dismiss();}
            catch(Exception ex){t.setError(ex.getMessage()==null?"Check this value":ex.getMessage());}
        });
        d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE);
        t.requestFocus();t.selectAll();
    }
    void jump(){
        EditText t=entry(""+(book.state.index+1));t.setInputType(InputType.TYPE_CLASS_NUMBER);
        ask("Go to page",t,"Go",s->{
            int i;try{i=Integer.parseInt(s);}catch(Exception ex){i=0;}
            if(i<1||i>book.state.pages.size())throw new IllegalArgumentException("Choose 1 to "+book.state.pages.size());go(i-1);
        });
    }
    void search(){reading.search();}
    void readText(String title,String s){
        TextView body=label(s.isEmpty()?"No readable text on this page.":s,15,ink,false);body.setTextIsSelectable(true);
        body.setLineSpacing(0,1.2f);pad(body,18,16);body.setBackgroundColor(card);
        ScrollView scroll=new ScrollView(this);scroll.addView(body);
        AlertDialog.Builder box=dialog(title).setView(scroll).setPositiveButton("Close",null);
        if(!s.isEmpty())box.setNeutralButton("Copy all",(d,i)->{
            ClipboardManager cb=getSystemService(ClipboardManager.class);cb.setPrimaryClip(ClipData.newPlainText(title,s));note("Copied");
        });box.show();
    }
    void more(){
        String toolbar=prefs.getBoolean("compact",false)?"Show tool labels":"Compact toolbar";
        String nightMode=night?"Light paper":"Dark paper",themeName=dark?"Light interface":"Dark interface";
        String[] items=book.locked?new String[]{"Reading view","Switch documents","Split view",nightMode,themeName,"Close PDF"}:
            new String[]{"PDF tools","Reading view","Contents","Comments","Switch documents","Split view","Bookmarks","Read aloud","Share PDF","Print","Export a copy","Extract pages","Add pages","Page text",toolbar,nightMode,themeName,"Close PDF"};
        menu("Document",items,i->{
            String item=items[i];
            if(item.equals("PDF tools"))workbench.tools();
            else if(item.equals("Reading view"))study.open();
            else if(item.equals("Contents"))review.contents();
            else if(item.equals("Comments"))review.comments();
            else if(item.equals("Switch documents"))switchDoc();
            else if(item.equals("Split view"))workspace.choose();
            else if(item.equals("Bookmarks"))workspace.places();
            else if(item.equals("Read aloud"))reading.aloud();
            else if(item.equals("Close PDF"))closeBook();
            else if(item.equals(nightMode)){night=!night;prefs.edit().putBoolean("night",night).apply();paper.setBackgroundColor(night?0xff080b0a:desk);paper.invalidate();}
            else if(item.equals(themeName))theme();
            else if(item.equals(toolbar))compact();
            else if(item.equals("Page text")){Book b=book;task("Reading text…",()->b.text(b.state.page()),s->readText("Page "+(b.state.index+1),s));}
            else if(item.equals("Add pages"))addPages();
            else if(item.equals("Extract pages"))pageRange(0);
            else if(item.equals("Export a copy"))output.menu();
            else if(item.equals("Share PDF"))share();
            else if(item.equals("Print"))printDoc();
        });
    }
    void compact(){
        boolean hide=!prefs.getBoolean("compact",false);
        prefs.edit().putBoolean("compact",hide).apply();
        reader();if(hide)note("Hold an icon for its name.");
    }
    void addPages(){
        menu("Insert after page "+(book.state.index+1),new String[]{"Blank page","Pages from a PDF","Photos","Ruled page","Grid page"},choice->{
            if(choice==0){book.add(Collections.singletonList(Book.blank()),book.state.index+1);update(true);}
            else if(choice>=3)template(choice==4,false);
            else pick(choice==1?APPEND:ADD_PHOTOS);
        });
    }
    volatile int gridVersion;
    final android.util.LruCache<Leaf,Bitmap> thumbs=new android.util.LruCache<Leaf,Bitmap>(7*1024*1024){
        public int sizeOf(Leaf k,Bitmap v){return v.getAllocationByteCount();}
    };
    @Override public void onConfigurationChanged(Configuration c){
        super.onConfigurationChanged(c);if(study.active()){study.resize();return;}workspace.resized();if(gridMode&&!busy)grid();
    }
    void grid(){
        drafts.track(book,false);
        if(paper!=null)paper.ticket++;
        paper=null;gridMode=true;root.removeAllViews();
        LinearLayout body=col();root.addView(body);
        LinearLayout bar=row();bar.setBackgroundColor(card);pad(bar,4,3);body.addView(bar,lp(MATCH,dp(55)));
        addIcon(bar,"back","Back to reading",this::reader);
        TextView title=label("Pages  ·  "+book.state.pages.size(),18,ink,true);single(title);bar.addView(title,expand());
        if(!book.locked){
            enable(addIcon(bar,"undo","Undo",()->{book.undo();grid();}),!book.undo.isEmpty());
            enable(addIcon(bar,"redo","Redo",()->{book.redo();grid();}),!book.redo.isEmpty());
            addIcon(bar,"add","Insert pages",this::addPages);
            addIcon(bar,"more","Page actions",()->menu("Pages",new String[]{"Extract to PDF","Delete pages","Rotate pages","Keep only selected pages","Save a copy","Split into PDFs · ZIP","Headers and page numbers"},k->{if(k==4)save(null,false);else if(k==5)output.export(Output.SPLIT);else if(k==6)output.labelPages();else pageRange(k);}));
        }
        TextView hint=label(book.locked?"Tap a page to open it.":"Tap to open. Hold and drag to reorder.",13,muted,false);
        hint.setGravity(Gravity.CENTER);pad(hint,8,12);body.addView(hint,lp(MATCH,WRAP));
        GridView grid=new GridView(this);int version=++gridVersion;
        int columns=Math.max(2,Math.min(6,getResources().getConfiguration().screenWidthDp/155));
        grid.setNumColumns(columns);grid.setHorizontalSpacing(dp(12));grid.setVerticalSpacing(dp(12));pad(grid,12,6);
        grid.setClipToPadding(false);grid.setStretchMode(GridView.STRETCH_COLUMN_WIDTH);grid.setSelector(new ColorDrawable(0));
        int height=Math.max(135,Math.min(224,(getResources().getConfiguration().screenWidthDp/columns-38)*13/10));
        grid.setAdapter(new BaseAdapter(){
            public int getCount(){return book==null?0:book.state.pages.size();}
            public Object getItem(int i){return book.state.pages.get(i);}
            public long getItemId(int i){return i;}
            public View getView(int i,View old,ViewGroup parent){
                Leaf p=book.state.pages.get(i);
                LinearLayout cell=col();pad(cell,6,6);
                GradientDrawable frame=shape(card,15);frame.setStroke(dp(i==book.state.index?2:1),i==book.state.index?green:border);cell.setBackground(frame);
                LinearLayout head=row();TextView number=label("  "+(i+1),14,ink,true);head.addView(number,expand());
                if(!book.locked)addIcon(head,"more","Page "+(i+1)+" options",()->pageMenu(i));
                cell.addView(head,lp(MATCH,dp(35)));
                ImageView photo=new ImageView(MainActivity.this);photo.setBackground(shape(desk,6));photo.setScaleType(ImageView.ScaleType.FIT_CENTER);
                photo.setContentDescription("Open page "+(i+1));pad(photo,5,5);
                cell.addView(photo,lp(MATCH,dp(height)));
                photo.setOnClickListener(v->{if(!busy){book.state.index=i;reader();}});
                Bitmap thumb=thumbs.get(p);if(thumb!=null)photo.setImageBitmap(thumb);
                else photo.post(()->{
                    if(!gridMode||!photo.isAttachedToWindow()||version!=gridVersion||!alive)return;
                    worker.execute(()->{
                        if(version!=gridVersion||!gridMode||!alive)return;
                        try{
                            Bitmap bm=Book.render(p,340,110000,true);
                            runOnUiThread(()->{if(alive&&gridMode&&version==gridVersion){thumbs.put(p,bm);if(photo.isAttachedToWindow())photo.setImageBitmap(bm);}});
                        }catch(Exception|LinkageError|OutOfMemoryError ignored){}
                    });
                });
                if(!book.locked){
                    photo.setOnLongClickListener(v->!busy&&v.startDragAndDrop(ClipData.newPlainText("Page","Page"),new View.DragShadowBuilder(v),Integer.valueOf(i),0));
                    cell.setOnDragListener((v,e)->{
                        if(!(e.getLocalState() instanceof Integer)||version!=gridVersion||busy)return false;
                        switch(e.getAction()){
                            case DragEvent.ACTION_DRAG_ENTERED:v.setAlpha(.53f);break;
                            case DragEvent.ACTION_DRAG_EXITED:case DragEvent.ACTION_DRAG_ENDED:v.setAlpha(1);break;
                            case DragEvent.ACTION_DROP:
                                int from=(Integer)e.getLocalState();book.relocate(from,i);v.post(()->{if(gridMode&&version==gridVersion)MainActivity.this.grid();});break;
                        }return true;
                    });
                    LinearLayout foot=row();foot.setGravity(Gravity.CENTER);
                    for(String name:new String[]{"rotate","copy","trash"}){
                        Icons b=ico(name,name.equals("rotate")?"Rotate clockwise":name.equals("copy")?"Duplicate page":"Delete page",
                                name.equals("trash")?0xffce494e:green,()->{
                            if(name.equals("rotate"))book.turn(i);else if(name.equals("copy")){if(book.state.pages.size()>=MAX_PAGES){note("Page limit reached.");return;}book.add(Collections.singletonList(p.copy()),i+1);}
                            else{if(book.state.pages.size()<2){note("Keep at least one page.");return;}book.delete(i);}
                            MainActivity.this.grid();
                        });
                        b.dp=18;foot.addView(b,new LinearLayout.LayoutParams(0,dp(42),1));
                    }
                    cell.addView(foot,lp(MATCH,dp(42)));
                }
                return cell;
            }
        });
        body.addView(grid,new LinearLayout.LayoutParams(MATCH,0,1));grid.setSelection(book.state.index);
    }
    void pageMenu(int i){
        menu("Page "+(i+1),new String[]{"Move to position","Extract this page","Insert after this page"},n->{
            if(n==0){
                EditText e=entry(""+(i+1));e.setInputType(InputType.TYPE_CLASS_NUMBER);
                ask("New position",e,"Move",s->{int to=Integer.parseInt(s);if(to<1||to>book.state.pages.size())throw new IllegalArgumentException("Enter a valid page number.");book.relocate(i,to-1);grid();});
            }else if(n==1)save(Collections.singletonList(book.state.pages.get(i)),false);
            else{book.state.index=i;addPages();}
        });
    }
    void pageRange(int action){
        EditText t=entry("");t.setHint("1-3,5,8-9 or odd, even, all");t.setSingleLine(true);
        ask(new String[]{"Extract pages","Delete pages","Rotate pages","Keep pages"}[action],t,action==0?"Export":"Apply",value->{
            int[] pick=Book.range(value,book.state.pages.size());ArrayList<Leaf> list=new ArrayList<>();
            for(int i:pick)list.add(book.state.pages.get(i));
            if(action==0){save(list,false);return;}
            ArrayList<Leaf> output=new ArrayList<>(book.state.pages);
            if(action==1){
                if(pick.length==output.size())throw new IllegalArgumentException("Keep at least one page.");
                output.removeAll(list);
            }else if(action==2)for(int i:pick){Leaf page=output.get(i).copy();page.turn=(page.turn+1)%4;output.set(i,page);}
            else output=list;
            book.commit(new Frame(output,0));update(true);
        });
    }

    File pending;
    boolean fullSave,closeAfter;
    String outputName,outputMime;
    Book targetBook;
    Book.Frame outputFrame;
    void save(List<Leaf> selection,boolean after){
        Book b=book;if(b==null||b.locked)return;
        Book.Frame snapshot=b.state;ArrayList<Leaf> pages=new ArrayList<>(selection==null?snapshot.pages:selection);
        String name=Book.stem(b.title)+(PdfTools.hasRedaction(b.state.pages)?" - redacted.pdf":selection==null?" - edited.pdf":" - pages.pdf");
        task("Preparing PDF…",()->b.export(pages),file->chooseDestination(file,b,snapshot,name,"application/pdf",selection==null,after));
    }
    void png(){
        Book b=book;Leaf p=b.state.page();String name=Book.stem(b.title)+" - page "+(b.state.index+1)+".png";
        task("Rendering page…",()->{
            File f=File.createTempFile("page-",".png",b.dir);
            Bitmap bitmap=Book.render(p,2500,4800000,true);
            try(OutputStream to=new FileOutputStream(f)){if(!bitmap.compress(Bitmap.CompressFormat.PNG,100,to))throw new IOException("Could not save this image.");}
            finally{bitmap.recycle();}return f;
        },f->chooseDestination(f,b,b.state,name,"image/png",false,false));
    }
    void clearExport(){if(pending!=null)pending.delete();pending=null;targetBook=null;outputFrame=null;closeAfter=false;}
    void chooseDestination(File f,Book b,Book.Frame snapshot,String name,String mime,boolean full,boolean after){
        pending=f;targetBook=b;outputFrame=snapshot;fullSave=full;closeAfter=after;outputName=name;outputMime=mime;
        Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).setType(mime).addCategory(Intent.CATEGORY_OPENABLE).putExtra(Intent.EXTRA_TITLE,name);
        try{startActivityForResult(i,WRITE);}catch(ActivityNotFoundException e){clearExport();note("Install a file picker to save a copy.");}
    }
    static boolean sameDocument(Uri first,Uri second){
        if(first==null||second==null)return false;
        if(first.equals(second))return true;
        if(!"content".equals(first.getScheme())||!"content".equals(second.getScheme())
            ||!Objects.equals(first.getAuthority(),second.getAuthority()))return false;
        try{
            return android.provider.DocumentsContract.getDocumentId(first)
                .equals(android.provider.DocumentsContract.getDocumentId(second));
        }catch(IllegalArgumentException|NullPointerException bad){return false;}
    }
    // Some file providers accept a write and silently leave only a prefix.
    // Reopen the chosen file before releasing a draft or closing a document.
    void verifyCopy(File staged,Uri dest)throws IOException{
        try(InputStream reopened=getContentResolver().openInputStream(dest);
            InputStream local=new FileInputStream(staged)){
            if(reopened==null)throw new IOException();
            DataInputStream remote=new DataInputStream(reopened);
            byte[] left=new byte[65536],right=new byte[left.length];
            int n;
            while((n=local.read(left))!=-1){
                if(Thread.currentThread().isInterrupted())throw new InterruptedIOException();
                remote.readFully(right,0,n);
                if(!Arrays.equals(left,right))throw new IOException();
            }
            if(remote.read()!=-1)throw new IOException();
        }catch(IOException|RuntimeException bad){
            throw new IOException("Could not verify the saved PDF. Your tab is still open. Check the copy or save to a different folder.",bad);
        }
    }
    void writeTo(Uri dest){
        if(pending==null||book!=targetBook||book==null){clearExport();note("Choose Save a copy again.");return;}
        for(Book b:tabs){
            if(sameDocument(dest,b.original)){clearExport();note("Please choose a new file for your copy.");return;}
            for(Book.Source s:b.sources)if(sameDocument(dest,s.uri)){clearExport();note("Choose a different name to keep the original.");return;}
        }
        File f=pending;boolean verify=fullSave;
        task("Saving your copy…",()->{
            try(InputStream in=new BufferedInputStream(new FileInputStream(f));OutputStream out=getContentResolver().openOutputStream(dest,"wt")){
                Book.copy(in,out,Long.MAX_VALUE);
            }
            if(verify)verifyCopy(f,dest);
            return Book.name(this,dest);
        },actualName->{
            boolean close=closeAfter;
            if(fullSave){
                book.saved=outputFrame;
                if(!book.dirty())drafts.remove(book);
                book.original=dest;book.title=actualName;persist(dest);remember();workspace.save();
            }else if(outputMime.equals("application/pdf")){persist(dest);remember(new Recent(dest,actualName,0,0));}
            clearExport();note("Saved "+actualName);
            if(close&&!book.dirty())removeBook();else update(false);
        },e->{clearExport();error(e);},null);
    }
    void share(){
        Book b=book;
        task("Preparing a share copy…",()->{
            File pdf=b.export(b.state.pages);
            try{return ShareProvider.prepare(this,pdf,Book.stem(b.title)+".pdf");}finally{pdf.delete();}
        },u->{
            Intent i=new Intent(Intent.ACTION_SEND).setType("application/pdf").putExtra(Intent.EXTRA_STREAM,u)
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            i.setClipData(ClipData.newRawUri("PDF",u));startActivity(Intent.createChooser(i,"Share PDF"));
        });
    }
    void printDoc(){
        PrintManager manager=getSystemService(PrintManager.class);
        if(manager==null){note("Printing isn’t available on this device.");return;}
        Book b=book;Book.Frame snapshot=b.state;String name=b.title;
        manager.print(name,new PrintDocumentAdapter(){
            public void onLayout(PrintAttributes a,PrintAttributes c,CancellationSignal signal,LayoutResultCallback callback,Bundle extra){
                if(signal.isCanceled()){callback.onLayoutCancelled();return;}
                callback.onLayoutFinished(new PrintDocumentInfo.Builder(name).setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT).setPageCount(snapshot.pages.size()).build(),true);
            }
            public void onWrite(PageRange[] ranges,ParcelFileDescriptor fd,CancellationSignal signal,WriteResultCallback result){
                worker.execute(()->{
                    ArrayList<Leaf> list=new ArrayList<>();
                    for(int j=0;j<snapshot.pages.size();j++)for(PageRange r:ranges)if(r.getStart()<=j&&j<=r.getEnd()){list.add(snapshot.pages.get(j));break;}
                    try(OutputStream out=new ParcelFileDescriptor.AutoCloseOutputStream(fd)){
                        if(signal.isCanceled()){result.onWriteCancelled();return;}
                        File file=b.export(list);
                        try(InputStream in=new FileInputStream(file)){Book.copy(in,out,Long.MAX_VALUE);}finally{file.delete();}
                    }catch(Exception|OutOfMemoryError e){result.onWriteFailed("Unable to print these pages.");return;}
                    if(signal.isCanceled())result.onWriteCancelled();else result.onWriteFinished(ranges);
                });
            }
        },null);
    }
}
