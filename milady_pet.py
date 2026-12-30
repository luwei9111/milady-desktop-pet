#!/usr/bin/env python3
"""Milady desktop pet for macOS and Linux. (Windows uses MiladyPet.cs.)"""
import ctypes, ctypes.util, math, os, random, shutil, subprocess, sys, tempfile, time

MAC, LINUX = sys.platform == "darwin", sys.platform.startswith("linux")
# Wayland doesn't let apps place their own windows, so go through XWayland there.
if LINUX and os.environ.get("DISPLAY"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PySide6.QtCore import QEvent, QLockFile, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QAction, QActionGroup, QColor, QCursor, QFont, QFontMetricsF, QGuiApplication,
                           QImage, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ASPECT, SIDE, TOP = 700 / 875, 50, 74
SIZES = {"Small": 150, "Medium": 230, "Large": 340}
NAP_AFTER = 180  # seconds
POKES = ["hehe", "hi hi", "oh! hello", "that tickles", "*happy noises*", "you're doing great", "boop", "again!"]
IDLE = ["gm", "drink some water?", "nice weather in here", "what are we working on?", "sit up straight ok",
        "i like it here", "*adjusts fez*"]
DROPS = ["wheee", "oof", "do that again", "i'm ok!"]


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class XRect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_short), ("y", ctypes.c_short), ("w", ctypes.c_ushort), ("h", ctypes.c_ushort)]


class XIdle(ctypes.Structure):
    _fields_ = [("window", ctypes.c_ulong), ("state", ctypes.c_int), ("kind", ctypes.c_int),
                ("since", ctypes.c_ulong), ("idle", ctypes.c_ulong), ("mask", ctypes.c_ulong)]


class Desktop:
    """The few things Qt can't do: idle time, and letting clicks through the see-through parts."""

    def __init__(self):
        self.dpy = self.xext = self.xss = self.objc = self.cg = None
        try:
            if MAC:
                self.objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
                self.objc.sel_registerName.restype = ctypes.c_void_p
                self.objc.sel_registerName.argtypes = [ctypes.c_char_p]
                self.cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
                self.cg.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
                self.cg.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
            elif LINUX and QGuiApplication.platformName() == "xcb":
                x = self.x = ctypes.CDLL("libX11.so.6")
                x.XOpenDisplay.restype = ctypes.c_void_p
                x.XDefaultRootWindow.restype = ctypes.c_ulong
                x.XDefaultRootWindow.argtypes = x.XFlush.argtypes = [ctypes.c_void_p]
                self.dpy = x.XOpenDisplay(None)
                self.xext = ctypes.CDLL("libXext.so.6")
                self.xext.XShapeCombineRectangles.argtypes = [
                    ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                    ctypes.POINTER(XRect), ctypes.c_int, ctypes.c_int, ctypes.c_int]
                # XWayland can't see typing in other apps, so idle time is only trusted on real X11
                if os.environ.get("XDG_SESSION_TYPE") != "wayland":
                    self.xss = ctypes.CDLL("libXss.so.1")
                    self.xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XIdle)]
        except OSError:
            pass  # a missing library only loses that one nicety

    def idle(self):
        """Seconds since the last input, or None if it can't be known."""
        if self.cg:
            return self.cg.CGEventSourceSecondsSinceLastEventType(0, 0xFFFFFFFF)
        if self.xss and self.dpy:
            info = XIdle()
            if self.xss.XScreenSaverQueryInfo(self.dpy, self.x.XDefaultRootWindow(self.dpy), ctypes.byref(info)):
                return info.idle / 1000
        return None

    def _send(self, obj, sel, res, *args):
        types = [ctypes.c_void_p, ctypes.c_void_p] + [t for t, _ in args]
        fn = ctypes.CFUNCTYPE(res, *types)(("objc_msgSend", self.objc))
        return fn(obj, self.objc.sel_registerName(sel), *[v for _, v in args])

    def mac_ignore(self, widget, on):
        win = self._send(int(widget.winId()), b"window", ctypes.c_void_p)
        self._send(win, b"setIgnoresMouseEvents:", None, (ctypes.c_bool, on))

    def mac_ignoring(self, widget):
        win = self._send(int(widget.winId()), b"window", ctypes.c_void_p)
        return self._send(win, b"ignoresMouseEvents", ctypes.c_bool)

    def x_shape(self, widget, rects):
        if not (self.xext and self.dpy):
            return False
        arr = (XRect * len(rects))(*[XRect(*r) for r in rects])
        self.xext.XShapeCombineRectangles(self.dpy, int(widget.winId()), 2, 0, 0, arr, len(rects), 0, 0)
        self.x.XFlush(self.dpy)
        return True


class Pet(QWidget):
    def __init__(self, live=True):
        super().__init__()
        self.setWindowTitle("Milady")
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        for a in (Qt.WA_TranslucentBackground, Qt.WA_ShowWithoutActivating, Qt.WA_MacAlwaysShowToolWindow):
            self.setAttribute(a)
        self.desk = Desktop()
        self.src = {n: QImage(os.path.join(HERE, "sprites", n + ".png")) for n in ("open", "half", "closed", "happy")}
        if any(i.isNull() for i in self.src.values()):
            raise SystemExit("sprites are missing")
        self.t = 0.0; self.vx = self.vy = 0.0; self.x_ = self.y_ = 0.0; self.pet_h = 0
        self.blink_at, self.blink_t = 2.0, -1.0
        self.happy_until = self.bubble_until = self.z_at = self.hop_t = 0.0
        self.think_at, self.land, self.target = 5.0, 9.0, 0.0
        self.walking = self.dragging = self.moved = self.asleep = self.manual = False
        self.wander, self.face_to, self.flip = True, 1, 1.0
        self.sx = self.sy = 1.0; self.angle = self.hop = 0.0
        self.last_dx = self.last_dy = 0.0; self.grab_at = None
        self.face, self.bubble, self.bits, self.ignoring, self.shaped = "open", "", [], None, None
        self.build_menu(); self.resize_pet(SIZES["Medium"], first=True)
        self.clock = time.monotonic(); self.idle_at = 0.0
        self.timer = QTimer(self); self.timer.setTimerType(Qt.PreciseTimer); self.timer.timeout.connect(self.tick)
        if live:
            self.timer.start(16)

    # --- geometry
    area = property(lambda s: QRectF(QGuiApplication.primaryScreen().availableGeometry()))
    pet_w = property(lambda s: s.pet_h * ASPECT)
    floor = property(lambda s: s.area.bottom() - s.height())
    min_x = property(lambda s: s.area.left() - SIDE)
    max_x = property(lambda s: s.area.right() - s.width() + SIDE)

    def resize_pet(self, h, first=False):
        mid = self.x_ + self.width() / 2
        self.pet_h = h
        self.setFixedSize(round(self.pet_w + SIDE * 2), h + TOP)
        r = max(1.0, self.devicePixelRatioF(), QGuiApplication.primaryScreen().devicePixelRatio())
        self.pix = {}
        for n, img in self.src.items():
            p = QPixmap.fromImage(img.scaled(round(self.pet_w * r), round(h * r), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            p.setDevicePixelRatio(r); self.pix[n] = p
        self.small = self.src["open"].scaled(round(self.pet_w), h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self.x_ = self.area.right() - self.width() - 60 if first else mid - self.width() / 2
        self.y_ = self.floor; self.vx = self.vy = 0.0; self.walking = False; self.shaped = None
        self.place()

    def place(self):
        self.x_ = clamp(self.x_, self.min_x, self.max_x)
        self.move(round(self.x_), round(self.y_))

    def solid(self, p):
        """Is this window point on her (and not on a see-through part)?"""
        x, y = p.x() - SIDE, p.y() - TOP + self.hop
        if self.flip < 0:
            x = 2 * .56 * self.pet_w - x
        x, y = int(x), int(y)
        return 0 <= x < self.small.width() and 0 <= y < self.small.height() and self.small.pixelColor(x, y).alpha() > 20

    def let_clicks_through(self):
        if MAC and self.desk.objc:
            ig = not (self.dragging or self.solid(self.mapFromGlobal(QCursor.pos())))
            if ig != self.ignoring:
                self.ignoring = ig; self.desk.mac_ignore(self, ig)
        elif LINUX:
            key = (int(self.winId()), self.pet_h, self.flip < 0)
            if key != self.shaped:
                self.shaped = key; r = self.devicePixelRatioF(); rects = []; step = 6
                for y in range(0, self.small.height(), step):
                    xs = [x for x in range(self.small.width()) if self.small.pixelColor(x, y).alpha() > 20]
                    if xs:
                        a, b = xs[0], xs[-1] + 1
                        if self.flip < 0:
                            a, b = 2 * .56 * self.pet_w - b, 2 * .56 * self.pet_w - a
                        rects.append((int((SIDE + a) * r), int((TOP + y) * r), int((b - a) * r), int(math.ceil(step * r))))
                self.desk.x_shape(self, rects)

    # --- talking, hearts, menu
    def say(self, s, secs):
        self.bubble, self.bubble_until = s, self.t + secs

    def emit(self, kind, size, x, y, vx, vy):
        self.bits.append([kind, size, x, y, vx, vy, 1.5])

    def poke(self):
        self.asleep = self.manual = False
        self.happy_until, self.hop_t = self.t + 1.8, .001
        self.say(random.choice(POKES), 2.2)
        for _ in range(6):
            self.emit("heart", random.randint(11, 19), SIDE + self.pet_w * random.random(),
                      TOP + self.pet_h * .3 * random.random(), random.randint(-25, 25), -random.randint(35, 65))

    def build_menu(self):
        m = self.menu = QMenu(self)
        sizes = m.addMenu("Size"); g = QActionGroup(self)
        for name, h in SIZES.items():
            a = sizes.addAction(name); a.setCheckable(True); a.setChecked(name == "Medium"); g.addAction(a)
            a.triggered.connect(lambda _=False, h=h: self.resize_pet(h))
        self.a_wander = m.addAction("Wander around"); self.a_wander.setCheckable(True); self.a_wander.setChecked(True)
        self.a_wander.toggled.connect(self.set_wander)
        self.a_nap = m.addAction("Take a nap"); self.a_nap.triggered.connect(self.toggle_nap)
        self.a_top = m.addAction("Always on top"); self.a_top.setCheckable(True); self.a_top.setChecked(True)
        self.a_top.toggled.connect(self.set_top)
        m.addSeparator()
        self.a_quit = m.addAction("Bye (quit)"); self.a_quit.triggered.connect(QApplication.quit)
        m.aboutToShow.connect(lambda: self.a_nap.setText("Wake up" if self.asleep else "Take a nap"))

    def set_wander(self, on):
        self.wander, self.walking = on, False

    def toggle_nap(self):
        self.asleep = self.manual = not self.asleep; self.walking = False

    def set_top(self, on):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on); self.ignoring = self.shaped = None; self.show()

    # --- mouse
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.grab_at = e.globalPosition(); self.dragging, self.moved, self.walking = True, False, False
            self.last_dx = self.last_dy = 0.0

    def mouseMoveEvent(self, e):
        if not self.dragging:
            return
        d = e.globalPosition() - self.grab_at
        if not self.moved and abs(d.x()) + abs(d.y()) < 5:
            return
        self.moved, self.asleep, self.manual, self.grab_at = True, False, False, e.globalPosition()
        self.x_ += d.x(); self.y_ += d.y()
        self.last_dx = self.last_dx * .6 + d.x() * .4; self.last_dy = self.last_dy * .6 + d.y() * .4
        self.place()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or not self.dragging:
            return
        self.dragging = False
        if self.moved:
            self.vx, self.vy = clamp(self.last_dx * 45, -1400, 1400), clamp(self.last_dy * 45, -1400, 900)
        else:
            self.poke()

    def contextMenuEvent(self, e):
        self.dragging = False; self.menu.popup(e.globalPos())

    # --- animation
    def step(self, dt):
        self.t += dt; t = self.t; fl = self.floor
        air = not self.dragging and self.y_ < fl - .5
        if air or (not self.dragging and self.vy < 0):
            self.vy += 2600 * dt; self.x_ += self.vx * dt; self.y_ += self.vy * dt
            if not self.min_x <= self.x_ <= self.max_x:
                self.vx *= -.5
            if self.y_ >= fl:
                self.y_ = fl
                if self.vy > 350:
                    self.land = 0.0
                    if self.vy > 1000:
                        self.say(random.choice(DROPS), 1.8)
                self.vy = -self.vy * .28 if self.vy > 700 else 0.0
                self.vx = self.vx * .5 if self.vy else 0.0
            self.place()
        elif not self.dragging and self.y_ > fl:
            self.y_ = fl; self.place()
        if not (self.asleep or self.dragging or air) and t > self.think_at:
            self.think_at = t + 5 + random.random() * 9; r = random.random()
            if self.wander and r < .55:
                self.target = clamp(self.x_ + (random.random() - .5) * 900, self.min_x + SIDE, self.max_x - SIDE)
                self.walking = abs(self.target - self.x_) > 40
            elif r < .72:
                self.say(random.choice(IDLE), 3)
        hop, tilt, sq = 0.0, math.sin(t * 1.1) * 1.3, math.sin(t * 2.4) * .009
        if self.walking and not air and not self.dragging:
            d = self.target - self.x_; self.face_to = 1 if d > 0 else -1
            self.x_ += math.copysign(min(abs(d), 75 * dt), d); self.place()
            hop, tilt = abs(math.sin(t * 7)) * self.pet_h * .035, math.sin(t * 7) * 4
            if abs(d) < 1:
                self.walking = False; self.think_at = t + 3 + random.random() * 5
        if self.hop_t > 0:
            self.hop_t += dt; u = self.hop_t / .7
            if u >= 1:
                self.hop_t = 0.0
            else:
                hop = abs(math.sin(u * math.pi * 2)) * self.pet_h * .07 * (1 - u * .4)
        if self.dragging and self.moved:
            tilt, sq = clamp(self.last_dx * 1.6, -16, 16) + math.sin(t * 9) * 2, .03
            self.last_dx *= .93; self.last_dy *= .93
        if self.land < .6:
            self.land += dt; sq -= .16 * math.exp(-self.land * 7) * math.cos(self.land * 22)
        if self.asleep:
            tilt, sq = 5 + math.sin(t * .9), math.sin(t * 1.4) * .016
        self.sy, self.sx = 1 + sq, 1 - sq * .7
        self.flip += (self.face_to - self.flip) * min(1, dt * 12)
        self.angle += (tilt - self.angle) * min(1, dt * 14)
        sink = 0 if self.dragging or air else math.sin(math.radians(abs(self.angle))) * self.pet_w * .4
        self.hop = hop - sink
        f = "open"
        if self.blink_t < 0 and t > self.blink_at:
            self.blink_t = 0.0
        if self.blink_t >= 0:
            self.blink_t += dt; f = "closed" if .05 <= self.blink_t < .13 else "half"
            if self.blink_t > .19:
                self.blink_t, f = -1.0, "open"
                self.blink_at = t + (.15 if random.random() < .2 else 2 + random.random() * 4)
        if self.dragging and self.moved:
            f = "open"
        if t < self.happy_until:
            f = "happy"
        if self.asleep:
            f = "closed"
            if t > self.z_at:
                self.z_at = t + 1.3
                self.emit("z", random.randint(15, 23), SIDE + self.pet_w * .72, TOP + self.pet_h * .05, 12, -30)
        self.face = f
        if self.bubble and t > self.bubble_until:
            self.bubble = ""
        for b in self.bits:
            b[2] += b[4] * dt; b[3] += b[5] * dt; b[6] -= dt
        self.bits = [b for b in self.bits if b[6] > 0]

    def tick(self):
        now = time.monotonic(); dt = min(now - self.clock, .05); self.clock = now
        if not self.manual and now > self.idle_at:
            self.idle_at = now + 1; idle = self.desk.idle()
            if idle is not None:
                if idle > NAP_AFTER and not self.asleep:
                    self.asleep, self.walking = True, False
                elif idle <= NAP_AFTER and self.asleep:
                    self.asleep = False; self.say("oh, you're back!", 2.5)
        self.step(dt); self.let_clicks_through(); self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setCompositionMode(QPainter.CompositionMode_Source); p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.save(); ox = .56 * self.pet_w
        p.translate(SIDE + ox, TOP - self.hop + self.pet_h); p.rotate(self.angle)
        p.scale(self.sx * self.flip, self.sy); p.drawPixmap(QPointF(-ox, -self.pet_h), self.pix[self.face]); p.restore()
        ink = QColor(35, 38, 42)
        for kind, size, x, y, _vx, _vy, life in self.bits:
            p.setOpacity(clamp(life, 0, 1))
            if kind == "z":
                f = QFont(self.font()); f.setPixelSize(size); f.setBold(True); p.setFont(f)
                p.setPen(QColor(120, 150, 215)); p.drawText(QPointF(x, y + size), "z")
            else:
                h = QPainterPath(QPointF(.5, .95))
                h.cubicTo(-.35, .35, .15, -.2, .5, .25); h.cubicTo(.85, -.2, 1.35, .35, .5, .95)
                p.save(); p.translate(x, y); p.scale(size, size); p.fillPath(h, QColor(214, 30, 62)); p.restore()
        p.setOpacity(1)
        if self.bubble:
            f = QFont(self.font()); f.setPixelSize(14); p.setFont(f); m = QFontMetricsF(f)
            w, h = m.horizontalAdvance(self.bubble) + 24, m.height() + 11
            r = QRectF(max(1, (self.width() - w) / 2), max(1, TOP - h - 22), w, h)
            p.setPen(QPen(ink, 1.5)); p.setBrush(Qt.white); p.drawRoundedRect(r, 12, 12)
            p.drawText(r, Qt.AlignCenter, self.bubble)


def selftest(app, shots):
    """Checks used by the build. Prints one line per check; exit code 1 if any fail."""
    fails = []

    def check(name, ok, info=""):
        print(f"{'PASS' if ok else 'FAIL'}: {name} {info}".rstrip(), flush=True)
        if not ok:
            fails.append(name)

    def pump(secs):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            app.processEvents(); time.sleep(.005)

    pet = Pet(live=False); pet.think_at = 1e9; pet.wander = False; pet.show(); pump(.5)
    run = lambda secs: [pet.step(1 / 60) for _ in range(int(secs * 60))]
    snap = lambda n: shots and pet.grab().save(os.path.join(shots, n + ".png"))

    def mouse(kind, pos, buttons=Qt.LeftButton):
        app.sendEvent(pet, QMouseEvent(kind, QPointF(pos), QPointF(pet.mapToGlobal(pos)), Qt.LeftButton, buttons, Qt.NoModifier))

    body = QPointF(SIDE + .56 * pet.pet_w, TOP + .85 * pet.pet_h).toPoint(); corner = QPointF(4, 4).toPoint()
    print("platform", app.platformName(), "scale", pet.devicePixelRatioF(), "area", pet.area.getRect())
    run(1); snap("1_idle"); img = pet.grab().toImage(); r = img.devicePixelRatio()
    check("corner is see-through", img.pixelColor(2, 2).alpha() == 0)
    check("she is drawn", img.pixelColor(int(body.x() * r), int(body.y() * r)).alpha() > 200)
    check("hit test", pet.solid(body) and not pet.solid(corner))
    mouse(QEvent.MouseButtonPress, body); mouse(QEvent.MouseButtonRelease, body, Qt.NoButton); run(.3); snap("2_poke")
    check("click pokes her", pet.face == "happy" and len(pet.bits) == 6 and bool(pet.bubble)); run(3)
    check("bubble and hearts clear", not pet.bubble and not pet.bits)
    x0 = pet.x_; pet.target, pet.walking = x0 - 200, True; run(1.2); snap("3_walk"); run(4)
    check("walks and stops", abs(pet.x_ - x0 + 200) < 1.5 and not pet.walking)
    y0 = pet.y_; mouse(QEvent.MouseButtonPress, body)
    for i in range(1, 11):
        mouse(QEvent.MouseMove, body - QPointF(0, 30).toPoint())
    lifted = y0 - pet.y_; mouse(QEvent.MouseButtonRelease, body, Qt.NoButton)
    check("drag lifts her", lifted > 100, f"({lifted:.0f}px)"); run(5)
    check("falls back to the floor", pet.y_ == pet.floor and pet.vy == 0)
    pet.y_, pet.vx = pet.floor - 300, -9000; run(4); check("hard throw stays on screen", pet.min_x <= pet.x_ <= pet.max_x)
    pump(.3); check("window really is where she is", abs(pet.pos().x() - pet.x_) <= 1 and abs(pet.pos().y() - pet.y_) <= 1, str(pet.pos().toTuple()))
    pet.a_nap.trigger(); run(3); snap("4_sleep"); check("nap", pet.asleep and pet.face == "closed"); pet.a_nap.trigger(); run(2)
    for h in SIZES.values():
        pet.resize_pet(h); run(.3); check(f"size {h} on floor", pet.y_ + pet.height() == pet.area.bottom())
    pet.resize_pet(230); pet.a_top.trigger(); pump(.2); pet.a_top.trigger(); pump(.2); check("always-on-top toggle", pet.isVisible())
    idle = pet.desk.idle(); print("idle seconds:", idle)
    if MAC:
        check("idle time readable", idle is not None and idle >= 0)
        for want in (True, False):
            pet.desk.mac_ignore(pet, want); check(f"click-through set to {want}", pet.desk.mac_ignoring(pet) is want)
    if LINUX:
        check("idle time readable", idle is not None or os.environ.get("XDG_SESSION_TYPE") == "wayland")
        pet.face_to = 1; pet.flip = 1.0; pet.x_ = pet.area.center().x(); pet.place(); pet.let_clicks_through(); pump(.3)
        if shutil.which("xdotool"):  # real clicks through the X server
            for where, want in ((corner, False), (body, True)):
                pet.happy_until = 0; g = pet.mapToGlobal(where)
                env = {k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"}
                subprocess.run(["xdotool", "mousemove", str(g.x()), str(g.y()), "click", "1"], check=True, env=env); pump(.4)
                check(f"real click on {'her' if want else 'empty corner'}", (pet.happy_until > 0) is want)
    n0, pet.clock = pet.t, time.monotonic(); pet.timer.start(16); pump(2)
    check("runs live", pet.t - n0 > 1.5, f"({pet.t - n0:.2f}s in 2s)")
    print("ALL PASSED" if not fails else "FAILED: " + ", ".join(fails), flush=True)
    return bool(fails)


def main():
    app = QApplication(sys.argv); app.setApplicationName("Milady"); app.setQuitOnLastWindowClosed(False)
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest"); return selftest(app, sys.argv[i + 1] if len(sys.argv) > i + 1 else None)
    user = os.getuid() if hasattr(os, "getuid") else "me"
    lock = QLockFile(os.path.join(tempfile.gettempdir(), f"milady-pet-{user}.lock")); lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return 0  # she's already out
    pet = Pet(); pet.show(); pet.say("hi!", 3)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
