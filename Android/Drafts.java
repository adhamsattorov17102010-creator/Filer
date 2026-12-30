// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;
import android.graphics.*;
import android.widget.*;
import java.util.*;
import java.io.*;
import java.util.zip.*;
import java.util.concurrent.atomic.AtomicBoolean;
import static dev.filer.reader.Book.*;

/** One private checkpoint per editable tab. Archives are internal only, never imported from a URI. */
final class Drafts {
    static final long LIMIT=96L<<20,TOTAL=256L<<20,DAY=86400000L;
    static final int MAGIC=0x46445201;
    final MainActivity a;
    Drafts(MainActivity a){this.a=a;}
    static File folder(android.content.Context ctx){return new File(ctx.getNoBackupFilesDir(),"drafts");}
    static File path(Book b){return new File(folder(b.ctx),b.draftId+".draft");}
    static boolean allowed(Book b,Frame frame){
        return !b.locked&&frame!=null&&!PdfTools.hasRedaction(frame.pages)&&!PdfTools.hasRedaction(b.state.pages);
    }
    File[] files(){
        File[] list=folder(a).listFiles((d,n)->n.matches("[0-9a-f-]{36}\\.draft"));
        if(list==null)return new File[0];
        Arrays.sort(list,(x,y)->Long.compare(y.lastModified(),x.lastModified()));return list;
    }
    void clean(){
        File[] all=folder(a).listFiles();if(all==null)return;
        for(File f:all){
            long age=System.currentTimeMillis()-f.lastModified();
            if((f.getName().endsWith(".draft")&&age>7*DAY)||(f.getName().endsWith(".tmp")&&age>DAY))f.delete();
        }
    }
    static void string(DataOutputStream d,String s)throws IOException{
        if(s==null){d.writeInt(-1);return;}
        byte[] raw=s.getBytes("UTF-8");if(raw.length>4000000)throw new IOException("A text block is too large for draft storage.");
        d.writeInt(raw.length);d.write(raw);
    }
    static int checked(int n,int max)throws IOException{
        if(n<0||n>max)throw new IOException("Invalid draft data.");return n;
    }
    static String string(DataInputStream in)throws IOException{
        int n=in.readInt();if(n==-1)return null;
        byte[] data=new byte[checked(n,4000000)];in.readFully(data);return new String(data,"UTF-8");
    }
    static void writePage(DataOutputStream d,Leaf p,List<Source> sources,List<Bitmap> images)throws IOException{
        d.writeInt(p.source==null?-1:sources.indexOf(p.source));d.writeInt(p.number);d.writeInt(p.turn);
        d.writeFloat(p.width);d.writeFloat(p.height);
        d.writeInt(checked(p.revisions.size(),20000));
        for(Map.Entry<String,String> edit:p.revisions.entrySet()){string(d,edit.getKey());string(d,edit.getValue());}
        d.writeInt(checked(p.marks.size(),100000));
        for(Mark m:p.marks){
            d.writeInt(m.type);d.writeInt(m.color);d.writeFloat(m.width);d.writeInt(m.turn);
            d.writeFloat(m.x);d.writeFloat(m.y);d.writeFloat(m.w);d.writeFloat(m.h);string(d,m.text);
            d.writeInt(m.image==null?-1:images.indexOf(m.image));
            d.writeInt(m.xy==null?0:checked(m.xy.length,80000));
            if(m.xy!=null)for(float f:m.xy)d.writeFloat(f);
        }
        d.writeBoolean(p.scan!=null);
        if(p.scan!=null){
            d.writeInt(p.scan.confidence);string(d,p.scan.text);d.writeInt(checked(p.scan.words.size(),100000));
            for(Scan.Word word:p.scan.words){
                string(d,word.value);d.writeFloat(word.x);d.writeFloat(word.y);
                d.writeFloat(word.w);d.writeFloat(word.h);d.writeInt(word.turn);
            }
        }
    }
    static Leaf readPage(DataInputStream in,List<List<Leaf>> sources,List<Bitmap> images)throws IOException{
        int src=in.readInt(),number=checked(in.readInt(),MAX_PAGES),turn=checked(in.readInt(),3);
        float w=in.readFloat(),h=in.readFloat();
        if(!Float.isFinite(w+h)||w<1||h<1||w>100000||h>100000)throw new IOException("Invalid page dimensions.");
        Leaf p;
        if(src==-1)p=new Leaf(null,0,w,h);
        else{
            List<Leaf> list=sources.get(checked(src,sources.size()-1));
            p=list.get(checked(number,list.size()-1)).copy();
        }
        p.turn=turn;
        for(int j=checked(in.readInt(),20000);j>0;j--)p.revisions.put(string(in),string(in));
        for(int j=checked(in.readInt(),100000);j>0;j--){
            Mark m=new Mark(checked(in.readInt(),NOTE),in.readInt(),in.readFloat());m.turn=checked(in.readInt(),3);
            if(m.type==REDACT)throw new IOException("Draft recovery is disabled for redactions.");
            m.x=in.readFloat();m.y=in.readFloat();m.w=in.readFloat();m.h=in.readFloat();m.text=string(in);
            int k=in.readInt();if(k!=-1)m.image=images.get(checked(k,images.size()-1));
            int n=checked(in.readInt(),80000);
            if(n%2!=0||(m.type==PHOTO&&m.image==null))throw new IOException("Incomplete draft artwork.");
            if(n>0){m.xy=new float[n];for(int t=0;t<n;t++)m.xy[t]=in.readFloat();}
            p.marks.add(m);
        }
        if(in.readBoolean()){
            int confidence=in.readInt();String text=string(in);ArrayList<Scan.Word> words=new ArrayList<>();
            for(int j=checked(in.readInt(),100000);j>0;j--)
                words.add(new Scan.Word(string(in),in.readFloat(),in.readFloat(),in.readFloat(),in.readFloat(),checked(in.readInt(),3)));
            p.scan=new Scan.Layer(text,words,confidence);
        }
        return p;
    }
    static void checkpoint(Book b,Frame f,AtomicBoolean cancelled)throws IOException{
        if(!allowed(b,f))throw new IOException("Protected or redacted pages cannot be kept as drafts.");
        File target=path(b),root=target.getParentFile();
        if(!root.isDirectory()&&!root.mkdirs())throw new IOException("Private storage unavailable.");
        long occupied=0,estimate=0;File[] all=root.listFiles();
        if(all!=null)for(File file:all)if(!file.equals(target)&&file.getName().endsWith(".draft"))occupied+=file.length();
        ArrayList<Source> sources=new ArrayList<>();ArrayList<Bitmap> images=new ArrayList<>();
        for(Leaf p:f.pages){
            if(p.source!=null&&!sources.contains(p.source)){sources.add(p.source);estimate+=p.source.file.length();}
            for(Mark m:p.marks)if(m.image!=null&&!images.contains(m.image))images.add(m.image);
        }
        if(estimate>LIMIT||occupied+estimate>TOTAL||estimate+8388608L>root.getUsableSpace())
            throw new IOException("Insufficient draft space. Save a PDF copy instead.");
        File temp=File.createTempFile("pending-",".tmp",root);
        try{
            try(FileOutputStream stream=new FileOutputStream(temp);ZipOutputStream out=new ZipOutputStream(new BufferedOutputStream(stream))){
                out.setLevel(1);
                out.putNextEntry(new ZipEntry("document"));
                DataOutputStream d=new DataOutputStream(out);
                d.writeInt(MAGIC);string(d,b.title);d.writeInt(f.index);d.writeInt(f.pages.size());
                d.writeInt(sources.size());d.writeInt(checked(images.size(),1000));
                for(Leaf p:f.pages){
                    if(cancelled.get())throw new InterruptedIOException();
                    writePage(d,p,sources,images);
                }
                d.flush();out.closeEntry();
                for(int i=0;i<sources.size();i++){
                    if(cancelled.get())throw new InterruptedIOException();
                    out.putNextEntry(new ZipEntry("source-"+i));
                    try(InputStream in=new FileInputStream(sources.get(i).file)){
                        byte[] block=new byte[65536];int n;
                        while((n=in.read(block))!=-1){if(cancelled.get())throw new InterruptedIOException();out.write(block,0,n);}
                    }
                    out.closeEntry();
                }
                for(int i=0;i<images.size();i++){
                    if(cancelled.get())throw new InterruptedIOException();
                    out.putNextEntry(new ZipEntry("photo-"+i));
                    if(!images.get(i).compress(Bitmap.CompressFormat.PNG,100,out))throw new IOException("Unable to store picture.");
                    out.closeEntry();
                }
                out.finish();out.flush();stream.getFD().sync();
            }
            if(temp.length()>LIMIT||temp.length()+occupied>TOTAL)throw new IOException("Draft is too large. Save a copy.");
            try(ZipFile verify=new ZipFile(temp)){
                if(verify.size()!=1+sources.size()+images.size())throw new IOException("Draft verification failed.");
            }
            synchronized(cancelled){
                if(cancelled.get())throw new InterruptedIOException();
                if(!temp.renameTo(target))throw new IOException("Could not finish saving the draft.");
            }
        }finally{temp.delete();}
    }
    static InputStream entry(ZipFile z,String name)throws IOException{
        ZipEntry e=z.getEntry(name);
        if(e==null||e.getSize()<0||e.getSize()>LIMIT)throw new IOException("Draft is incomplete.");
        return z.getInputStream(e);
    }
    static DataInputStream header(ZipFile z)throws IOException{
        DataInputStream d=new DataInputStream(new BufferedInputStream(entry(z,"document")));
        if(d.readInt()!=MAGIC)throw new IOException("Unsupported draft.");return d;
    }
    static Book restore(android.content.Context context,File file)throws IOException{
        Book b=new Book(context,"Recovered.pdf");
        boolean ok=false;
        try(ZipFile z=new ZipFile(file);DataInputStream d=header(z)){
            b.draftId=file.getName().replace(".draft","");
            String name=string(d);if(name==null)throw new IOException("Missing draft name.");
            b.title=name;
            int index=d.readInt(),count=checked(d.readInt(),MAX_PAGES),inputs=checked(d.readInt(),count),photos=checked(d.readInt(),1000);
            if(count==0)throw new IOException("The draft is empty.");
            List<List<Leaf>> sources=new ArrayList<>();
            for(int i=0;i<inputs;i++){
                File copy=File.createTempFile("draft-",".pdf",b.dir);
                try(InputStream in=entry(z,"source-"+i);OutputStream out=new FileOutputStream(copy)){Book.copy(in,out,LIMIT);}
                sources.add(b.readFile(copy,null,""));
                if(b.locked)throw new IOException("Cannot reopen a protected draft.");
            }
            List<Bitmap> images=new ArrayList<>();
            for(int i=0;i<photos;i++)try(InputStream in=entry(z,"photo-"+i)){
                Bitmap image=BitmapFactory.decodeStream(in);if(image==null)throw new IOException("Missing image.");images.add(image);
            }
            List<Leaf> pages=new ArrayList<>();
            for(int i=0;i<count;i++)pages.add(readPage(d,sources,images));
            if(d.read()!=-1)throw new IOException("Unexpected draft data.");
            b.start(pages,true);b.state.index=checked(index,count-1);
            ok=true;return b;
        }finally{if(!ok)b.close();}
    }
    static final class Job {
        final AtomicBoolean cancelled=new AtomicBoolean();
        Frame frame;Runnable start;boolean queued;
        void cancel(){synchronized(cancelled){cancelled.set(true);}}
    }
    final Map<Book,Job> jobs=new HashMap<>();
    boolean enabled(){return a.prefs.getBoolean("draftsEnabled",false);}
    void cancel(Book b){
        Job j=jobs.remove(b);
        if(j!=null){j.cancel();a.root.removeCallbacks(j.start);}
    }
    void remove(Book b){
        cancel(b);File f=path(b);
        a.worker.execute(()->{
            if(f.exists()&&!f.delete())a.runOnUiThread(()->{if(a.alive)a.note("Could not clear this draft. Check Draft recovery.");});
        });
    }
    void track(Book b,boolean flush){
        if(b==null||b.locked||!a.alive)return;
        if(!b.dirty()||!allowed(b,b.state)){
            if(jobs.containsKey(b)||path(b).exists())remove(b);
            return;
        }
        if(!enabled())return;
        Job prior=jobs.get(b);
        if(prior!=null&&prior.frame==b.state){
            if(flush&&!prior.queued){a.root.removeCallbacks(prior.start);prior.start.run();}
            return;
        }
        cancel(b);Job job=new Job();jobs.put(b,job);
        job.frame=b.state;
        job.start=()->{
            if(job.cancelled.get()||job.queued||!a.alive)return;
            job.queued=true;
            a.worker.execute(()->{
                if(job.cancelled.get())return;
                try{checkpoint(b,job.frame,job.cancelled);}
                catch(Exception|OutOfMemoryError e){
                    if(!job.cancelled.get())a.runOnUiThread(()->{
                        if(a.alive&&jobs.get(b)==job){
                            a.note("Draft unavailable for "+shortName(b.title)+". Save a PDF copy.");
                        }
                    });
                }
            });
        };
        if(flush)job.start.run();else a.root.postDelayed(job.start,2200);
    }
    void flush(){if(a.alive)for(Book b:a.tabs)track(b,true);}
    void shelf(LinearLayout l){
        if(files().length==0)return;
        a.gap(l,12);l.addView(a.pill("Review local drafts",a.tint,a.green,this::list));
    }
    static String shortName(String s){return s==null?"Untitled":s.length()>56?s.substring(0,54)+"…":s;}
    void menu(){
        boolean on=enabled();
        String[] choices={on?"Automatic recovery   ·   On":"Automatic recovery   ·   Off","Review local drafts","How it works"};
        a.menu("Draft recovery",choices,i->{
            if(i==1){list();return;}
            android.app.AlertDialog.Builder dialog=a.dialog("Local drafts").setMessage(
              "When enabled, Filer keeps a private editable draft after a short pause in editing and when you leave the app. Recent changes can still be lost. Use Save a copy for important work.\n\nDrafts include source files, even removed pages. Protected PDFs and pending redactions are excluded. Saving a full copy or discarding the tab removes its draft. Filer checks for drafts over 7 days old at startup. Limits are 96 MB per file and 256 MB total.\n\nTurning recovery off stops new drafts. You can delete existing ones in Review local drafts.");
            if(i==2){dialog.setPositiveButton("OK",null).show();return;}
            dialog.setNegativeButton("Cancel",null).setPositiveButton(on?"Turn off":"Turn on",(d,k)->{
                a.prefs.edit().putBoolean("draftsEnabled",!on).apply();
                if(on){for(Book b:new ArrayList<>(jobs.keySet()))cancel(b);}
                else flush();
                a.note(on?"Automatic recovery off":"Automatic recovery on");
            }).show();
        });
    }
    void list(){
        a.task("Checking drafts…",()->{
            clean();LinkedHashMap<File,String> rows=new LinkedHashMap<>();
            for(File f:files()){
                String title;
                try(ZipFile zip=new ZipFile(f);DataInputStream in=header(zip)){title=shortName(string(in));}
                catch(IOException|RuntimeException ex){title="Unreadable draft";}
                rows.put(f,title+"\n"+java.text.DateFormat.getDateTimeInstance(java.text.DateFormat.MEDIUM,java.text.DateFormat.SHORT).format(new Date(f.lastModified()))+"   ·   "+android.text.format.Formatter.formatShortFileSize(a,f.length()));
            }
            return rows;
        },rows->{
            if(rows.isEmpty()){a.note("No local drafts.");return;}
            List<File> files=new ArrayList<>(rows.keySet());
            String[] labels=rows.values().toArray(new String[0]);
            android.widget.ArrayAdapter<String> options=new android.widget.ArrayAdapter<String>(a,android.R.layout.simple_list_item_1,labels){
                public android.view.View getView(int n,android.view.View old,android.view.ViewGroup parent){
                    TextView t=a.label(labels[n],15,a.ink,false);a.pad(t,20,14);t.setBackgroundColor(a.card);return t;
                }
            };
            a.dialog("Local drafts").setAdapter(options,(d,i)->choose(files.get(i),labels[i])).setNegativeButton("Close",null).show();
        });
    }
    void choose(File file,String label){
        Book open=null;for(Book tab:a.tabs)if(path(tab).equals(file))open=tab;
        final Book existing=open;
        a.dialog("Local draft").setMessage(label+"\n\n"+(existing==null?
            "Recovery opens a separate editable tab. Choose Save a copy to keep the recovered PDF.":"This document is already open."))
          .setPositiveButton(existing==null?"Recover":"Go to tab",(d,i)->{
              if(existing!=null){a.activate(existing);return;}
              if(a.room())a.task("Restoring draft…",()->restore(a,file),a::activate);
          }).setNegativeButton("Cancel",null).setNeutralButton("Delete",(d,i)->
              a.dialog("Delete this draft?").setMessage("This removes the recovery file. The original document stays unchanged.")
                .setNegativeButton("Cancel",null).setPositiveButton("Delete",(box,k)->{
                    if(existing!=null)cancel(existing);
                    a.task("Clearing draft…",()->!file.exists()||file.delete(),ok->{
                        a.note(ok?"Draft removed":"Unable to remove draft");
                        if(a.book==null)a.home();
                    });
                }).show()).show();
    }
}
