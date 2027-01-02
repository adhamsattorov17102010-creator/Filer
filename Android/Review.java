// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.AlertDialog;
import android.graphics.*;
import android.net.Uri;
import com.tom_roush.pdfbox.pdmodel.interactive.action.*;
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.destination.*;
import android.text.*;
import android.view.*;
import android.widget.*;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle;
import com.tom_roush.pdfbox.pdmodel.graphics.color.*;
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.*;
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.outline.*;
import com.tom_roush.pdfbox.util.Matrix;
import java.io.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import static dev.filer.reader.Book.*;

/** Internal PDF navigation and interoperable sticky notes. PDF actions are never run. */
final class Review {
    final MainActivity a;
    Review(MainActivity a){this.a=a;}
    static final int MAX_ROWS=5000;
    static class Item {
        final int page;
        final String title,detail;
        String id;int mark=-1,level;
        Item(int n,String t,String d){page=n;title=t;detail=d;}
        boolean matches(String q){return (title+" "+detail).toLowerCase(Locale.ROOT).contains(q);}
    }
    static class Index extends ArrayList<Item> {
        boolean partial;int chars;
        boolean room(){return size()<MAX_ROWS && chars<2_000_000;}
        void record(Item i){chars+=i.title.length()+i.detail.length();add(i);}
    }
    static boolean hasNotes(Leaf p){for(Mark m:p.marks)if(m.type==NOTE)return true;return false;}
    static boolean editable(PDAnnotation n){
        String id=n.getAnnotationName();
        return n instanceof PDAnnotationText&&id!=null&&id.startsWith("Filer-")&&!n.isLocked()&&!n.isReadOnly()&&!n.isLockedContents()
                &&!n.getCOSObject().containsKey(COSName.getPDFName("RC"));
    }
    // PDFBox imports the page dictionary, but its annotations can still point
    // into the original page tree. Rebuild links against the final page order.
    static final class Imported {
        final PDDocument out;
        final Map<Source,Map<Integer,PDPage>> targets=new IdentityHashMap<>();
        final Map<Source,Map<COSDictionary,Integer>> positions=new IdentityHashMap<>();
        final List<Runnable> pending=new ArrayList<>();
        final Set<String> names=new HashSet<>();
        Imported(PDDocument output,List<Leaf> pages){
            out=output;
            for(Leaf p:pages)if(p.source!=null)
                targets.computeIfAbsent(p.source,key->new HashMap<>()).put(p.number,null);
        }
        void resolve(){for(Runnable save:pending)save.run();}
        boolean link(PDDocument in,Leaf leaf,PDPage page,COSDictionary dict)throws IOException{
            PDAnnotationLink a=new PDAnnotationLink(dict);
            PDDestination dest=a.getDestination();
            if(dest==null){
                PDAction action=a.getAction();
                if(!(action instanceof PDActionGoTo))return true;
                dest=((PDActionGoTo)action).getDestination();
            }
            if(dest instanceof PDNamedDestination)dest=in.getDocumentCatalog().findNamedDestinationPage((PDNamedDestination)dest);
            if(!(dest instanceof PDPageDestination))return false;
            PDPageDestination local=(PDPageDestination)dest;PDPage target=local.getPage();
            Map<COSDictionary,Integer> index=positions.get(leaf.source);
            if(index==null){
                index=new IdentityHashMap<>();int j=0;
                for(PDPage p:in.getPages())index.put(p.getCOSObject(),j++);
                positions.put(leaf.source,index);
            }
            Integer n=target==null?Integer.valueOf(local.getPageNumber()):index.get(target.getCOSObject());
            Map<Integer,PDPage> map=targets.get(leaf.source);
            if(n==null||!map.containsKey(n))return false;
            COSArray source=local.getCOSObject();
            if(source.size()<2)return false;
            COSArray copy=new COSArray();copy.addAll(source);
            dict.removeItem(COSName.A);dict.setItem(COSName.DEST,copy);
            pending.add(()->copy.set(0,(n==leaf.number?page:map.get(n)).getCOSObject()));
            return true;
        }
        void widget(PDDocument in,COSDictionary d){
            // Detach field parents so a sibling on an omitted page cannot
            // carry its old page tree. Retain simple text and checkbox fields.
            COSBase parent=d.getDictionaryObject(COSName.PARENT);
            for(int level=0;level<32&&parent instanceof COSDictionary;level++){
                COSDictionary node=(COSDictionary)parent;
                for(String name:new String[]{"FT","T","Ff","V","DV","DA","Q","MaxLen"}){
                    COSName key=COSName.getPDFName(name);
                    if(!d.containsKey(key)&&node.containsKey(key))d.setItem(key,node.getItem(key));
                }
                parent=node.getDictionaryObject(COSName.PARENT);
            }
            d.removeItem(COSName.PARENT);d.removeItem(COSName.KIDS);
            String ft=d.getNameAsString(COSName.FT),stem=d.getString(COSName.T);
            if(stem==null||stem.isEmpty()||!("Tx".equals(ft)||("Btn".equals(ft)&&(d.getInt(COSName.FF,0)&49152)==0)))return;
            com.tom_roush.pdfbox.pdmodel.interactive.form.PDAcroForm form=out.getDocumentCatalog().getAcroForm();
            if(form==null){
                form=new com.tom_roush.pdfbox.pdmodel.interactive.form.PDAcroForm(out);
                out.getDocumentCatalog().setAcroForm(form);
                com.tom_roush.pdfbox.pdmodel.interactive.form.PDAcroForm old=in.getDocumentCatalog().getAcroForm();
                if(old!=null){
                    if(old.getDefaultResources()!=null)form.setDefaultResources(privateResources(old.getDefaultResources()));
                    if(old.getDefaultAppearance()!=null)form.setDefaultAppearance(old.getDefaultAppearance());
                }
            }
            String root=stem.replace('.','_'),chosen=root;
            for(int k=2;names.contains(chosen)||form.getField(chosen)!=null;k++)chosen=root+"_"+k;
            names.add(chosen);d.setString(COSName.T,chosen);
            COSArray fields=(COSArray)form.getCOSObject().getDictionaryObject(COSName.FIELDS);
            if(fields==null){fields=new COSArray();form.getCOSObject().setItem(COSName.FIELDS,fields);}
            fields.add(d);
        }
        void prepare(PDDocument in,PDPage src,PDPage page,Leaf leaf)throws IOException{
            Map<Integer,PDPage> map=targets.get(leaf.source);
            if(map.get(leaf.number)==null)map.put(leaf.number,page);
            COSBase stored=src.getCOSObject().getDictionaryObject(COSName.ANNOTS);
            if(!(stored instanceof COSArray))return;
            COSArray original=(COSArray)stored,clean=new COSArray();
            Map<COSDictionary,COSDictionary> own=new IdentityHashMap<>();
            for(int j=0;j<original.size();j++){
                COSBase ref=original.getObject(j);if(!(ref instanceof COSDictionary))continue;
                COSDictionary old=(COSDictionary)ref,copy=new COSDictionary(old);
                String kind=copy.getNameAsString(COSName.SUBTYPE);
                if("Link".equals(kind)&&!link(in,leaf,page,copy))continue;
                if("Widget".equals(kind))widget(in,copy);
                if(copy.containsKey(COSName.P)||"Widget".equals(kind))copy.setItem(COSName.P,page);
                clean.add(copy);own.put(old,copy);
            }
            for(COSDictionary d:own.values()){
                for(String name:new String[]{"Popup","IRT","Parent"}){
                    COSName key=COSName.getPDFName(name);
                    if(!d.containsKey(key))continue;
                    COSDictionary replacement=own.get(d.getDictionaryObject(key));
                    if(replacement==null)d.removeItem(key);else d.setItem(key,replacement);
                }
            }
            page.getCOSObject().setItem(COSName.ANNOTS,clean);
        }
    }
    static void write(PDPage page,Leaf leaf)throws IOException{
        // Imported pages can share their annotation array. Isolate it before editing.
        COSBase stored=page.getCOSObject().getDictionaryObject(COSName.ANNOTS);
        COSArray array=new COSArray();
        if(stored instanceof COSArray)array.addAll((COSArray)stored);
        else if(stored!=null)throw new IOException("This page has an unreadable comment list.");
        Set<String> done=new HashSet<>();
        if(!leaf.revisions.isEmpty())for(int i=0;i<array.size();i++){
            COSBase ref=array.getObject(i);if(!(ref instanceof COSDictionary))continue;
            COSDictionary d=(COSDictionary)ref;String id=d.getString(COSName.NM);
            if(id==null||!leaf.revisions.containsKey(id))continue;
            if(!done.add(id)||!editable(PDAnnotation.createAnnotation(d)))throw new IOException("Could not match an edited comment safely.");
            PDAnnotationText copy=new PDAnnotationText(new COSDictionary(d));
            copy.setContents(leaf.revisions.get(id));copy.setModifiedDate(Calendar.getInstance());
            array.set(i,copy.getCOSObject());
        }
        if(done.size()!=leaf.revisions.size())throw new IOException("A saved comment changed. Reopen the original PDF.");
        for(Mark m:leaf.marks)if(m.type==NOTE){
            Matrix map=transform(page.getCropBox(),page.getRotation()+90*m.turn);
            PointF p=map.transformPoint(m.x,m.y),z=map.transformPoint(m.x+m.w,m.y+m.h);
            PDAnnotationText n=new PDAnnotationText();
            n.setRectangle(new PDRectangle(Math.min(p.x,z.x),Math.min(p.y,z.y),Math.abs(z.x-p.x),Math.abs(z.y-p.y)));
            n.setName("Comment");n.setContents(m.text);n.setOpen(false);n.setPrinted(false);
            n.setAnnotationName("Filer-"+UUID.randomUUID());n.setTitlePopup("Filer");
            n.setColor(new PDColor(new float[]{1f,.8f,.25f},PDDeviceRGB.INSTANCE));
            n.setCreationDate(Calendar.getInstance());n.setModifiedDate(Calendar.getInstance());
            array.add(n.getCOSObject());
        }
        page.getCOSObject().setItem(COSName.ANNOTS,array);
    }
    static void available(Book b)throws IOException{
        if(b==null||b.locked)throw new IOException("Unavailable on a protected document.");
    }
    static String shortText(String s,int limit){
        if(s==null)return "";
        return s.length()<=limit?s:s.substring(0,limit)+"…";
    }
    static Index notes(Book b,AtomicBoolean stop)throws IOException{return notes(b,stop,null);}
    static Index notes(Book b,AtomicBoolean stop,Set<Integer> pages)throws IOException{
        available(b);Index rows=new Index();
        Source open=null;PDDocument pdf=null;
        try{
            for(int i=0;i<b.state.pages.size()&&!stop.get();i++){
                if(pages!=null&&!pages.contains(i))continue;
                if(!rows.room()){rows.partial=true;break;}
                Leaf p=b.state.pages.get(i);if(p.redacted())continue;
                String label="Page "+(i+1);
                for(int j=0;j<p.marks.size();j++){
                    Mark m=p.marks.get(j);if(m.type!=NOTE)continue;
                    if(!rows.room()){rows.partial=true;break;}
                    Item r=new Item(i,m.text,label+"   ·   New note");r.mark=j;rows.record(r);
                }
                if(p.source==null)continue;
                if(open!=p.source){
                    if(pdf!=null)pdf.close();
                    pdf=b.load(p.source.file,"");open=p.source;
                }
                if(!pdf.getCurrentAccessPermission().canExtractContent())continue;
                try{
                    for(PDAnnotation n:pdf.getPage(p.number).getAnnotations()){
                        if(!rows.room()){rows.partial=true;break;}
                        if(!(n instanceof PDAnnotationMarkup)||n.isHidden()||n.isInvisible()||n.isNoView())continue;
                        String id=n.getAnnotationName(),s=n.getContents();
                        if(id!=null&&p.revisions.containsKey(id))s=p.revisions.get(id);
                        if(s==null||s.trim().isEmpty())continue;
                        if(s.length()>16000)rows.partial=true;
                        String by=shortText(((PDAnnotationMarkup)n).getTitlePopup(),70);
                        Item r=new Item(i,shortText(s,16000),label+"   ·   "+(by.isEmpty()?n.getSubtype():by));
                        if(editable(n)&&s.length()<=4000)r.id=id;
                        rows.record(r);
                    }
                }catch(IOException|RuntimeException bad){rows.partial=true;}
            }
        }finally{if(pdf!=null)pdf.close();}
        return rows;
    }
    static class Node {
        PDOutlineItem item;int level;
        Node(PDOutlineItem i,int depth){item=i;level=depth;}
    }
    static Index chapters(Book b,AtomicBoolean stop)throws IOException{
        available(b);Index rows=new Index();
        Map<Source,Map<Integer,Integer>> offsets=new LinkedHashMap<>();
        for(int i=0;i<b.state.pages.size();i++){
            Leaf p=b.state.pages.get(i);if(p.source==null||p.redacted())continue;
            offsets.computeIfAbsent(p.source,k->new HashMap<>()).putIfAbsent(p.number,i);
        }
        int scanned=0;
        for(Source source:offsets.keySet()){
            if(stop.get())break;
            try(PDDocument pdf=b.load(source.file,"")){
                PDDocumentOutline outline=pdf.getDocumentCatalog().getDocumentOutline();
                if(outline==null||!pdf.getCurrentAccessPermission().canExtractContent())continue;
                Map<COSDictionary,Integer> dest=new IdentityHashMap<>();
                for(Map.Entry<Integer,Integer> e:offsets.get(source).entrySet())
                    dest.put(pdf.getPage(e.getKey()).getCOSObject(),e.getValue());
                Set<COSDictionary> visited=Collections.newSetFromMap(new IdentityHashMap<COSDictionary,Boolean>());
                ArrayDeque<Node> pending=new ArrayDeque<>();pending.push(new Node(outline.getFirstChild(),0));
                while(!pending.isEmpty()&&!stop.get()){
                    if(++scanned>12000||!rows.room()){rows.partial=true;return rows;}
                    Node node=pending.pop();PDOutlineItem item=node.item;
                    if(item==null||!visited.add(item.getCOSObject()))continue;
                    PDOutlineItem next=item.getNextSibling(),child=item.getFirstChild();
                    if(next!=null)pending.push(new Node(next,node.level));
                    if(child!=null)pending.push(new Node(child,Math.min(5,node.level+1)));
                    try{
                        PDPage page=item.findDestinationPage(pdf);
                        Integer num=page==null?null:dest.get(page.getCOSObject());
                        String t=shortText(item.getTitle(),320).trim();
                        if(num==null||t.isEmpty())continue;
                        Item r=new Item(num,t,"Page "+(num+1));r.level=node.level;rows.record(r);
                    }catch(IOException|RuntimeException ignore){rows.partial=true;}
                }
            }catch(RuntimeException malformed){rows.partial=true;}
        }
        return rows;
    }
    void show(String title,String hint,Index rows,Consumer<Item> pick,String action,Runnable add){
        LinearLayout panel=a.col();panel.setBackgroundColor(a.card);a.pad(panel,13,5);
        AlertDialog d=a.dialog(null).create();
        LinearLayout head=a.row();TextView heading=a.label(title,19,a.ink,true);
        a.pad(heading,7,0);head.addView(heading,a.expand());a.addIcon(head,"close","Close",d::dismiss);panel.addView(head);
        EditText query=a.entry("");query.setTextSize(15);query.setSingleLine(true);query.setHint(hint);
        if(!rows.isEmpty())panel.addView(query);
        if(rows.partial)panel.addView(a.label("Only part of the list could be shown.",13,a.muted,false));
        ListView list=new ListView(a);list.setDividerHeight(0);
        List<Item> filtered=new ArrayList<>(rows);
        BaseAdapter adapter=new BaseAdapter(){
            public int getCount(){return filtered.size();}
            public Item getItem(int i){return filtered.get(i);}
            public long getItemId(int i){return i;}
            public View getView(int i,View old,ViewGroup parent){
                Item item=getItem(i);
                LinearLayout line=a.col();line.setPadding(a.dp(8+10*item.level),a.dp(12),a.dp(6),a.dp(12));
                TextView sub=a.label(item.detail,12,a.green,true);a.single(sub);line.addView(sub);a.gap(line,4);
                TextView text=a.label(item.title,15,a.ink,false);text.setMaxLines(3);text.setEllipsize(TextUtils.TruncateAt.END);
                line.addView(text);return line;
            }
        };
        list.setAdapter(adapter);list.setOnItemClickListener((v,row,index,id)->{Item choice=filtered.get(index);d.dismiss();pick.accept(choice);});
        TextView empty=a.label(rows.isEmpty()?hint:"No matches",15,a.muted,false);
        a.pad(empty,8,16);panel.addView(empty);list.setEmptyView(empty);
        panel.addView(list,new LinearLayout.LayoutParams(-1,-2,1));
        if(add!=null){panel.addView(a.pill(action,a.tint,a.green,()->{d.dismiss();add.run();}));a.gap(panel,10);}
        query.addTextChangedListener(new TextWatcher(){
            public void onTextChanged(CharSequence s,int n,int before,int count){}
            public void beforeTextChanged(CharSequence s,int n,int count,int after){}
            public void afterTextChanged(Editable text){
                String s=text.toString().trim().toLowerCase(Locale.ROOT);
                filtered.clear();for(Item i:rows)if(i.matches(s))filtered.add(i);
                adapter.notifyDataSetChanged();list.setSelection(0);
            }
        });
        d.setView(panel);d.show();Window win=d.getWindow();
        win.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE|WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN);
        win.setLayout(Math.min(a.dp(500),a.getResources().getDisplayMetrics().widthPixels-a.dp(10)),
                WindowManager.LayoutParams.WRAP_CONTENT);
        if(a.getResources().getConfiguration().screenWidthDp<570)win.setGravity(Gravity.BOTTOM);
    }
    void contents(){
        Book b=a.book;if(b==null||b.locked)return;
        AtomicBoolean stop=new AtomicBoolean();
        a.task("Reading contents…",()->chapters(b,stop),rows->{
            if(stop.get())return;
            if(rows.isEmpty()){a.note("No linked chapters found. Use page numbers to navigate.");return;}
            show("Contents","Search chapters",rows,item->{
                if(a.study.active())a.study.go(item.page);else a.go(item.page);
            },null,null);
        },a::error,stop);
    }
    void comments(){
        Book b=a.book;if(b==null||b.locked)return;
        AtomicBoolean stop=new AtomicBoolean();
        a.task("Reading comments…",()->notes(b,stop),rows->{
            if(stop.get())return;
            boolean canAdd=!PdfTools.hasRedaction(b.state.pages);
            show("Comments",rows.isEmpty()?(canAdd?"Add a note, then tap where it belongs on the page.":"Redacted copies cannot keep comments."):"Search notes and authors",
                rows,this::open,"Add a note",canAdd?()->a.select(NOTE):null);
        },a::error,stop);
    }
    void open(Item item){
        a.go(item.page);a.select(HAND);
        TextView message=a.label(item.title,16,a.ink,false);message.setTextIsSelectable(true);a.pad(message,20,12);
        ScrollView body=new ScrollView(a);body.addView(message);
        AlertDialog.Builder d=a.dialog(item.detail).setView(body).setNegativeButton("Close",null)
            .setNeutralButton("All notes",(dialog,i)->comments());
        if((item.mark>=0||item.id!=null)&&!PdfTools.hasRedaction(a.book.state.pages))
            d.setPositiveButton("Edit",(dialog,i)->{if(item.mark>=0)edit(item.mark);else compose(null,-1,item);});
        d.show();
    }
    void place(float x,float y){
        Leaf p=a.book.state.page();Mark m=new Mark(NOTE,0xffffcd43,1);m.turn=p.turn;
        m.w=m.h=Math.min(28,Math.min(p.viewWidth(),p.viewHeight()));
        m.x=Math.max(0,Math.min(p.viewWidth()-m.w,x-m.w/2));
        m.y=Math.max(0,Math.min(p.viewHeight()-m.h,y-m.h/2));
        m.text="";compose(m,-1,null);
    }
    void edit(int index){
        Mark m=a.book.state.page().marks.get(index);
        if(m.type==NOTE)compose(m.copy(),index,null);
    }
    void compose(Mark mark,int index,Item saved){
        Book b=a.book;if(b.locked||PdfTools.hasRedaction(b.state.pages)){a.note("A redacted copy cannot keep comments.");return;}
        EditText t=a.entry(saved==null?mark.text:saved.title);
        t.setFilters(new InputFilter[]{new InputFilter.LengthFilter(4000)});
        t.setHint("Write a comment");t.setMinLines(2);t.setMaxLines(7);t.setGravity(Gravity.TOP);
        a.ask(index<0&&saved==null?"Add a note":"Edit note",t,index<0&&saved==null?"Add":"Apply",text->{
            String s=text.trim();if(s.isEmpty())throw new IllegalArgumentException("Enter a comment.");
            if(saved!=null){b.changedPage().revisions.put(saved.id,s);a.update(false);}
            else{mark.text=s;a.mark(mark,index);}
        });
    }
    void library(){
        Index rows=new Index();Set<Uri> seen=new HashSet<>();
        Map<Item,Runnable> actions=new IdentityHashMap<>();
        for(Book b:a.tabs){
            if(b.original!=null)seen.add(b.original);
            Item row=new Item(b.state.index,b.title,"Open   ·   Page "+(b.state.index+1)+(b.dirty()?"   ·   Unsaved":""));
            rows.add(row);actions.put(row,()->a.activate(b));
        }
        for(int group=0;group<2;group++)for(MainActivity.Recent r:group==0?a.workspace.favorites():a.recents()){
            if(!seen.add(r.uri))continue;
            Item row=new Item(r.page,r.name,(group==0?"Pinned":"Recent")+"   ·   Page "+(r.page+1));
            rows.add(row);actions.put(row,()->a.open(r.uri,""));
        }
        show("Find a PDF","File name, open, pinned or recent",rows,i->actions.get(i).run(),"Browse files",()->a.pick(MainActivity.OPEN));
    }

    // Cache just internal page destinations and note markers, independent of the PDF object graph.
    static class Target {
        RectF box;
        int destination=-1;
        Mark marker;
        String id,by;
    }
    static PointF pagePoint(PDPage page,float x,float y){
        PDRectangle crop=page.getCropBox();
        float l=x-crop.getLowerLeftX(),u=y-crop.getLowerLeftY();
        switch(page.getRotation()){
            case 90:return new PointF(u,l);
            case 180:return new PointF(crop.getWidth()-l,u);
            case 270:return new PointF(crop.getHeight()-u,crop.getWidth()-l);
            default:return new PointF(l,crop.getHeight()-u);
        }
    }
    static void indexTargets(PDDocument pdf,Source s,List<PDPage> annotated,Map<COSDictionary,Integer> positions){
        int budget=18000,textBudget=750000;
        for(PDPage page:annotated){
            int at=positions.get(page.getCOSObject());
            COSBase value=page.getCOSObject().getDictionaryObject(COSName.ANNOTS);
            if(!(value instanceof COSArray))continue;
            COSArray array=(COSArray)value;
            for(int i=0;i<array.size();i++){
                if(--budget<0)return;
                try{
                    COSBase entry=array.getObject(i);if(!(entry instanceof COSDictionary))continue;
                    COSDictionary raw=(COSDictionary)entry;
                    String sub=raw.getNameAsString(COSName.SUBTYPE);
                    if(!"Link".equals(sub)&&!"Text".equals(sub))continue;
                    PDAnnotation n=PDAnnotation.createAnnotation(raw);
                    PDRectangle r=n.getRectangle();
                    if(n.isInvisible()||n.isNoView()||n.isHidden()||r==null||r.getWidth()<=0||r.getHeight()<=0)continue;
                    PointF low=pagePoint(page,r.getLowerLeftX(),r.getLowerLeftY()),high=pagePoint(page,r.getUpperRightX(),r.getUpperRightY());
                    if(!Float.isFinite(low.x+low.y+high.x+high.y))continue;
                    Target t=new Target();t.box=new RectF(low.x,low.y,high.x,high.y);t.box.sort();
                    if(n instanceof PDAnnotationLink){
                        PDAnnotationLink link=(PDAnnotationLink)n;
                        PDDestination dest=link.getDestination();
                        if(dest==null){
                            PDAction action=link.getAction();
                            if(action instanceof PDActionGoTo)dest=((PDActionGoTo)action).getDestination();
                        }
                        if(dest instanceof PDNamedDestination)dest=pdf.getDocumentCatalog().findNamedDestinationPage((PDNamedDestination)dest);
                        if(!(dest instanceof PDPageDestination))continue;
                        PDPageDestination local=(PDPageDestination)dest;PDPage target=local.getPage();
                        Integer pageIndex=target==null?Integer.valueOf(local.getPageNumber()):positions.get(target.getCOSObject());
                        if(pageIndex==null||pageIndex<0||pageIndex>=positions.size())continue;
                        t.destination=pageIndex;
                    }else if(n instanceof PDAnnotationText){
                        String text=n.getContents();if(text==null||text.trim().isEmpty()||text.length()>textBudget)continue;
                        textBudget-=text.length();t.by=shortText(((PDAnnotationText)n).getTitlePopup(),70);
                        Mark m=new Mark(NOTE,0xffffcc33,1);m.x=t.box.left;m.y=t.box.top;
                        m.w=m.h=Math.min(28,Math.min(t.box.width(),t.box.height()));m.text=shortText(text,16000);t.marker=m;
                        if(editable(n)&&text.length()<=4000)t.id=n.getAnnotationName();
                    }else continue;
                    s.targets.computeIfAbsent(at,key->new ArrayList<>()).add(t);
                }catch(IOException|RuntimeException malformed){/* A malformed annotation must not block opening a page. */}
            }
        }
    }
    static List<Target> targets(Leaf p){
        return p.source==null||p.redacted()?Collections.emptyList():p.source.targets.getOrDefault(p.number,Collections.emptyList());
    }
    static void drawPins(Leaf page,Canvas canvas,Paint brush){
        for(Target t:targets(page))if(t.marker!=null){
            canvas.save();canvas.concat(turnMatrix(page,0,page.turn));t.marker.paint(canvas,brush);canvas.restore();
        }
    }
    static final class Location {
        Source source;int number;
        Location(Leaf leaf){source=leaf.source;number=leaf.number;}
        Location(Source s,int n){source=s;number=n;}
        int find(Book doc){
            for(int i=0;i<doc.state.pages.size();i++){
                Leaf leaf=doc.state.pages.get(i);
                if(leaf.source==source&&leaf.number==number)return i;
            }
            return -1;
        }
    }
    private final Map<Book,ArrayDeque<Location>> history=new WeakHashMap<>();
    boolean back(){
        ArrayDeque<Location> stack=history.get(a.book);
        while(stack!=null&&!stack.isEmpty()){
            int page=stack.pop().find(a.book);
            if(page>=0&&page!=a.book.state.index){a.go(page);return true;}
        }
        return false;
    }
    boolean tap(Paper paper,float x,float y,boolean links){
        if(a.book==null||a.book.locked||paper!=a.paper||paper.leaf!=a.book.state.page())return false;
        Leaf leaf=paper.leaf;float[] local=paper.coords(x,y,0);
        List<Target> entries=targets(leaf);
        for(Target t:entries)if(t.marker!=null&&t.marker.hit(local[0],local[1],6*paper.density/paper.factor)){
            String text=t.id==null?t.marker.text:leaf.revisions.getOrDefault(t.id,t.marker.text);
            Item row=new Item(a.book.state.index,text,"Page "+(a.book.state.index+1)+"   ·   "+(t.by.isEmpty()?"Note":t.by));
            row.id=t.id;open(row);return true;
        }
        if(links)for(Target t:entries)if(t.destination>=0&&t.box.contains(local[0],local[1])){
            int page=new Location(leaf.source,t.destination).find(a.book);
            if(page<0){a.note("This page was removed.");return true;}
            if(page!=a.book.state.index){
                ArrayDeque<Location> stack=history.computeIfAbsent(a.book,key->new ArrayDeque<>());
                stack.push(new Location(leaf));if(stack.size()>32)stack.removeLast();
                a.go(page);a.note("Page "+(page+1)+"   ·   Back to return");
            }
            return true;
        }
        return false;
    }
}
