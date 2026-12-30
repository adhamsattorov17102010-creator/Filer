// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;
import android.content.*;
import android.graphics.*;
import android.view.*;
import android.app.*;
import android.widget.EditText;
import android.os.*;
import android.net.Uri;
import com.tom_roush.pdfbox.android.PDFBoxResourceLoader;
import com.tom_roush.pdfbox.pdmodel.*;
import com.tom_roush.pdfbox.pdmodel.interactive.annotation.*;
import com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.outline.*;
import com.tom_roush.pdfbox.pdmodel.common.PDRectangle;
import org.junit.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.*;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.shadows.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import static org.junit.Assert.*;
import static dev.filer.reader.Book.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=35, qualifiers="w390dp-h830dp-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class Check {
  Context ctx;
  @Before public void setup(){ctx=RuntimeEnvironment.getApplication();PDFBoxResourceLoader.init(ctx);}
  static void snap(MainActivity a,String name,int w,int h)throws Exception{
    a.root.measure(View.MeasureSpec.makeMeasureSpec(w,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(h,View.MeasureSpec.EXACTLY));
    a.root.layout(0,0,w,h);
    Bitmap b=Bitmap.createBitmap(w,h,Bitmap.Config.ARGB_8888);a.root.draw(new Canvas(b));
    try(FileOutputStream out=new FileOutputStream(name+".png")){assertTrue(b.compress(Bitmap.CompressFormat.PNG,100,out));}
    b.recycle();
  }
  static void settle(MainActivity a)throws Exception{
    for(int i=0;i<6;i++){
      Shadows.shadowOf(Looper.getMainLooper()).idle();
      a.worker.submit(()->{}).get(40,java.util.concurrent.TimeUnit.SECONDS);
      Shadows.shadowOf(Looper.getMainLooper()).idle();
    }
  }
  @Test public void screenFlow()throws Exception{
    try(ActivityController<MainActivity> handler=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=handler.get();
      snap(a,"home",390,830);a.sample();settle(a);
      assertNotNull(a.book);assertEquals(2,a.book.state.pages.size());
      snap(a,"start",390,830);settle(a);snap(a,"read",390,830);
      assertNotNull(a.paper.base);
      a.select(PEN);snap(a,"ink",390,830);
      Paper v=a.paper;
      for(int i=0;i<=4;i++)v.onTouchEvent(MotionEvent.obtain(1,1+i*12,i==0?MotionEvent.ACTION_DOWN:i==4?MotionEvent.ACTION_UP:MotionEvent.ACTION_MOVE,50+i*35,300+i*5,0));
      assertEquals(1,a.book.state.page().marks.size());assertTrue(a.book.dirty());
      a.select(HAND);a.step(1);settle(a);assertEquals(1,a.book.state.index);
      a.grid();snap(a,"start-grid",390,830);settle(a);snap(a,"grid",390,830);
      a.reader();a.theme();settle(a);snap(a,"dark",360,740);
      a.closeBook();assertNotNull(ShadowAlertDialog.getLatestAlertDialog());ShadowAlertDialog.getLatestAlertDialog().dismiss();
      a.book.undo();assertFalse(a.book.dirty());a.closeBook();assertNull(a.book);
      settle(a);snap(a,"darkhome",360,740);
    }
  }
  @Test public void pageRanges(){
    assertArrayEquals(new int[]{0,1,2,4,7,8},Book.range("1-3, 5,8-9",10));
    assertArrayEquals(new int[]{2,0,1},Book.range("3,1-3",3));
    for(String s:new String[]{"","0","1,,2","5-2","4-99","1,","cat","-","1 1","1-1 0"}) assertThrows(IllegalArgumentException.class,()->Book.range(s,11));
  }
  @Test public void history()throws Exception{
    try(Book b=new Book(ctx,"A.pdf")){
      Leaf p=blank();b.start(Arrays.asList(p,blank()),false);b.turn(0);b.add(Arrays.asList(p.copy()),1);
      b.relocate(0,2);assertEquals(1,b.state.pages.get(2).turn);b.delete(1);assertEquals(2,b.state.pages.size());
      b.undo();b.undo();b.undo();b.undo();assertFalse(b.dirty());b.redo();assertTrue(b.dirty());
      assertEquals(1,b.state.page().turn);b.delete(0);assertThrows(IllegalArgumentException.class,()->b.delete(0));
    }
  }
  @Test public void roundTrip()throws Exception{
    try(Book b=new Book(ctx,"sample.pdf")){
      Leaf p=blank();p.marks.add(MainActivity.sampleLine("Hello Filer",60,65,24,Color.BLACK));Leaf q=blank();
      q.marks.add(MainActivity.sampleLine("Page two",60,65,24,Color.BLACK));
      File original=b.export(Arrays.asList(p,q));byte[] before=java.nio.file.Files.readAllBytes(original.toPath());
      List<Leaf> in=b.readFile(original,null,"");b.start(in,false);
      assertTrue(b.text(in.get(0)).contains("Hello Filer"));
      assertEquals(1,b.find(in,0,"two",new AtomicBoolean()));
      assertEquals(-1,b.find(in,0,"Absent",new AtomicBoolean()));
      assertEquals(-1,b.find(in,0,"Filer",new AtomicBoolean(true)));
      Mark mark=new Mark(HILITE,Color.YELLOW,13);mark.xy=new float[]{61,78,156,78};b.changedPage().marks.add(mark);
      Mark sign=new Mark(INK,Color.BLUE,2);sign.xy=new float[]{51,132,72,140,83,103,93,133,106,143};b.changedPage().marks.add(sign);
      Mark image=new Mark(PHOTO,0,1);image.image=Bitmap.createBitmap(40,20,Bitmap.Config.ARGB_8888);image.image.eraseColor(Color.RED);
      image.x=200;image.y=230;image.w=100;image.h=50;b.changedPage().marks.add(image);
      Mark box=new Mark(BOX,Color.GREEN,3);box.x=30;box.y=36;box.w=330;box.h=120;b.changedPage().marks.add(box);
      File edited=b.export(b.state.pages);List<Leaf> again=b.readFile(edited,null,"");
      assertTrue(b.text(again.get(0)).contains("Hello Filer"));
      Bitmap bitmap=Book.render(again.get(0),842,600000,true);
      assertTrue(Color.red(bitmap.getPixel(245,251))>200);assertTrue(Color.green(bitmap.getPixel(245,251))<50);bitmap.recycle();
      b.turn(0);b.add(Collections.singletonList(b.state.page().copy()),1);b.relocate(2,0);
      File merged=b.export(b.state.pages);List<Leaf> last=b.readFile(merged,null,"");
      assertEquals(3,last.size());assertEquals(842,last.get(1).width,.05);assertTrue(b.text(last.get(0)).contains("two"));
      assertTrue(b.text(last.get(2)).contains("Hello"));
      assertArrayEquals(before,java.nio.file.Files.readAllBytes(original.toPath()));
      assertFalse(b.dirty()&&b.saved==b.state);
      try(FileOutputStream out=new FileOutputStream("roundtrip.pdf")){try(InputStream stream=new FileInputStream(merged)){Book.copy(stream,out,Long.MAX_VALUE);}}
    }
  }
  @Test public void rotateAndCrop()throws Exception{
    try(Book b=new Book(ctx,"Cropped.pdf")){
      File f=new File(b.dir,"source.pdf");
      try(PDDocument document=new PDDocument()){
        for(int i=0;i<4;i++){
          PDPage page=new PDPage(new PDRectangle(560,790));page.setCropBox(new PDRectangle(40,30,460,650));page.setRotation(90*i);document.addPage(page);
        }
        document.save(f);
      }
      List<Leaf> list=b.readFile(f,null,"");
      for(Leaf leaf:list){
        Mark a=new Mark(PEN,Color.BLUE,8);a.xy=new float[]{20,20,90,20};leaf.marks.add(a);
        leaf.marks.add(MainActivity.sampleLine("Test",30,40,20,Color.BLACK));
      }
      File out=b.export(list);
      try(InputStream in=new FileInputStream(out);OutputStream to=new FileOutputStream("cropped.pdf")){Book.copy(in,to,Long.MAX_VALUE);}
      for(Leaf p:b.readFile(out,null,"")){
        Bitmap img=Book.render(p,650,800000,true);assertTrue(Color.red(img.getPixel(40,20))<70);img.recycle();
      }
    }
  }
  @Test public void differentInputsAndPhotos()throws Exception{
    try(Book b=new Book(ctx,"Combined.pdf")){
      Uri photo=Uri.parse("content://example.test/myphoto");
      ByteArrayOutputStream bytes=new ByteArrayOutputStream();
      Bitmap source=Bitmap.createBitmap(120,240,Bitmap.Config.ARGB_8888);
      source.eraseColor(Color.GREEN);
      Paint red=new Paint();red.setColor(Color.RED);
      new Canvas(source).drawRect(0,0,120,120,red);
      assertTrue(source.compress(Bitmap.CompressFormat.PNG,100,bytes));
      Shadows.shadowOf(ctx.getContentResolver()).registerInputStreamSupplier(photo,()->new ByteArrayInputStream(bytes.toByteArray()));
      List<Leaf> sheets=b.photoPages(Arrays.asList(photo,photo));
      assertEquals(2,sheets.size());assertEquals(421,sheets.get(0).width,.2);
      Leaf one=blank(),two=blank();
      one.marks.add(MainActivity.sampleLine("Apple",30,60,24,Color.BLACK));
      two.marks.add(MainActivity.sampleLine("Pear",30,60,24,Color.BLACK));
      Leaf apple=b.readFile(b.export(Arrays.asList(one)),null,"").get(0);
      Leaf pear=b.readFile(b.export(Arrays.asList(two)),null,"").get(0);
      File mixed=b.export(Arrays.asList(pear,sheets.get(1),apple));
      List<Leaf> dest=b.readFile(mixed,null,"");
      assertEquals(3,dest.size());assertEquals("Pear",b.text(dest.get(0)));assertEquals("Apple",b.text(dest.get(2)));
      Bitmap frame=Book.render(dest.get(1),842,400000,true);
      assertTrue(Color.red(frame.getPixel(100,80))>200 && Color.green(frame.getPixel(100,80))<45);
      assertTrue(Color.green(frame.getPixel(100,700))>200 && Color.red(frame.getPixel(100,700))<45);
      try(InputStream in=new FileInputStream(mixed);OutputStream out=new FileOutputStream("mixed.pdf")){Book.copy(in,out,Long.MAX_VALUE);}
    }
  }
  @Test public void cancelAndSaveCopy()throws Exception{
    try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=controller.get();
      a.sample();settle(a);a.step(1);
      a.mark(MainActivity.sampleLine("Test copy",75,52,14,Color.BLUE),-1);
      Uri original=Uri.parse("content://example.test/original");
      Uri dest=Uri.parse("content://example.test/new");
      a.book.original=original;
      a.save(null,false);settle(a);assertNotNull(a.pending);
      a.onActivityResult(MainActivity.WRITE,Activity.RESULT_CANCELED,null);
      assertTrue(a.book.dirty());assertNull(a.pending);
      a.save(null,false);settle(a);a.writeTo(original);assertTrue(a.book.dirty());assertNull(a.pending);
      a.save(null,false);settle(a);assertNotNull(a.pending);
      ByteArrayOutputStream buffer=new ByteArrayOutputStream();
      Shadows.shadowOf(a.getContentResolver()).registerOutputStream(dest,buffer);
      a.onActivityResult(MainActivity.WRITE,Activity.RESULT_OK,new Intent().setData(dest));settle(a);
      assertFalse(a.book.dirty());assertNull(a.pending);assertEquals(dest,a.book.original);
      assertEquals(1,a.previousPage(dest));
      try(PDDocument saved=PDDocument.load(buffer.toByteArray())){assertEquals(2,saved.getNumberOfPages());}
      a.book.undo();assertTrue(a.book.dirty());a.book.redo();assertFalse(a.book.dirty());
    }
  }
  static EditText input(View v){
    if(v instanceof EditText)return (EditText)v;
    if(v instanceof ViewGroup){
      ViewGroup group=(ViewGroup)v;
      for(int i=0;i<group.getChildCount();i++){EditText e=input(group.getChildAt(i));if(e!=null)return e;}
    }
    return null;
  }
  @Test public void liveTextAndSwitch()throws Exception{
    try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=controller.get();a.sample();settle(a);
      a.select(TEXT);snap(a,"compact",320,640);settle(a);
      Paper paper=a.paper;
      paper.onTouchEvent(MotionEvent.obtain(1,1,MotionEvent.ACTION_DOWN,105,288,0));
      paper.onTouchEvent(MotionEvent.obtain(1,2,MotionEvent.ACTION_UP,105,288,0));
      AlertDialog dlg=ShadowAlertDialog.getLatestAlertDialog();assertNotNull(dlg);
      View decor=dlg.getWindow().getDecorView();
      EditText entry=input(decor);entry.setText("My study notes");
      assertEquals("My study notes",a.paper.preview.text);assertFalse(a.book.dirty());
      decor.measure(View.MeasureSpec.makeMeasureSpec(310,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(450,View.MeasureSpec.AT_MOST));
      decor.layout(0,0,310,decor.getMeasuredHeight());
      Bitmap screen=Bitmap.createBitmap(310,decor.getMeasuredHeight(),Bitmap.Config.ARGB_8888);
      decor.draw(new Canvas(screen));
      try(OutputStream out=new FileOutputStream("editor.png")){screen.compress(Bitmap.CompressFormat.PNG,100,out);}
      dlg.getButton(DialogInterface.BUTTON_POSITIVE).performClick();settle(a);
      assertTrue(a.book.dirty());assertEquals(1,a.book.state.page().marks.size());
      Book first=a.book;
      a.editText(first.state.page().marks.get(0),0);
      dlg=ShadowAlertDialog.getLatestAlertDialog();input(dlg.getWindow().getDecorView()).setText("Do not keep");
      dlg.getButton(DialogInterface.BUTTON_NEGATIVE).performClick();settle(a);
      assertNull(a.paper.preview);assertEquals("My study notes",first.state.page().marks.get(0).text);
      a.home();a.sample();settle(a);assertEquals(2,a.tabs.size());a.activate(first);settle(a);
      assertEquals("My study notes",a.book.state.page().marks.get(0).text);
      a.paper.setZoom(32,100,200);assertEquals(6,a.paper.zoom,.01);
      a.paper.setZoom(.4f,100,200);assertEquals(1,a.paper.zoom,.01);
      a.book.undo();assertFalse(a.book.dirty());
    }
  }
  @Test public void uriScope()throws Exception{
    ShareProvider provider=new ShareProvider();provider.attachInfo(ctx,new android.content.pm.ProviderInfo());
    assertThrows(FileNotFoundException.class,()->provider.openFile(Uri.parse("content://dev.filer.reader.files/../other.pdf"),"r"));
    assertThrows(FileNotFoundException.class,()->provider.openFile(Uri.parse("content://dev.filer.reader.files/anything"),"w"));
  }
  static void saveFixture(File f,String name)throws Exception{
    java.nio.file.Files.copy(f.toPath(),new File(name).toPath(),java.nio.file.StandardCopyOption.REPLACE_EXISTING);
  }
  @Test public void paragraphEdit()throws Exception{
    try(Book b=new Book(ctx,"simple.pdf")){
      Leaf p=blank();p.marks.add(MainActivity.sampleLine("First line here\nNext line here",31,70,18,Color.BLACK));
      p.marks.add(MainActivity.sampleLine("Keep me",50,200,18,Color.BLACK));
      File f=b.export(Arrays.asList(p));b.start(b.readFile(f,null,""),false);
      List<Paragraphs.Block> parts=Paragraphs.get(b,b.state.page(),true);
      assertEquals(2,parts.size());assertEquals("First line here\nNext line here",parts.get(0).value);
      b.commit(Paragraphs.replace(b,parts.get(0),"Edited paragraph"));
      assertFalse(b.text(b.state.page()).contains("First"));assertTrue(b.text(b.state.page()).contains("Keep me"));
      File newFile=b.export(b.state.pages);saveFixture(newFile,"paragraph.pdf");
      String after=b.text(b.readFile(newFile,null,"").get(0));
      assertTrue(after.contains("Edited"));assertTrue(after.contains("Keep me"));assertFalse(after.contains("Next line"));
      b.undo();assertTrue(b.text(b.state.page()).contains("First"));assertFalse(b.dirty());
      b.redo();assertTrue(b.text(b.state.page()).contains("Edited"));
    }
  }
  @Test public void redactedExport()throws Exception{
    try(Book b=new Book(ctx,"secret.pdf")){
      Leaf p=blank();p.marks.add(MainActivity.sampleLine("Secret559",50,40,28,Color.BLACK));
      File orig=b.export(Arrays.asList(p,blank()));
      b.start(b.readFile(orig,null,""),false);
      Mark red=new Mark(REDACT,0,2);red.x=45;red.y=25;red.w=230;red.h=75;
      b.changedPage().marks.add(red);b.turn(0);assertThrows(IOException.class,()->b.text(b.state.page()));
      assertEquals(-1,b.find(b.state.pages,0,"Secret559",new AtomicBoolean()));
      File safe=b.export(b.state.pages);saveFixture(safe,"redacted.pdf");
      try(PDDocument checked=b.load(safe,"")){
        assertTrue(new com.tom_roush.pdfbox.text.PDFTextStripper().getText(checked).trim().isEmpty());
        assertEquals(2,checked.getNumberOfPages());
        assertNull(checked.getDocumentCatalog().getNames());
        assertEquals(0,checked.getPage(0).getAnnotations().size());
      }
      Leaf page=b.readFile(safe,null,"").get(0);Bitmap rendered=Book.render(page,842,600000,true);
      assertTrue(Color.red(rendered.getPixel(790,90))<18);assertTrue(Color.red(rendered.getPixel(300,220))>230);
      b.undo();b.undo();assertTrue(b.text(b.state.page()).contains("Secret559"));
    }
  }
  @Test public void formLifecycle()throws Exception{
    try(Book b=new Book(ctx,"form.pdf")){
      Leaf p=blank();Mark text=new Mark(FIELD,0,1);text.x=80;text.y=94;text.w=220;text.h=36;text.text="Test";
      Mark tick=new Mark(CHECK,0,1);tick.x=80;tick.y=150;tick.w=28;tick.h=28;tick.text="Off";
      p.marks.add(text);p.marks.add(tick);
      b.start(b.readFile(b.export(Arrays.asList(p)),null,""),false);
      List<PdfTools.Field> fields=PdfTools.fields(b);assertEquals(2,fields.size());assertEquals("Test",fields.get(0).value);
      b.commit(PdfTools.fill(b,fields.get(0).name,"Study notes"));b.commit(PdfTools.fill(b,fields.get(1).name,"Yes"));
      File saved=b.export(b.state.pages);saveFixture(saved,"checked.pdf");
      b.start(b.readFile(saved,null,""),false);fields=PdfTools.fields(b);
      assertEquals("Study notes",fields.get(0).value);assertEquals("Yes",fields.get(1).value);
      b.commit(PdfTools.fill(b,fields.get(1).name,"Off"));
      assertEquals("Off",PdfTools.fields(b).get(1).value);b.undo();assertEquals("Yes",PdfTools.fields(b).get(1).value);
    }
  }
  @Test public void ocrLayer()throws Exception{
    try(Book b=new Book(ctx,"scanned.pdf")){
      b.start(Arrays.asList(blank(),blank()),false);ArrayList<Scan.Word> words=new ArrayList<>();
      words.add(new Scan.Word("Filer",70,54,55,15,0));words.add(new Scan.Word("notes",142,54,55,15,0));
      Scan.apply(b,Collections.singletonMap(1,new Scan.Layer("Filer notes",words,94)));
      assertEquals(1,b.find(b.state.pages,0,"notes",new AtomicBoolean()));assertEquals("Filer notes",b.text(b.state.pages.get(1)));
      b.turn(1);File out=b.export(b.state.pages);saveFixture(out,"searchable.pdf");
      List<Leaf> again=b.readFile(out,null,"");assertTrue(b.text(again.get(1)).replaceAll("\\s+","").contains("Filer"));
      Bitmap rendered=Book.render(again.get(1),842,600000,true);
      for(int i=67;i<200;i++)for(int j=50;j<80;j++)assertEquals(Color.WHITE,rendered.getPixel(842-j,i));
      b.undo();b.undo();assertFalse(b.dirty());assertTrue(b.text(b.state.pages.get(1)).isEmpty());
    }
  }
  @Test public void detachedSignature()throws Exception{
    try(Book b=new Book(ctx,"test.pdf")){
      Leaf leaf=blank();leaf.marks.add(MainActivity.sampleLine("Test signed copy",70,80,19,Color.BLACK));b.start(Arrays.asList(leaf),false);
      java.security.KeyPairGenerator gen=java.security.KeyPairGenerator.getInstance("RSA");gen.initialize(2048);
      java.security.KeyPair pair=gen.generateKeyPair();
      javax.security.auth.x500.X500Principal name=new javax.security.auth.x500.X500Principal("CN=Filer QA temporary certificate");
      long now=System.currentTimeMillis();
      org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder builder=new org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder(
        name,java.math.BigInteger.ONE,new Date(now-3600000L),new Date(now+86400000L),name,pair.getPublic());
      java.security.cert.X509Certificate cert=new org.bouncycastle.cert.jcajce.JcaX509CertificateConverter().getCertificate(
        builder.build(new org.bouncycastle.operator.jcajce.JcaContentSignerBuilder("SHA256withRSA").build(pair.getPrivate())));
      File file=CertificatePdf.sign(b,pair.getPrivate(),new java.security.cert.X509Certificate[]{cert});
      CertificatePdf.verify(b,file,cert);saveFixture(file,"signed.pdf");assertFalse(b.dirty());
    }
  }
  static org.json.JSONObject release(String name)throws Exception{
    String tag="android-v"+name;
    org.json.JSONObject asset=new org.json.JSONObject().put("name","Filer.apk").put("size",3120)
        .put("browser_download_url",Updates.WEB+"/download/"+tag+"/Filer.apk")
        .put("digest","sha256:"+String.join("",Collections.nCopies(64,"b")));
    return new org.json.JSONObject().put("tag_name",tag).put("assets",new org.json.JSONArray().put(asset));
  }
  @Test public void androidReleases()throws Exception{
    assertNull(Updates.latest(new org.json.JSONArray().put(release("1.0.0")).put(release("1.1.0")).put(release("1.2.0")).put(release("1.3.0")).toString()));
    org.json.JSONArray list=new org.json.JSONArray().put(release("1.8.0")).put(release("1.12.1")).put(release("1.2.0"))
       .put(release("1.14.0").put("draft",true)).put(release("6.2.0").put("tag_name","v6.2.0"));
    org.json.JSONObject external=release("9.0.0");external.getJSONArray("assets").getJSONObject(0).put("browser_download_url","https://example.invalid/Filer.apk");
    list.put(external);Updates.Release r=Updates.latest(list.toString());assertEquals("1.12.1",r.name);
    File file=File.createTempFile("fixture",".apk",ctx.getCacheDir());
    try(FileOutputStream out=new FileOutputStream(file)){out.write("abc".getBytes("UTF-8"));}
    assertThrows(IOException.class,()->Updates.verifyBytes(file,r));r.size=3;
    assertThrows(IOException.class,()->Updates.verifyBytes(file,r));r.digest="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
    Updates.verifyBytes(file,r);
  }
  @Test public void cameraScopeAndHandoff()throws Exception{
    ShareProvider provider=new ShareProvider();provider.attachInfo(ctx,new android.content.pm.ProviderInfo());
    Uri uri=ShareProvider.createPhoto(ctx);
    File capture=ShareProvider.photo(ctx,uri);assertNotNull(capture);
    assertEquals("image/jpeg",provider.getType(uri));assertNull(ShareProvider.photo(ctx,ShareProvider.UPDATE));
    try(ParcelFileDescriptor fd=provider.openFile(uri,"wt");OutputStream stream=new ParcelFileDescriptor.AutoCloseOutputStream(fd)){
      stream.write(new byte[]{1,2,3});
    }
    assertEquals(3,capture.length());assertTrue(capture.delete());
    assertThrows(FileNotFoundException.class,()->provider.openFile(uri,"w"));
    assertThrows(FileNotFoundException.class,()->provider.openFile(ShareProvider.UPDATE,"w"));
    File file=File.createTempFile("sample-",".pdf",ctx.getCacheDir());
    Uri share=ShareProvider.prepare(ctx,file,"Shared.pdf");
    assertThrows(FileNotFoundException.class,()->provider.openFile(share,"w"));
    assertNull(ShareProvider.photo(ctx,Uri.parse("content://dev.filer.reader.files/camera/../Filer-update.apk")));
  }
  @Test public void preventDuplicateSearchLayer()throws Exception{
    try(Book b=new Book(ctx,"test.pdf")){
      Leaf p=blank();p.marks.add(MainActivity.sampleLine("Already",50,60,24,Color.BLACK));
      b.start(b.readFile(b.export(Arrays.asList(p)),null,""),false);Leaf first=b.state.page();
      ArrayList<Scan.Word> items=new ArrayList<>();items.add(new Scan.Word("AIready",50,65,78,22,0));
      new Scan.Existing(b,first).filter(items);assertTrue(items.isEmpty());
      Scan.apply(b,Collections.singletonMap(0,new Scan.Layer("Already",items,90)));assertFalse(b.dirty());
      items.add(new Scan.Word("Already",50,65,78,22,0));items.add(new Scan.Word("Image",50,205,74,24,0));
      new Scan.Existing(b,first).filter(items);assertEquals(1,items.size());
      Scan.apply(b,Collections.singletonMap(0,new Scan.Layer("Already Image",items,90)));assertTrue(b.dirty());
      File pdf=b.export(b.state.pages);String text=b.text(b.readFile(pdf,null,"").get(0));
      assertTrue(text.contains("Image"));assertTrue(text.contains("Already"));assertEquals(text.indexOf("Already"),text.lastIndexOf("Already"));
      b.undo();b.turn(0);Scan.Existing rotated=new Scan.Existing(b,b.state.page());
      assertTrue(rotated.contains(new Scan.Word("Already",842-87,50,22,78,1)));
    }
  }
  @Test public void rescanSameTabAndReopen()throws Exception{
    try(Book b=new Book(ctx,"again.pdf")){
      b.start(Arrays.asList(blank()),false);
      Scan.Word first=new Scan.Word("Chapter",70,90,85,23,0);
      Scan.apply(b,Collections.singletonMap(0,new Scan.Layer("Chapter",new ArrayList<>(Arrays.asList(first)),95)));
      b.saved=b.state;
      ArrayList<Scan.Word> repeat=new ArrayList<>(Arrays.asList(new Scan.Word("Chapter",71,89,84,24,0)));
      new Scan.Existing(b,b.state.page()).filter(repeat);assertTrue(repeat.isEmpty());
      Scan.apply(b,Collections.singletonMap(0,new Scan.Layer("Chapter",repeat,96)));assertFalse(b.dirty());
      b.turn(0);
      Scan.Word turned=new Scan.Word("Chapter",842-113,70,23,85,1);
      Scan.Word second=new Scan.Word("Water",50,50,53,17,1);
      repeat.add(turned);repeat.add(second);new Scan.Existing(b,b.state.page()).filter(repeat);
      assertEquals(Collections.singletonList(second),repeat);
      Scan.apply(b,Collections.singletonMap(0,new Scan.Layer("Water",repeat,93)));
      assertEquals("Chapter Water",b.text(b.state.page()));
      File pdf=b.export(b.state.pages);Leaf opened=b.readFile(pdf,null,"").get(0);
      Scan.Existing exported=new Scan.Existing(b,opened);
      assertTrue("original layer",exported.contains(turned));assertTrue("new layer",exported.contains(second));
      b.undo();assertEquals("Chapter",b.text(b.state.page()));b.undo();assertFalse(b.dirty());
    }
  }
  @Test public void scanInputAndCancel()throws Exception{
    try(Book b=new Book(ctx,"Image scan.pdf")){
      Leaf p=blank();p.marks.add(MainActivity.sampleLine("Filer study notes",44,80,33,Color.BLACK));
      p.marks.add(MainActivity.sampleLine("Chapter seven",44,170,24,Color.BLACK));
      p.marks.add(MainActivity.sampleLine("Water boils at 100 degrees.",44,230,20,Color.BLACK));
      p.marks.add(MainActivity.sampleLine("Bugun havo juda yaxshi.",44,290,20,Color.BLACK));
      File f=PdfTools.flatten(b,Arrays.asList(p));saveFixture(f,"ImageScan.pdf");
      b.start(b.readFile(f,null,""),false);assertTrue(b.text(b.state.page()).isEmpty());
      Scan.Job j=new Scan.Job(b,new int[]{0},"eng",s->{});j.stop();assertTrue(j.cancelled.get());assertFalse(b.dirty());
      assertEquals(0,j.run().size());
    }
  }
  @Test public void expandedPageRanges(){
    assertArrayEquals(new int[]{0,2,4},range("odd",5));
    assertArrayEquals(new int[]{1,3,0,2},range("EVEN,1-3",5));
    assertArrayEquals(new int[]{0,1,2},range("all",3));
    assertThrows(IllegalArgumentException.class,()->range("even",1));
    assertThrows(IllegalArgumentException.class,()->range("even,,3",4));
  }
  @Test public void twoViews()throws Exception{
    try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=controller.get();a.sample();settle(a);Book b=a.book;
      a.workspace.split(b);snap(a,"pair-start",360,700);settle(a);
      Workspace.Split pair=a.workspace.pair;assertNotNull(pair);
      assertSame(pair.left.b,pair.right.b);assertEquals(1,pair.right.index);
      assertEquals(0,pair.left.index);assertNotNull("First pane",pair.left.paper.base);assertNotNull("Second pane",pair.right.paper.base);
      snap(a,"pair",360,700);pair.left.paper.setZoom(2,50,70);assertEquals(1,pair.right.paper.zoom,0.01);
      pair.right.move(0);assertEquals(0,pair.left.index);pair.link.performClick();pair.left.move(1);assertEquals(1,pair.right.index);
      pair.mode=1;pair.ratio=.4f;pair.swapped=true;pair.layout();snap(a,"pair-wide",830,390);settle(a);
      assertSame(pair.right.group,pair.canvas.getChildAt(0));assertTrue(pair.left.paper.getWidth()>pair.right.paper.getWidth());
      pair.open(pair.left);settle(a);assertSame(b,a.book);assertEquals(1,b.state.index);assertNull(a.workspace.pair);
      assertFalse(b.dirty());assertEquals(2,a.paper.zoom,.01);
      a.sample();settle(a);Book other=a.book;other.title="Exam.pdf";a.workspace.split(b);snap(a,"pair-other",360,720);settle(a);
      assertNotSame(a.workspace.pair.left.b,a.workspace.pair.right.b);a.workspace.pair.right.move(0);
      assertEquals(0,other.state.index);a.workspace.pair.right.full();assertEquals(b,a.book);
      assertNotNull(a.paper);assertEquals(2,a.tabs.size());a.go(1);a.onBackPressed();assertNull(a.book);assertEquals(2,a.tabs.size());
    }
  }
  @Test public void restoreViewAndPins()throws Exception{
    Uri saved=Uri.parse("content://local/test-notes.pdf");
    try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=controller.get();a.sample();settle(a);Book b=a.book;b.original=saved;
      byte[] bytes=java.nio.file.Files.readAllBytes(b.sources.get(0).file.toPath());
      Shadows.shadowOf(a.getContentResolver()).registerInputStreamSupplier(saved,()->new ByteArrayInputStream(bytes));
      a.go(1);a.paper.setZoom(2,35,23);
      a.workspace.toggle(a.recents().get(0));a.forget(saved);assertTrue(a.workspace.pinned(saved));
      a.workspace.place(b,1,"Exam");assertEquals("Exam",a.workspace.places(b).get(1));
      a.workspace.save();String state=a.prefs.getString("session2","");assertTrue(state.contains("test-notes"));
      b.locked=true;a.workspace.save();assertFalse(a.prefs.getString("session2","").contains("test-notes"));b.locked=false;
      a.workspace.save();a.tabs.clear();a.book=null;b.close();a.home();
      assertTrue(a.workspace.restore());settle(a);assertNotNull(a.book);assertEquals(1,a.book.state.index);
      assertEquals(2,a.paper.zoom,.01);assertEquals("Exam",a.workspace.places(a.book).get(1));
      a.workspace.split(a.book);a.workspace.pair.linked=true;a.workspace.save();
      String pair=a.prefs.getString("session2","");assertTrue(pair.contains("split"));
      a.workspace.close();a.workspace.place(a.book,1,null);assertTrue(a.workspace.places(a.book).isEmpty());
      a.closeBook();assertFalse(a.workspace.restore());
    }
  }
  @Test public void textMapSelection()throws Exception{
    try(Book b=new Book(ctx,"test.pdf")){
      Leaf p=blank();p.marks.add(MainActivity.sampleLine("Study notes",40,100,22,Color.BLACK));
      b.start(b.readFile(b.export(Collections.singletonList(p)),null,""),false);
      Reading.Words map=new Reading.Words(b,b.state.page());
      assertEquals("Study notes",Reading.plain(map.list));
      List<Reading.Word> selected=map.select(new RectF(54,115,54,115),10);
      assertEquals("Study",Reading.plain(selected));assertTrue(map.select(new RectF(510,112,546,130),5).isEmpty());
      Reading.annotate(b,map.list,1,Color.YELLOW,Color.BLACK);assertTrue(b.dirty());
      assertEquals(1,b.state.page().marks.size());assertEquals(HILITE,b.state.page().marks.get(0).type);
      Reading.annotate(b,selected,2,Color.YELLOW,Color.BLUE);Reading.annotate(b,selected,3,Color.YELLOW,Color.RED);
      saveFixture(b.export(b.state.pages),"markup12.pdf");b.undo();b.undo();b.undo();assertFalse(b.dirty());
      b.turn(0);map=new Reading.Words(b,b.state.page());assertEquals("Study",Reading.plain(map.select(new RectF(727,54,727,54),10)));
      Reading.annotate(b,map.list,2,Color.YELLOW,Color.BLUE);
      Mark under=b.state.page().marks.get(0);assertEquals(0,under.turn);assertEquals(under.xy[1],under.xy[3],.01f);
      assertTrue(under.xy[1]>120&&under.xy[1]<130);
      b.changedPage().marks.add(new Mark(REDACT,Color.BLACK,1));
      assertThrows(IOException.class,()->new Reading.Words(b,b.state.page()));
    }
  }
  @Test public void searchAndReading()throws Exception{
    try(Book b=new Book(ctx,"phrase.pdf")){
      Leaf first=blank(),second=blank(),third=blank();
      first.marks.add(MainActivity.sampleLine("Hello\nworld hello",25,50,16,Color.BLACK));
      second.marks.add(MainActivity.sampleLine("Hello",25,54,18,Color.BLACK));
      second.marks.add(new Mark(REDACT,Color.BLACK,2));
      b.start(Arrays.asList(first,second,third),false);
      Scan.apply(b,Collections.singletonMap(2,new Scan.Layer("HELLO",new ArrayList<>(Collections.singletonList(new Scan.Word("HELLO",50,35,80,20,0))),96)));
      List<Reading.Hit> result=Reading.results(b,"  HeLLo ",new AtomicBoolean(),s->{});
      assertEquals(2,result.size());assertEquals(2,result.get(0).count);assertEquals(2,result.get(1).page);
      assertEquals(1,Reading.results(b,"hello world",new AtomicBoolean(),s->{}).size());
      assertEquals("HELLO",Reading.plain(new Reading.Words(b,b.state.pages.get(2)).list));
      assertTrue(Reading.results(b,"hello",new AtomicBoolean(true),s->{}).isEmpty());
      String story="Read this 🎓 lesson in small pieces and keep each whole word.";
      List<String> chunks=Reading.pieces(story,11);assertEquals(story,String.join("",chunks));
      for(String s:chunks){assertTrue(s.length()<=11);assertFalse(Character.isHighSurrogate(s.charAt(s.length()-1)));}
    }
  }
  @Test public void splitAndExport()throws Exception{
    try(Book b=new Book(ctx,"pages.pdf")){
      Leaf p=blank(),q=blank();
      p.marks.add(MainActivity.sampleLine("First",30,80,24,Color.BLUE));q.marks.add(MainActivity.sampleLine("Second",30,80,24,Color.RED));
      b.start(Arrays.asList(p,q),false);b.turn(0);
      for(int k:new int[]{Output.SPLIT,Output.PNG,Output.JPG,Output.TXT}){
        File result=Output.create(b,new int[]{1,0},k,new AtomicBoolean(),s->{});
        if(k==Output.TXT){
          String text=new String(java.nio.file.Files.readAllBytes(result.toPath()),"UTF-8");
          assertEquals("Page 2\nSecond\n\nPage 1\nFirst",text);continue;
        }
        try(java.util.zip.ZipFile zip=new java.util.zip.ZipFile(result)){
          assertEquals(2,zip.size());java.util.zip.ZipEntry entry=zip.entries().nextElement();assertTrue(entry.getName().startsWith("Page-0002."));
          try(InputStream in=zip.getInputStream(entry)){
            if(k==Output.SPLIT)try(PDDocument d=PDDocument.load(in)){assertEquals(1,d.getNumberOfPages());assertTrue(new com.tom_roush.pdfbox.text.PDFTextStripper().getText(d).contains("Second"));}
            else{Bitmap bitmap=BitmapFactory.decodeStream(in);assertNotNull(bitmap);assertTrue(bitmap.getHeight()>bitmap.getWidth());bitmap.recycle();}
          }
        }
      }
      assertThrows(InterruptedIOException.class,()->Output.create(b,new int[]{0},Output.PNG,new AtomicBoolean(true),s->{}));
      b.changedPage().marks.add(new Mark(REDACT,Color.BLACK,1));
      assertThrows(IOException.class,()->Output.create(b,new int[]{1},Output.TXT,new AtomicBoolean(),s->{}));
    }
  }
  @Test public void protectedExport()throws Exception{
    try(Book b=new Book(ctx,"original.pdf")){
      Leaf page=blank();page.marks.add(MainActivity.sampleLine("Final project",40,140,18,Color.BLACK));
      b.start(Arrays.asList(page,blank()),false);
      String password="test-only-12";
      File secure=Output.protect(b,password);saveFixture(secure,"protected12.pdf");
      assertThrows(com.tom_roush.pdfbox.pdmodel.encryption.InvalidPasswordException.class,()->b.load(secure,""));
      try(PDDocument pdf=b.load(secure,password)){
          assertTrue(pdf.isEncrypted());assertEquals(256,pdf.getEncryption().getLength());assertEquals(2,pdf.getNumberOfPages());
          assertTrue(new com.tom_roush.pdfbox.text.PDFTextStripper().getText(pdf).contains("Final project"));
      }
      assertFalse(b.dirty());assertFalse(b.locked);
    }
  }
  @Test public void compactAndLabel()throws Exception{
    try(Book b=new Book(ctx,"numbering.pdf")){
      b.start(Arrays.asList(blank(),blank(),blank()),false);b.turn(2);
      Output.labels(b,range("odd",3),"Page {n} of {total}",false);
      assertTrue(b.state.pages.get(1).marks.isEmpty());assertEquals(1,b.state.pages.get(2).marks.get(0).turn);
      assertEquals("Page 3 of 3",b.state.pages.get(2).marks.get(0).text);
      File f=b.export(b.state.pages);saveFixture(f,"numbered12.pdf");
      assertTrue(b.text(b.readFile(f,null,"").get(0)).contains("Page 1 of 3"));
      File small=PdfTools.imageCopy(b,b.state.pages,1050,.62f,new AtomicBoolean(),s->{});
      try(PDDocument pdf=b.load(small,"")){
          assertEquals(3,pdf.getNumberOfPages());assertTrue(new com.tom_roush.pdfbox.text.PDFTextStripper().getText(pdf).trim().isEmpty());
          assertTrue(pdf.getPage(2).getMediaBox().getWidth()>pdf.getPage(2).getMediaBox().getHeight());
      }
      b.undo();for(Leaf p:b.state.pages)assertTrue(p.marks.isEmpty());b.undo();assertFalse(b.dirty());
    }
  }
  @Test public void paperTemplatesAndCompactTools()throws Exception{
    try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=controller.get();a.template(false,true);settle(a);
      assertTrue(a.book.dirty());assertEquals(1,a.book.state.pages.size());
      assertTrue(a.book.state.page().marks.isEmpty());assertNotNull(a.book.state.page().source);
      a.template(true,false);settle(a);assertEquals(2,a.book.state.pages.size());
      assertEquals(1,a.book.state.index);a.book.undo();assertEquals(1,a.book.state.pages.size());
      a.reader();a.compact();snap(a,"slim",360,710);settle(a);
      assertTrue(a.prefs.getBoolean("compact",false));assertEquals(View.GONE,((ViewGroup)a.toolButtons.get(SELECT)).getChildAt(2).getVisibility());
      a.select(SELECT);assertEquals(SELECT,a.tool);a.select(HAND);a.compact();
      assertEquals(View.VISIBLE,((ViewGroup)a.toolButtons.get(TEXT)).getChildAt(2).getVisibility());
    }
  }
  @Test public void searchableTools()throws Exception{
    try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=controller.get();a.sample();settle(a);a.workbench.tools();
      AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
      View view=dialog.getWindow().getDecorView();EditText query=input(view);assertNotNull(query);
      query.setText("password");ArrayList<View> rows=new ArrayList<>();
      view.findViewsWithText(rows,"Export a copy",View.FIND_VIEWS_WITH_TEXT);
      assertEquals(1,rows.size());View row=(View)rows.get(0).getParent().getParent();
      assertEquals(View.VISIBLE,row.getVisibility());query.setText("no match");assertEquals(View.GONE,row.getVisibility());
      query.setText("");assertEquals(View.VISIBLE,row.getVisibility());dialog.dismiss();
    }
  }
  @Test public void skippedRelease()throws Exception{
    try(ActivityController<MainActivity> controller=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=controller.get();
      Updates.Release r=Updates.latest(new org.json.JSONArray().put(release("1.2.0")).put(release("1.3.1")).toString());
      assertEquals("1.3.1",r.name);
      a.updates.offer(r);AlertDialog dialog=ShadowAlertDialog.getLatestAlertDialog();
      assertNotNull(dialog);dialog.getButton(DialogInterface.BUTTON_NEUTRAL).performClick();settle(a);
      assertEquals("1.3.1",a.prefs.getString("skipVersion",""));
      a.updates.offer(r);assertTrue(ShadowAlertDialog.getLatestAlertDialog().isShowing());
      ShadowAlertDialog.getLatestAlertDialog().dismiss();
    }
  }
  static Mark sticky(String t){
      Mark m=new Mark(NOTE,0xffffcc00,1);m.x=36;m.y=80;m.w=m.h=28;m.text=t;return m;
  }
  @Test public void stickyNotesSurviveSaveAndReopen()throws Exception{
    try(Book b=new Book(ctx,"review.pdf")){
      Leaf p=blank();p.marks.add(sticky("Recheck 4.2 • o‘qish"));b.start(Arrays.asList(p,blank()),true);
      File first=b.export(b.state.pages);saveFixture(first,"notes.pdf");
      try(PDDocument pdf=b.load(first,"")){
          PDAnnotationText note=(PDAnnotationText)pdf.getPage(0).getAnnotations().get(0);
          assertEquals("Recheck 4.2 • o‘qish",note.getContents());
          assertEquals(36,note.getRectangle().getLowerLeftX(),.1);
          assertEquals(762,note.getRectangle().getUpperRightY(),.1);
          assertFalse(note.isPrinted());assertTrue(pdf.getPage(1).getAnnotations().isEmpty());
      }
      b.start(b.readFile(first,null,""),false);
      Review.Index index=Review.notes(b,new AtomicBoolean());
      assertEquals(1,index.size());assertNotNull(index.get(0).id);
      assertTrue(index.get(0).matches("recheck"));
      b.changedPage().revisions.put(index.get(0).id,"Verified result");
      assertEquals("Verified result",Review.notes(b,new AtomicBoolean()).get(0).title);
      b.undo();assertFalse(b.dirty());assertEquals("Recheck 4.2 • o‘qish",Review.notes(b,new AtomicBoolean()).get(0).title);
      b.redo();File second=b.export(b.state.pages);saveFixture(second,"revised-notes.pdf");
      try(PDDocument original=b.load(first,"");PDDocument revised=b.load(second,"")){
          assertEquals("Recheck 4.2 • o‘qish",original.getPage(0).getAnnotations().get(0).getContents());
          assertEquals("Verified result",revised.getPage(0).getAnnotations().get(0).getContents());
          assertEquals(1,revised.getPage(0).getAnnotations().size());
      }
    }
  }
  @Test public void separateNotesOnCopiedPages()throws Exception{
    try(Book b=new Book(ctx,"duplicate.pdf")){
      Leaf p=blank();p.marks.add(sticky("Question"));b.start(Collections.singletonList(p),true);
      b.start(b.readFile(b.export(b.state.pages),null,""),false);
      String id=Review.notes(b,new AtomicBoolean()).get(0).id;
      b.add(Collections.singletonList(b.state.page().copy()),1);
      b.changedPage().revisions.put(id,"Second copy");
      b.changedPage().marks.add(sticky("Extra"));b.turn(1);
      File result=b.export(b.state.pages);
      try(PDDocument pdf=b.load(result,"")){
          assertEquals("Question",pdf.getPage(0).getAnnotations().get(0).getContents());
          assertEquals(1,pdf.getPage(0).getAnnotations().size());
          assertEquals(2,pdf.getPage(1).getAnnotations().size());
          assertEquals("Second copy",pdf.getPage(1).getAnnotations().get(0).getContents());
          assertEquals(90,pdf.getPage(1).getRotation());
      }
      b.changedPage().revisions.put("Filer-missing","do not silently omit this");
      assertThrows(IOException.class,()->b.export(b.state.pages));
    }
  }
  @Test public void reviewDoesNotLeakRedactedComments()throws Exception{
    try(Book b=new Book(ctx,"comments.pdf")){
      Leaf p=blank();p.marks.add(sticky("Hidden note 0781"));b.start(Collections.singletonList(p),true);
      b.start(b.readFile(b.export(b.state.pages),null,""),false);
      b.changedPage().marks.add(sticky("Also hidden 2107"));
      assertTrue(Review.notes(b,new AtomicBoolean(true)).isEmpty());assertEquals(2,Review.notes(b,new AtomicBoolean()).size());
      Mark cover=new Mark(REDACT,Color.BLACK,4);cover.w=200;cover.h=200;b.changedPage().marks.add(cover);
      assertTrue(Review.notes(b,new AtomicBoolean()).isEmpty());
      File result=b.export(b.state.pages);saveFixture(result,"redacted-notes.pdf");
      try(PDDocument doc=b.load(result,"")){assertTrue(doc.getPage(0).getAnnotations().isEmpty());}
      assertThrows(IOException.class,()->b.text(b.state.page()));
      b.undo();b.locked=true;
      assertThrows(IOException.class,()->Review.notes(b,new AtomicBoolean()));
      assertThrows(IOException.class,()->Review.chapters(b,new AtomicBoolean()));
    }
  }
  @Test public void mapChaptersAfterMovingPages()throws Exception{
    try(Book b=new Book(ctx,"book.pdf")){
      File f=new File(b.dir,"outline.pdf");
      try(PDDocument pdf=new PDDocument()){
          pdf.addPage(new PDPage());pdf.addPage(new PDPage());pdf.addPage(new PDPage());
          PDDocumentOutline outline=new PDDocumentOutline();pdf.getDocumentCatalog().setDocumentOutline(outline);
          PDOutlineItem first=new PDOutlineItem(),last=new PDOutlineItem(),nested=new PDOutlineItem();
          first.setTitle("Begin");first.setDestination(pdf.getPage(0));outline.addLast(first);
          nested.setTitle("Methods");nested.setDestination(pdf.getPage(1));first.addLast(nested);
          last.setTitle("Exercises");last.setDestination(pdf.getPage(2));outline.addLast(last);
          pdf.save(f);
      }
      saveFixture(f,"outline.pdf");b.start(b.readFile(f,null,""),false);
      Review.Index result=Review.chapters(b,new AtomicBoolean());
      assertEquals(3,result.size());assertEquals("Methods",result.get(1).title);assertEquals(1,result.get(1).level);
      b.relocate(2,0);result=Review.chapters(b,new AtomicBoolean());
      assertEquals(0,result.get(2).page);assertEquals(1,result.get(0).page);
      b.delete(2);result=Review.chapters(b,new AtomicBoolean());assertEquals(2,result.size());
      assertTrue(Review.chapters(b,new AtomicBoolean(true)).isEmpty());
      b.changedPage().marks.add(new Mark(REDACT,Color.BLACK,1));assertEquals(1,Review.chapters(b,new AtomicBoolean()).size());
    }
  }
  @Test public void readContinuousAndReflow()throws Exception{
    try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=c.get();a.sample();settle(a);snap(a,"editor13",360,720);
      a.pickTool(SCROLL);assertTrue(a.study.active());assertFalse(a.study.flow);
      snap(a,"pre-scroll",360,720);settle(a);snap(a,"scroll",360,720);
      assertTrue(a.study.pictures.size()>0);assertEquals(2,a.study.list.getCount());
      a.study.mode(true);snap(a,"pre-flow",360,720);settle(a);snap(a,"flow",360,720);settle(a);
      assertTrue(a.study.words.get(a.book.state.pages.get(0)).contains("page yours"));
      assertTrue(a.prefs.getBoolean("reflow",false));a.study.go(1);assertEquals(1,a.book.state.index);
      a.study.settings();AlertDialog d=ShadowAlertDialog.getLatestAlertDialog();assertTrue(d.isShowing());d.dismiss();
      a.study.go(1);a.onBackPressed();settle(a);assertFalse(a.study.active());
      assertSame(a.book.state.pages.get(1),a.paper.leaf);assertFalse(a.book.dirty());
      assertEquals(0,a.study.words.size());assertEquals(0,a.study.pictures.size());
    }
  }
  @Test public void reflowKeepsParagraphsAndLists(){
    String result=Study.reflow("An unusually long wrapped paragraph of chemistry\ncontinues here.\n\n  Reactions  \n1. Salt\n2. Water\n•  Test  ");
    assertEquals("An unusually long wrapped paragraph of chemistry continues here.\n\nReactions\n1. Salt\n2. Water\n• Test",result);
    assertEquals("",Study.reflow("\r\n \t \n"));assertEquals("Na+ + Cl−",Study.reflow("Na+ + Cl−"));
  }
  @Test public void customToolsAndNoteTap()throws Exception{
    try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=c.get();a.sample();settle(a);
      a.prefs.edit().putString("priorityTools",NOTE+","+PEN+","+PEN+",99,bad,-1").apply();
      a.reader();snap(a,"note-tool",390,830);settle(a);
      ArrayList<Integer> order=new ArrayList<>(a.toolOrder());assertEquals(MainActivity.TOOL_NAMES.length,order.size());
      assertEquals(Integer.valueOf(NOTE),order.get(1));assertEquals(Integer.valueOf(PEN),order.get(2));
      a.pickTool(NOTE);Paper v=a.paper;
      v.onTouchEvent(MotionEvent.obtain(0,1,MotionEvent.ACTION_DOWN,160,300,0));
      v.onTouchEvent(MotionEvent.obtain(0,3,MotionEvent.ACTION_UP,160,300,0));
      AlertDialog dlg=ShadowAlertDialog.getLatestAlertDialog();input(dlg.getWindow().getDecorView()).setText("Check the formula");
      dlg.getButton(-1).performClick();settle(a);assertTrue(a.book.dirty());
      assertEquals("Check the formula",a.book.state.page().marks.get(0).text);
      a.review.comments();settle(a);dlg=ShadowAlertDialog.getLatestAlertDialog();assertTrue(dlg.isShowing());
      EditText query=input(dlg.getWindow().getDecorView());assertNotNull(query);query.setText("formula");dlg.dismiss();
      snap(a,"comment-mark",390,830);
      a.book.undo();assertFalse(a.book.dirty());a.book.redo();assertEquals(1,a.book.state.page().marks.size());
    }
  }
  @Test public void switchReadingModesDuringLoad()throws Exception{
    try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=c.get();a.sample();settle(a);
      for(int i=0;i<3;i++){
          a.study.open();snap(a,"transient",320,542);a.study.mode(true);a.study.go(1);a.study.mode(false);a.study.leave();
      }
      settle(a);assertNotNull(a.paper);assertNull(a.study.list);assertEquals(0,a.study.words.size());
      a.book.locked=true;a.study.open();a.study.mode(true);assertFalse(a.study.flow);a.study.leave();
    }
  }
  @Test public void noteSummaryRespectsRangesAndRedaction()throws Exception{
    try(Book doc=new Book(ctx,"summary.pdf")){
      Leaf p=blank(),q=blank(),r=blank();
      p.marks.add(sticky("First idea"));q.marks.add(sticky("Excluded item"));r.marks.add(sticky("So‘nggi savol"));
      doc.start(Arrays.asList(p,q,r),true);
      File out=Output.create(doc,range("1,3",3),Output.NOTES,new AtomicBoolean(),msg->{});
      String text=new String(java.nio.file.Files.readAllBytes(out.toPath()),"UTF-8");
      assertTrue(text.contains("Page 1")&&text.contains("Page 3")&&text.contains("First idea")&&text.contains("So‘nggi savol"));
      assertFalse(text.contains("Excluded item"));
      assertThrows(InterruptedIOException.class,()->Output.create(doc,new int[]{0},Output.NOTES,new AtomicBoolean(true),msg->{}));
      q.marks.add(new Mark(REDACT,Color.BLACK,1));
      assertThrows(IOException.class,()->Output.create(doc,new int[]{0},Output.NOTES,new AtomicBoolean(),msg->{}));
    }
  }
  @Test public void followOnlyInternalLinksAndReturn()throws Exception{
    try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=c.get();Book b=new Book(ctx,"linked.pdf");File f=new File(b.dir,"linked.pdf");
      try(PDDocument doc=new PDDocument()){
        PDPage first=new PDPage(new PDRectangle(600,800));doc.addPage(first);doc.addPage(new PDPage());doc.addPage(new PDPage());
        PDAnnotationLink link=new PDAnnotationLink();link.setRectangle(new PDRectangle(50,700,120,40));
        com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.destination.PDPageFitDestination dest=new com.tom_roush.pdfbox.pdmodel.interactive.documentnavigation.destination.PDPageFitDestination();
        dest.setPage(doc.getPage(2));link.setDestination(dest);first.getAnnotations().add(link);
        PDAnnotationLink remote=new PDAnnotationLink();remote.setRectangle(new PDRectangle(180,500,50,20));
        com.tom_roush.pdfbox.pdmodel.interactive.action.PDActionURI url=new com.tom_roush.pdfbox.pdmodel.interactive.action.PDActionURI();
        url.setURI("https://example.invalid");remote.setAction(url);first.getAnnotations().add(remote);doc.save(f);
      }
      b.start(b.readFile(f,null,""),false);b.relocate(2,1);b.state.index=0;a.activate(b);snap(a,"link",390,830);settle(a);
      assertEquals(1,Review.targets(b.state.page()).size());float[] tap={100,80};a.paper.screen.mapPoints(tap);
      assertTrue(a.review.tap(a.paper,tap[0],tap[1],true));assertEquals(1,b.state.index);
      a.onBackPressed();assertEquals(0,b.state.index);assertFalse(a.review.back());
      b.turn(0);a.update(true);snap(a,"link-rotated",390,830);
      tap=new float[]{720,100};a.paper.screen.mapPoints(tap);assertTrue(a.review.tap(a.paper,tap[0],tap[1],true));assertEquals(1,b.state.index);
      a.review.back();b.changedPage().marks.add(new Mark(REDACT,Color.BLACK,1));assertTrue(Review.targets(b.state.page()).isEmpty());
    }
  }
  @Test public void savedPinsAndExternalComments()throws Exception{
    try(Book b=new Book(ctx,"comments.pdf")){
      File f=new File(b.dir,"review.pdf");
      try(PDDocument pdf=new PDDocument()){
        PDPage page=new PDPage(new PDRectangle(600,800));page.setCropBox(new PDRectangle(10,40,500,700));page.setRotation(90);pdf.addPage(page);
        PDAnnotationText m=new PDAnnotationText();m.setRectangle(new PDRectangle(30,90,18,18));m.setContents("Teacher note");
        m.setTitlePopup("Author");page.getAnnotations().add(m);
        PDAnnotationText hidden=new PDAnnotationText();hidden.setHidden(true);hidden.setContents("private");hidden.setRectangle(new PDRectangle(30,100,12,12));page.getAnnotations().add(hidden);
        pdf.save(f);
      }
      b.start(b.readFile(f,null,""),false);
      Review.Index rows=Review.notes(b,new AtomicBoolean());assertEquals(1,rows.size());assertNull(rows.get(0).id);
      assertTrue(rows.get(0).matches("author"));assertEquals("Teacher note",rows.get(0).title);
      List<Review.Target> pins=Review.targets(b.state.page());assertEquals(1,pins.size());
      assertEquals(50,pins.get(0).marker.x,.1);assertEquals(20,pins.get(0).marker.y,.1);
    }
  }
  @Test public void searchOpenAndRecent()throws Exception{
    try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()){
        MainActivity a=c.get();a.sample();settle(a);
        a.remember(new MainActivity.Recent(Uri.parse("content://example/one"),"Test handbook.pdf",0,3));
        a.home();a.review.library();settle(a);
        AlertDialog dlg=ShadowAlertDialog.getLatestAlertDialog();View root=dlg.getWindow().getDecorView();
        EditText query=input(root);query.setText("test HANDBOOK");settle(a);
        ArrayList<View> found=new ArrayList<>();root.findViewsWithText(found,"Test handbook.pdf",View.FIND_VIEWS_WITH_TEXT);
        assertFalse(found.isEmpty());dlg.dismiss();
    }
  }
  @Test public void manyPagesAreNotPrerendered()throws Exception{
    try(ActivityController<MainActivity> c=Robolectric.buildActivity(MainActivity.class).setup()){
      MainActivity a=c.get();Book b=new Book(ctx,"long.pdf");
      List<Leaf> pages=new ArrayList<>();for(int i=0;i<1000;i++)pages.add(blank());
      b.start(pages,false);a.activate(b);a.study.open();snap(a,"long-doc",390,830);settle(a);
      assertTrue(a.study.pictures.snapshot().size()<8);a.study.go(780);snap(a,"long-jump",390,830);settle(a);
      assertEquals(780,a.book.state.index);assertTrue(a.study.pictures.snapshot().size()<10);
      a.study.leave();assertEquals(780,b.state.index);assertSame(pages.get(780),a.paper.leaf);
    }
  }
}
