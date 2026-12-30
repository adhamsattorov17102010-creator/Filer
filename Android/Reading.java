// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.AlertDialog;
import android.content.*;
import android.graphics.*;
import android.speech.tts.*;
import android.view.*;
import android.widget.*;
import com.tom_roush.pdfbox.text.*;
import com.tom_roush.pdfbox.pdmodel.*;
import java.util.*;
import java.io.*;
import java.util.concurrent.atomic.AtomicBoolean;
import static dev.filer.reader.Book.*;

/** Select existing words in visible page coordinates, including on rotated/OCR pages. */
final class Reading {
    final MainActivity a;
    Reading(MainActivity a){this.a=a;}
    static final class Word {
        final RectF box;
        final String text;
        final int turn;
        Word(String s,RectF r,int turn){text=s;box=r;this.turn=turn;}
    }
    static final class Words extends PDFTextStripper {
        final Leaf leaf;
        final ArrayList<Word> list=new ArrayList<>();
        final Matrix placement;
        Words(Book b,Leaf page)throws IOException{
            check(b,page);leaf=page;placement=turnMatrix(leaf,0,leaf.turn);
            if(leaf.source!=null)try(PDDocument pdf=b.load(leaf.source.file,"")){
                if(!pdf.getCurrentAccessPermission().canExtractContent())throw new IOException("Selection is restricted.");
                setSortByPosition(true);setStartPage(leaf.number+1);setEndPage(leaf.number+1);getText(pdf);
            }
            if(leaf.scan!=null)for(Scan.Word w:leaf.scan.words){
                RectF r=new RectF(w.x,w.y,w.x+w.w,w.y+w.h);turnMatrix(page,w.turn,page.turn).mapRect(r);
                add(w.value,r,w.turn);
            }
            for(Mark m:page.marks)if(m.type==TEXT&&m.text!=null){
                Paint paint=new Paint();paint.setTextSize(m.width);paint.setTypeface(Typeface.SANS_SERIF);
                float baseline=m.y+m.width;Matrix move=turnMatrix(page,m.turn,page.turn);
                for(String line:m.text.split("\n",-1)){
                    java.util.regex.Matcher words=java.util.regex.Pattern.compile("\\S+").matcher(line);
                    float x=m.x;int last=0;
                    while(words.find()){
                        x+=paint.measureText(line,last,words.start());float width=paint.measureText(words.group());
                        RectF r=new RectF(x,baseline-m.width*.87f,x+width,baseline+.16f*m.width);move.mapRect(r);
                        add(words.group(),r,m.turn);x+=width;last=words.end();
                    }
                    baseline+=1.24f*m.width;
                }
            }
        }
        void add(String s,RectF r,int turn)throws IOException{
            if(list.size()>=35000)throw new IOException("Too many words for page selection. Use Page text.");
            if(!s.isEmpty()&&r.intersect(0,0,leaf.viewWidth(),leaf.viewHeight()))list.add(new Word(s,new RectF(r),turn));
        }
        @Override protected void writeString(String s,List<TextPosition> positions)throws IOException{
            StringBuilder word=new StringBuilder();RectF wordRect=new RectF();int turn=0;
            for(TextPosition ch:positions){
                String value=ch.getUnicode();
                int orientation=(4+Math.round((ch.getDir()-ch.getRotation())/90f))%4;
                boolean space=value==null||value.trim().isEmpty();
                float em=ch.getYScale(),w=ch.getWidthDirAdj();
                if(!Float.isFinite(em+w+ch.getX()+ch.getY())||em<=0)continue;
                RectF rect=new RectF(0,-em*.86f,Math.max(w,.1f),em*.18f);
                Matrix rotate=new Matrix();rotate.setRotate(ch.getRotation()-ch.getDir());rotate.mapRect(rect);
                rect.offset(ch.getX(),ch.getY());placement.mapRect(rect);
                if(word.length()>0&&(space||orientation!=turn||rect.left-wordRect.right>em*.23f||wordRect.left-rect.right>em*.23f||
                    rect.top-wordRect.bottom>em*.23f||wordRect.top-rect.bottom>em*.23f)){
                    add(word.toString(),wordRect,turn);word.setLength(0);wordRect.setEmpty();
                }
                if(!space){turn=orientation;word.append(value);wordRect.union(rect);}
            }
            if(word.length()>0)add(word.toString(),wordRect,turn);
        }
        ArrayList<Word> select(RectF area,float margin){
            ArrayList<Word> chosen=new ArrayList<>();boolean point=Math.max(area.width(),area.height())<margin;
            if(point){
                Word best=null;double closest=margin;
                for(Word w:list){
                    RectF r=w.box;float x=area.centerX(),y=area.centerY();
                    double dist=Math.hypot(Math.max(0,Math.max(r.left-x,x-r.right)),Math.max(0,Math.max(r.top-y,y-r.bottom)));
                    if(dist<closest){closest=dist;best=w;}
                }
                if(best!=null)chosen.add(best);
            }else{
                RectF r=new RectF(area);if(r.height()<margin*.4f)r.inset(0,-margin*.24f);
                if(r.width()<margin*.4f)r.inset(-margin*.24f,0);
                for(Word w:list)if(RectF.intersects(r,w.box))chosen.add(w);
            }
            return chosen;
        }
    }
    static void check(Book b,Leaf p)throws IOException{
        if(b.locked||p.redacted())throw new IOException("Text is unavailable on protected pages or pages with pending redactions.");
    }
    void select(RectF area){
        Book b=a.book;Paper v=a.paper;if(b==null||v==null||b.locked||a.busy)return;
        Leaf page=b.state.page();float margin=9*a.dp(1f)/Math.max(v.factor,.01f);
        if(v.words!=null&&v.words.leaf==page){selected(v,v.words.select(area,margin));return;}
        a.task("Locating words…",()->new Words(b,page),words->{
            if(a.book!=b||a.paper!=v||b.state.page()!=page)return;
            v.words=words;
            if(words.list.isEmpty()){
                a.dialog("No selectable words").setMessage("Run OCR first if this page is a scan.").setPositiveButton("Scan & OCR",(d,i)->a.workbench.scan()).setNegativeButton("Close",null).show();
            }else selected(v,words.select(area,margin));
        });
    }
    static String plain(List<Word> words){
        StringBuilder s=new StringBuilder();RectF prev=null;
        for(Word w:words){
            if(prev!=null)s.append(Math.abs(prev.centerY()-w.box.centerY())>Math.max(prev.height(),w.box.height())*.72f?'\n':' ');
            s.append(w.text);prev=w.box;
        }
        return s.toString();
    }
    void selected(Paper v,List<Word> words){
        if(words.isEmpty()){a.note("Touch a word or drag through a line of text.");return;}
        v.selected=words;v.invalidate();
        String value=plain(words);
        String[] options={"Copy","Highlight","Underline","Strike through","Read aloud","View selected text","Make a study card"};
        String caption=value.replace('\n',' ');if(caption.length()>43)caption=caption.substring(0,42)+"…";
        AlertDialog dialog=a.dialog(caption).setItems(options,(d,i)->{
            if(i==0){
                a.getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("Selection",value));
                a.note("Copied");
            }else if(i==4)speech(value);else if(i==5)a.readText("Selected text",value);
            else if(i==6)a.cards.create(value,words.get(0).box);
            else{annotate(a.book,words,i,a.highlightHue,a.textHue);a.select(HAND);a.update(false);}
        }).setNegativeButton("Cancel",null).create();
        dialog.setOnDismissListener(d->{v.selected=null;v.invalidate();});dialog.show();
    }
    static void annotate(Book b,List<Word> words,int style,int marker,int color){
        if(words.isEmpty()||b.locked||b.state.page().redacted())return;
        Leaf out=b.changedPage();ArrayList<RectF> lines=new ArrayList<>();ArrayList<Integer> turns=new ArrayList<>();
        for(Word word:words){
            RectF box=new RectF(word.box);turnMatrix(out,out.turn,word.turn).mapRect(box);
            RectF r=lines.isEmpty()||turns.get(turns.size()-1)!=word.turn?null:lines.get(lines.size()-1);
            if(r!=null&&Math.abs(r.centerY()-box.centerY())<=.32f*Math.max(r.height(),box.height())&&box.left>=r.left&&box.left-r.right<box.height()*.85f)
                r.union(box);
            else{lines.add(box);turns.add(word.turn);}
        }
        int line=0;for(RectF r:lines){
            boolean highlight=style==1;float width=highlight?r.height()*.94f:Math.max(.8f,r.height()*.075f);
            float y=style==2?r.bottom:r.centerY(),inset=highlight?Math.min(width*.36f,r.width()*.42f):0;
            Mark m=new Mark(highlight?HILITE:LINE,highlight?marker:color,width);
            m.turn=turns.get(line++);m.xy=new float[]{r.left+inset,y,r.right-inset,y};out.marks.add(m);
        }
    }
    static final class Hit {
        int page,count;String preview;
        Hit(int p,String text,String needle,int at){
            page=p;String lower=text.toLowerCase(Locale.ROOT);
            for(int i=at;i>=0;i=lower.indexOf(needle,i+needle.length()))count++;
            int from=Math.max(0,at-37),to=Math.min(text.length(),at+needle.length()+60);
            preview=(from>0?"…":"")+text.substring(Math.min(from,to),to)+(to<text.length()?"…":"");
        }
    }
    static String pageText(Book b,Leaf leaf,PDDocument pdf)throws IOException{
        check(b,leaf);StringBuilder s=new StringBuilder();
        if(pdf!=null){
            if(!pdf.getCurrentAccessPermission().canExtractContent())throw new IOException("Text extraction is restricted.");
            PDFTextStripper strip=new PDFTextStripper();
            strip.setSortByPosition(true);strip.setStartPage(leaf.number+1);strip.setEndPage(leaf.number+1);
            s.append(strip.getText(pdf));
        }
        if(leaf.scan!=null)s.append('\n').append(leaf.scan.text);
        for(Mark m:leaf.marks)if((m.type==TEXT||m.type==FIELD)&&m.text!=null)s.append('\n').append(m.text);
        return s.toString().trim();
    }
    static String clean(String text){return text.trim().replaceAll("\\s+"," ");}
    static List<Hit> results(Book b,String query,AtomicBoolean stop,Scan.Progress report)throws IOException{
        List<Hit> matches=new ArrayList<>();String term=clean(query).toLowerCase(Locale.ROOT);
        if(term.isEmpty())throw new IOException("Enter a word or phrase.");
        Source source=null;PDDocument pdf=null;
        try{
            for(int i=0;i<b.state.pages.size()&&!stop.get();i++){
                Leaf p=b.state.pages.get(i);if(p.redacted())continue;
                if(p.source!=source){
                    if(pdf!=null)pdf.close();source=p.source;pdf=source==null?null:b.load(source.file,"");
                }
                if(i%8==0)report.show("Searching page "+(i+1)+" of "+b.state.pages.size());
                String text=clean(pageText(b,p,pdf));int at=text.toLowerCase(Locale.ROOT).indexOf(term);
                if(at>=0)matches.add(new Hit(i,text,term,at));
            }
        }finally{if(pdf!=null)pdf.close();}
        return matches;
    }
    static final class Cross {
        final Review.Index rows=new Review.Index();
        final Map<Review.Item,Book> targets=new IdentityHashMap<>();
        int excluded;
    }
    static Cross across(List<Book> books,String phrase,AtomicBoolean stopped,Scan.Progress report)throws IOException{
        Cross out=new Cross();
        if(clean(phrase).isEmpty())throw new IOException("Enter a phrase.");
        for(Book b:books){
            if(stopped.get())break;
            if(b.locked){out.excluded++;continue;}
            try{
                List<Hit> hits=results(b,phrase,stopped,step->report.show(Drafts.shortName(b.title)+"\n"+step));
                for(Hit hit:hits){
                    if(!out.rows.room()){out.rows.partial=true;return out;}
                    Review.Item row=new Review.Item(hit.page,hit.preview,Drafts.shortName(b.title)+"   ·   p. "+(hit.page+1)+"   ·   "+hit.count+(hit.count==1?" match":" matches"));
                    out.rows.record(row);out.targets.put(row,b);
                }
            }catch(IOException|RuntimeException failed){out.excluded++;}
        }
        return out;
    }
    void searchAll(){
        ArrayList<Book> books=new ArrayList<>(a.tabs);
        if(books.isEmpty()){a.note("Open PDFs to search their contents.");return;}
        EditText t=a.entry(a.query);t.setSingleLine(true);t.setHint("Search open PDFs");
        a.ask("Find in open PDFs",t,"Search",raw->{
            String term=clean(raw);if(term.isEmpty()||term.length()>200)throw new IllegalArgumentException("Enter 1 to 200 characters.");
            a.query=term;AtomicBoolean stop=new AtomicBoolean();
            a.task("Searching open PDFs…",()->across(books,term,stop,a::progress),res->{
                if(stop.get())return;
                if(res.excluded>0)a.note(res.excluded+" protected or unreadable PDFs skipped.");
                if(res.rows.isEmpty()){a.note("No matches. Scans may need OCR. Redacted pages are skipped.");return;}
                a.review.show("Matching pages","Filter by file, page or text",res.rows,row->{
                    Book target=res.targets.get(row);if(!a.tabs.contains(target))return;
                    if(a.book!=target)a.activate(target);else a.select(HAND);
                    a.query=term;clear();phrase=term;a.go(row.page);markMatches(row.page);
                },"New search",this::searchAll);
            },a::error,stop);
        });
    }
    List<Hit> last;
    Frame searched;String phrase;
    void search(){
        EditText field=a.entry(a.query);field.setSingleLine(true);field.setHint("Word or phrase");
        a.ask("Find in PDF",field,"Search",input->{
            String term=clean(input);if(term.isEmpty()||term.length()>200)throw new IllegalArgumentException("Enter 1 to 200 characters.");
            Book b=a.book;a.query=term;
            if(searched==b.state&&last!=null&&term.equals(phrase)){show(last);return;}
            AtomicBoolean stop=new AtomicBoolean();
            a.task("Searching…",()->results(b,term,stop,a::progress),rows->{
                if(stop.get())return;
                last=rows;searched=b.state;phrase=term;show(rows);
            },a::error,stop);
        });
    }
    void clear(){last=null;searched=null;phrase=null;}
    void show(List<Hit> hits){
        if(hits.isEmpty()){a.dialog("No matches").setMessage("Image-only pages may need OCR. Pages with pending redactions are skipped.").setPositiveButton("Scan & OCR",(d,i)->a.workbench.scan()).setNegativeButton("Close",null).show();return;}
        String[] entries=new String[hits.size()];int count=0;
        for(int j=0;j<hits.size();j++){
            Hit h=hits.get(j);count+=h.count;
            entries[j]="Page "+(h.page+1)+"  ·  "+h.count+(h.count==1?" match":" matches")+"\n"+h.preview;
        }
        AlertDialog dialog=a.dialog(count+(count==1?" match":" matches")+"  ·  "+hits.size()+(hits.size()==1?" page":" pages"))
          .setAdapter(new ArrayAdapter<String>(a,android.R.layout.simple_list_item_1,entries){
              @Override public View getView(int position,View convert,ViewGroup group){
                  TextView row=a.label(entries[position],14,a.ink,false);a.pad(row,19,14);row.setBackgroundColor(a.card);row.setLineSpacing(0,1.15f);return row;
              }
          },(d,i)->{Hit hit=hits.get(i);a.go(hit.page);markMatches(hit.page);})
          .setNegativeButton("Close",null).setNeutralButton("New search",(d,i)->search()).create();
        dialog.show();
    }
    void markMatches(int index){
        Paper view=a.paper;Book b=a.book;Leaf page=b.state.page();String term=phrase;
        a.worker.execute(()->{
            try{
                Words map=new Words(b,page);List<Word> words=map.list;
                StringBuilder all=new StringBuilder();int[] start=new int[words.size()];
                for(int i=0;i<words.size();i++){if(i>0)all.append(' ');start[i]=all.length();all.append(words.get(i).text.toLowerCase(Locale.ROOT));}
                String lower=all.toString(),target=term.toLowerCase(Locale.ROOT);
                ArrayList<Word> found=new ArrayList<>();int j=0;
                for(int at=lower.indexOf(target);at!=-1;at=lower.indexOf(target,at+target.length())){
                    while(j<words.size()&&start[j]+words.get(j).text.toLowerCase(Locale.ROOT).length()<=at)j++;
                    while(j<words.size()&&start[j]<at+target.length())found.add(words.get(j++));
                }
                a.runOnUiThread(()->{if(a.alive&&view==a.paper&&view.leaf==page&&b.state.index==index&&a.tool==HAND){
                    view.words=map;view.selected=found;view.invalidate();
                }});
            }catch(Exception|OutOfMemoryError ignored){}
        });
    }
    TextToSpeech engine;
    int token;
    void stop(){
        token++;if(engine!=null){engine.stop();engine.shutdown();engine=null;}
    }
    void aloud(){
        Book b=a.book;
        a.task("Reading page…",()->b.text(b.state.page()),this::speech);
    }
    void speech(String text){
        if(text.trim().isEmpty()){a.note("No text to read. Try Scan & OCR.");return;}
        a.menu("Read aloud",new String[]{"English","Uzbek · Latin","Device language"},i->{
            Locale lang=i==0?Locale.ENGLISH:i==1?Locale.forLanguageTag("uz"):Locale.getDefault();
            begin(text,lang);
        });
    }
    static List<String> pieces(String value,int max){
        ArrayList<String> parts=new ArrayList<>();
        for(int pos=0;pos<value.length();){
            int end=Math.min(value.length(),pos+max);
            if(end<value.length()){
                int split=value.lastIndexOf(' ',end);
                if(split>=pos+max/2&&split<end)end=split+1;
                else if(Character.isHighSurrogate(value.charAt(end-1)))end--;
            }
            parts.add(value.substring(pos,end));pos=end;
        }return parts;
    }
    void begin(String text,Locale locale){
        stop();int id=token;
        if(text.length()>120000){a.note("Select a shorter passage to read aloud.");return;}
        try{
            engine=new TextToSpeech(a.getApplicationContext(),result->a.root.post(()->{
                if(id!=token||!a.alive||engine==null||a.isFinishing())return;
                Voice local=null;
                if(result==TextToSpeech.SUCCESS&&engine.getVoices()!=null)for(Voice voice:engine.getVoices()){
                    if(voice.isNetworkConnectionRequired()||!locale.getLanguage().equals(voice.getLocale().getLanguage())||
                      (voice.getFeatures()!=null&&voice.getFeatures().contains(TextToSpeech.Engine.KEY_FEATURE_NOT_INSTALLED)))continue;
                    if(local==null||voice.getLocale().equals(locale)||voice.getQuality()>local.getQuality())local=voice;
                }
                if(local==null||engine.setVoice(local)!=TextToSpeech.SUCCESS){
                    stop();a.note("No matching offline voice. Install one in Android speech settings.");return;
                }
                AlertDialog dlg=a.dialog("Reading aloud").setMessage(local.getLocale().getDisplayName()).setPositiveButton("Stop",null).create();
                dlg.setOnDismissListener(d->{if(id==token)stop();});dlg.show();
                engine.setOnUtteranceProgressListener(new UtteranceProgressListener(){
                    public void onStart(String u){}
                    public void onDone(String u){if("last".equals(u))finish(false);}
                    public void onError(String u){finish(true);}
                    void finish(boolean error){a.runOnUiThread(()->{if(a.alive&&token==id){dlg.dismiss();if(error)a.note("Voice unavailable.");}});}
                });
                List<String> chunks=pieces(text,2800);
                for(int j=0;j<chunks.size();j++){
                    int resultCode=engine.speak(chunks.get(j),TextToSpeech.QUEUE_ADD,null,j==chunks.size()-1?"last":"part"+j);
                    if(resultCode==TextToSpeech.ERROR){dlg.dismiss();a.note("Voice unavailable.");break;}
                }
            }));
        }catch(RuntimeException ex){stop();a.note("Android speech service unavailable.");}
    }
}
