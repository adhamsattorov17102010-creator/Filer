// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.app.AlertDialog;
import android.graphics.*;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.encryption.*;
import java.util.*;
import java.util.zip.*;
import java.util.concurrent.atomic.AtomicBoolean;
import java.io.*;
import static dev.filer.reader.Book.*;

final class Output {
    static final int TXT=0,SPLIT=1,PNG=2,JPG=3,NOTES=4;
    final MainActivity a;
    Output(MainActivity app){a=app;}
    void menu(){
        a.menu("Export a copy",new String[]{"Compress to image-only PDF","Password-protected PDF","Plain text · UTF-8","Split into PDFs · ZIP","PNG pages · ZIP","JPEG pages · ZIP","Current page as PNG","Comment summary · UTF-8"},i->{
            if(i==0)compress();
            else if(i==1)password();
            else if(i==6)a.png();
            else if(i==7)export(NOTES);
            else export(i-2);
        });
    }
    void destination(Book b,File f,String suffix,String type){
        a.chooseDestination(f,b,b.state,stem(b.title)+suffix,type,false,false);
    }
    void compress(){
        Book b=a.book;
        a.dialog("Compress scanned pages").setMessage("Create a separate image-only PDF. This flattens all pages and removes searchable text, comment contents, forms, links and signatures. Text PDFs may grow. Check the size and quality before sharing.")
          .setPositiveButton("Balanced",(d,i)->compress(b,1600,.78f)).setNeutralButton("Small",(d,i)->compress(b,1050,.62f))
          .setNegativeButton("Cancel",null).show();
    }
    static String size(long bytes){return String.format(Locale.ROOT,bytes<1000000?"%.1f KB":"%.2f MB",bytes<1000000?bytes/1000d:bytes/1000000d);}
    void compress(Book b,int edge,float quality){
        AtomicBoolean stop=new AtomicBoolean();
        a.task("Compressing…",()->PdfTools.imageCopy(b,b.state.pages,edge,quality,stop,a::progress),file->{
            if(stop.get()){file.delete();return;}
            String from="";
            if(intact(b.state.pages)&&!b.dirty()&&b.sources.size()==1&&Objects.equals(b.original,b.sources.get(0).uri)){
                long bytes=b.sources.get(0).file.length();
                from="Original   "+size(bytes)+"\n"+(bytes<file.length()?"This copy is larger than the original.\n":"");
            }
            AlertDialog d=a.dialog("Image-only PDF").setMessage(from+"New copy   "+size(file.length())+"\n\nOpen the exported file to check legibility. Your original stays unchanged.")
                .setNegativeButton("Discard",null).setPositiveButton("Save copy",(dlg,i)->destination(b,file," - compact.pdf","application/pdf")).create();
            d.setOnDismissListener(v->{if(a.pending!=file)file.delete();});d.show();
        },e->{if(!stop.get())a.error(e);},stop);
    }
    void password(){
        Book b=a.book;LinearLayout body=a.col();a.pad(body,19,15);body.setBackgroundColor(a.card);
        body.addView(a.label("Choose a password for a separate PDF. Keep it somewhere safe. Filer cannot recover it. Opening protected files in Filer requires Android 15 or later.",14,a.ink,false));
        EditText one=secret("New password"),two=secret("Repeat password");body.addView(one);body.addView(two);
        ScrollView sc=new ScrollView(a);sc.addView(body);
        AlertDialog d=a.dialog("Protect a PDF").setView(sc).setPositiveButton("Create",null).setNegativeButton("Cancel",null).create();
        d.show();d.getButton(-1).setOnClickListener(v->{
            String pw=one.getText().toString();
            if(pw.trim().length()<8||pw.getBytes(java.nio.charset.StandardCharsets.UTF_8).length>100){
                one.setError("Use at least 8 characters and up to 100 UTF-8 bytes.");return;
            }
            if(!pw.equals(two.getText().toString())){two.setError("Passwords must match.");return;}
            one.setText("");two.setText("");d.dismiss();
            a.task("Protecting and checking the copy…",()->protect(b,pw),f->destination(b,f," - protected.pdf","application/pdf"));
        });
    }
    EditText secret(String hint){
        EditText e=a.entry("");e.setSingleLine(true);e.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        e.setHint(hint);e.setSaveEnabled(false);e.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);return e;
    }
    static File protect(Book b,String password)throws IOException{
        if(b.locked||password==null||password.isEmpty())throw new IOException("Use an editable document and a password.");
        File src=b.export(b.state.pages),out=File.createTempFile("protected-",".pdf",b.dir);
        boolean ready=false;
        try{
            try(PDDocument pdf=b.load(src,"")){
                if(!pdf.getSignatureDictionaries().isEmpty())throw new IOException("Choose an unsigned copy before protecting the PDF.");
                StandardProtectionPolicy policy=new StandardProtectionPolicy(password,password,new AccessPermission());
                policy.setEncryptionKeyLength(256);policy.setPreferAES(true);
                pdf.protect(policy);pdf.save(out);
            }
            try(PDDocument check=b.load(out,password)){
                if(!check.isEncrypted()||check.getNumberOfPages()!=b.state.pages.size())throw new IOException("Protection could not be verified.");
            }
            ready=true;return out;
        }finally{src.delete();if(!ready)out.delete();}
    }
    void export(int type){
        Book b=a.book;EditText pages=a.entry("all");pages.setHint("1-3,5 or odd, even, all");pages.setSingleLine(true);
        String[] names={"Export text","One PDF per page","Export PNG pages","Export JPEG pages","Export comments from pages"};
        a.ask(names[type],pages,"Export",input->{
            int[] pick=range(input,b.state.pages.size());
            if((type==TXT||type==NOTES)&&PdfTools.hasRedaction(b.state.pages))throw new IllegalArgumentException("Text export is disabled during redaction.");
            AtomicBoolean stop=new AtomicBoolean();
            String[] suffix={" - text.txt"," - pages.zip"," - PNG.zip"," - JPEG.zip"," - comments.txt"};
            a.task("Exporting…",()->create(b,pick,type,stop,a::progress),file->{
                if(stop.get()){file.delete();return;}
                destination(b,file,suffix[type],(type==TXT||type==NOTES)?"text/plain":"application/zip");
            },error->{if(!stop.get())a.error(error);},stop);
        });
    }
    static File create(Book b,int[] pick,int type,AtomicBoolean stop,Scan.Progress report)throws IOException{
        if(b.locked||pick.length==0)throw new IOException("Select pages from an editable document.");
        if((type==TXT||type==NOTES)&&PdfTools.hasRedaction(b.state.pages))throw new IOException("Text export is disabled during redaction.");
        File f=File.createTempFile("export-",(type==TXT||type==NOTES)?".txt":".zip",b.dir);
        boolean ready=false;
        try{
            if(type==NOTES){
                Set<Integer> pages=new HashSet<>();
                for(int n:pick)pages.add(n);
                Review.Index rows=Review.notes(b,stop,pages);
                if(stop.get())throw new InterruptedIOException();
                if(rows.partial)throw new IOException("Some notes could not be read. Try fewer pages.");
                if(rows.isEmpty())throw new IOException("No comments on the selected pages.");
                try(Writer out=new BufferedWriter(new OutputStreamWriter(new FileOutputStream(f),"UTF-8"))){
                    for(Review.Item row:rows){
                        if(stop.get())throw new InterruptedIOException();
                        out.write(row.detail+"\n"+row.title+"\n\n");
                    }
                }
            }else if(type==TXT){
                boolean any=false;
                try(Writer out=new BufferedWriter(new OutputStreamWriter(new FileOutputStream(f),"UTF-8"))){
                    Source source=null;PDDocument input=null;
                    try{
                        for(int i=0;i<pick.length;i++){
                            if(stop.get())throw new InterruptedIOException();
                            Leaf p=b.state.pages.get(pick[i]);report.show("Reading page "+(i+1)+" of "+pick.length);
                            if(p.source!=source){
                                if(input!=null)input.close();source=p.source;input=source==null?null:b.load(source.file,"");
                            }
                            String text=Reading.pageText(b,p,input);if(!text.isEmpty())any=true;
                            if(i!=0)out.write("\n\n");out.write("Page "+(pick[i]+1)+"\n");out.write(text);
                        }
                    }finally{if(input!=null)input.close();}
                }
                if(!any)throw new IOException("No readable text. Run Scan & OCR first.");
            }else{
                try(ZipOutputStream out=new ZipOutputStream(new BufferedOutputStream(new FileOutputStream(f)))){
                    out.setLevel(type==SPLIT?6:1);
                    for(int index=0;index<pick.length;index++){
                        if(stop.get())throw new InterruptedIOException();
                        int n=pick[index];Leaf page=b.state.pages.get(n);
                        report.show("Exporting "+(index+1)+" of "+pick.length);
                        String name=String.format(Locale.ROOT,"Page-%04d.",n+1)+(type==SPLIT?"pdf":type==PNG?"png":"jpg");
                        out.putNextEntry(new ZipEntry(name));
                        if(type==SPLIT){
                            File item=b.export(Collections.singletonList(page));
                            try(InputStream in=new FileInputStream(item)){Book.copy(in,out,Long.MAX_VALUE);}
                            finally{item.delete();}
                        }else{
                            Bitmap image=Book.render(page,2300,(int)Math.min(4000000L,Runtime.getRuntime().maxMemory()/50),true);
                            try{
                                if(!image.compress(type==PNG?Bitmap.CompressFormat.PNG:Bitmap.CompressFormat.JPEG,92,out))throw new IOException("Could not export page "+(n+1));
                            }finally{image.recycle();}
                        }
                        out.closeEntry();
                    }
                }
                try(ZipFile zip=new ZipFile(f)){if(zip.size()!=pick.length)throw new IOException("The archive is incomplete.");}
            }
            if(stop.get())throw new InterruptedIOException();
            ready=true;return f;
        }finally{if(!ready)f.delete();}
    }
    void labelPages(){
        Book b=a.book;LinearLayout panel=a.col();panel.setBackgroundColor(a.card);a.pad(panel,19,14);
        EditText value=a.entry("Page {n} of {total}"),pages=a.entry("all");value.setSingleLine(true);pages.setSingleLine(true);
        panel.addView(a.label("Label",13,a.green,true));panel.addView(value);
        panel.addView(a.label("{n} is the page number. {total} is the document length. Use plain text for a repeating header.",13,a.muted,false));
        a.gap(panel,14);panel.addView(a.label("Pages",13,a.green,true));panel.addView(pages);pages.setHint("1,3-6 or odd, even, all");
        ScrollView scroll=new ScrollView(a);scroll.addView(panel);
        AlertDialog d=a.dialog("Headers and page numbers").setView(scroll).setPositiveButton("Footer",null).setNeutralButton("Header",null).setNegativeButton("Cancel",null).create();
        d.show();
        for(int button:new int[]{-1,-3})d.getButton(button).setOnClickListener(v->{
            try{
                int[] pick=range(pages.getText().toString(),b.state.pages.size());
                labels(b,pick,value.getText().toString(),button==-3);d.dismiss();a.update(false);
                a.note("Added to "+pick.length+" pages. Review the placement before saving.");
            }catch(IllegalArgumentException e){pages.setError(e.getMessage());}
        });
    }
    static void labels(Book b,int[] pages,String template,boolean header){
        if(b.locked||template.trim().isEmpty()||template.length()>140)throw new IllegalArgumentException("Use 1 to 140 characters.");
        Frame f=new Frame(b.state.pages,b.state.index);Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);p.setTextSize(11);
        for(int i:pages){
            Leaf page=f.pages.get(i).copy();
            String text=template.replace("{n}",""+(i+1)).replace("{total}",""+f.pages.size());
            float w=p.measureText(text),scale=Math.min(1,(page.viewWidth()*.86f)/Math.max(w,1));
            if(scale<.55f||page.viewHeight()<70)throw new IllegalArgumentException("Use a shorter label or a larger page.");
            Mark m=new Mark(TEXT,0xff34433c,scale*11);m.text=text;m.turn=page.turn;
            m.w=w*scale;m.h=m.width*1.3f;m.x=(page.viewWidth()-m.w)/2;m.y=header?12:page.viewHeight()-m.h-12;
            page.marks.add(m);f.pages.set(i,page);
        }
        b.commit(f);
    }
}
