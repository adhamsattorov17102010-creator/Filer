// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import org.json.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import static dev.filer.reader.Book.*;
import static dev.filer.reader.MainActivity.*;

/** Local reading positions. Never persist document bytes, passwords, or unsaved edits here. */
final class Workspace {
    final MainActivity a;
    Split pair;
    boolean restoring;
    Workspace(MainActivity app){a=app;}
    boolean enabled(){return a.prefs.getBoolean("restoreTabs",true);}
    void configure(){
        boolean active=enabled();
        a.dialog("Reopen documents").setMessage("Restore saved tabs, pages and zoom when Filer starts. Missing and protected files are skipped. Save edits before leaving. Unsaved changes do not survive a restart.")
          .setNegativeButton("Cancel",null).setPositiveButton(active?"Turn off":"Turn on",(d,i)->{
            a.prefs.edit().putBoolean("restoreTabs",!active).remove("session2").apply();
            if(!active)save();a.note(active?"Reopening off":"Reopening on");
          }).show();
    }
    static boolean eligible(Book b){
        return b!=null&&!b.locked&&b.original!=null&&"content".equals(b.original.getScheme())&&b.saved!=null;
    }
    void save(){
        if(restoring||a.prefs==null||!enabled())return;
        if(pair==null&&a.book!=null&&a.paper!=null&&a.paper.leaf==a.book.state.page())a.book.zoom=a.paper.zoom;
        JSONObject session=new JSONObject();
        try{
            JSONArray books=new JSONArray();
            for(Book b:a.tabs)if(eligible(b)){
                books.put(new JSONArray().put(b.original.toString()).put(b.state.index).put((double)b.zoom));
            }
            session.put("tabs",books);
            if(eligible(a.book))session.put("focus",a.book.original.toString());
            if(pair!=null&&eligible(pair.left.b)&&eligible(pair.right.b)){
                session.put("split",new JSONArray().put((pair.swapped?pair.right:pair.left).info()).put((pair.swapped?pair.left:pair.right).info()).put(pair.linked).put(pair.mode).put((double)pair.ratio));
            }
            a.prefs.edit().putString("session2",session.toString()).apply();
        }catch(JSONException ignored){}
    }
    static int clamp(Book b,int p){return Math.max(0,Math.min(b.state.pages.size()-1,p));}
    static float safeZoom(double z){return (float)(Double.isFinite(z)?Math.max(1,Math.min(z,6)):1);}
    Book find(String uri){
        for(Book b:a.tabs)if(b.original!=null&&b.original.toString().equals(uri))return b;
        return null;
    }
    boolean restore(){
        if(!enabled()||!a.tabs.isEmpty()||a.busy)return false;
        final JSONObject session;
        try{session=new JSONObject(a.prefs.getString("session2","{}"));}catch(JSONException bad){return false;}
        final JSONArray list=session.optJSONArray("tabs");
        if(list==null||list.length()==0)return false;
        AtomicBoolean cancel=new AtomicBoolean();restoring=true;
        a.task("Reopening documents…",()->{
            Restored result=new Restored();
            try{
                for(int i=0;i<Math.min(6,list.length())&&!cancel.get();i++){
                    JSONArray item=list.optJSONArray(i);if(item==null)continue;
                    Uri u=Uri.parse(item.optString(0));if(!"content".equals(u.getScheme()))continue;
                    Book b=new Book(a,Book.name(a,u));b.original=u;
                    try{
                        b.start(b.read(u,""),false);
                        if(b.locked){b.close();continue;}
                        b.state.index=clamp(b,item.optInt(1));b.zoom=safeZoom(item.optDouble(2,1));
                        result.add(b);
                    }catch(Exception skip){b.close();}
                }
                return result;
            }catch(Throwable e){result.close();throw e;}
        },result->{
            restoring=false;
            if(cancel.get()){a.worker.execute(result::close);a.prefs.edit().remove("session2").apply();return;}
            a.tabs.addAll(result);
            Book focus=find(session.optString("focus"));
            JSONArray pairInfo=session.optJSONArray("split");
            if(pairInfo!=null&&pairInfo.optJSONArray(0)!=null&&pairInfo.optJSONArray(1)!=null){
                JSONArray l=pairInfo.optJSONArray(0),r=pairInfo.optJSONArray(1);
                Book first=find(l.optString(0)),second=find(r.optString(0));
                if(first!=null&&second!=null){
                    a.book=first;start(first,second,l.optInt(1),r.optInt(1),safeZoom(l.optDouble(2,1)),safeZoom(r.optDouble(2,1)),pairInfo.optBoolean(2),pairInfo.optInt(3),(float)pairInfo.optDouble(4,.5));
                    return;
                }
            }
            if(focus!=null)a.activate(focus);else a.home();
            save();
            if(result.size()<list.length())a.note("Some documents could not reopen. Choose them in Files.");
        },e->{restoring=false;a.error(e);},cancel);
        return true;
    }
    static final class Restored extends ArrayList<Book> implements Closeable{
        public void close(){for(Book b:this)b.close();}
    }

    // Favorites outlive the recent list, but unpinning the last shortcut releases its file grant.
    List<Recent> favorites(){
        List<Recent> out=new ArrayList<>();List<Recent> recent=a.recents();
        try{
            JSONArray pins=new JSONArray(a.prefs.getString("pins","[]"));
            for(int i=0;i<pins.length();i++){
                JSONArray item=pins.getJSONArray(i);Uri uri=Uri.parse(item.getString(0));
                Recent pin=new Recent(uri,item.getString(1),item.optInt(2),item.optInt(3));
                for(Recent r:recent)if(r.uri.equals(pin.uri))pin=r;
                out.add(pin);
            }
        }catch(Exception ignored){}return out;
    }
    boolean pinned(Uri uri){for(Recent r:favorites())if(r.uri.equals(uri))return true;return false;}
    void toggle(Recent pin){
        List<Recent> pins=favorites();boolean removing=pins.removeIf(r->r.uri.equals(pin.uri));
        if(!removing){
            if(pins.size()>=12){a.note("Unpin a file first. You can pin up to 12.");return;}
            pins.add(0,pin);
        }
        JSONArray list=new JSONArray();
        for(Recent r:pins)list.put(new JSONArray().put(r.uri.toString()).put(r.name).put(r.page).put(r.pages));
        a.prefs.edit().putString("pins",list.toString()).apply();
        if(removing)releaseUnused(pin.uri);
        a.note(removing?"Unpinned":"Pinned on Home");
        if(a.book==null)a.home();
    }
    void releaseUnused(Uri uri){
        if(uri==null||pinned(uri))return;
        for(Recent r:a.recents())if(uri.equals(r.uri))return;
        for(Book b:a.tabs)if(uri.equals(b.original))return;
        try{a.getContentResolver().releasePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);}catch(Exception ignored){}
    }
    void pins(LinearLayout body){
        List<Recent> list=favorites();if(list.isEmpty())return;
        a.gap(body,20);body.addView(a.label("Pinned",18,a.ink,true));a.gap(body,9);
        for(Recent r:list)a.fileRow(body,r.name,"Page "+(r.page+1),"star",()->a.open(r.uri,""),()->options(r));
    }
    void options(Recent r){
        a.menu(r.name,new String[]{"Open",pinned(r.uri)?"Unpin":"Pin on Home","Remove from recent"},i->{
            if(i==0)a.open(r.uri,"");
            if(i==1)toggle(r);
            if(i==2){a.forget(r.uri);a.home();}
        });
    }
    String key(Book b){return "places/"+b.original;}
    TreeMap<Integer,String> places(Book b){
        TreeMap<Integer,String> m=new TreeMap<>();
        if(b.original==null)return m;
        try{
            JSONObject data=new JSONObject(a.prefs.getString(key(b),"{}"));
            Iterator<String> it=data.keys();while(it.hasNext()){
                String k=it.next();int n=Integer.parseInt(k);
                if(n>=0&&n<b.state.pages.size())m.put(n,data.optString(k));
            }
        }catch(Exception ignored){}return m;
    }
    void place(Book b,int page,String name){
        TreeMap<Integer,String> m=places(b);
        if(name==null)m.remove(page);else m.put(page,name);
        JSONObject obj=new JSONObject();
        try{for(Map.Entry<Integer,String> e:m.entrySet())obj.put(e.getKey().toString(),e.getValue());}catch(JSONException ignored){return;}
        a.prefs.edit().putString(key(b),obj.toString()).apply();
    }
    void places(){
        Book b=a.book;
        if(!eligible(b)){a.note("Save an unprotected copy first to keep bookmarks.");return;}
        TreeMap<Integer,String> m=places(b);int current=b.state.index;
        ArrayList<Integer> pages=new ArrayList<>(m.keySet());
        ArrayList<String> options=new ArrayList<>();
        options.add(m.containsKey(current)?"Rename this bookmark":"Bookmark this page");
        options.add(pinned(b.original)?"Unpin from Home":"Pin PDF on Home");
        for(int page:pages)options.add((page+1)+"   ·   "+m.get(page));
        a.menu("Bookmarks on this device",options.toArray(new String[0]),choice->{
            if(choice==0){namePlace(b,current,m.get(current));return;}
            if(choice==1){toggle(new Recent(b.original,b.title,current,b.state.pages.size()));return;}
            int page=pages.get(choice-2);
            a.menu(m.get(page),new String[]{"Go to page "+(page+1),"Rename","Remove"},i->{
                if(i==0)a.go(page);
                if(i==1)namePlace(b,page,m.get(page));
                if(i==2){place(b,page,null);places();}
            });
        });
    }
    void namePlace(Book b,int page,String old){
        EditText t=a.entry(old==null?"Page "+(page+1):old);t.setSingleLine(true);
        a.ask("Bookmark page "+(page+1),t,"Save",s->{
            if(s.trim().isEmpty()||s.length()>90)throw new IllegalArgumentException("Use 1 to 90 characters.");
            place(b,page,s.trim());a.note("Bookmark saved on this device");
        });
    }

    void choose(){
        ArrayList<Book> other=new ArrayList<>(a.tabs);other.remove(a.book);
        ArrayList<String> labels=new ArrayList<>();
        labels.add("Open another PDF");labels.add("Another page of this PDF");
        for(Book b:other)labels.add(b.title);
        a.menu("Split view",labels.toArray(new String[0]),i->{
            if(i==0){a.pick(MainActivity.SPLIT);return;}
            split(i==1?a.book:other.get(i-2));
        });
    }
    void split(Book second){
        Book first=a.book;if(first==null)return;
        if(!a.tabs.contains(second))a.tabs.add(second);
        int i=first.state.index;
        int j=first==second?(i+1<first.state.pages.size()?i+1:Math.max(0,i-1)):second.state.index;
        a.note("Tap a pane to read or edit it full screen.");
        start(first,second,i,j,a.paper==null?first.zoom:a.paper.zoom,first==second?1:second.zoom,false,a.prefs.getInt("splitAxis",0),.5f);
    }
    void start(Book first,Book second,int i,int j,float z,float otherZoom,boolean sync,int mode,float ratio){
        if(a.paper!=null)a.paper.ticket++;
        a.tool=HAND;a.gridMode=false;a.paper=null;a.focus=false;a.book=first;
        a.root.removeAllViews();
        pair=new Split(first,second,i,j,z,otherZoom,sync,mode,ratio);a.root.addView(pair.body);save();
    }
    void close(){if(pair!=null)pair.open(pair.swapped?pair.right:pair.left);}
    void resized(){if(pair!=null)pair.layout();}
    final class Pane {
        final Book b;final LinearLayout group;final Paper paper;final TextView title;
        final View prev,next;int index;
        Pane(Book doc,int page,float zoom){
            b=doc;group=a.col();group.setBackgroundColor(a.card);
            LinearLayout bar=a.row();group.addView(bar,a.lp(MATCH,a.dp(40)));
            prev=a.addIcon(bar,"prev","Previous page of "+doc.title,()->step(-1));
            title=a.label("",12,a.ink,true);title.setGravity(Gravity.CENTER);a.single(title);
            a.tap(title,0,8,this::jump);bar.addView(title,a.expand());
            next=a.addIcon(bar,"next","Next page of "+doc.title,()->step(1));
            paper=new Paper(a);paper.pane=this;paper.setBackgroundColor(a.night?0xff080b0a:a.desk);
            group.addView(paper,new LinearLayout.LayoutParams(MATCH,0,1));
            show(page);paper.zoom=zoom;
        }
        void jump(){
            EditText t=a.entry(""+(index+1));t.setInputType(InputType.TYPE_CLASS_NUMBER);
            a.ask("Page in "+b.title,t,"Go",s->{
                int n=Integer.parseInt(s);if(n<1||n>b.state.pages.size())throw new IllegalArgumentException("Page out of range.");move(n-1);
            });
        }
        void show(int n){
            index=clamp(b,n);float zoom=paper.zoom;paper.show(b.state.pages.get(index),true);
            if(zoom>1f)paper.setZoom(zoom,paper.getWidth()/2f,paper.getHeight()/2f);
            title.setText((index+1)+"/"+b.state.pages.size()+"  "+Book.stem(b.title));
            title.setContentDescription(b.title+", page "+(index+1)+" of "+b.state.pages.size()+". Jump to page.");
            a.enable(prev,index>0);a.enable(next,index+1<b.state.pages.size());
        }
        void move(int n){
            if(pair==null||n<0||n==index||n>=b.state.pages.size())return;
            int delta=n-index;show(n);
            if(pair.linked){Pane other=pair.other(this);int to=clamp(other.b,other.index+delta);if(to!=other.index)other.show(to);}
            pair.remember();save();
        }
        void step(int delta){move(index+delta);}
        void full(){if(pair!=null)pair.open(this);}
        JSONArray info()throws JSONException{return new JSONArray().put(b.original.toString()).put(index).put((double)paper.zoom);}
    }
    final class Split {
        final LinearLayout body=a.col(),canvas=a.row(),bar=a.row();
        final Pane left,right;
        final View grip;
        final TextView link;
        int mode;boolean linked,swapped;float ratio;
        // A short, bounded coast. Use raw pointer coordinates because the handle itself moves.
        final class Divider extends Touch.Frame implements View.OnTouchListener {
            float speed,carry,last,origin;
            long stamp,grabbed;
            boolean moved;
            int span(){return Math.max(1,(vertical()?canvas.getHeight():canvas.getWidth())-a.dp(18));}
            boolean move(float value){
                float next=Math.max(.25f,Math.min(.75f,value));
                if(next!=ratio){ratio=next;weights();}
                return next==value;
            }
            public boolean onTouch(View v,MotionEvent e){
                int event=e.getActionMasked();long now=e.getEventTime();
                float at=vertical()?e.getRawY():e.getRawX();
                if(event==MotionEvent.ACTION_DOWN){
                    carry=scheduled?speed:0;stop();speed=0;grabbed=stamp=now;
                    last=origin=at;moved=false;grip.setBackground(a.shape(a.green,3));
                }else if(event==MotionEvent.ACTION_MOVE){
                    float delta=(at-last)/span();long ms=now-stamp;
                    moved|=Math.abs(at-origin)>a.touch.slop;
                    if(ms>0)speed=Touch.clamp(delta*1000/ms*.7f+speed*.3f,1.7f);
                    move(ratio+delta);last=at;stamp=now;
                }else if(event==MotionEvent.ACTION_UP||event==MotionEvent.ACTION_CANCEL){
                    grip.setBackground(a.shape(a.muted,3));
                    speed=Touch.handoff(moved&&now-stamp<70?speed:0,carry,now-grabbed);
                    if(event==MotionEvent.ACTION_UP&&!a.touch.reduced()&&Math.abs(speed)>.13f)start();
                    else{speed=0;save();}
                }
                return true;
            }
            boolean step(float dt){
                if(pair!=Split.this||!canvas.isAttachedToWindow())return false;
                float decay=(float)Math.exp(-16*dt);
                boolean more=!a.touch.reduced()&&move(ratio+speed*(1-decay)/16);
                speed*=decay;
                if(!more||Math.abs(speed)*span()<6){speed=0;save();return false;}
                return true;
            }
        }
        final Divider divider=new Divider();
        Split(Book first,Book second,int i,int j,float z,float otherZoom,boolean sync,int axis,float share){
            left=new Pane(first,i,z);right=new Pane(second,j,otherZoom);mode=axis;linked=sync;ratio=Math.max(.25f,Math.min(.75f,share));
            bar.setBackgroundColor(a.card);body.addView(bar,a.lp(MATCH,a.dp(46)));
            a.addIcon(bar,"back","Exit split view",Workspace.this::close);
            TextView title=a.label("Split view",15,a.ink,true);a.single(title);bar.addView(title,a.expand());
            link=a.pill("",a.tint,a.green,()->{linked=!linked;updateLink();save();});a.pad(link,11,4);link.setMinHeight(0);
            bar.addView(link,a.lp(WRAP,a.dp(34)));updateLink();
            a.addIcon(bar,"swap","Swap panes",()->{swapped=!swapped;ratio=1-ratio;layout();save();});
            a.addIcon(bar,"split","Split layout",()->a.menu("Split layout",new String[]{"Automatic","Side by side","Top and bottom","Reset divider"},k->{
                if(k==3)ratio=.5f;else{mode=k;a.prefs.edit().putInt("splitAxis",k).apply();}
                layout();save();
            }));
            body.addView(canvas,new LinearLayout.LayoutParams(MATCH,0,1));canvas.setBackgroundColor(a.border);
            grip=new View(a);grip.setContentDescription("Drag to resize panes");
            grip.setOnTouchListener(divider);
            layout();
        }
        Pane other(Pane pane){return left==pane?right:left;}
        void updateLink(){link.setText(linked?"Linked":"Link");link.setContentDescription(linked?"Unlink page turns":"Link page turns");}
        boolean vertical(){return mode==2||(mode==0&&a.getResources().getConfiguration().orientation!=android.content.res.Configuration.ORIENTATION_LANDSCAPE);}
        LinearLayout.LayoutParams part(float w){return new LinearLayout.LayoutParams(vertical()?MATCH:0,vertical()?0:MATCH,w);}
        void weights(){canvas.getChildAt(0).setLayoutParams(part(ratio));canvas.getChildAt(2).setLayoutParams(part(1-ratio));}
        void layout(){
            divider.stop();canvas.removeAllViews();boolean vert=vertical();canvas.setOrientation(vert?LinearLayout.VERTICAL:LinearLayout.HORIZONTAL);
            canvas.addView((swapped?right:left).group,part(ratio));
            FrameLayout handle=new FrameLayout(a);handle.setBackgroundColor(a.border);grip.setBackground(a.shape(a.muted,3));
            if(grip.getParent()!=null)((ViewGroup)grip.getParent()).removeView(grip);
            handle.addView(grip,new FrameLayout.LayoutParams(a.dp(vert?40:4),a.dp(vert?4:40),Gravity.CENTER));
            handle.setOnTouchListener((v,e)->grip.dispatchTouchEvent(e));
            canvas.addView(handle,a.lp(vert?MATCH:a.dp(18),vert?a.dp(18):MATCH));
            canvas.addView((swapped?left:right).group,part(1-ratio));
        }
        void remember(){
            left.b.state.index=left.index;left.b.zoom=left.paper.zoom;
            if(right.b!=left.b){right.b.state.index=right.index;right.b.zoom=right.paper.zoom;}
        }
        void open(Pane pane){
            remember();pane.b.state.index=pane.index;pane.b.zoom=pane.paper.zoom;
            pair=null;a.activate(pane.b);a.remember();save();
        }
    }
}
