// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.graphics.Bitmap;
import android.graphics.PointF;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.io.MemoryUsageSetting;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle;
import com.tom_roush.pdfbox.pdmodel.font.PDType1Font;
import com.tom_roush.pdfbox.pdmodel.graphics.image.*;
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.*;
import com.tom_roush.pdfbox.pdmodel.interactive.form.*;
import com.tom_roush.pdfbox.util.Matrix;
import java.util.*;
import java.io.*;
import static dev.filer.reader.Book.*;

final class PdfTools {
    static boolean hasRedaction(List<Leaf> pages){for(Leaf p:pages)if(p.redacted())return true;return false;}
    // Redaction uses a new document with one opaque pixel image per page. Never import
    // source page objects, hidden text, annotations, attachments, metadata or forms.
    static File flatten(Book b,List<Leaf> pages)throws IOException{
        return imageCopy(b,pages,2250,.96f,new java.util.concurrent.atomic.AtomicBoolean(),s->{});
    }
    static File imageCopy(Book b,List<Leaf> pages,int edge,float quality,java.util.concurrent.atomic.AtomicBoolean cancel,Scan.Progress report)throws IOException{
        if(b.locked||pages.isEmpty())throw new IOException("Choose an editable PDF.");
        File out=File.createTempFile("flat-",".pdf",b.dir);
        boolean ready=false;
        try{
        try(PDDocument doc=new PDDocument(MemoryUsageSetting.setupMixed(9*1024*1024).setTempDir(b.dir))){
            int current=0;
            for(Leaf p:pages){
                if(cancel.get()||Thread.currentThread().isInterrupted())throw new InterruptedIOException();
                report.show("Processing page "+(++current)+" of "+pages.size());
                Bitmap bitmap=Book.render(p,edge,(int)Math.min(3400000L,Runtime.getRuntime().maxMemory()/58),true);
                try{
                    bitmap.setHasAlpha(false);
                    PDPage page=new PDPage(new PDRectangle(p.viewWidth(),p.viewHeight()));doc.addPage(page);
                    try(PDPageContentStream c=new PDPageContentStream(doc,page)){
                        c.drawImage(JPEGFactory.createFromImage(doc,bitmap,quality),0,0,p.viewWidth(),p.viewHeight());
                    }
                }finally{bitmap.recycle();}
            }
            doc.save(out);
        }
        try(PDDocument check=b.load(out,"")){
            if(check.getNumberOfPages()!=pages.size()||check.getDocumentCatalog().getAcroForm()!=null)throw new IOException("Could not verify this redacted document.");
            for(PDPage page:check.getPages()){
                PDResources r=page.getResources();int count=0;
                for(COSName name:r.getXObjectNames()){
                    if(!(r.getXObject(name) instanceof PDImageXObject))throw new IOException("Unexpected page data.");
                    count++;
                }
                if(count!=1||r.getFontNames().iterator().hasNext()||!page.getAnnotations().isEmpty())throw new IOException("Could not verify a redacted page.");
            }
        }
        ready=true;return out;
        }finally{if(!ready)out.delete();}
    }
    static void addWidget(PDDocument doc,PDPage page,Mark m,int serial)throws IOException{
        PDAcroForm form=doc.getDocumentCatalog().getAcroForm();
        if(form==null){form=new PDAcroForm(doc);doc.getDocumentCatalog().setAcroForm(form);}
        PDResources fonts=form.getDefaultResources();
        if(fonts==null){fonts=new PDResources();form.setDefaultResources(fonts);}
        fonts.put(COSName.getPDFName("FilerSans"),PDType1Font.HELVETICA);
        String style="/FilerSans 0 Tf 0 g";
        if(form.getDefaultAppearance()==null)form.setDefaultAppearance(style);
        boolean box=m.type==CHECK;
        PDTerminalField f=box?new PDCheckBox(form):new PDTextField(form);
        String prefix=box?"Check_":"Text_";
        while(form.getField(prefix+serial)!=null)serial++;
        f.setPartialName(prefix+serial);form.getFields().add(f);
        PDAnnotationWidget w=f.getWidgets().get(0);
        Matrix map=transform(page.getCropBox(),page.getRotation()+90*m.turn);
        PointF a=map.transformPoint(m.x,m.y),z=map.transformPoint(m.x+m.w,m.y+m.h);
        float bw=Math.abs(z.x-a.x),bh=Math.abs(z.y-a.y);
        if(bw<1||bh<1)throw new IOException("Draw a larger field.");
        w.setRectangle(new PDRectangle(Math.min(a.x,z.x),Math.min(a.y,z.y),bw,bh));
        w.setPrinted(true);w.setPage(page);page.getAnnotations().add(w);
        PDAppearanceCharacteristicsDictionary styleBox=new PDAppearanceCharacteristicsDictionary(new COSDictionary());
        styleBox.setRotation((page.getRotation()+90*m.turn)%360);
        styleBox.setBorderColour(new com.tom_roush.pdfbox.pdmodel.graphics.color.PDColor(
            new float[]{.12f,.35f,.58f},com.tom_roush.pdfbox.pdmodel.graphics.color.PDDeviceRGB.INSTANCE));
        w.setAppearanceCharacteristics(styleBox);
        PDBorderStyleDictionary border=new PDBorderStyleDictionary();border.setWidth(1);w.setBorderStyle(border);
        if(box){
            COSDictionary states=new COSDictionary();
            for(String state:new String[]{"Yes","Off"}){
                PDAppearanceStream stream=new PDAppearanceStream(doc);
                stream.setResources(new PDResources());stream.setBBox(new PDRectangle(bw,bh));
                try(PDPageContentStream c=new PDPageContentStream(doc,stream)){
                    c.setStrokingColor(.12f,.35f,.58f);c.setLineWidth(1);c.addRect(.5f,.5f,bw-1,bh-1);c.stroke();
                    if(state.equals("Yes")){
                        c.setLineWidth(Math.max(1,Math.min(bw,bh)*.085f));
                        c.moveTo(bw*.18f,bh*.5f);c.lineTo(bw*.4f,bh*.23f);c.lineTo(bw*.86f,bh*.8f);c.stroke();
                    }
                }
                states.setItem(COSName.getPDFName(state),stream);
            }
            PDAppearanceDictionary ap=new PDAppearanceDictionary();ap.setNormalAppearance(new PDAppearanceEntry(states));w.setAppearance(ap);
            String value="Yes".equals(m.text)?"Yes":"Off";
            w.setAppearanceState(value);f.getCOSObject().setName(COSName.V,value);
        }else{
            PDTextField t=(PDTextField)f;t.setDefaultAppearance(style);
            t.setValue(m.text==null?"":m.text);
        }
    }
    static final class Field {
        final String name,value;final boolean box;
        Field(PDField f)throws IOException{
            name=f.getFullyQualifiedName();box=f instanceof PDCheckBox;
            value=box?(((PDCheckBox)f).isChecked()?"Yes":"Off"):f.getValueAsString();
        }
    }
    static void requireFormSource(Book b)throws IOException{
        if(!intact(b.state.pages)||hasRedaction(b.state.pages))throw new IOException("Save and reopen a copy before filling existing fields.");
    }
    static List<Field> fields(Book b)throws IOException{
        requireFormSource(b);List<Field> result=new ArrayList<>();
        try(PDDocument d=b.load(b.state.page().source.file,"")){
            PDAcroForm form=d.getDocumentCatalog().getAcroForm();
            if(form!=null&&!form.hasXFA())for(PDField f:form.getFieldTree()){
                if(f.isReadOnly()||f.getFullyQualifiedName()==null)continue;
                if((f instanceof PDTextField&&!((PDTextField)f).isPassword())||f instanceof PDCheckBox)result.add(new Field(f));
            }
        }return result;
    }
    static Frame fill(Book b,String name,String value)throws IOException{
        requireFormSource(b);
        File out=File.createTempFile("form-",".pdf",b.dir);
        try(PDDocument doc=b.load(b.state.page().source.file,"")){
            PDAcroForm form=doc.getDocumentCatalog().getAcroForm();
            if(form==null||form.hasXFA())throw new IOException("This form is not supported.");
            PDField f=form.getField(name);
            if(f==null||f.isReadOnly())throw new IOException("This field cannot be edited.");
            if(f instanceof PDCheckBox){
                if(value.equals("Yes"))((PDCheckBox)f).check();else ((PDCheckBox)f).unCheck();
            }else if(f instanceof PDTextField&&!((PDTextField)f).isPassword()){
                PDTextField t=(PDTextField)f;
                if(t.getMaxLen()>0&&value.length()>t.getMaxLen())throw new IOException("Use at most "+t.getMaxLen()+" characters.");
                t.setValue(value);
            }else throw new IOException("This field type is not supported.");
            doc.save(out);
        }
        Frame next=new Frame(b.state.pages,b.state.index);
        List<Leaf> rendered=b.readFile(out,null,"");
        for(int i=0;i<next.pages.size();i++){
            Leaf p=next.pages.get(i).copy();p.source=rendered.get(i).source;next.pages.set(i,p);
        }return next;
    }
}
