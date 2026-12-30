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
}
