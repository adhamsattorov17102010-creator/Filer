# SPDX-License-Identifier: AGPL-3.0-or-later
"""Filer pointer feedback, inertial panning and elastic edges for Qt widgets."""
import math
import sys
import time
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractScrollArea,
    QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QGraphicsEffect,
    QLineEdit, QListView, QMenu, QMenuBar, QPlainTextEdit, QScrollArea, QTableView, QTabBar,
    QTextEdit, QWidget)
from shiboken6 import isValid

def system_reduced():
    if sys.platform != 'win32':
        return False
    import ctypes
    active = ctypes.c_int(1)
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(active), 0)
        return bool(ok and not active.value)
    except (AttributeError, OSError):
        return False

def alive(w):
    return w is not None and isValid(w)

def clamp(value, limit):
    return max(-limit, min(value, limit))

class Spring:
    """Analytic solution with damping ratio 0.80. No timing curves or frame counters."""
    def __init__(self, x=0.0):
        self.x, self.v = x, 0.0

    def step(self, goal, omega, dt, tol):
        f, k, h = omega*.6, omega*.8, self.x-goal
        s, c, decay = math.sin(f*dt)/f, math.cos(f*dt), math.exp(-k*dt)
        self.x = goal+decay*(h*c+(self.v+k*h)*s)
        self.v = decay*(self.v*c-(omega*omega*h+k*self.v)*s)
        if abs(self.x-goal)<tol and abs(self.v)<tol*omega:
            self.x, self.v = goal, 0.
            return False
        return True

class Surface(QGraphicsEffect):
    """Paint the live control about its center. Geometry and hit areas never move."""
    def __init__(self, widget):
        super().__init__(widget)
        self.press = self.stretch_x = self.stretch_y = 0.
        self.part = None
        self.still = False

    def draw(self, p):
        r = self.sourceBoundingRect(Qt.LogicalCoordinates)
        if r.isEmpty():
            return
        p.save()
        try:
            p.setClipRect(r, Qt.IntersectClip)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.setRenderHint(QPainter.Antialiasing)
            if self.stretch_x or self.stretch_y:
                tx = r.right() if self.stretch_x > 0 else r.left()
                ty = r.bottom() if self.stretch_y > 0 else r.top()
                p.translate(tx, ty)
                p.scale(1+abs(self.stretch_x)/max(1,r.width()),1+abs(self.stretch_y)/max(1,r.height()))
                p.translate(-tx, -ty)
            if self.part is None and self.press and not self.still:
                scale = 1-self.press*min(.053,3/max(1,r.width(),r.height()))
                p.translate(r.center())
                p.scale(scale,scale)
                p.translate(-r.center())
            offset = QPoint()
            pixmap = self.sourcePixmap(Qt.LogicalCoordinates,offset,QGraphicsEffect.NoPad)
            p.drawPixmap(offset,pixmap)
            if self.press>0:
                rect = QRectF(self.part) if self.part is not None else r
                p.setBrush(QColor(10,176,117,min(62,round(self.press*53))))
                p.setPen(QColor(0,145,89,min(160,round(self.press*119))))
                p.drawRoundedRect(rect.adjusted(1,1,-1,-1),7,7)
        finally:
            p.restore()

def effect(w):
    e = w.graphicsEffect()
    if e is None:
        e = Surface(w)
        w.setGraphicsEffect(e)
    return e if isinstance(e, Surface) else None

def clear_if_idle(w, e):
    if alive(w) and alive(e) and not (e.press or e.stretch_x or e.stretch_y):
        if w.graphicsEffect() is e:
            w.setGraphicsEffect(None)
            w.update()

class Pulse:
    def __init__(self, w, visual):
        self.w, self.visual = w, visual
        self.spring = Spring(.36)
        self.held = True

    def show(self, reduced):
        self.visual.still = reduced
        self.visual.press = float(self.held) if reduced else self.spring.x
        self.visual.update()

    def clear(self):
        if alive(self.visual):
            self.visual.press = 0
            self.visual.update()
            clear_if_idle(self.w, self.visual)

    def step(self, dt, reduced):
        if not alive(self.w) or not alive(self.visual) or not self.w.isEnabled() or not self.w.isVisible():
            self.clear()
            return False
        more = not reduced and self.spring.step(int(self.held),58 if self.held else 36,dt,.003)
        if not more and not self.held:
            self.clear()
            return False
        self.show(reduced)
        return more

class Axis:
    """Positive velocity means increasing scrollbar position. All units are logical pixels."""
    def __init__(self, bar):
        self.bar = bar
        self.edge = Spring()
        self.v = self.carry = self.rest = self.measured = 0.
        self.last_move = -1.
        self.last_pos = bar.value()

    def grab(self):
        self.carry = self.edge.v/.36 if self.edge.x else self.v
        self.v = self.edge.v = self.measured = 0.
        self.last_move = -1.

    def move(self, delta, extent, reduced):
        bar = self.bar
        if not delta or extent < 1:
            return
        if self.edge.x and delta*self.edge.x < 0:
            initial = self.edge.x
            self.edge.x += delta*.55
            if initial*self.edge.x>0:
                return
            delta, self.edge.x = self.edge.x/.55, 0.
        delta += self.rest
        pixels = round(delta)
        self.rest = delta-pixels
        if not pixels:
            return
        target = bar.value()+pixels
        bar.setValue(target)
        self.last_pos = bar.value()
        excess = target-self.last_pos
        if excess and not reduced:
            maximum = min(64,extent*.115)
            room = max(0., maximum-abs(self.edge.x))
            self.edge.x = clamp(self.edge.x+math.copysign(room*(1-math.exp(-abs(excess)*.44/maximum)),excess),maximum)

    def sample(self, delta, now, elapsed):
        if elapsed>0 and delta:
            speed = clamp(delta/max(.004,elapsed),6400)
            weight = 1. if self.measured*speed<=0 else 1-math.exp(-elapsed*43)
            self.measured += (speed-self.measured)*weight
            self.last_move = now

    def release(self, now, held, extent, reduced):
        if reduced:
            self.v = self.edge.x = self.edge.v = 0.
            return
        measured = self.measured if now-self.last_move < .080 else 0.
        if measured*self.carry >= 0:
            carry = self.carry*max(0.,1-held/.14)
            if abs(carry)>abs(measured):
                measured = carry
        self.carry = 0.
        if self.edge.x:
            self.edge.v = clamp(.36*measured,min(64,extent*.115)*11)
            self.v = 0.
        else:
            self.v = measured if abs(measured)>42 else 0.

    def step(self, dt, extent):
        if self.edge.x or self.edge.v:
            return self.edge.step(0,25,dt,.14)
        if not self.v:
            return False
        damp = math.exp(-5.1*dt)
        self.move(self.v*(1-damp)/5.1,extent,False)
        self.v *= damp
        if self.edge.x:
            self.edge.v = clamp(.28*self.v,min(64,extent*.115)*10)
            self.v = 0.
        elif abs(self.v)<9:
            self.v = 0.
        return bool(self.edge.x or self.v)

class Drift:
    """Bounded coast for a floating toolbar or splitter. New input takes it over."""
    def __init__(self, widget, now):
        self.widget, self.running = widget, False
        self.speed = self.carry = self.residual = QPointF()
        self.prev = QPointF()
        self.stamp = self.start = now

    def grab(self,point,now):
        self.carry=self.speed if self.running else QPointF()
        self.speed=self.residual=QPointF()
        self.running=False
        self.prev=point
        self.stamp=self.start=now

    def move(self,point,now):
        elapsed=max(.004,now-self.stamp)
        dx=(point-self.prev)/elapsed
        if dx.manhattanLength()>2200:
            dx*=2200/dx.manhattanLength()
        self.speed=self.speed*.3+dx*.7
        self.prev,self.stamp=point,now

    def release(self,now):
        if now-self.stamp>.07:
            self.speed=QPointF()
        carry=self.carry*max(0.,1-(now-self.start)/.14)
        if QPointF.dotProduct(carry,self.speed)>=0 and carry.manhattanLength()>self.speed.manhattanLength():
            self.speed=carry
        self.running=self.speed.manhattanLength()>115
        return self.running

    def step(self,dt):
        if not alive(self.widget) or not self.widget.isVisible():
            return False
        k=18 if self.widget.motion_grip=='divider' else 13
        damp=math.exp(-k*dt)
        ds=self.residual+self.speed*((1-damp)/k)
        px=ds.toPoint()
        self.residual=ds-QPointF(px)
        self.speed*=damp
        if not px.isNull():
            self.widget.motion_by(px)
        return self.speed.manhattanLength()>10

    def finish(self):
        if self.running and alive(self.widget):
            self.widget.motion_done()
        self.running=False

class Pan:
    def __init__(self, area):
        self.area, self.view = area, area.viewport()
        self.x, self.y = Axis(area.horizontalScrollBar()), Axis(area.verticalScrollBar())
        self.running = self.dragging = self.caught = False
        self.visual = None
        self.start = self.prev = QPointF()
        self.down = self.last = 0.

    def valid(self):
        return (alive(self.area) and alive(self.view) and self.view.isVisible() and
                alive(self.x.bar) and alive(self.y.bar) and self.area.viewport() is self.view)

    def grab(self, pt, now):
        self.caught, self.running, self.dragging = self.running, False, False
        self.start = self.prev = pt
        self.down = self.last = now
        self.x.grab()
        self.y.grab()

    def paint(self):
        x,y = self.x.edge.x,self.y.edge.x
        if not x and not y:
            self.restore()
            return
        if not alive(self.visual):
            self.visual = effect(self.view)
        if self.visual is not None:
            self.visual.stretch_x,self.visual.stretch_y = x,y
            self.visual.update()

    def restore(self):
        e, self.visual = self.visual, None
        if alive(e):
            e.stretch_x = e.stretch_y = 0.
            e.update()
            clear_if_idle(self.view,e)

    def move(self, pt, now, reduced):
        dx,dy = (self.prev.x()-pt.x()),(self.prev.y()-pt.y())
        elapsed = max(.004, now-self.last)
        if self.x.bar.maximum()>0 or abs(pt.x()-self.start.x())>abs(pt.y()-self.start.y())*1.3:
            self.x.move(dx,self.view.width(),reduced)
            self.x.sample(dx,now,elapsed)
        if self.y.bar.maximum()>0 or abs(pt.y()-self.start.y())>=abs(pt.x()-self.start.x()):
            self.y.move(dy,self.view.height(),reduced)
            self.y.sample(dy,now,elapsed)
        self.prev, self.last = pt, now
        self.paint()

    def release(self, now, reduced):
        self.x.release(now,now-self.down,self.view.width(),reduced)
        self.y.release(now,now-self.down,self.view.height(),reduced)
        self.running = bool(self.x.v or self.y.v or self.x.edge.x or self.y.edge.x)
        self.dragging = self.caught = False
        if not self.running:
            self.restore()

    def step(self, dt):
        if not self.valid():
            return False
        # Programmatic jumps, external scrollbar changes and tab switches win.
        for axis in (self.x,self.y):
            if (axis.v or axis.edge.x) and axis.bar.value()!=axis.last_pos:
                return False
        moving_x = self.x.step(dt,self.view.width())
        moving_y = self.y.step(dt,self.view.height())
        self.paint()
        self.running = moving_x or moving_y
        return self.running

def area_for(w):
    while w is not None:
        if isinstance(w,(QLineEdit,QAbstractSlider,QAbstractSpinBox,QComboBox,QTextEdit,QPlainTextEdit)):
            return None
        if isinstance(w, QAbstractScrollArea):
            if isinstance(w,(QScrollArea,QListView,QTableView)) or getattr(w,'motion_role',''):
                return w
            return None
        w = w.parentWidget()

def region(w, local):
    if isinstance(w,QAbstractButton) or getattr(w,"motion_grip",None):
        return w,None
    if isinstance(w,QTabBar):
        i=w.tabAt(local)
        if i>=0 and w.isTabEnabled(i):
            return w,w.tabRect(i)
    if isinstance(w,(QMenu,QMenuBar)):
        act=w.actionAt(local)
        if act is not None and act.isEnabled() and not act.isSeparator():
            return w,w.actionGeometry(act)
    parent=w.parentWidget()
    if isinstance(parent,(QListView,QTableView)) and w is parent.viewport():
        i=parent.indexAt(local)
        if i.isValid() and (i.flags() & Qt.ItemIsEnabled):
            return w,parent.visualRect(i)
    if getattr(parent,'motion_role',None)=='organizer' and w is parent.viewport():
        i,part=parent.cell_at(local)
        if i>=0:
            r=parent.rect_for(i)
            return w,r if part<0 else parent.controls(r)[part]
    return None,None

INTERESTING = frozenset((QEvent.MouseButtonPress,QEvent.MouseButtonDblClick,QEvent.MouseMove,
    QEvent.MouseButtonRelease,QEvent.KeyPress,QEvent.KeyRelease,QEvent.Wheel,QEvent.Hide,
    QEvent.ApplicationDeactivate,QEvent.WindowDeactivate,QEvent.TouchCancel,QEvent.ApplicationStateChange,
    QEvent.EnabledChange,QEvent.FocusOut))

class Motion(QObject):
    def __init__(self, app, preferred):
        super().__init__(app)
        self.preferred = preferred
        self.reduced = preferred or system_reduced()
        self.held = self.pan = self.target = self.drift = None
        self.pulses = {}
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.last = 0.
        self.checked = 0.
        self.pos = QPointF()
        self.swallowed = False
        app.installEventFilter(self)

    def preference(self, preferred):
        self.preferred=preferred
        self.sync()

    def sync(self):
        self.checked=time.monotonic()
        new=self.preferred or system_reduced()
        if new!=self.reduced:
            self.reduced=new
            if new:
                self.stop_drift()
                if self.pan and not self.pan.running and self.pan.valid():
                    self.pan.restore()
                    for axis in (self.pan.x,self.pan.y):
                        axis.edge.x=axis.edge.v=axis.v=axis.measured=axis.carry=0.
                else:
                    self.stop_pan()
                for w,p in list(self.pulses.items()):
                    if not p.held or not alive(p.visual):
                        self.remove(w)
                    else:
                        p.show(True)
                self.timer.stop()

    def wake(self):
        if self.reduced or self.timer.isActive():
            return
        self.last=time.monotonic()
        screen=QApplication.primaryScreen()
        hz=screen.refreshRate() if screen else 60
        self.timer.start(max(6,round(1000/max(60,hz))))

    def tick(self):
        now=time.monotonic()
        dt=max(0.,min(.064,now-self.last))
        self.last=now
        if now-self.checked>.15:
            self.sync()
        running=False
        for w,p in list(self.pulses.items()):
            if p.step(dt,self.reduced):
                running=True
            elif not p.held or not alive(p.visual):
                self.pulses.pop(w,None)
                if w is self.held:
                    self.held=None
        if self.pan and self.pan.running:
            if not self.reduced and self.pan.step(dt):
                running=True
            else:
                self.stop_pan()
        drift=self.drift
        if drift and drift.running:
            if drift.step(dt):
                running=True
            else:
                self.stop_drift()
        if not running:
            self.timer.stop()

    def remove(self,w):
        p=self.pulses.pop(w,None)
        if p:
            p.clear()
        if self.held is w:
            self.held=None

    def press(self,w,part=None):
        self.lift()
        if not alive(w) or not w.isVisible() or not w.isEnabled():
            return
        p=self.pulses.get(w)
        if not p or not alive(p.visual):
            visual=effect(w)
            if not visual:
                return
            p=self.pulses[w]=Pulse(w,visual)
        p.visual.part=part
        p.held=True
        p.spring.x=max(.36,p.spring.x)
        self.held=w
        p.show(self.reduced)
        self.wake()

    def lift(self):
        w,self.held=self.held,None
        p=self.pulses.get(w)
        if p:
            p.held=False
            if self.reduced or not alive(p.visual):
                self.remove(w)
            else:
                self.wake()

    def stop_pan(self,area=None):
        if self.pan and (area is None or area is self.pan.area):
            p,self.pan=self.pan,None
            p.restore()

    def stop_drift(self):
        drift,self.drift=self.drift,None
        if drift:
            drift.finish()

    def cancel(self):
        self.stop_drift()
        self.stop_pan()
        self.target=None
        self.swallowed=False
        for w in list(self.pulses):
            self.remove(w)
        self.timer.stop()

    def arrange(self,area):
        if self.pan and (self.pan.area is not area or not self.pan.valid()):
            self.stop_pan()
        if area is None:
            return None
        if isinstance(area,(QListView,QTableView)) and area.verticalScrollMode()!=QAbstractItemView.ScrollPerPixel:
            area.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        if self.pan is None:
            self.pan=Pan(area)
        return self.pan

    def wheel(self,w,e):
        if self.target is not None:
            return False
        area=area_for(w)
        if not area or w is not area.viewport():
            return False
        if e.modifiers()!=Qt.NoModifier or getattr(area,'single',False):
            self.stop_pan()
            return False
        now=time.monotonic()
        if now-self.checked>.15:
            self.sync()
        # Precision touchpads supply pixel deltas and their own momentum.
        pixel=e.pixelDelta()
        if self.reduced or not pixel.isNull() or e.phase()!=Qt.NoScrollPhase:
            self.stop_pan()
            return False
        dx,dy=e.angleDelta().x(),e.angleDelta().y()
        horizontal=abs(dx)>abs(dy)
        bar=area.horizontalScrollBar() if horizontal else area.verticalScrollBar()
        if not bar.maximum() or not (dx or dy):
            self.stop_pan()
            return False
        p=self.arrange(area)
        axis=p.x if horizontal else p.y
        extent=area.viewport().width() if horizontal else area.viewport().height()
        units=-(dx if horizontal else dy)/120
        lines=QApplication.wheelScrollLines()
        if not lines:
            self.stop_pan()
            return False
        lines=max(1,lines)
        pitch=bar.singleStep()
        if pitch<=2:
            pitch=area.fontMetrics().lineSpacing()
        step=units*min(max(1,extent*.86),max(1,pitch)*lines)
        if step*axis.v<0:
            axis.v=0
        # Move on the very first wheel event, then integrate the remaining impulse.
        if axis.edge.x and step*axis.edge.x<0:
            axis.edge.x=axis.edge.v=0.
        axis.move(step*.28,extent,False)
        if axis.edge.x:
            axis.edge.v=clamp(step*1.2,extent*.9)
            axis.v=0.
        else:
            axis.v=clamp(axis.v+step*.72*5.1,7000)
        p.running=True
        p.paint()
        self.wake()
        e.accept()
        return True

    def down(self,w,e):
        point=e.globalPosition()
        # A mouse event ignored by a label is also delivered to its parents.
        if self.target is not None and self.target is not w and self.pos==point:
            return self.swallowed
        self.sync()
        self.swallowed=False
        self.target=w
        self.pos=point
        if self.drift and self.drift.widget is not w:
            self.stop_drift()
        if getattr(w,"motion_grip",None) and e.button()==Qt.LeftButton and not self.reduced:
            if e.type()==QEvent.MouseButtonDblClick:
                self.stop_drift()
            else:
                now=time.monotonic()
                if not self.drift:
                    self.drift=Drift(w,now)
                self.drift.grab(point,now)
        area=area_for(w)
        role=getattr(area,'motion_role',None)
        left=e.button()==Qt.LeftButton
        self.lift()
        if role=='document':
            if not (w is area.viewport() and area.v and
                    (e.button()==Qt.MiddleButton or (left and area.win.tool=='hand'))):
                area=None
        elif not left or e.modifiers()!=Qt.NoModifier:
            area=None
        elif (role=='organizer' or isinstance(area,(QListView,QTableView))) and e.source()==Qt.MouseEventNotSynthesized:
            # Keep ordinary mouse multi-selection and page drag/drop. A moving
            # list can still be caught from the mouse as well as from touch.
            if not self.pan or self.pan.area is not area or not self.pan.running:
                area=None
        p=self.arrange(area)
        if p:
            p.grab(point,time.monotonic())
            if p.caught:
                self.swallowed=True
        if left and not self.swallowed:
            self.press(*region(w,e.position().toPoint()))
        return self.swallowed

    def move(self,e):
        if self.target is None or not e.buttons():
            return False
        point=e.globalPosition()
        if self.drift and self.drift.widget is self.target:
            self.drift.move(point,time.monotonic())
        dist=(point-self.pos).manhattanLength()
        p=self.pan
        if dist>=QApplication.startDragDistance():
            self.lift()
            if p and p.valid() and not p.dragging:
                if getattr(p.area,'dragging',False):
                    self.stop_pan()
                    return False
                if getattr(p.area,'motion_role',None)=='organizer':
                    p.area.cancel_drag()
                if alive(self.target) and isinstance(self.target,QAbstractButton):
                    self.target.setDown(False)
                if isinstance(p.area,(QListView,QTableView)):
                    p.area.setState(QAbstractItemView.NoState)
                p.dragging=self.swallowed=True
        if p and p.dragging and p.valid():
            p.move(point,time.monotonic(),self.reduced)
        return self.swallowed

    def up(self,e):
        swallowed,self.swallowed=self.swallowed,False
        if self.drift and self.drift.widget is self.target:
            if self.drift.release(time.monotonic()):
                self.wake()
            else:
                self.stop_drift()
        self.lift()
        self.target=None
        p=self.pan
        if not p or p.running:
            return swallowed
        if not p.valid():
            self.stop_pan()
            return swallowed
        if getattr(p.area,'motion_role',None)=='document' and getattr(p.area,'pan',None):
            p.view.setCursor(p.area.pan[3])
            p.area.pan=None
        if p.dragging or p.caught:
            if p.dragging and e.globalPosition()!=p.prev:
                p.move(e.globalPosition(),time.monotonic(),self.reduced)
            p.release(time.monotonic(),self.reduced)
        if p.running:
            self.wake()
        else:
            self.stop_pan()
        return swallowed

    def eventFilter(self,w,e):
        t=e.type()
        if t not in INTERESTING:
            return False
        if t in (QEvent.ApplicationDeactivate,QEvent.TouchCancel):
            self.cancel()
        elif t==QEvent.ApplicationStateChange:
            self.sync()
        elif not isinstance(w,QWidget):
            return False
        elif t==QEvent.WindowDeactivate and w.isWindow():
            self.cancel()
        elif t==QEvent.Hide or (t==QEvent.EnabledChange and not w.isEnabled()):
            if w in self.pulses:
                self.remove(w)
            if self.drift and self.drift.widget is w:
                self.stop_drift()
            if w is self.target:
                self.target=None
            if self.pan and (self.pan.view is w or self.pan.area is w):
                self.stop_pan()
        elif t in (QEvent.MouseButtonPress,QEvent.MouseButtonDblClick):
            return self.down(w,e)
        elif t==QEvent.MouseMove:
            return self.move(e)
        elif t==QEvent.MouseButtonRelease:
            return self.up(e)
        elif t==QEvent.Wheel:
            return self.wheel(w,e)
        elif t==QEvent.FocusOut and self.held is w:
            self.lift()
        elif t in (QEvent.KeyPress,QEvent.KeyRelease) and not e.isAutoRepeat():
            if t==QEvent.KeyPress:
                self.stop_pan()
            if isinstance(w,QAbstractButton) and e.key() in (Qt.Key_Space,Qt.Key_Return,Qt.Key_Enter):
                if t==QEvent.KeyPress:
                    self.sync()
                    self.press(w)
                else:
                    self.lift()
        return False

def install(preferred):
    app=QApplication.instance()
    if not hasattr(app,'filer_motion'):
        app.filer_motion=Motion(app,preferred)
    return app.filer_motion
