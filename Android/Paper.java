// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;
import android.graphics.*;
import android.view.*;
import java.util.*;
import static dev.filer.reader.Book.*;

/** Rendering and all touch input use one transform between screen and PDF points. */
final class Paper extends View {
    final MainActivity host;
    Workspace.Pane pane;
    Reading.Words words;
    List<Reading.Word> selected;
    RectF selection;
    final float density;
    final Paint brush=new Paint(Paint.ANTI_ALIAS_FLAG|Paint.FILTER_BITMAP_FLAG);
    final Paint shadow=new Paint(Paint.ANTI_ALIAS_FLAG);
    final Paint bitmapPaint=new Paint(Paint.FILTER_BITMAP_FLAG|Paint.ANTI_ALIAS_FLAG);
    final GestureDetector gestures;
    final ScaleGestureDetector pinch;
    final Matrix screen=new Matrix();
    final Matrix inverse=new Matrix();
    final Path trace=new Path();
    float zoom=1,panX,panY,factor=1;
    float sx,sy,px,py,focusX,focusY;
    boolean multi,active,dragged,moved,catchPan;
    Leaf leaf;Bitmap base;
    Mark preview;
    float[] points=new float[128];int count,picked=-1;
    volatile long ticket;
    boolean rendering;
    final Runnable refresh=()->requestBitmap();
    Paper(MainActivity a){
        super(a);host=a;density=getResources().getDisplayMetrics().density;
        setFocusable(true);setContentDescription("PDF page. Swipe to change pages. Pinch or double-tap to zoom.");
        shadow.setColor(Color.WHITE);shadow.setShadowLayer(6*density,0,2*density,0x33000000);
        gestures=new GestureDetector(a,new GestureDetector.SimpleOnGestureListener(){
            public boolean onDown(MotionEvent e){return true;}
            public boolean onSingleTapConfirmed(MotionEvent e){if(host.tool==HAND&&!multi&&!catchPan&&isAttachedToWindow()&&!host.busy){if(pane!=null)pane.full();else {
                int i=find(e.getX(),e.getY());
                if(i>=0&&leaf.marks.get(i).type==NOTE&&!leaf.redacted())host.review.edit(i);
                else if(!host.review.tap(Paper.this,e.getX(),e.getY(),true))host.toggleFocus();
            }}return true;}
            public void onLongPress(MotionEvent e){
                if(pane==null&&!multi&&host.tool==HAND&&host.book!=null&&!host.book.locked&&isAttachedToWindow()&&!host.busy){
                    float[] q=toPage(e.getX(),e.getY());multi=true;
                    host.reading.select(new RectF(q[0],q[1],q[0],q[1]));
                }
            }
            public boolean onDoubleTap(MotionEvent e){glide.zoomTo(zoom>1.05f?1:2.25f,e.getX(),e.getY());return true;}
        });
        pinch=new ScaleGestureDetector(a,new ScaleGestureDetector.SimpleOnScaleGestureListener(){
            public boolean onScaleBegin(ScaleGestureDetector d){focusX=d.getFocusX();focusY=d.getFocusY();return true;}
            public boolean onScale(ScaleGestureDetector d){
                float nx=d.getFocusX(),ny=d.getFocusY();
                panX+=nx-focusX;panY+=ny-focusY;focusX=nx;focusY=ny;
                setZoom(zoom*d.getScaleFactor(),nx,ny);return true;
            }
        });
        pinch.setQuickScaleEnabled(false);
    }
    // Fling the viewport only. PDF marks, ink and form fields always use exact coordinates.
    final Glide glide=new Glide();
    final class Glide extends Touch.Frame {
        float vx,vy,grabX,grabY,anchorX,anchorY,goal;
        long grabbed=-1000;
        VelocityTracker tracker;
        Touch.Spring magnification;
        void halt(){
            stop();vx=vy=grabX=grabY=0;magnification=null;
            if(tracker!=null){tracker.recycle();tracker=null;}
        }
        void down(MotionEvent e){
            float dx=vx,dy=vy;boolean coast=scheduled&&magnification==null;
            halt();grabbed=e.getEventTime();grabX=dx;grabY=dy;
            tracker=VelocityTracker.obtain();tracker.addMovement(e);
            catchPan=coast;
        }
        void zoomTo(float z,float x,float y){
            if(host.touch.reduced()){halt();setZoom(z,x,y);return;}
            anchorX=x;anchorY=y;goal=z;vx=vy=0;
            if(magnification==null)magnification=new Touch.Spring(zoom);
            start();
        }
        void up(MotionEvent e){
            if(tracker==null)return;
            tracker.computeCurrentVelocity(1000,host.touch.maxSpeed);
            long elapsed=e.getEventTime()-grabbed;
            vx=Touch.handoff(tracker.getXVelocity(),grabX,elapsed);
            vy=Touch.handoff(tracker.getYVelocity(),grabY,elapsed);
            tracker.recycle();tracker=null;
            if(magnification!=null||zoom<=1.01f||host.touch.reduced()||
                    Math.hypot(vx,vy)<density*58||(!catchPan&&Math.hypot(e.getX()-sx,e.getY()-sy)<host.touch.slop)){
                vx=vy=0;return;
            }
            start();
        }
        boolean step(float dt){
            if(!isAttachedToWindow()||host.busy||!host.alive||host.tool!=HAND||leaf==null){halt();return false;}
            if(host.touch.reduced()){
                if(magnification!=null)setZoom(goal,anchorX,anchorY);
                halt();return false;
            }
            if(magnification!=null){
                boolean more=magnification.step(goal,23,dt,.001f);
                setZoom(magnification.x,anchorX,anchorY);
                if(!more)magnification=null;
                return more;
            }
            float damp=(float)Math.exp(-5.1f*dt);
            float u=panX+vx*(1-damp)/5.1f,v=panY+vy*(1-damp)/5.1f;
            panX=u;panY=v;updateMatrix();invalidate();
            vx=panX==u?vx*damp:0;vy=panY==v?vy*damp:0;
            if(Math.hypot(vx,vy)>density*9)return true;
            vx=vy=0;return false;
        }
    }
    void setZoom(float z,float x,float y){
        z=Math.max(1,Math.min(6,z));float k=z/zoom;
        panX=(x-getWidth()/2f)*(1-k)+panX*k;panY=(y-getHeight()/2f)*(1-k)+panY*k;zoom=z;
        updateMatrix();invalidate();host.controls();removeCallbacks(refresh);postDelayed(refresh,220);
    }
    void show(Leaf p,boolean reset){
        if(reset||leaf==null||p.source!=leaf.source||p.number!=leaf.number||p.turn!=leaf.turn){
            glide.halt();ticket++;zoom=1;panX=panY=0;base=null;
        }
        if(p!=leaf){selected=null;words=null;selection=null;}
        leaf=p;preview=null;picked=-1;active=false;updateMatrix();invalidate();
        if(base==null)requestBitmap();
    }
    void requestBitmap(){
        if(!host.alive||leaf==null||getWidth()<2||getHeight()<2||!isAttachedToWindow())return;
        int edge=Math.min(4200,Math.max(760,(int)(Math.max(leaf.width,leaf.height)*factor*1.18f)));
        if(base!=null&&Math.max(base.getWidth(),base.getHeight())>=edge*.92f)return;
        long id=++ticket;Leaf target=leaf;rendering=true;
        host.worker.execute(()->{
            if(id!=ticket)return;
            try{
                int max=(int)Math.min(4800000L,Runtime.getRuntime().maxMemory()/(pane==null?42:70));
                Bitmap b=Book.render(target,edge,max,false);
                host.runOnUiThread(()->{if(ticket==id&&isAttachedToWindow()){base=b;rendering=false;invalidate();}else b.recycle();});
            }catch(Exception|LinkageError|OutOfMemoryError e){
                host.runOnUiThread(()->{if(ticket==id){rendering=false;host.error(e);invalidate();}});
            }
        });
    }
    protected void onAttachedToWindow(){super.onAttachedToWindow();post(refresh);}
    protected void onDetachedFromWindow(){glide.halt();super.onDetachedFromWindow();ticket++;removeCallbacks(refresh);}
    protected void onSizeChanged(int w,int h,int oldW,int oldH){updateMatrix();removeCallbacks(refresh);postDelayed(refresh,pane!=null&&oldW>0&&base!=null?180:0);}
    void updateMatrix(){
        if(leaf==null)return;
        float w=leaf.viewWidth(),h=leaf.viewHeight();
        float fit=Math.max(.001f,Math.min((getWidth()-18*density)/w,(getHeight()-20*density)/h));
        factor=fit*zoom;
        float bx=Math.max(0,(w*factor-getWidth())/2+8*density),by=Math.max(0,(h*factor-getHeight())/2+8*density);
        panX=Math.min(bx,Math.max(-bx,panX));panY=Math.min(by,Math.max(-by,panY));
        screen.setScale(factor,factor);screen.postTranslate((getWidth()-w*factor)/2+panX,(getHeight()-h*factor)/2+panY);
        screen.invert(inverse);
    }
    float[] toPage(float x,float y){float[] q={x,y};inverse.mapPoints(q);return q;}
    float[] coords(float x,float y,int turn){float[] f=toPage(x,y);turnMatrix(leaf,leaf.turn,turn).mapPoints(f);return f;}
    protected void onDraw(Canvas c){
        if(leaf==null)return;
        float w=leaf.viewWidth(),h=leaf.viewHeight();
        RectF bounds=new RectF(0,0,w,h);screen.mapRect(bounds);
        shadow.setColor(host.night?0xff212724:Color.WHITE);c.drawRect(bounds,shadow);
        c.save();c.concat(screen);c.clipRect(0,0,w,h);
        if(base!=null){
            c.save();c.concat(turnMatrix(leaf,0,leaf.turn));
            if(host.night)bitmapPaint.setColorFilter(new ColorMatrixColorFilter(new float[]{-.85f,0,0,0,247, 0,-.84f,0,0,248, 0,0,-.84f,0,246, 0,0,0,1,0}));
            else bitmapPaint.setColorFilter(null);
            c.drawBitmap(base,null,new RectF(0,0,leaf.width,leaf.height),bitmapPaint);c.restore();
        }
        Review.drawPins(leaf,c,brush);
        Book.overlay(leaf,c,picked);
        if(selected!=null||selection!=null){
            brush.reset();brush.setColor(0x6643b2fa);
            if(selected!=null)for(Reading.Word word:selected)c.drawRect(word.box,brush);
            if(selection!=null){
                brush.setColor(0x393fbdf2);c.drawRect(selection,brush);
                brush.setStyle(Paint.Style.STROKE);brush.setStrokeWidth(1.3f*density/factor);brush.setColor(0xff009464);
                c.drawRect(selection,brush);
            }
        }
        if(preview!=null){c.save();c.concat(turnMatrix(leaf,preview.turn,leaf.turn));preview.paint(c,brush);c.restore();}
        if(active&&count>=2){
            brush.reset();brush.setAntiAlias(true);brush.setStyle(Paint.Style.STROKE);brush.setStrokeWidth(host.thickness());
            brush.setStrokeCap(Paint.Cap.ROUND);brush.setStrokeJoin(Paint.Join.ROUND);brush.setColor(host.markColor());
            if(host.tool==HILITE)brush.setAlpha(100);c.drawPath(trace,brush);
        }
        c.restore();
        if(base==null&&rendering&&leaf.source!=null){
            brush.reset();brush.setAntiAlias(true);brush.setTextSize(13*density);brush.setColor(0xff85968e);brush.setTextAlign(Paint.Align.CENTER);
            c.drawText("Rendering page…",getWidth()/2f,getHeight()/2f,brush);
        }
    }
    int find(float x,float y){
        for(int i=leaf.marks.size()-1;i>=0;i--){
            Mark a=leaf.marks.get(i);float[] q=coords(x,y,a.turn);
            if(a.hit(q[0],q[1],9*density/factor))return i;
        }return -1;
    }
    void addPoint(float x,float y){
        if(count>=80000)return;
        if(count>0&&Math.hypot(points[count-2]-x,points[count-1]-y)*factor<1)return;
        if(count>=points.length)points=Arrays.copyOf(points,count*2);
        points[count++]=x;points[count++]=y;
        if(count==2)trace.moveTo(x,y);else trace.lineTo(x,y);
    }
    void cancel(){selection=null;selected=null;preview=null;active=false;count=0;picked=-1;trace.reset();invalidate();}
    void newDrawing(float[] q){
        if(host.tool==BOX||host.tool==LINE||host.tool==FIELD||host.tool==CHECK||host.tool==REDACT){
            float[] t=toPage(sx,sy);
            preview=new Mark(host.tool,host.markColor(),host.thickness());preview.turn=leaf.turn;
            if(host.tool!=LINE){preview.x=Math.min(q[0],t[0]);preview.y=Math.min(q[1],t[1]);preview.w=Math.abs(q[0]-t[0]);preview.h=Math.abs(q[1]-t[1]);
                if(host.tool==CHECK)preview.w=preview.h=Math.min(preview.w,preview.h);
                if(host.tool==FIELD||host.tool==CHECK)preview.text="";}
            else preview.xy=new float[]{t[0],t[1],q[0],q[1]};
        }else addPoint(q[0],q[1]);
    }
    @Override public boolean onTouchEvent(MotionEvent e){
        if(leaf==null||host.busy)return true;
        int op=e.getActionMasked(),tool=host.tool;
        float x=e.getX(),y=e.getY();
        if(op==MotionEvent.ACTION_DOWN){
            multi=false;dragged=false;sx=px=x;sy=py=y;cancel();
            if(tool==HAND)glide.down(e);else glide.halt();
        }else if(glide.tracker!=null)glide.tracker.addMovement(e);
        if(e.getPointerCount()>1||op==MotionEvent.ACTION_CANCEL)glide.halt();
        if(e.getPointerCount()>1){multi=true;cancel();}
        pinch.onTouchEvent(e);
        if(tool==HAND)gestures.onTouchEvent(e);
        if(multi){glide.halt();return true;}
        if(op==MotionEvent.ACTION_CANCEL){cancel();return true;}
        if(tool==HAND){
            if(op==MotionEvent.ACTION_MOVE&&zoom>1.01f){
                if(glide.magnification!=null&&Math.hypot(x-sx,y-sy)>host.touch.slop){
                    glide.magnification=null;glide.stop();
                }
                if(glide.magnification==null){panX+=x-px;panY+=y-py;updateMatrix();invalidate();}
            }
            if(op==MotionEvent.ACTION_UP)glide.up(e);
            if(op==MotionEvent.ACTION_UP&&zoom<=1.01f){
                float dx=x-sx,dy=y-sy;
                if(Math.max(Math.abs(dx),Math.abs(dy))>54*density){int delta=(Math.abs(dx)>Math.abs(dy)?dx:dy)<0?1:-1;if(pane!=null)pane.step(delta);else host.step(delta);}
            }
            px=x;py=y;return true;
        }
        float[] q=toPage(x,y);
        if(tool==NOTE){
            if(op==MotionEvent.ACTION_UP&&Math.hypot(x-sx,y-sy)<8*density&&q[0]>=0&&q[1]>=0&&q[0]<=leaf.viewWidth()&&q[1]<=leaf.viewHeight()){
                int i=find(x,y);
                if(i>=0&&leaf.marks.get(i).type==NOTE)host.review.edit(i);
                else if(!host.review.tap(this,x,y,false))host.review.place(q[0],q[1]);
            }
            return true;
        }
        if(tool==SELECT){
            float[] start=toPage(sx,sy);RectF area=new RectF(start[0],start[1],q[0],q[1]);area.sort();
            if(op==MotionEvent.ACTION_UP){cancel();host.reading.select(area);}
            else{selection=area;invalidate();}
            return true;
        }
        if(op==MotionEvent.ACTION_DOWN){
            if(q[0]<0||q[1]<0||q[0]>leaf.viewWidth()||q[1]>leaf.viewHeight())return true;
            active=true;
            if(tool==MOVE){picked=find(x,y);if(picked>=0)preview=leaf.marks.get(picked).copy();}
            else if(tool!=TEXT&&tool!=RUBBER)newDrawing(q);
        }
        if(!active)return true;
        if(Math.hypot(sx-x,sy-y)>4*density)dragged=true;
        q[0]=Math.max(0,Math.min(leaf.viewWidth(),q[0]));q[1]=Math.max(0,Math.min(leaf.viewHeight(),q[1]));
        if(op==MotionEvent.ACTION_MOVE||op==MotionEvent.ACTION_UP){
            if(tool==MOVE){
                if(preview!=null&&dragged){
                    float[] before=coords(px,py,preview.turn),after=coords(x,y,preview.turn);
                    preview.x+=after[0]-before[0];preview.y+=after[1]-before[1];
                    RectF b=preview.bounds();float w=preview.turn%2==0?leaf.width:leaf.height,h=preview.turn%2==0?leaf.height:leaf.width;
                    preview.x+=Math.max(-b.left,Math.min(0,w-b.right));preview.y+=Math.max(-b.top,Math.min(0,h-b.bottom));
                }
            }else if(tool!=TEXT&&tool!=RUBBER)newDrawing(q);
            px=x;py=y;
        }
        if(op==MotionEvent.ACTION_UP){
            if(tool==TEXT&&!dragged){int i=find(x,y);cancel();if(i>=0&&leaf.marks.get(i).type==TEXT)host.editText(leaf.marks.get(i),i);else host.addText(q[0],q[1]);return true;}
            else if(tool==RUBBER){int i=find(x,y);if(i>=0)host.removeMark(i);else host.note("Tap a mark you added in this session.");}
            else if(tool==MOVE&&picked>=0){if(dragged)host.mark(preview,picked);else host.editMark(picked);}
            else if(tool==BOX||tool==LINE||tool==REDACT||tool==FIELD||tool==CHECK){
                if(dragged&&preview!=null&&(tool==LINE||(preview.h>2&&preview.w>2))){
                    host.mark(preview,-1);
                    if(tool==FIELD||tool==CHECK)host.note("Use Move to reposition or tap the field to set its value.");
                }else if(tool>=REDACT)host.note("Drag across the page to draw a larger area.");
            }
            else if(count>=2){
                if(count==2){points[2]=points[0]+.05f;points[3]=points[1]+.05f;count=4;}
                Mark a=new Mark(tool,host.markColor(),host.thickness());a.xy=Arrays.copyOf(points,count);a.turn=leaf.turn;host.mark(a,-1);
            }
            cancel();
        }
        invalidate();return true;
    }
}
