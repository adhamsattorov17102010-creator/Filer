// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.graphics.Bitmap;
import android.graphics.Rect;
import android.graphics.RectF;
import android.content.Context;
import com.googlecode.tesseract.android.TessBaseAPI;
import com.googlecode.tesseract.android.ResultIterator;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.graphics.state.RenderingMode;
import com.tom_roush.pdfbox.util.Matrix;
import com.tom_roush.pdfbox.text.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import static dev.filer.reader.Book.*;

/** Native OCR runs only on the document worker. No file or text leaves the device. */
final class Scan {
    /** Track searchable glyph locations in page space, including rotated pages and new notes.
     * At most 128 KiB per page. Match by position, since OCR spelling is never guaranteed. */
    static final class Existing extends PDFTextStripper {
        final BitSet mask=new BitSet(1024*1024);final Leaf p;
        final float sx,sy;
        final android.graphics.Matrix toView;
        Existing(Book b,Leaf page)throws IOException{
            p=page;sx=1024/p.viewWidth();sy=1024/p.viewHeight();toView=turnMatrix(p,0,p.turn);
            if(p.source!=null){
                try(PDDocument input=b.load(p.source.file,"")){
                    setStartPage(p.number+1);setEndPage(p.number+1);getText(input);
                }
            }
            for(Mark m:p.marks)if(m.type==TEXT||m.type==FIELD){
                RectF r=m.bounds();turnMatrix(p,m.turn,p.turn).mapRect(r);cover(r);
            }
            // Save a copy keeps the original source and editable changes in this tab.
            if(p.scan!=null){
                android.graphics.Matrix[] rotations=new android.graphics.Matrix[4];
                for(Word word:p.scan.words){
                    if(rotations[word.turn]==null)rotations[word.turn]=turnMatrix(p,word.turn,p.turn);
                    RectF r=new RectF(word.x,word.y,word.x+word.w,word.y+word.h);
                    rotations[word.turn].mapRect(r);cover(r);
                }
            }
        }
        @Override protected void processTextPosition(TextPosition pos){
            if(pos.getUnicode()==null||pos.getUnicode().trim().isEmpty())return;
            float x=pos.getX(),y=pos.getY(),w=pos.getWidthDirAdj(),em=pos.getYScale();
            if(em<=0||w<=0||!Float.isFinite(em+w+x+y))return;
            RectF r=new RectF(0,-em*.94f,w,em*.24f);
            android.graphics.Matrix rotation=new android.graphics.Matrix();
            rotation.setRotate(pos.getRotation()-pos.getDir());rotation.mapRect(r);
            r.offset(x,y);toView.mapRect(r);cover(r);
        }
        void cover(RectF r){
            int l=Math.max(0,(int)(r.left*sx)-1),t=Math.max(0,(int)(r.top*sy)-1);
            int right=Math.min(1024,(int)(r.right*sx)+2),bottom=Math.min(1024,(int)(r.bottom*sy)+2);
            if(right>l)for(int y=t;y<bottom;y++)mask.set(y*1024+l,y*1024+right);
        }
        boolean contains(Word w){
            int hits=0,y=(int)((w.y+w.h*.54f)*sy);
            for(int i=1;i<6;i++){
                int x=(int)((w.x+w.w*i/6)*sx);
                if(x>=0&&x<1024&&y>=0&&y<1024&&mask.get(y*1024+x))hits++;
            }
            return hits>=2;
        }
        void filter(List<Word> words){
            words.removeIf(this::contains);
        }
    }
    static final class Word {
        final String value;final float x,y,w,h;final int turn,confidence,offset,end;
        final boolean reviewed;
        Word(String s,float x,float y,float w,float h,int turn){
            this(s,x,y,w,h,turn,-1,-1,-1,false);
        }
        Word(String s,float x,float y,float w,float h,int turn,int quality,int start,int stop,boolean fixed){
            value=s;this.x=x;this.y=y;this.w=w;this.h=h;this.turn=turn;
            confidence=quality;offset=start;end=stop;reviewed=fixed;
        }
        Word revise(String value){return new Word(value,x,y,w,h,turn,confidence,offset,end,true);}
    }
    static final class Layer {
        final String text;final ArrayList<Word> words;final int confidence;
        Layer(String t,ArrayList<Word> w,int c){text=t;words=w;confidence=c;}
        void write(Book.Pen pen,PDPage page,PDPageContentStream target)throws IOException{
            if(words.isEmpty())return;
            pen.ensureFont();
            // Later scans can add words after a quarter turn. Each group keeps its own baseline.
            boolean[] used=new boolean[4];
            for(Word w:words)used[w.turn]=true;
            for(int turn=0;turn<4;turn++)if(used[turn])writeGroup(pen,page,target,turn);
        }
        private void writeGroup(Book.Pen pen,PDPage page,PDPageContentStream target,int turn)throws IOException{
            target.saveGraphicsState();
            try{
                target.transform(transform(page.getCropBox(),page.getRotation()+90*turn));
                target.beginText();
                target.setRenderingMode(RenderingMode.NEITHER);
                for(Word word:words){
                    if(word.turn!=turn)continue;
                    float size=Math.max(1,word.h*1.14f);
                    String s=word.value;
                    float advance;
                    try{advance=pen.font.getStringWidth(s)*size/1000;}
                    catch(IllegalArgumentException e){continue;}
                    if(advance<=0||word.w<=0)continue;
                    target.setFont(pen.font,size);target.setHorizontalScaling(100f*word.w/advance);
                    target.setTextMatrix(new Matrix(1,0,0,-1,word.x,word.y+word.h*.94f));
                    target.showText(s);
                }
                target.endText();
            }finally{target.restoreGraphicsState();}
        }
    }
    interface Progress {void show(String line);}
    static final class Job {
        final AtomicBoolean cancelled=new AtomicBoolean();
        final Book b;final int[] pages;final String languages;final Progress report;
        private TessBaseAPI active;
        Job(Book b,int[] pages,String languages,Progress progress){this.b=b;this.pages=pages;this.languages=languages;report=progress;}
        synchronized void stop(){cancelled.set(true);if(active!=null)active.stop();}
        static synchronized File data(Context c,String lang)throws IOException{
            File base=new File(c.getNoBackupFilesDir(),"ocr-v1");
            File dir=new File(base,"tessdata");if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException("OCR storage unavailable.");
            for(String code:lang.split("\\+")){
                if(!code.equals("eng")&&!code.equals("uzb"))throw new IOException("Unsupported OCR language.");
                File model=new File(dir,code+".traineddata");
                if(model.isFile()&&model.length()>0)continue;
                File tmp=File.createTempFile("model-",".tmp",dir);
                try{
                    try(InputStream in=c.getAssets().open("tessdata/"+model.getName());OutputStream out=new FileOutputStream(tmp)){
                        Book.copy(in,out,12000000);
                    }
                    if(!tmp.renameTo(model))throw new IOException("Could not prepare OCR data.");
                }finally{tmp.delete();}
            }
            return base;
        }
        int ordinal,last=-1;
        String message(){return "Reading page "+(pages[ordinal]+1)+"  ·  "+(ordinal+1)+" of "+pages.length;}
        HashMap<Integer,Layer> run()throws IOException{
            HashMap<Integer,Layer> layers=new HashMap<>();
            if(cancelled.get())return layers;
            File dir=data(b.ctx,languages);
            if(cancelled.get())return layers;
            TessBaseAPI engine=new TessBaseAPI(v->{
                int pct=Math.min(100,Math.max(0,v.getPercent()));
                if(!cancelled.get()&&pct>=last+5&&ordinal<pages.length){last=pct;report.show(message()+"\n"+pct+"%");}
            });
            try{
                if(!engine.init(dir.getAbsolutePath(),languages))throw new IOException("OCR could not start.");
                engine.setPageSegMode(TessBaseAPI.PageSegMode.PSM_AUTO);
                for(ordinal=0;ordinal<pages.length&&!cancelled.get();ordinal++){
                    last=-1;report.show(message());
                    int i=pages[ordinal];Leaf leaf=b.state.pages.get(i);
                    if(leaf.redacted())throw new IOException("Save and reopen the redacted copy before running OCR.");
                    int pixels=(int)Math.min(3400000L,Runtime.getRuntime().maxMemory()/54);
                    Bitmap frame=Book.render(leaf,2180,pixels,true);
                    try{
                        if(cancelled.get())break;
                        engine.setImage(frame);
                        synchronized(this){if(cancelled.get())break;active=engine;}
                        String text=engine.getUTF8Text();
                        synchronized(this){active=null;}
                        if(cancelled.get()||text==null||text.trim().isEmpty())continue;
                        ArrayList<Word> words=new ArrayList<>();
                        float sx=leaf.viewWidth()/frame.getWidth(),sy=leaf.viewHeight()/frame.getHeight();
                        ResultIterator it=engine.getResultIterator();
                        if(it!=null)try{
                            int level=TessBaseAPI.PageIteratorLevel.RIL_WORD;
                            text=text.trim();int cursor=0;it.begin();
                            do{
                                String w=it.getUTF8Text(level);Rect r=it.getBoundingRect(level);
                                if(w!=null&&!w.trim().isEmpty()&&r!=null&&!r.isEmpty()){
                                    String term=w.trim();int position=text.indexOf(term,cursor);
                                    int end=position<0?-1:position+term.length();if(end>=0)cursor=end;
                                    int quality=Math.min(100,Math.max(0,Math.round(it.confidence(level))));
                                    words.add(new Word(term,r.left*sx,r.top*sy,r.width()*sx,r.height()*sy,leaf.turn,quality,position,end,false));
                                }
                            }while(!cancelled.get()&&it.next(level));
                        }finally{it.delete();}
                        if(!words.isEmpty()){
                            new Existing(b,leaf).filter(words);
                            layers.put(i,new Layer(text.trim(),words,engine.meanConfidence()));
                        }
                    }finally{
                        synchronized(this){active=null;}engine.clear();frame.recycle();
                    }
                }
            }finally{ synchronized(this){active=null;}engine.recycle(); }
            return layers;
        }
    }
    static void apply(Book b,Map<Integer,Layer> layers){
        Frame f=new Frame(b.state.pages,b.state.index);
        boolean changed=false;
        for(Map.Entry<Integer,Layer> entry:layers.entrySet()){
            Layer layer=entry.getValue();if(layer.words.isEmpty())continue;
            int index=entry.getKey();Leaf p=f.pages.get(index).copy();
            ArrayList<Word> all=new ArrayList<>();
            if(p.scan!=null)all.addAll(p.scan.words);
            all.addAll(layer.words);
            StringBuilder searchable=new StringBuilder();
            for(Word w:all){if(searchable.length()>0)searchable.append(' ');searchable.append(w.value);}
            p.scan=new Layer(searchable.toString(),all,layer.confidence);f.pages.set(index,p);changed=true;
        }
        if(changed)b.commit(f);
    }
}
