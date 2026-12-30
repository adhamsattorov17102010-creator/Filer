// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import com.tom_roush.pdfbox.text.*;
import com.tom_roush.pdfbox.contentstream.operator.Operator;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.pdfparser.PDFStreamParser;
import com.tom_roush.pdfbox.pdfwriter.ContentStreamWriter;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDStream;
import com.tom_roush.pdfbox.pdmodel.graphics.state.PDTextState;
import com.tom_roush.pdfbox.util.Matrix;
import android.graphics.Color;
import android.graphics.Paint;
import java.io.*;
import java.util.*;
import static dev.filer.reader.Book.*;

/** Edit complete horizontal text runs in a page stream. Forms, paths and pictures stay untouched. */
final class Paragraphs {
    static final class Run {
        int index;float skip,x,y,end,size;
        boolean valid=true;
        final StringBuilder text=new StringBuilder();
        void capture(TextPosition p){
            String s=p.getUnicode();float em=p.getYScale();
            if(s==null||s.indexOf('\ufffd')>=0||p.getDir()!=0||em<1||em>400||!Float.isFinite(em+p.getX()+p.getY())){
                valid=false;return;
            }
            if(text.length()==0){x=p.getX();y=p.getY();size=em;}
            else{
                if(Math.abs(p.getY()-y)>size*.25f||p.getX()<end-size*.45f||p.getX()-end>size*1.4f)valid=false;
                if(p.getX()-end>size*.22f&&!s.startsWith(" "))text.append(' ');
            }
            text.append(s);end=p.getX()+p.getWidth();
        }
    }
    static boolean show(String name){return "Tj".equals(name)||"TJ".equals(name);}
    static final class Reader extends PDFTextStripper {
        int index,depth;
        Run current;final List<Run> runs=new ArrayList<>();
        Reader()throws IOException{}
        @Override protected void processOperator(Operator op,List<COSBase> args)throws IOException{
            boolean outer=depth++==0;
            try{
                if(outer&&"Do".equals(op.getName()))return;
                if(!outer||!show(op.getName())){super.processOperator(op,args);return;}
                int id=index++;PDTextState st=getGraphicsState().getTextState();
                if(getTextMatrix()==null||st.getFont()==null||st.getFont().isVertical()||!st.getRenderingMode().isFill()||st.getRenderingMode().isClip()){
                    super.processOperator(op,args);return;
                }
                float x=getTextMatrix().getTranslateX(),unit=getTextMatrix().getScaleX()*st.getFontSize()*st.getHorizontalScaling()*.01f;
                Run r=new Run();current=r;r.index=id;
                try{super.processOperator(op,args);}finally{current=null;}
                if(getTextMatrix()==null||Math.abs(unit)<.001f)return;
                r.skip=-1000*(getTextMatrix().getTranslateX()-x)/unit;
                if(r.valid&&Float.isFinite(r.skip)&&r.end>r.x&&r.text.length()>0)runs.add(r);
            }finally{depth--;}
        }
        @Override protected void processTextPosition(TextPosition p){if(current!=null)current.capture(p);}
    }
    static final class Block {
        ArrayList<Run> runs=new ArrayList<>();float left,baseline,end,bottom,size;
        String value="";int lines;
        Block(Run r){
            left=r.x;baseline=r.y;size=r.size;bottom=r.y;end=r.end;runs.add(r);value=r.text.toString();lines=1;
        }
        boolean add(Run r){
            if(Math.abs(r.y-baseline)>size*.27f||r.x<end-size*.28f||r.x>end+size*1.55f||Math.abs(r.size-size)>size*.32f)return false;
            if(r.x>end+size*.21f&&!value.endsWith(" ")&&!r.text.toString().startsWith(" "))value+=" ";
            end=r.end;runs.add(r);value+=r.text.toString();return true;
        }
        boolean flowsTo(Block b){
            return Math.abs(left-b.left)<size*.94f&&Math.abs(b.size-size)<size*.11f&&b.baseline-bottom>size*.76f&&b.baseline-bottom<size*1.76f;
        }
        Block through(Block b){
            Block both=new Block(runs.get(0));both.runs=new ArrayList<>(runs);both.runs.addAll(b.runs);
            both.end=Math.max(end,b.end);both.bottom=b.bottom;both.value=value+"\n"+b.value;both.lines=lines+b.lines;
            return both;
        }
    }
    static List<Block> get(Book b,Leaf p,boolean paragraphs)throws IOException{
        if(p.source==null||p.redacted())throw new IOException("Choose a PDF page with editable text.");
        try(PDDocument doc=b.load(p.source.file,"")){
            PDPage page=doc.getPage(p.number);
            if(page.getRotation()!=0)throw new IOException("Editing existing text requires a page with no built-in rotation.");
            Reader reader=new Reader();reader.setStartPage(p.number+1);reader.setEndPage(p.number+1);reader.getText(doc);
            ArrayList<Block> lines=new ArrayList<>();
            for(Run r:reader.runs)if(lines.isEmpty()||!lines.get(lines.size()-1).add(r))lines.add(new Block(r));
            lines.removeIf(s->s.value.trim().isEmpty());
            if(!paragraphs)return lines;
            ArrayList<Block> result=new ArrayList<>();
            for(Block line:lines){
                int last=result.size()-1;
                if(last>=0&&result.get(last).flowsTo(line)&&result.get(last).value.length()+line.value.length()<1650)
                    result.set(last,result.get(last).through(line));
                else result.add(line);
            }
            return result;
        }
    }
    static Mark replacement(Leaf page,Block line,String value){
        Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);paint.setTextSize(line.size);
        float width=Math.max(1,Math.min(page.width-line.left-1,line.end-line.left));
        StringBuilder result=new StringBuilder();float max=0;int n=0;
        for(String para:value.replace('\t',' ').split("\n",-1)){
            StringBuilder row=new StringBuilder();
            for(String word:para.trim().split("\\s+")){
                String candidate=row.length()==0?word:row+" "+word;
                if(line.lines>1&&row.length()>0&&paint.measureText(candidate)>width){
                    if(n++>0)result.append('\n');result.append(row);max=Math.max(max,paint.measureText(row.toString()));row.setLength(0);
                }
                if(row.length()>0)row.append(" ");row.append(word);
            }
            if(n++>0)result.append('\n');result.append(row);max=Math.max(max,paint.measureText(row.toString()));
        }
        float scale=Math.min(1,Math.min(width/Math.max(1,max),(line.bottom-line.baseline+line.size*1.25f)/(line.size*n*1.24f)));
        Mark m=new Mark(TEXT,Color.BLACK,line.size*scale);m.text=result.toString();
        m.x=line.left;m.y=line.baseline-m.width;m.w=max*scale;m.h=n*1.24f*m.width;
        return m;
    }
    static Frame replace(Book b,Block block,String value)throws IOException{
        Leaf old=b.state.page();if(old.source==null||old.redacted())throw new IOException("Choose the text again.");
        Map<Integer,Float> remove=new HashMap<>();for(Run r:block.runs)remove.put(r.index,r.skip);
        File out=File.createTempFile("replaced-",".pdf",b.dir);
        try(PDDocument doc=b.load(old.source.file,"")){
            PDPage page=doc.getPage(old.number);
            PDFStreamParser parser=new PDFStreamParser(page);parser.parse();List<Object> tokens=parser.getTokens();int id=0;
            for(int j=0;j<tokens.size();j++)if(tokens.get(j) instanceof Operator){
                Operator op=(Operator)tokens.get(j);if(!show(op.getName()))continue;
                Float shift=remove.remove(id++);if(shift==null)continue;
                if(j==0||!(tokens.get(j-1) instanceof COSString||tokens.get(j-1) instanceof COSArray))throw new IOException("Unsupported PDF text structure.");
                // An empty TJ spacing adjustment advances the text matrix without retaining the old glyphs.
                COSArray spacing=new COSArray();spacing.add(new COSFloat(shift));tokens.set(j-1,spacing);tokens.set(j,Operator.getOperator("TJ"));
            }
            if(!remove.isEmpty())throw new IOException("Text layout changed. Reopen the editor.");
            PDStream updated=new PDStream(doc);
            try(OutputStream stream=updated.createOutputStream(COSName.FLATE_DECODE)){new ContentStreamWriter(stream).writeTokens(tokens);}
            page.setContents(updated);doc.save(out);
        }
        List<Leaf> revised=b.readFile(out,null,"");
        Frame next=new Frame(b.state.pages,b.state.index);
        boolean whole=intact(next.pages);
        for(int i=0;i<next.pages.size();i++)if(whole||i==next.index){
            Leaf item=next.pages.get(i).copy();item.source=revised.get(item.number).source;next.pages.set(i,item);
        }
        if(!value.trim().isEmpty())next.page().marks.add(replacement(old,block,value));
        return next;
    }
}
