// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.content.*;
import android.database.Cursor;
import android.graphics.*;
import android.graphics.pdf.PdfRenderer;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import com.tom_roush.pdfbox.io.MemoryUsageSetting;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle;
import com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException;
import com.tom_roush.pdfbox.pdmodel.graphics.image.*;
import com.tom_roush.pdfbox.pdmodel.graphics.state.PDExtendedGraphicsState;
import com.tom_roush.pdfbox.pdmodel.graphics.blend.BlendMode;
import com.tom_roush.pdfbox.pdmodel.font.PDType0Font;
import com.tom_roush.pdfbox.cos.*;
import com.tom_roush.pdfbox.text.PDFTextStripper;
import com.tom_roush.pdfbox.util.Matrix;
import com.tom_roush.pdfbox.rendering.PageDrawer;
import com.tom_roush.pdfbox.rendering.PageDrawerParameters;
import java.io.*;
import java.util.*;

/** One document, with non-destructive page order and mark history. Heavy I/O runs on the worker. */
final class Book implements Closeable {
    static final int HAND=0, PEN=1, HILITE=2, TEXT=3, BOX=4, INK=5, PHOTO=6, MOVE=7, RUBBER=8, LINE=9;
    static final int REDACT=10,FIELD=11,CHECK=12,REPLACE=13,SCAN=14,SELECT=15,NOTE=16,SCROLL=17;
    static final int MAX_PAGES=5000;
    final Context ctx;
    final File dir;
    String title;
    String draftId=UUID.randomUUID().toString();
    Uri original;
    boolean locked;float zoom=1;
    final ArrayList<Source> sources=new ArrayList<>();
    static class Source implements Closeable {
        File file;
        Uri uri;
        PdfRenderer renderer;
        final Map<Integer,List<Review.Target>> targets=new HashMap<>();
        int count;
        Source(File f, Uri u){ file=f;uri=u; }
        void init() throws IOException {
            ParcelFileDescriptor fd=ParcelFileDescriptor.open(file,ParcelFileDescriptor.MODE_READ_ONLY);
            try {renderer=new PdfRenderer(fd); count=renderer.getPageCount();}
            catch(IOException | IllegalArgumentException | LinkageError e){
                fd.close();
                // Use the Java renderer on devices without a working native PDF backend.
                try(PDDocument d=PDDocument.load(file,MemoryUsageSetting.setupMixed(8*1024*1024).setTempDir(file.getParentFile()))){ count=d.getNumberOfPages(); }
            }
        }
        public void close(){if(renderer!=null)renderer.close();renderer=null;}
    }
    static final class Mark {
        int type,color,turn;
        float width,x,y,w,h;
        float[] xy;
        String text;
        Bitmap image;
        Mark(int t,int c,float s){type=t;color=c;width=s;}
        Mark copy(){
            Mark a=new Mark(type,color,width);a.xy=xy;a.x=x;a.y=y;a.w=w;a.h=h;
            a.text=text;a.image=image;a.turn=turn;return a;
        }
        RectF bounds(){
            if(xy==null)return new RectF(x,y,x+w,y+h);
            RectF a=new RectF(xy[0],xy[1],xy[0],xy[1]);
            for(int i=2;i<xy.length;i+=2)a.union(xy[i],xy[i+1]);
            a.inset(-width/2,-width/2);a.offset(x,y);return a;
        }
        boolean hit(float px,float py,float margin){
            RectF b=bounds();b.inset(-margin,-margin);
            if(!b.contains(px,py))return false;
            if(xy==null||type==BOX)return true;
            for(int i=2;i<xy.length;i+=2){
                float dx=xy[i]-xy[i-2],dy=xy[i+1]-xy[i-1],ox=px-x-xy[i-2],oy=py-y-xy[i-1];
                float u=Math.max(0,Math.min(1,(dx*ox+dy*oy)/Math.max(.00001f,dx*dx+dy*dy)));
                if(Math.hypot(ox-dx*u,oy-dy*u)<=margin+width/2)return true;
            }
            return false;
        }
        void paint(Canvas c,Paint p){
            p.reset();p.setAntiAlias(true);p.setFilterBitmap(true);p.setColor(color);
            if(type==NOTE){
                p.setColor(0xffffcd43);c.drawRoundRect(bounds(),w*.19f,h*.19f,p);
                p.setColor(0xff654400);p.setStrokeWidth(w*.07f);p.setStyle(Paint.Style.STROKE);
                c.drawRoundRect(bounds(),w*.19f,h*.19f,p);
                c.drawLine(x+w*.22f,y+h*.36f,x+w*.78f,y+h*.36f,p);
                c.drawLine(x+w*.22f,y+h*.63f,x+w*.58f,y+h*.63f,p);return;
            }
            if(type==REDACT){p.setColor(Color.BLACK);p.setAntiAlias(false);c.drawRect(x-1,y-1,x+w+1,y+h+1,p);return;}
            if(type==FIELD||type==CHECK){
                p.setColor(0x221777ee);c.drawRect(bounds(),p);
                p.setColor(0xff2864ae);p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(1);
                c.drawRect(bounds(),p);p.setStyle(Paint.Style.FILL);
                if(type==CHECK&&"Yes".equals(text)){
                    p.setStrokeWidth(Math.max(1,h*.08f));c.drawLine(x+w*.2f,y+h*.48f,x+w*.43f,y+h*.76f,p);
                    c.drawLine(x+w*.43f,y+h*.76f,x+w*.86f,y+h*.2f,p);
                }else if(type==FIELD&&text!=null){
                    p.setTextSize(Math.min(h*.6f,Math.min(16,w/Math.max(.6f,text.length()*.57f))));
                    c.save();c.clipRect(bounds());c.drawText(text,x+2,y+h*.72f,p);c.restore();
                }
                return;
            }
            if(type==PHOTO){p.setAlpha(255);c.drawBitmap(image,null,bounds(),p);return;}
            if(type==TEXT){
                p.setTextSize(width);p.setTypeface(Typeface.SANS_SERIF);
                int i=0;for(String line:text.split("\n",-1))c.drawText(line,x,y+width*(1+1.24f*i++),p);return;
            }
            if(type==HILITE)p.setAlpha(100);
            p.setStyle(Paint.Style.STROKE);p.setStrokeWidth(width);p.setStrokeJoin(Paint.Join.ROUND);p.setStrokeCap(Paint.Cap.ROUND);
            if(type==BOX){c.drawRect(bounds(),p);return;}
            if(xy==null||xy.length<4)return;
            Path path=new Path();path.moveTo(x+xy[0],y+xy[1]);
            for(int i=2;i<xy.length;i+=2)path.lineTo(x+xy[i],y+xy[i+1]);
            c.drawPath(path,p);
        }
    }
    static class Leaf {
        Scan.Layer scan;
        // Saved note IDs map to edits on this page only. Never modify a source document.
        final Map<String,String> revisions=new HashMap<>();
        boolean redacted(){for(Mark m:marks)if(m.type==REDACT)return true;return false;}
        Source source;int number,turn;float width,height;
        ArrayList<Mark> marks=new ArrayList<>();
        Leaf(Source s,int n,float w,float h){source=s;number=n;width=w;height=h;}
        Leaf copy(){Leaf p=new Leaf(source,number,width,height);p.turn=turn;p.scan=scan;p.revisions.putAll(revisions);p.marks.addAll(marks);return p;}
        float viewWidth(){return turn%2==0?width:height;}
        float viewHeight(){return turn%2==0?height:width;}
    }
    static class Frame {
        final ArrayList<Leaf> pages;
        int index;
        Frame(List<Leaf> list,int at){pages=new ArrayList<>(list);index=at;}
        Leaf page(){return pages.get(index);}
    }
    Frame state=new Frame(Collections.emptyList(),0), saved;
    final ArrayDeque<Frame> undo=new ArrayDeque<>(),redo=new ArrayDeque<>();
    Book(Context context,String name) throws IOException {
        ctx=context.getApplicationContext();title=name;
        dir=new File(ctx.getCacheDir(),"job-"+UUID.randomUUID());
        if(!dir.mkdir())throw new IOException("Could not create a temporary workspace.");
    }
    void start(List<Leaf> p,boolean edited){state=new Frame(p,0);saved=edited?null:state;}
    void commit(Frame replacement){
        if(replacement.pages.isEmpty())throw new IllegalArgumentException("Keep at least one page.");
        undo.addLast(state);while(undo.size()>40)undo.removeFirst();redo.clear();state=replacement;
    }
    Leaf changedPage(){
        Frame f=new Frame(state.pages,state.index);Leaf p=f.page().copy();f.pages.set(f.index,p);commit(f);return p;
    }
    boolean dirty(){return state!=saved;}
    long imageBytes(){
        Set<Leaf> pages=new HashSet<>(state.pages);
        for(Frame f:undo)pages.addAll(f.pages);
        if(saved!=null)pages.addAll(saved.pages);
        Set<Bitmap> unique=new HashSet<>();long bytes=0;
        for(Leaf p:pages)for(Mark m:p.marks)
            if(m.image!=null&&unique.add(m.image))bytes+=m.image.getAllocationByteCount();
        return bytes;
    }
    void undo(){if(!undo.isEmpty()){redo.addLast(state);state=undo.removeLast();}}
    void redo(){if(!redo.isEmpty()){undo.addLast(state);state=redo.removeLast();}}
    void add(List<Leaf> add,int at){
        if(state.pages.size()+add.size()>MAX_PAGES)throw new IllegalArgumentException("Too many pages.");
        Frame f=new Frame(state.pages,at);f.pages.addAll(at,add);commit(f);
    }
    void relocate(int i,int j){
        if(i==j)return;
        Frame f=new Frame(state.pages,j);f.pages.add(j,f.pages.remove(i));commit(f);
    }
    void turn(int i){Frame f=new Frame(state.pages,i);Leaf a=f.page().copy();a.turn=(a.turn+1)%4;f.pages.set(i,a);commit(f);}
    void delete(int i){Frame f=new Frame(state.pages,Math.min(i,state.pages.size()-2));f.pages.remove(i);commit(f);}
    static Leaf blank(){return new Leaf(null,0,595,842);}
    static String name(Context c,Uri u){
        try(Cursor q=c.getContentResolver().query(u,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){
            if(q!=null&&q.moveToFirst()&&q.getString(0)!=null)return q.getString(0);
        }catch(Exception ignored){}return "Document.pdf";
    }
    static String stem(String name){return name.replaceAll("(?i)\\.pdf$","").replaceAll("[\\p{Cntrl}/\\\\:*?\"<>|]","_");}
    static void copy(InputStream from,OutputStream to,long limit) throws IOException {
        if(from==null||to==null)throw new IOException("No access to this file.");
        byte[] buf=new byte[65536];long size=0;int n;
        while((n=from.read(buf))!=-1){
            if(Thread.currentThread().isInterrupted())throw new InterruptedIOException();
            if((size+=n)>limit)throw new IOException("This file is too large for this operation.");
            to.write(buf,0,n);
        }to.flush();
    }
    File local(Uri u,String ext) throws IOException {
        if(!"content".equals(u.getScheme()))throw new IOException("Choose a local document through Files.");
        File f=File.createTempFile("in-",ext,dir);
        try(InputStream in=ctx.getContentResolver().openInputStream(u);OutputStream out=new FileOutputStream(f)){
            copy(in,out,350_000_000L);
        } catch(IOException ex){f.delete();throw ex;}
        return f;
    }
    PDDocument load(File f,String pwd) throws IOException {
        return PDDocument.load(f,pwd,MemoryUsageSetting.setupMixed(12L*1024*1024).setTempDir(dir));
    }
    List<Leaf> read(Uri uri,String pwd) throws IOException {
        return readFile(local(uri,".pdf"),uri,pwd);
    }
    List<Leaf> readFile(File path,Uri uri,String pwd) throws IOException {
        Source s=new Source(path,uri);ArrayList<Leaf> pages=new ArrayList<>();
        try(PDDocument doc=load(path,pwd)){
            if(doc.getNumberOfPages()==0||doc.getNumberOfPages()>MAX_PAGES)throw new IOException("Open a PDF with 1 to "+MAX_PAGES+" pages.");
            if(doc.isEncrypted()){
                if(!sources.isEmpty()||!state.pages.isEmpty())throw new IOException("Open this protected PDF separately.");
                // Only display a protected input after a normal password-authenticated open.
                // Use the platform's read-only renderer on API 35+. Never export an unprotected copy.
                if(android.os.Build.VERSION.SDK_INT<35)throw new IOException("Protected reading requires Android 15 or later.");
                locked=true;
            }
            int i=0;
            List<PDPage> annotated=new ArrayList<>();
            Map<COSDictionary,Integer> positions=new IdentityHashMap<>();
            for(PDPage p:doc.getPages()){
                positions.put(p.getCOSObject(),i);
                if(p.getCOSObject().containsKey(COSName.ANNOTS))annotated.add(p);
                PDRectangle r=p.getCropBox();float w=r.getWidth(),h=r.getHeight();
                if(!Float.isFinite(w+h)||w<1||h<1||w>100000||h>100000)throw new IOException("Unusable page dimensions.");
                boolean side=p.getRotation()%180!=0;
                pages.add(new Leaf(s,i++,side?h:w,side?w:h));
            }
            if(!locked&&!annotated.isEmpty()&&doc.getCurrentAccessPermission().canExtractContent())
                Review.indexTargets(doc,s,annotated,positions);
        }
        if(locked) ProtectedPages.open(s,pwd);else s.init();
        if(s.count!=pages.size()){s.close();throw new IOException("The PDF page index is damaged.");}
        sources.add(s);return pages;
    }
    private static class ProtectedPages {
        static void open(Source s,String password)throws IOException{
            ParcelFileDescriptor fd=ParcelFileDescriptor.open(s.file,ParcelFileDescriptor.MODE_READ_ONLY);
            try{
                android.graphics.pdf.LoadParams lp=new android.graphics.pdf.LoadParams.Builder().setPassword(password).build();
                s.renderer=new PdfRenderer(fd,lp);s.count=s.renderer.getPageCount();
            }catch(Exception ex){fd.close();throw ex;}
        }
    }
    Bitmap photo(Uri uri,int cap) throws IOException {
        File temp=local(uri,".img");
        try{
            BitmapFactory.Options o=new BitmapFactory.Options();o.inJustDecodeBounds=true;BitmapFactory.decodeFile(temp.toString(),o);
            if(o.outWidth<1||o.outHeight<1)throw new IOException("Choose a supported image.");
            o.inJustDecodeBounds=false;o.inSampleSize=1;
            while(Math.max(o.outWidth,o.outHeight)/o.inSampleSize>cap)o.inSampleSize*=2;
            Bitmap b=BitmapFactory.decodeFile(temp.toString(),o);
            if(b==null)throw new IOException("The image could not be decoded.");
            try{
                int ex=new ExifInterface(temp.getPath()).getAttributeInt(ExifInterface.TAG_ORIENTATION,1);
                android.graphics.Matrix m=new android.graphics.Matrix();
                if(ex==3||ex==4)m.setRotate(180);if(ex==6||ex==5)m.setRotate(90);if(ex==7||ex==8)m.setRotate(-90);
                if(ex==2||ex==4||ex==5||ex==7)m.postScale(-1,1);
                if(!m.isIdentity()){Bitmap rot=Bitmap.createBitmap(b,0,0,b.getWidth(),b.getHeight(),m,true);if(rot!=b)b.recycle();b=rot;}
            }catch(IOException ignored){}
            return b;
        }finally{temp.delete();}
    }
    List<Leaf> photoPages(List<Uri> photos)throws IOException {
        if(photos.size()>60)throw new IOException("Choose up to 60 photos at a time.");
        File output=File.createTempFile("photos-",".pdf",dir);
        try(PDDocument d=new PDDocument(MemoryUsageSetting.setupMixed(8*1024*1024).setTempDir(dir))){
            for(Uri u:photos){
                Bitmap b=photo(u,2048);
                try{
                    float size=842f/Math.max(b.getWidth(),b.getHeight());float w=Math.max(1,b.getWidth()*size),h=Math.max(1,b.getHeight()*size);
                    PDPage page=new PDPage(new PDRectangle(w,h));d.addPage(page);
                    try(PDPageContentStream out=new PDPageContentStream(d,page)){
                        out.drawImage(JPEGFactory.createFromImage(d,b,.90f),0,0,w,h);
                    }
                }finally{b.recycle();}
            }
            d.save(output);
        }
        return readFile(output,null,"");
    }
    static android.graphics.Matrix turnMatrix(Leaf p,int from,int to){
        android.graphics.Matrix m=new android.graphics.Matrix();
        m.setTranslate(-((from&1)==0?p.width:p.height)/2,-((from&1)==0?p.height:p.width)/2);
        m.postRotate((to-from)*90);
        m.postTranslate(((to&1)==0?p.width:p.height)/2,((to&1)==0?p.height:p.width)/2);return m;
    }
    static void overlay(Leaf p,Canvas c,int omit){
        Paint brush=new Paint();
        for(int pass=0;pass<2;pass++)for(int i=0;i<p.marks.size();i++)if(i!=omit){
            Mark a=p.marks.get(i);if((a.type==REDACT)!=(pass==1))continue;
            c.save();c.concat(turnMatrix(p,a.turn,p.turn));a.paint(c,brush);c.restore();
        }
    }
    /** Some graphics backends store B,G,R,A. PDFBox's raw decoder writes R,G,B,A bytes. */
    static class JavaRenderer extends com.tom_roush.pdfbox.rendering.PDFRenderer {
        static final boolean bgra=probe();
        JavaRenderer(PDDocument d){super(d);}
        static boolean probe(){
            Bitmap test=Bitmap.createBitmap(1,1,Bitmap.Config.ARGB_8888);
            test.copyPixelsFromBuffer(java.nio.ByteBuffer.wrap(new byte[]{-1,0,0,-1}));
            boolean blue=test.getPixel(0,0)==Color.BLUE;test.recycle();return blue;
        }
        @Override protected PageDrawer createPageDrawer(PageDrawerParameters args)throws IOException{
            if(!bgra)return super.createPageDrawer(args);
            return new PageDrawer(args){
                @Override public void drawImage(PDImage image)throws IOException{
                    if(image.isStencil()||image.getBitsPerComponent()!=8||"jpg".equals(image.getSuffix())||
                            image.getColorSpace().getNumberOfComponents()!=3){super.drawImage(image);return;}
                    Paint swap=new Paint();
                    swap.setColorFilter(new ColorMatrixColorFilter(new float[]{
                        0,0,1,0,0, 0,1,0,0,0, 1,0,0,0,0, 0,0,0,1,0}));
                    setClip();
                    Canvas canvas=getCanvas();
                    int saved=canvas.saveLayer(null,swap);
                    try{super.drawImage(image);}finally{canvas.restoreToCount(saved);}
                }
            };
        }
    }
    static Bitmap render(Leaf p,int longEdge,int pixels,boolean complete){
        float s=Math.min(longEdge/Math.max(p.width,p.height),(float)Math.sqrt(pixels/(p.width*p.height)));
        int w=Math.max(1,Math.round(s*p.width)),h=Math.max(1,Math.round(s*p.height));
        Bitmap b=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);b.eraseColor(Color.WHITE);
        if(p.source!=null && p.source.renderer==null){
            try(PDDocument d=PDDocument.load(p.source.file,MemoryUsageSetting.setupMixed(12L*1024*1024).setTempDir(p.source.file.getParentFile()))){
                b.recycle();b=new JavaRenderer(d).renderImage(p.number,s);
                w=b.getWidth();h=b.getHeight();
            }catch(IOException ex){throw new IllegalStateException("Could not draw this page.",ex);}
        } else if(p.source!=null)try(PdfRenderer.Page page=p.source.renderer.openPage(p.number)){
            page.render(b,null,null,PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
        }
        if(!complete)return b;
        if(p.turn!=0){
            android.graphics.Matrix rotate=new android.graphics.Matrix();rotate.setRotate(p.turn*90);
            Bitmap m=Bitmap.createBitmap(b,0,0,w,h,rotate,true);
            if(m!=b)b.recycle();b=m;
        }
        if(!b.isMutable()){Bitmap m=b.copy(Bitmap.Config.ARGB_8888,true);b.recycle();b=m;}
        Canvas c=new Canvas(b);c.scale(b.getWidth()/p.viewWidth(),b.getHeight()/p.viewHeight());overlay(p,c,-1);
        return b;
    }
    static int[] range(String input,int count){
        LinkedHashSet<Integer> pages=new LinkedHashSet<>();
        String normalized=input.replace('\u00a0',' ').replace('\u202f',' ').trim().replace('–','-').replace('—','-')
                .replace('‑','-').replace('−','-').replace('，',',').replace(';',',').replaceAll("\\s*([,-])\\s*","$1");
        if(normalized.isEmpty())throw new IllegalArgumentException("Enter pages, such as 1-3,5,8-9.");
        for(String token:normalized.toLowerCase(Locale.ROOT).split(",",-1)){
            if(token.equals("all")||token.equals("odd")||token.equals("even")){
                int every=token.equals("all")?1:2;
                for(int n=token.equals("even")?1:0;n<count;n+=every)pages.add(n);
                continue;
            }
            if(!token.matches("[0-9]{1,5}(-[0-9]{1,5})?"))throw new IllegalArgumentException("Use 1-3,5, odd, even or all.");
            String[] ends=token.split("-");
            int lo=Integer.parseInt(ends[0]),hi=Integer.parseInt(ends[ends.length-1]);
            if(lo<1||hi>count||lo>hi)throw new IllegalArgumentException("Choose ascending ranges from 1 to "+count+".");
            for(int i=lo;i<=hi;i++)pages.add(i-1);
        }
        if(pages.isEmpty())throw new IllegalArgumentException("This selection has no pages.");
        int[] out=new int[pages.size()];int j=0;for(int i:pages)out[j++]=i;return out;
    }
    static Matrix transform(PDRectangle box,int rotation){
        float x=box.getLowerLeftX(),y=box.getLowerLeftY(),w=box.getWidth(),h=box.getHeight();
        switch((rotation%360+360)%360){
            case 90:return new Matrix(0,1,1,0,x,y);
            case 180:return new Matrix(-1,0,0,1,x+w,y);
            case 270:return new Matrix(0,-1,-1,0,x+w,y+h);
            default:return new Matrix(1,0,0,-1,x,y+h);
        }
    }
    static class Pen {
        final PDDocument doc;PDType0Font font;
        Pen(PDDocument d){doc=d;}
        void ensureFont()throws IOException{
            if(font==null)try(InputStream in=com.tom_roush.pdfbox.android.PDFBoxResourceLoader.getStream("com/tom_roush/pdfbox/resources/ttf/LiberationSans-Regular.ttf")){
                font=PDType0Font.load(doc,in,true);
            }
        }
        void mark(PDPageContentStream out,PDPage page,Mark m)throws IOException {
            out.saveGraphicsState();
            try{
                out.transform(transform(page.getCropBox(),page.getRotation()+90*m.turn));
                float r=Color.red(m.color)/255f,g=Color.green(m.color)/255f,b=Color.blue(m.color)/255f;
                if(m.type==PHOTO){
                    PDImageXObject im=LosslessFactory.createFromImage(doc,m.image);
                    out.drawImage(im,m.x,m.y+m.h,m.w,-m.h);
                }else if(m.type==TEXT){
                    ensureFont();
                    boolean ok=true;
                    try{font.getStringWidth(m.text.replace("\n"," "));}catch(IllegalArgumentException e){ok=false;}
                    if(ok){
                        out.setNonStrokingColor(r,g,b);int n=0;
                        for(String line:m.text.split("\n",-1)){
                            out.beginText();out.setFont(font,m.width);
                            out.setTextMatrix(new Matrix(1,0,0,-1,m.x,m.y+m.width*(1+n++*1.24f)));
                            out.showText(line);out.endText();
                        }
                    }else{
                        float z=Math.min(3f,1800/Math.max(m.w,m.h));
                        Bitmap im=Bitmap.createBitmap(Math.max(1,(int)Math.ceil((m.w+2)*z)),Math.max(1,(int)Math.ceil((m.h+3)*z)),Bitmap.Config.ARGB_8888);
                        Canvas c=new Canvas(im);c.scale(z,z);c.translate(-m.x,-m.y);m.paint(c,new Paint());
                        out.drawImage(LosslessFactory.createFromImage(doc,im),m.x,m.y+im.getHeight()/z,im.getWidth()/z,-im.getHeight()/z);im.recycle();
                    }
                }else{
                    out.setStrokingColor(r,g,b);out.setLineJoinStyle(1);out.setLineCapStyle(1);out.setLineWidth(m.width);
                    if(m.type==HILITE){
                        PDExtendedGraphicsState alpha=new PDExtendedGraphicsState();
                        alpha.setStrokingAlphaConstant(.39f);alpha.setBlendMode(BlendMode.MULTIPLY);out.setGraphicsStateParameters(alpha);
                    }
                    if(m.type==BOX)out.addRect(m.x,m.y,m.w,m.h);
                    else{
                        out.moveTo(m.x+m.xy[0],m.y+m.xy[1]);
                        for(int i=2;i<m.xy.length;i+=2)out.lineTo(m.x+m.xy[i],m.y+m.xy[i+1]);
                    }
                    out.stroke();
                }
            }finally{out.restoreGraphicsState();}
        }
    }
    static PDResources privateResources(PDResources resources){
        if(resources==null)return new PDResources();
        COSDictionary clone=new COSDictionary(resources.getCOSObject());
        for(COSName key:new COSName[]{COSName.FONT,COSName.XOBJECT,COSName.EXT_G_STATE,COSName.COLORSPACE,COSName.PATTERN,COSName.SHADING,COSName.PROPERTIES}){
            COSBase value=clone.getDictionaryObject(key);
            if(value instanceof COSDictionary)clone.setItem(key,new COSDictionary((COSDictionary)value));
        }
        return new PDResources(clone);
    }
    static boolean intact(List<Leaf> pages){
        if(pages.isEmpty())return false;
        Source src=pages.get(0).source;
        if(src==null||pages.size()!=src.count)return false;
        int n=0;for(Leaf p:pages)if(p.source!=src||p.number!=n++)return false;return true;
    }
    File export(List<Leaf> pages)throws IOException{
        if(locked)throw new IOException("This document is open for reading only.");
        if(pages.isEmpty())throw new IOException("Select at least one page.");
        if(PdfTools.hasRedaction(pages)||PdfTools.hasRedaction(state.pages))return PdfTools.flatten(this,pages);
        boolean whole=intact(pages);
        File file=File.createTempFile("output-",".pdf",dir);
        Map<Source,PDDocument> loaded=new HashMap<>();
        try(PDDocument dest=whole?load(pages.get(0).source.file,""):new PDDocument(MemoryUsageSetting.setupMixed(16*1024*1024).setTempDir(dir))){
            Pen pen=new Pen(dest);int index=0,serial=0;
            Review.Imported imports=whole?null:new Review.Imported(dest,pages);
            for(Leaf p:pages){
                if(Thread.currentThread().isInterrupted())throw new InterruptedIOException();
                PDPage page;
                if(whole){page=dest.getPage(index);}
                else if(p.source==null){page=new PDPage(new PDRectangle(p.width,p.height));dest.addPage(page);}
                else{
                    PDDocument input=loaded.get(p.source);
                    if(input==null){input=load(p.source.file,"");loaded.put(p.source,input);}
                    PDPage src=input.getPage(p.number);
                    page=dest.importPage(src);page.setResources(privateResources(src.getResources()));
                    imports.prepare(input,src,page,p);
                }
                if(!p.revisions.isEmpty()||Review.hasNotes(p))Review.write(page,p);
                if(!p.marks.isEmpty()||p.scan!=null){
                    if(whole)page.setResources(privateResources(page.getResources()));
                    try(PDPageContentStream stream=new PDPageContentStream(dest,page,PDPageContentStream.AppendMode.APPEND,true,true)){
                        if(p.scan!=null)p.scan.write(pen,page,stream);
                        for(Mark a:p.marks)if(a.type!=FIELD&&a.type!=CHECK&&a.type!=NOTE)pen.mark(stream,page,a);
                    }
                    for(Mark a:p.marks)if(a.type==FIELD||a.type==CHECK)PdfTools.addWidget(dest,page,a,++serial);
                }
                if(p.turn!=0)page.setRotation((page.getRotation()+90*p.turn)%360);
                index++;
            }
            if(imports!=null)imports.resolve();
            dest.save(file);
        }finally{for(PDDocument d:loaded.values())d.close();}
        // Only expose the verified temporary export to the selected destination.
        try(PDDocument check=load(file,"")){
            if(check.getNumberOfPages()!=pages.size())throw new IOException("Could not verify the saved pages.");
        }
        return file;
    }
    String text(Leaf p)throws IOException{
        if(p.redacted())throw new IOException("Text is disabled on pages with pending redactions.");
        StringBuilder b=new StringBuilder();
        if(p.source!=null&&!locked){
            try(PDDocument input=load(p.source.file,"")){
                if(!input.getCurrentAccessPermission().canExtractContent())throw new IOException("Text extraction is restricted.");
                PDFTextStripper strip=new PDFTextStripper();strip.setStartPage(p.number+1);strip.setEndPage(p.number+1);
                strip.setSortByPosition(true);b.append(strip.getText(input));
            }
        }
        if(p.scan!=null)b.append('\n').append(p.scan.text);
        for(Mark m:p.marks)if(m.type==TEXT||m.type==FIELD)b.append('\n').append(m.text);
        return b.toString().trim();
    }
    int find(List<Leaf> pages,int start,String query,java.util.concurrent.atomic.AtomicBoolean cancel)throws IOException{
        String term=query.toLowerCase(Locale.ROOT);int count=pages.size();
        Source current=null;PDDocument input=null;
        try{
            for(int i=0;i<count&&!cancel.get();i++){
                int at=(start+i)%count;Leaf page=pages.get(at);
                if(page.redacted())continue;
                if(page.scan!=null&&page.scan.text.toLowerCase(Locale.ROOT).contains(term))return at;
                for(Mark a:page.marks)if((a.type==TEXT||a.type==FIELD)&&a.text.toLowerCase(Locale.ROOT).contains(term))return at;
                if(page.source==null)continue;
                if(current!=page.source){
                    if(input!=null)input.close();current=page.source;input=load(current.file,"");
                }
                if(!input.getCurrentAccessPermission().canExtractContent())continue;
                PDFTextStripper strip=new PDFTextStripper();strip.setStartPage(page.number+1);strip.setEndPage(page.number+1);
                if(strip.getText(input).toLowerCase(Locale.ROOT).contains(term))return at;
            }return -1;
        }finally{if(input!=null)input.close();}
    }
    @Override public void close(){for(Source s:sources)s.close();sources.clear();removeTree(dir);}
    static void removeTree(File f){
        File[] children=f.listFiles();if(children!=null)for(File child:children)removeTree(child);f.delete();
    }
}
