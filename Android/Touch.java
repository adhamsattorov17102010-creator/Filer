// SPDX-License-Identifier: AGPL-3.0-or-later
package dev.filer.reader;

import android.animation.ValueAnimator;
import android.app.AlertDialog;
import android.graphics.Matrix;
import android.graphics.Rect;
import android.graphics.drawable.GradientDrawable;
import android.view.*;
import android.view.accessibility.AccessibilityEvent;
import android.widget.*;
import java.util.List;
import java.util.WeakHashMap;

/** One gesture owner for each activity/dialog window. Native widgets keep their clicks,
 * focus, long presses and accessibility actions. Only a confirmed pan cancels a tap. */
final class Touch {
    final MainActivity a;
    final int slop, maxSpeed;
    final WeakHashMap<View,Integer> corners=new WeakHashMap<>();
    final WeakHashMap<View,Press> presses=new WeakHashMap<>();
    Press pressed;
    Rail rail;
    View candidate;
    VelocityTracker velocity;
    float x0,y0,last;
    boolean dragging,blocked,consumed,preferLess,nativeHold;
    long down;

    Touch(MainActivity a) {
        this.a=a;
        ViewConfiguration cfg=ViewConfiguration.get(a);
        slop=cfg.getScaledTouchSlop();
        maxSpeed=cfg.getScaledMaximumFlingVelocity();
        preferLess=a.prefs.getBoolean("reduceMotion",false);
    }
    boolean reduced(){return preferLess || !ValueAnimator.areAnimatorsEnabled();}
    void preference(){
        preferLess=!preferLess;
        a.prefs.edit().putBoolean("reduceMotion",preferLess).apply();
        clear();
        a.note(reduced()?"Reduced motion · Color feedback only":"Motion follows Android");
    }
    void remember(){if(a.alive&&a.study.active()){a.remember();a.workspace.save();}}
    void clear(){
        cancelGesture();
        if(rail!=null)rail.finish();
        for(Press p:new java.util.ArrayList<>(presses.values()))if(p!=null)p.erase();
    }
    static float clamp(float x,float limit){return Math.max(-limit,Math.min(limit,x));}
    // Exact damped oscillator solution. Changing the destination preserves position
    // and velocity, even if a second press lands on the first release frame.
    static final class Spring {
        float x,v;
        Spring(float x){this.x=x;}
        boolean step(float goal,float omega,float dt,float tolerance){
            double f=omega*.6, k=omega*.8, h=x-goal, t=f*dt;
            double s=Math.sin(t)/f, c=Math.cos(t), d=Math.exp(-k*dt);
            x=goal+(float)(d*(h*c+(v+k*h)*s));
            v=(float)(d*(v*c-(omega*omega*h+k*v)*s));
            if(Math.abs(x-goal)<tolerance && Math.abs(v)<tolerance*omega){
                x=goal;v=0;return false;
            }
            return true;
        }
    }
    abstract static class Frame implements Choreographer.FrameCallback {
        boolean scheduled;
        long prev;
        final void start(){
            if(!scheduled){
                scheduled=true;prev=System.nanoTime();
                Choreographer.getInstance().postFrameCallback(this);
            }
        }
        final void stop(){
            if(scheduled)Choreographer.getInstance().removeFrameCallback(this);
            scheduled=false;
        }
        public final void doFrame(long time){
            if(!scheduled)return;
            float dt=Math.min(.064f,Math.max(0,(time-prev)*1e-9f));
            prev=time;
            if(step(dt)&&scheduled)Choreographer.getInstance().postFrameCallback(this);
            else scheduled=false;
        }
        abstract boolean step(float dt);
    }
    final class Press extends Frame implements View.OnAttachStateChangeListener {
        final View view;
        final GradientDrawable wash=new GradientDrawable();
        final Spring spring=new Spring(.32f);
        final float baseX,baseY,depth;
        boolean held;
        Press(View view){
            this.view=view;baseX=view.getScaleX();baseY=view.getScaleY();
            depth=Math.min(.052f,a.dp(2.5f)/(float)Math.max(1,Math.max(view.getWidth(),view.getHeight())));
            wash.setColor(a.dark?0xff65ffbd:0xff007654);
            wash.setCornerRadius(Math.min(view.getHeight()/2f,a.dp(corners.containsKey(view)?corners.get(view):9)));
            wash.setBounds(0,0,view.getWidth(),view.getHeight());
            view.getOverlay().add(wash);view.addOnAttachStateChangeListener(this);
        }
        void show(boolean hold){
            held=hold;
            if(reduced()){
                stop();if(hold)paint(1,true);else erase();
                return;
            }
            if(held&&spring.x<.32f)spring.x=.32f;
            paint(spring.x,false);start();
        }
        void paint(float amount,boolean still){
            float k=still?1:1-depth*amount;
            view.setScaleX(baseX*k);view.setScaleY(baseY*k);
            wash.setAlpha(Math.max(0,Math.round(50*Math.min(1,amount))));
        }
        boolean step(float dt){
            if(!view.isAttachedToWindow()||!view.isEnabled()||!view.isShown()){erase();return false;}
            if(reduced()){if(held)paint(1,true);else erase();return false;}
            boolean active=spring.step(held?1:0,held?58:36,dt,.003f);
            if(!active&&!held)erase();else paint(spring.x,false);
            return active;
        }
        void erase(){
            stop();view.getOverlay().remove(wash);
            view.setScaleX(baseX);view.setScaleY(baseY);
            view.removeOnAttachStateChangeListener(this);
            presses.remove(view);if(pressed==this)pressed=null;
        }
        public void onViewAttachedToWindow(View v){}
        public void onViewDetachedFromWindow(View v){erase();}
    }
    void press(View v){
        if(pressed!=null&&pressed.view==v)return;
        lift();if(v==null||!v.isEnabled()||v.getWidth()<=0)return;
        pressed=presses.get(v);
        if(pressed==null){pressed=new Press(v);presses.put(v,pressed);}
        pressed.show(true);
    }
    void lift(){if(pressed!=null){Press p=pressed;pressed=null;p.show(false);}}
    static boolean scroll(View v){return v instanceof ScrollView||v instanceof HorizontalScrollView||v instanceof AbsListView;}
    static boolean sensitive(View v){
        return v instanceof EditText||v instanceof AbsSeekBar||v instanceof Paper||v instanceof Spinner;
    }
    static boolean clickable(View v){
        return !sensitive(v)&&!scroll(v)&&(v.hasOnClickListeners()||v instanceof Button);
    }
    // Resolve from the actual window, including system insets and transformed children.
    static View hit(View v,float x,float y){
        if(!v.isShown()||v.getAlpha()<=.01f||x<0||y<0||x>=v.getWidth()||y>=v.getHeight())return null;
        if(v instanceof ViewGroup){
            ViewGroup g=(ViewGroup)v;
            for(int i=g.getChildCount()-1;i>=0;i--){
                View c=g.getChildAt(i);
                float u=x+v.getScrollX()-c.getLeft(),w=y+v.getScrollY()-c.getTop();
                if(!c.getMatrix().isIdentity()){
                    Matrix inv=new Matrix();float[] pt={u,w};
                    if(c.getMatrix().invert(inv)){inv.mapPoints(pt);u=pt[0];w=pt[1];}
                }
                View found=hit(c,u,w);if(found!=null)return found;
            }
        }
        return v;
    }
    static View parent(View v){return v.getParent() instanceof View?(View)v.getParent():null;}
    void begin(View root,MotionEvent e){
        cancelGesture();nativeHold=false;down=e.getEventTime();x0=e.getX();y0=e.getY();
        View leaf=hit(root,x0,y0),target=null,child=null;
        for(View v=leaf;v!=null;child=v,v=parent(v)){
            if(sensitive(v)){target=null;break;}
            if(v.isLongClickable()&&!(v instanceof AbsListView))nativeHold=true;
            if(v instanceof AbsListView&&((AbsListView)v).getOnItemLongClickListener()!=null)nativeHold=true;
            if(scroll(v)){
                candidate=v;
                if(target==null&&v instanceof AbsListView&&child!=null&&((AbsListView)v).getOnItemClickListener()!=null)
                    target=child;
                break;
            }
            if(target==null&&clickable(v))target=v;
        }
        if(rail!=null){
            if(rail.view==candidate){
                if(rail.scheduled){rail.grab(down);consumed=true;}
            }else rail.finish();
        }
        if(candidate!=null){
            last=candidate instanceof HorizontalScrollView?x0:y0;
            velocity=VelocityTracker.obtain();velocity.addMovement(e);
        }
        if(!consumed)press(target);
    }
    void cancelGesture(){
        lift();candidate=null;dragging=blocked=consumed=false;
        if(velocity!=null){velocity.recycle();velocity=null;}
    }
    boolean dispatch(Window w,Window.Callback recipient,MotionEvent e){
        int action=e.getActionMasked();
        if(action==MotionEvent.ACTION_DOWN){
            begin(w.getDecorView(),e);
            if(consumed)return true;
        }else if(action==MotionEvent.ACTION_CANCEL||action==MotionEvent.ACTION_POINTER_DOWN){
            boolean intercepted=consumed;
            if(rail!=null)rail.finish();
            cancelGesture();blocked=true;consumed=intercepted;
            if(intercepted)return true;
        }else if(!blocked&&(action==MotionEvent.ACTION_MOVE||action==MotionEvent.ACTION_UP)){
            float dx=e.getX()-x0,dy=e.getY()-y0;
            if(velocity!=null)velocity.addMovement(e);
            if(Math.max(Math.abs(dx),Math.abs(dy))>slop)lift();
            if(candidate!=null){
                boolean horizontal=candidate instanceof HorizontalScrollView;
                float at=horizontal?e.getX():e.getY(),distance=horizontal?dx:dy;
                if(!dragging&&Math.abs(distance)>slop&&Math.abs(distance)>Math.abs(horizontal?dy:dx)*.65f){
                    // Preserve native long-press selection, text handles and page reordering.
                    if(nativeHold&&!consumed&&e.getEventTime()-down>=ViewConfiguration.getLongPressTimeout()){
                        cancelGesture();blocked=true;
                        return recipient.dispatchTouchEvent(e);
                    }
                    if(!consumed){
                        MotionEvent cancel=MotionEvent.obtain(e);
                        cancel.setAction(MotionEvent.ACTION_CANCEL);
                        try{recipient.dispatchTouchEvent(cancel);}finally{cancel.recycle();}
                    }
                    if(rail==null)rail=new Rail(candidate);
                    last+=Math.copySign(slop,distance);
                    consumed=dragging=true;
                }
                if(dragging&&rail!=null){rail.drag(last-at);last=at;}
            }
            if(action==MotionEvent.ACTION_UP){
                boolean intercepted=consumed;
                if(intercepted&&rail!=null&&velocity!=null){
                    velocity.computeCurrentVelocity(1000,maxSpeed);
                    float speed=rail.horizontal?-velocity.getXVelocity():-velocity.getYVelocity();
                    rail.release(dragging?speed:0,e.getEventTime());
                }
                cancelGesture();if(intercepted)return true;
            }else if(consumed)return true;
        }else if(consumed)return true;
        return recipient.dispatchTouchEvent(e);
    }

    static float handoff(float measured,float old,long elapsed){
        if(elapsed<0 || elapsed>=140 || old*measured<0)return measured;
        float carry=old*(1-elapsed/140f);
        return Math.abs(measured)>Math.abs(carry)?measured:carry;
    }
    final class Rail extends Frame {
        final View view;
        final boolean horizontal;
        final float oldPivot,oldScale;
        final Rect oldClip;
        final Spring edge=new Spring(0);
        float speed,carry,remainder;
        int origin;
        boolean stretched;
        long grabbed=-1000;
        Rail(View v){
            view=v;horizontal=v instanceof HorizontalScrollView;
            oldScale=horizontal?v.getScaleX():v.getScaleY();
            oldPivot=horizontal?v.getPivotX():v.getPivotY();
            oldClip=v.getClipBounds();
        }
        int extent(){return horizontal?view.getWidth():view.getHeight();}
        float limit(){return Math.max(1,Math.min(a.dp(64),extent()*.115f));}
        boolean can(int d){return horizontal?view.canScrollHorizontally(d):view.canScrollVertically(d);}
        void restore(){
            if(!stretched)return;
            stretched=false;
            if(horizontal){view.setScaleX(oldScale);view.setPivotX(oldPivot);}
            else{view.setScaleY(oldScale);view.setPivotY(oldPivot);}
            view.setClipBounds(oldClip);
        }
        void draw(){
            int n=extent();if(n<=0||Math.abs(edge.x)<.01f){restore();return;}
            float stretch=1+Math.min(limit(),Math.abs(edge.x))/n;
            int anchor=origin<0?0:n;
            int bound=(int)Math.ceil(n/stretch);
            Rect clip=new Rect(0,0,view.getWidth(),view.getHeight());
            if(horizontal){
                view.setPivotX(anchor);view.setScaleX(oldScale*stretch);
                if(anchor==0)clip.right=bound;else clip.left=n-bound;
            }else{
                view.setPivotY(anchor);view.setScaleY(oldScale*stretch);
                if(anchor==0)clip.bottom=bound;else clip.top=n-bound;
            }
            if(oldClip!=null)clip.intersect(oldClip);
            view.setClipBounds(clip);stretched=true;
        }
        void grab(long at){
            stop();grabbed=at;carry=edge.x==0?speed:edge.v/.36f;
            speed=0;edge.v=0;
        }
        void drag(float delta){
            if(!view.isAttachedToWindow()||extent()==0)return;
            boolean still=reduced();
            if(still){edge.x=edge.v=0;restore();}
            if(edge.x!=0&&edge.x*delta<0){
                float previous=edge.x;
                edge.x+=delta*.55f;
                if(previous*edge.x>0){draw();return;}
                delta=edge.x/.55f;edge.x=0;restore();
            }
            delta+=remainder;
            int pixels=Math.round(delta);remainder=delta-pixels;
            if(pixels==0)return;
            int sign=pixels<0?-1:1;
            if(can(sign)&&edge.x==0){
                if(view instanceof AbsListView){
                    AbsListView list=(AbsListView)view;
                    int before=list.getFirstVisiblePosition();
                    View first=list.getChildAt(0);
                    int top=first==null?0:first.getTop();
                    list.scrollListBy(pixels);
                    if(first==null||list.getChildAt(0)!=first||before!=list.getFirstVisiblePosition())return;
                    pixels-=top-first.getTop();
                }else{
                    int pos=horizontal?view.getScrollX():view.getScrollY();
                    view.scrollBy(horizontal?pixels:0,horizontal?0:pixels);
                    pixels-=(horizontal?view.getScrollX():view.getScrollY())-pos;
                }
            }
            if(pixels==0||can(sign)||still||pixels*sign<0)return;
            origin=sign;
            float room=limit()-Math.abs(edge.x);
            edge.x=clamp(edge.x+sign*room*(1-(float)Math.exp(-Math.abs(pixels)*.44f/limit())),limit());
            draw();
        }
        void release(float measured,long at){
            if(reduced()){finish();return;}
            float v=clamp(handoff(measured,carry,at-grabbed),maxSpeed);
            carry=0;speed=0;
            if(edge.x!=0)edge.v=clamp(v*.36f,limit()*11);
            else speed=Math.abs(v)>a.dp(42)?v:0;
            if(speed==0&&edge.x==0)finish();else start();
        }
        boolean step(float dt){
            if(reduced()||!view.isAttachedToWindow()||!view.isShown()){finish();return false;}
            if(edge.x!=0||edge.v!=0){
                boolean more=edge.step(0,25,dt,.14f);
                draw();if(!more)finish();return more;
            }
            float decay=(float)Math.exp(-5.1f*dt);
            drag(speed*(1-decay)/5.1f);speed*=decay;
            if(edge.x!=0){edge.v=clamp(speed*.28f,limit()*10);speed=0;}
            else if(Math.abs(speed)<a.dp(9)){finish();return false;}
            return true;
        }
        void finish(){
            stop();speed=edge.x=edge.v=remainder=carry=0;restore();
            if(rail==this)rail=null;
            if(view==a.study.list)remember();
        }
    }
    void key(Window w,KeyEvent e){
        int k=e.getKeyCode();
        if(k!=KeyEvent.KEYCODE_ENTER&&k!=KeyEvent.KEYCODE_SPACE&&k!=KeyEvent.KEYCODE_DPAD_CENTER)return;
        View v=w.getCurrentFocus();
        if(e.getAction()==KeyEvent.ACTION_UP)lift();
        else if(v!=null&&clickable(v)&&e.getRepeatCount()==0)press(v);
    }
    AlertDialog.Builder dialog(String title,int theme){
        return new AlertDialog.Builder(a,theme){
            @Override public AlertDialog create(){
                AlertDialog d=super.create();
                Window w=d.getWindow();
                if(w!=null)w.setCallback(new Hook(w));
                return d;
            }
        }.setTitle(title);
    }
    // Intercept before Android delays pressed state in scrollable parents. Delegate
    // everything else, including IME, accessibility, focus and contextual actions.
    final class Hook implements Window.Callback {
        final Window window;
        final Window.Callback inner;
        Hook(Window w){window=w;inner=w.getCallback();}
        public boolean dispatchTouchEvent(MotionEvent e){return dispatch(window,inner,e);}
        public boolean dispatchKeyEvent(KeyEvent e){key(window,e);return inner.dispatchKeyEvent(e);}
        public void onWindowFocusChanged(boolean focused){if(!focused)clear();inner.onWindowFocusChanged(focused);}
        public void onDetachedFromWindow(){inner.onDetachedFromWindow();}
        public void onAttachedToWindow(){inner.onAttachedToWindow();}
        public void onContentChanged(){inner.onContentChanged();}
        public void onWindowAttributesChanged(WindowManager.LayoutParams p){inner.onWindowAttributesChanged(p);}
        public boolean dispatchKeyShortcutEvent(KeyEvent e){return inner.dispatchKeyShortcutEvent(e);}
        public boolean dispatchTrackballEvent(MotionEvent e){return inner.dispatchTrackballEvent(e);}
        public boolean dispatchGenericMotionEvent(MotionEvent e){return inner.dispatchGenericMotionEvent(e);}
        public boolean dispatchPopulateAccessibilityEvent(AccessibilityEvent e){return inner.dispatchPopulateAccessibilityEvent(e);}
        public void onActionModeStarted(ActionMode m){inner.onActionModeStarted(m);}
        public void onActionModeFinished(ActionMode m){inner.onActionModeFinished(m);}
        public ActionMode onWindowStartingActionMode(ActionMode.Callback c){return inner.onWindowStartingActionMode(c);}
        public ActionMode onWindowStartingActionMode(ActionMode.Callback c,int i){return inner.onWindowStartingActionMode(c,i);}
        public boolean onCreatePanelMenu(int i,Menu m){return inner.onCreatePanelMenu(i,m);}
        public View onCreatePanelView(int i){return inner.onCreatePanelView(i);}
        public boolean onMenuItemSelected(int i,MenuItem item){return inner.onMenuItemSelected(i,item);}
        public boolean onMenuOpened(int i,Menu m){return inner.onMenuOpened(i,m);}
        public void onPanelClosed(int i,Menu m){inner.onPanelClosed(i,m);}
        public boolean onPreparePanel(int i,View v,Menu m){return inner.onPreparePanel(i,v,m);}
        public boolean onSearchRequested(){return inner.onSearchRequested();}
        public boolean onSearchRequested(SearchEvent e){return inner.onSearchRequested(e);}
        public void onPointerCaptureChanged(boolean c){inner.onPointerCaptureChanged(c);}
        public void onProvideKeyboardShortcuts(List<KeyboardShortcutGroup> l,Menu m,int d){inner.onProvideKeyboardShortcuts(l,m,d);}
    }
}
