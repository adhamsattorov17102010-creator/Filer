# SPDX-License-Identifier: AGPL-3.0-or-later
"""Headless integration checks of Filer's actual Qt motion and event filter."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
sys.path.insert(0,str(Path(__file__).parent/"Folio"))
from PySide6.QtWidgets import (QApplication,QScrollArea,QPushButton,QWidget,QListWidget,QAbstractItemView,
    QVBoxLayout,QSlider,QMenu,QCheckBox,QLabel)
from PySide6.QtCore import Qt,QPoint,QPointF,QEvent,QTimer,QSettings,QTemporaryDir
from PySide6.QtGui import QWheelEvent,QMouseEvent
from PySide6.QtTest import QTest
import motion
import desktop as D

app=D.app=QApplication.instance() or QApplication([])
controller=motion.install(False)

class MotionTests(unittest.TestCase):
    def setUp(self):
        controller.cancel()
        controller.preference(False)
        self.sc=QScrollArea()
        self.body=QWidget()
        self.body.setFixedSize(294,1600)
        self.tile=QPushButton('Open PDF',self.body)
        self.tile.setGeometry(15,75,230,80)
        self.footer=QLabel('Last document',self.body)
        self.footer.setGeometry(20,1490,214,80)
        self.sc.setWidget(self.body)
        self.sc.resize(350,365)
        self.sc.show()
        app.processEvents()
        self.calls=[]
        self.tile.clicked.connect(lambda:self.calls.append(1))

    def tearDown(self):
        controller.cancel()
        self.sc.close()
        self.sc.deleteLater()
        app.processEvents()

    def test_spring_timing_and_mid_return(self):
        for hz in (30,60,90,120,144):
            s=motion.Spring()
            peak=0
            for _ in range(hz):
                s.step(1,36,1/hz,1e-5)
                peak=max(peak,s.x)
            self.assertGreater(peak,1.)
            self.assertLess(peak,1.02)
            self.assertAlmostEqual(s.x,1.,places=4)
        s=motion.Spring(.8)
        s.step(0,36,.02,.001)
        before=s.x,s.v
        s.step(1,55,0,.001)
        self.assertEqual((s.x,s.v),before)

    def test_feedback_precedes_release_and_only_one_action(self):
        before=self.sc.grab().toImage()
        QTest.mousePress(self.tile,Qt.LeftButton)
        self.assertIs(controller.held,self.tile)
        self.assertGreater(self.tile.graphicsEffect().press,0)
        self.assertNotEqual(before,self.sc.grab().toImage())
        self.assertFalse(self.calls)
        QTest.mouseRelease(self.tile,Qt.LeftButton)
        self.assertEqual(self.calls,[1])
        QTest.qWait(400)
        self.assertIsNone(self.tile.graphicsEffect())
        self.assertFalse(controller.timer.isActive())

    def test_cancel_during_drag_and_reverse(self):
        QTest.mousePress(self.tile,Qt.LeftButton,pos=QPoint(30,72))
        QTest.mouseMove(self.tile,QPoint(30,19),14)
        self.assertGreater(self.sc.verticalScrollBar().value(),20)
        QTest.mouseRelease(self.tile,Qt.LeftButton,pos=QPoint(30,19))
        self.assertFalse(self.tile.isDown())
        self.assertFalse(self.calls)
        self.assertTrue(controller.pan.running)
        self.assertGreater(controller.pan.y.v,0)
        p=controller.pan
        p.grab(QPointF(125,50),99.)
        self.assertFalse(p.running)
        old=p.y.carry
        p.release(99.02,False)
        self.assertGreater(p.y.v,.75*old)
        p.grab(QPointF(125,50),99.06)
        p.move(QPointF(125,97),99.08,False)
        p.release(99.09,False)
        self.assertLess(p.y.v,0)
        self.assertFalse(self.calls)

    def test_pull_top_bottom_and_reset(self):
        for bottom in (False,True):
            sb=self.sc.verticalScrollBar()
            sb.setValue(sb.maximum() if bottom else 0)
            before=self.sc.grab().toImage()
            p=controller.arrange(self.sc)
            p.grab(QPointF(0,30),0)
            p.move(QPointF(0,-90 if bottom else 180),.06,False)
            self.assertTrue(0<abs(p.y.edge.x)<.116*p.view.height())
            self.assertEqual(p.y.edge.x>0,bottom)
            self.assertNotEqual(self.sc.grab().toImage(),before, str(bottom))
            p.release(.16,False)
            for _ in range(100):
                if not p.step(1/60):
                    break
            self.assertIsNone(p.view.graphicsEffect())
            self.assertEqual(0,p.y.edge.x)
            self.assertEqual(sb.value(),sb.maximum() if bottom else 0)
            controller.stop_pan()

    def test_reduced_feedback_is_still_and_immediate(self):
        controller.preference(True)
        QTest.mousePress(self.tile,Qt.LeftButton)
        self.assertTrue(self.tile.graphicsEffect().still)
        self.assertFalse(controller.timer.isActive())
        QTest.mouseRelease(self.tile,Qt.LeftButton)
        self.assertIsNone(self.tile.graphicsEffect())
        self.assertEqual(self.calls,[1])
        QTest.mousePress(self.tile,Qt.LeftButton,pos=QPoint(50,65))
        QTest.mouseMove(self.tile,QPoint(50,15),10)
        QTest.mouseRelease(self.tile,Qt.LeftButton,pos=QPoint(50,15))
        self.assertGreater(self.sc.verticalScrollBar().value(),0)
        self.assertIsNone(controller.pan)
        self.assertFalse(controller.timer.isActive())
        self.assertEqual(self.calls,[1])

    def test_windows_preference_overrides_app(self):
        p=controller.arrange(self.sc)
        p.grab(QPointF(),.1);p.move(QPointF(0,90),.2,False);p.release(.21,False)
        controller.wake()
        self.assertTrue(controller.timer.isActive())
        with patch.object(motion,'system_reduced',return_value=True):
            controller.preference(False)
            self.assertTrue(controller.reduced)
            self.assertFalse(controller.timer.isActive())
            self.assertIsNone(self.sc.viewport().graphicsEffect())
            self.assertIsNone(controller.pan)

    def test_space_key_and_disabled(self):
        self.tile.setFocus()
        QTest.keyPress(self.tile,Qt.Key_Space)
        self.assertIs(controller.held,self.tile)
        QTest.keyRelease(self.tile,Qt.Key_Space)
        self.assertEqual(self.calls,[1])
        self.tile.setDisabled(True)
        QTest.mouseClick(self.tile,Qt.LeftButton)
        self.assertFalse(controller.held)
        self.assertIsNone(self.tile.graphicsEffect())
        self.assertEqual(self.calls,[1])

    def test_wheel_immediate_then_grab_and_stop(self):
        view=self.sc.viewport()
        wheel=QWheelEvent(QPointF(10,30),QPointF(30,30),QPoint(),QPoint(0,-120),Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
        app.sendEvent(view,wheel)
        self.assertGreater(self.sc.verticalScrollBar().value(),0)
        self.assertTrue(controller.pan.running)
        QTest.mousePress(self.tile,Qt.LeftButton)
        self.assertFalse(controller.pan.running)
        QTest.qWait(170)
        QTest.mouseRelease(self.tile,Qt.LeftButton)
        self.assertFalse(self.calls)
        self.assertIsNone(controller.pan)
        self.assertIsNone(self.tile.graphicsEffect())

    def test_controls_do_not_become_pans(self):
        slider=QSlider(Qt.Horizontal,self.body)
        slider.show()
        self.assertIsNone(motion.area_for(slider))
        self.assertIs(motion.area_for(self.tile),self.sc)

    def test_close_while_pressed(self):
        QTest.mousePress(self.tile,Qt.LeftButton)
        self.tile.hide()
        self.assertIsNone(controller.held)
        self.assertIsNone(self.tile.graphicsEffect())
        self.sc.hide()
        self.assertIsNone(controller.pan)

    def test_list_row_region_and_recycling(self):
        items=QListWidget()
        items.addItems([str(i) for i in range(60)])
        items.show();app.processEvents()
        try:
            v=items.viewport()
            QTest.mousePress(v,Qt.LeftButton,pos=QPoint(10,8))
            self.assertIs(controller.held,v)
            self.assertIsNotNone(v.graphicsEffect().part)
            QTest.mouseRelease(v,Qt.LeftButton,pos=QPoint(10,8))
            self.assertEqual(items.currentRow(),0)
            items.clear()
            QTest.qWait(400)
            self.assertIsNone(v.graphicsEffect())
        finally:
            items.close()

    def test_real_home_tile_and_preferences_cancel(self):
        folder=QTemporaryDir()
        settings=QSettings(folder.filePath('test.ini'),QSettings.IniFormat)
        with patch.object(D.W,'settings',return_value=settings):
            w=D.Window()
            w.show()
            app.processEvents()
            try:
                tile=w.findChild(D.WelcomeTile)
                self.assertIsNotNone(tile)
                QTest.mousePress(tile,Qt.LeftButton)
                self.assertIs(controller.held,tile)
                self.assertFalse(w.grab().isNull())
                QTest.mouseRelease(tile,Qt.LeftButton,pos=QPoint(-100,-100))
                self.assertFalse(tile.isDown())
                found=[]
                def toggle():
                    dlg=app.activeModalWidget()
                    for cb in dlg.findChildren(QCheckBox):
                        if cb.text()=='Reduce motion':
                            cb.click()
                            found.append(controller.preferred)
                    dlg.reject()
                QTimer.singleShot(1,toggle)
                w.preferences()
                self.assertEqual(found,[True])
                self.assertFalse(controller.preferred)
            finally:
                w.close()
                app.processEvents()

    def test_touch_list_swipe_has_no_click(self):
        items=QListWidget()
        items.addItems([str(i) for i in range(120)])
        items.itemClicked.connect(lambda _:self.calls.append(1))
        items.show()
        app.processEvents()
        try:
            v=items.viewport()
            for kind,y in ((QEvent.MouseButtonPress,140),(QEvent.MouseMove,68),(QEvent.MouseButtonRelease,68)):
                pos=QPointF(30,y)
                ev=QMouseEvent(kind,pos,pos,QPointF(v.mapToGlobal(pos.toPoint())),
                    Qt.NoButton if kind==QEvent.MouseMove else Qt.LeftButton,
                    Qt.NoButton if kind==QEvent.MouseButtonRelease else Qt.LeftButton,
                    Qt.NoModifier,Qt.MouseEventSynthesizedByQt)
                app.sendEvent(v,ev)
            self.assertFalse(self.calls)
            self.assertGreater(items.verticalScrollBar().value(),0)
            self.assertTrue(controller.pan.running)
            self.assertEqual(items.verticalScrollMode(),QAbstractItemView.ScrollPerPixel)
        finally:
            items.close()

    def test_live_palette_drag_catch_and_save(self):
        folder=QTemporaryDir()
        settings=QSettings(folder.filePath('test.ini'),QSettings.IniFormat)
        settings.setValue('toolbarPlacement','Floating')
        with patch.object(D.W,'settings',return_value=settings):
            w=D.Window()
            w.show()
            try:
                w.demo()
                app.processEvents()
                p=w.palettebar
                handle=p.handle
                self.assertTrue(handle.isVisible())
                start=p.x()
                drift=motion.Drift(handle,1.)
                drift.grab(QPointF(4,7),1.)
                drift.move(QPointF(44,7),1.04)
                self.assertTrue(drift.release(1.05))
                drift.step(.02)
                self.assertGreater(p.x(),start)
                speed=drift.speed.x()
                drift.grab(QPointF(61,7),1.08)
                self.assertFalse(drift.running)
                self.assertTrue(drift.release(1.09))
                self.assertGreater(drift.speed.x(),speed*.8)
                drift.finish()
                self.assertEqual(int(settings.value('toolbarX')),p.x())
                self.assertLess(p.x(),w.work.width()-p.width())
            finally:
                for meta in w.files.values():
                    meta['dirty']=False
                w.close()
                app.processEvents()

    def test_many_presses_and_stretches_leave_no_effects(self):
        for j in range(100):
            controller.press(self.tile)
            controller.tick()
            self.assertFalse(self.sc.grab().isNull())
            controller.lift()
            p=controller.arrange(self.sc)
            p.grab(QPointF(),2.)
            p.move(QPointF(0,100+j),2.09,False)
            self.assertFalse(self.sc.grab().isNull())
            controller.cancel()
        self.assertFalse(controller.timer.isActive())
        self.assertIsNone(self.tile.graphicsEffect())
        self.assertIsNone(self.sc.viewport().graphicsEffect())
        self.assertFalse(self.calls)
        self.assertFalse(controller.pulses)

    def test_repeated_real_cards_and_scroll(self):
        folder=QTemporaryDir()
        settings=QSettings(folder.filePath('test.ini'),QSettings.IniFormat)
        with patch.object(D.W,'settings',return_value=settings):
            w=D.Window()
            w.show();app.processEvents()
            try:
                cards=w.findChildren(D.WelcomeTile)
                self.assertGreaterEqual(len(cards),4)
                for j in range(100):
                    b=cards[j%len(cards)]
                    QTest.mousePress(b,Qt.LeftButton)
                    app.processEvents()
                    self.assertIs(controller.held,b)
                    self.assertFalse(w.grab().isNull())
                    QTest.mouseRelease(b,Qt.LeftButton,pos=QPoint(-10,-10))
                    app.processEvents()
                QTest.qWait(400)
                self.assertFalse(controller.pulses)
                self.assertFalse(controller.timer.isActive())
                self.assertFalse(w.v)
            finally:
                w.close()
                app.processEvents()

if __name__=='__main__':
    unittest.main(verbosity=2)
