"""Dialogs and popups."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from PyQt6.QtCore import QDate, QPoint, QPointF, QRectF, QSize, Qt, QTime, pyqtSignal, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen, QPixmap, QGuiApplication
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                             QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QTimeEdit, QToolButton, QVBoxLayout,
                             QWidget, QScrollArea, QApplication, QMessageBox)

from . import model
from .i18n import lang, tr
from .views import fmt_date_long, fmt_time, use_24h, qloc


# ----------------------------------------------------------------- glyphs
def glyph(name, color, size=18):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    s = size
    c = s / 2
    if name == "left":
        p.drawPolyline([QPointF(c + 2.5, c - 5), QPointF(c - 2.5, c), QPointF(c + 2.5, c + 5)])
    elif name == "right":
        p.drawPolyline([QPointF(c - 2.5, c - 5), QPointF(c + 2.5, c), QPointF(c - 2.5, c + 5)])
    elif name == "plus":
        p.drawLine(QPointF(c, c - 6), QPointF(c, c + 6))
        p.drawLine(QPointF(c - 6, c), QPointF(c + 6, c))
    elif name == "mic":
        p.drawRoundedRect(QRectF(c - 2.8, c - 7, 5.6, 9.5), 2.8, 2.8)
        p.drawArc(QRectF(c - 5.5, c - 4.5, 11, 10), 200 * 16, 140 * 16)
        p.drawLine(QPointF(c, c + 5.5), QPointF(c, c + 7.5))
        p.drawLine(QPointF(c - 3, c + 7.5), QPointF(c + 3, c + 7.5))
    elif name == "menu":
        for dy in (-4.5, 0, 4.5):
            p.drawLine(QPointF(c - 6, c + dy), QPointF(c + 6, c + dy))
    elif name == "sync":
        r = QRectF(c - 6, c - 6, 12, 12)
        p.drawArc(r, 30 * 16, 150 * 16)
        p.drawArc(r, 210 * 16, 150 * 16)
        p.drawPolyline([QPointF(c + 6.5, c - 5), QPointF(c + 5.2, c - 1), QPointF(c + 1.5, c - 2.5)])
        p.drawPolyline([QPointF(c - 6.5, c + 5), QPointF(c - 5.2, c + 1), QPointF(c - 1.5, c + 2.5)])
    elif name == "search":
        p.drawEllipse(QRectF(c - 6, c - 6, 9.5, 9.5))
        p.drawLine(QPointF(c + 2.2, c + 2.2), QPointF(c + 6, c + 6))
    elif name == "trash":
        p.drawLine(QPointF(c - 6, c - 4), QPointF(c + 6, c - 4))
        p.drawLine(QPointF(c - 2, c - 6.5), QPointF(c + 2, c - 6.5))
        path = QPainterPath()
        path.moveTo(c - 4.5, c - 4)
        path.lineTo(c - 3.5, c + 6.5)
        path.lineTo(c + 3.5, c + 6.5)
        path.lineTo(c + 4.5, c - 4)
        p.drawPath(path)
    elif name == "close":
        p.drawLine(QPointF(c - 4.5, c - 4.5), QPointF(c + 4.5, c + 4.5))
        p.drawLine(QPointF(c + 4.5, c - 4.5), QPointF(c - 4.5, c + 4.5))
    elif name == "repeat":
        r = QRectF(c - 5, c - 5, 10, 10)
        p.drawArc(r, 60 * 16, 280 * 16)
        p.drawPolyline([QPointF(c + 1, c - 7.5), QPointF(c + 3.5, c - 4.6), QPointF(c + 0.5, c - 2.5)])
    elif name == "bell":
        path = QPainterPath()
        path.moveTo(c - 5.5, c + 3.5)
        path.cubicTo(c - 4, c + 1, c - 5, c - 6, c, c - 6)
        path.cubicTo(c + 5, c - 6, c + 4, c + 1, c + 5.5, c + 3.5)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(c - 1.5, c + 6), QPointF(c + 1.5, c + 6))
    elif name == "pin":
        path = QPainterPath()
        path.moveTo(c, c + 7)
        path.cubicTo(c - 3, c + 2, c - 5.5, c - 0.5, c - 5.5, c - 2)
        path.arcTo(QRectF(c - 5.5, c - 7.5, 11, 11), 180, -180)
        path.cubicTo(c + 5.5, c - 0.5, c + 3, c + 2, c, c + 7)
        p.drawPath(path)
        p.drawEllipse(QPointF(c, c - 2), 1.8, 1.8)
    elif name == "clock":
        p.drawEllipse(QRectF(c - 6.5, c - 6.5, 13, 13))
        p.drawPolyline([QPointF(c, c - 3.5), QPointF(c, c), QPointF(c + 3, c + 1.5)])
    elif name == "note":
        for dy in (-4, 0, 4):
            p.drawLine(QPointF(c - 5.5, c + dy), QPointF(c + (5.5 if dy < 4 else 1.5), c + dy))
    elif name == "phone":
        path = QPainterPath()
        path.addRoundedRect(QRectF(c - 4, c - 7, 8, 14), 2, 2)
        p.drawPath(path)
        p.drawLine(QPointF(c - 1, c + 4.5), QPointF(c + 1, c + 4.5))
    elif name == "mail":
        p.drawRoundedRect(QRectF(c - 6.5, c - 4.5, 13, 9), 1.5, 1.5)
        p.drawPolyline([QPointF(c - 6, c - 3.5), QPointF(c, c + 1), QPointF(c + 6, c - 3.5)])
    elif name == "cake":
        p.drawRoundedRect(QRectF(c - 6, c, 12, 6), 1.5, 1.5)
        p.drawLine(QPointF(c, c - 1), QPointF(c, c - 4))
        p.drawEllipse(QPointF(c, c - 5.8), 1, 1.3)
    elif name == "check":
        p.drawPolyline([QPointF(c - 4.5, c), QPointF(c - 1, c + 3.5), QPointF(c + 5, c - 3.5)])
    p.end()
    return QIcon(pm)


def color_dot(color, size=12):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(1, 1, size - 2, size - 2))
    p.end()
    return QIcon(pm)


def qd(d: date):
    return QDate(d.year, d.month, d.day)


def pyd(q: QDate):
    return date(q.year(), q.month(), q.day())


ALERTS = [-1, 0, 5, 10, 15, 30, 60, 120, 1440, 2880, 10080]


def alert_label(m):
    if m < 0:
        return tr("none")
    if m == 0:
        return tr("at_time")
    if m < 60:
        return tr("min_before", n=m)
    if m == 60:
        return tr("hour_before")
    if m < 1440:
        return tr("hours_before", n=m // 60)
    if m == 1440:
        return tr("day_before")
    if m == 10080:
        return tr("week_before")
    return tr("days_before", n=m // 1440)


REPEATS = [("", "never"), ("DAILY", "daily"), ("WEEKLY", "weekly"), ("MONTHLY", "monthly"), ("YEARLY", "yearly")]


def _date_edit():
    e = QDateEdit()
    e.setCalendarPopup(True)
    e.setDisplayFormat("d MMM yyyy" if lang() == "pl" else "MMM d, yyyy")
    e.setLocale(qloc())
    return e


def _time_edit():
    e = QTimeEdit()
    e.setDisplayFormat("HH:mm" if use_24h() else "h:mm AP")
    e.setMinimumWidth(70)
    return e


# ------------------------------------------------------------------ login
class LoginDialog(QDialog):
    def __init__(self, store, icon, parent=None, message=""):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle(tr("login_title"))
        self.setWindowIcon(icon)
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 22)
        lay.setSpacing(10)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icon.pixmap(64, 64))
        top.addWidget(ic)
        t = QLabel(tr("login_title"))
        t.setObjectName("Big")
        top.addWidget(t, 1)
        lay.addLayout(top)
        self.user = QLineEdit(store.user)
        self.user.setPlaceholderText(tr("apple_id"))
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("xxxx-xxxx-xxxx-xxxx")
        lay.addWidget(QLabel(tr("apple_id")))
        lay.addWidget(self.user)
        lay.addWidget(QLabel(tr("app_password")))
        lay.addWidget(self.pw)
        info = QLabel(tr("login_info"))
        info.setWordWrap(True)
        info.setOpenExternalLinks(True)
        info.setObjectName("Muted")
        lay.addWidget(info)
        priv = QLabel(tr("login_privacy"))
        priv.setWordWrap(True)
        priv.setObjectName("Muted")
        lay.addWidget(priv)
        self.err = QLabel(message)
        self.err.setStyleSheet("color:#FF3B30;")
        self.err.setWordWrap(True)
        self.err.setVisible(bool(message))
        lay.addWidget(self.err)
        b = QHBoxLayout()
        b.addStretch(1)
        self.cancel = QPushButton(tr("cancel"))
        self.ok = QPushButton(tr("sign_in"))
        self.ok.setObjectName("Primary")
        self.ok.setDefault(True)
        b.addWidget(self.cancel)
        b.addWidget(self.ok)
        lay.addLayout(b)
        self.cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self.go)
        (self.pw if store.user else self.user).setFocus()

    def go(self):
        u, p = self.user.text().strip(), self.pw.text().strip().replace(" ", "")
        if not u or not p:
            return
        self.ok.setEnabled(False)
        self.ok.setText(tr("signing_in"))
        self.err.hide()

        def err(e):
            from .dav import AuthError
            self.ok.setEnabled(True)
            self.ok.setText(tr("sign_in"))
            self.err.setText(tr("login_failed") if isinstance(e, AuthError) else tr("conn_failed", e=e))
            self.err.show()
        self.store.sign_in(u, p, self.accept, err)


# ------------------------------------------------------------ event edit
class EventDialog(QDialog):
    def __init__(self, store, parent=None, fields=None, cal_url=None, repeat=None, alarm=-1,
                 editing=False, instance=False, readonly_cal=False):
        super().__init__(parent)
        self.store = store
        self.deleted = False
        self.setWindowTitle(tr("edit_event") if editing else tr("new_event"))
        self.setMinimumWidth(480)
        f = fields or {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        self.title = QLineEdit(f.get("summary", ""))
        self.title.setObjectName("BigEdit")
        self.title.setPlaceholderText(tr("untitled"))
        lay.addWidget(self.title)
        self.location = QLineEdit(f.get("location", ""))
        self.location.setPlaceholderText(tr("location"))
        lay.addWidget(self.location)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(8)
        self.allday = QCheckBox(tr("all_day"))
        self.allday.setChecked(bool(f.get("allday")))
        g.addWidget(self.allday, 0, 1, 1, 2)
        s = f.get("start") or model.now_local().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        e = f.get("end") or s + timedelta(hours=1)
        if f.get("allday"):
            e = e - timedelta(days=1)  # inclusive display
        self.sd, self.st, self.ed, self.et = _date_edit(), _time_edit(), _date_edit(), _time_edit()
        self.sd.setDate(qd(s.date()))
        self.st.setTime(QTime(s.hour, s.minute))
        self.ed.setDate(qd(e.date()))
        self.et.setTime(QTime(e.hour, e.minute))
        g.addWidget(QLabel(tr("starts")), 1, 0)
        g.addWidget(self.sd, 1, 1)
        g.addWidget(self.st, 1, 2)
        g.addWidget(QLabel(tr("ends")), 2, 0)
        g.addWidget(self.ed, 2, 1)
        g.addWidget(self.et, 2, 2)
        self.cal = QComboBox()
        cals = store.writable_calendars()
        for c in cals:
            self.cal.addItem(color_dot(c.color), c.name, c.url)
        cur = cal_url or (store.default_calendar().url if store.default_calendar() else None)
        i = self.cal.findData(cur)
        if i >= 0:
            self.cal.setCurrentIndex(i)
        self.cal.setEnabled(not instance)
        g.addWidget(QLabel(tr("calendar_lbl")), 3, 0)
        g.addWidget(self.cal, 3, 1, 1, 2)
        self.repeat = QComboBox()
        for key, lab in REPEATS:
            self.repeat.addItem(tr(lab), key)
        if repeat == "CUSTOM":
            self.repeat.addItem(tr("custom"), "CUSTOM")
        i = self.repeat.findData(repeat or "")
        self.repeat.setCurrentIndex(max(0, i))
        self.repeat_lbl = QLabel(tr("repeat"))
        g.addWidget(self.repeat_lbl, 4, 0)
        g.addWidget(self.repeat, 4, 1, 1, 2)
        self.repeat.setVisible(not instance)
        self.repeat_lbl.setVisible(not instance)
        self.alert = QComboBox()
        for m in ALERTS:
            self.alert.addItem(alert_label(m), m)
        if alarm not in ALERTS:
            self.alert.addItem(alert_label(alarm), alarm)
        self.alert.setCurrentIndex(max(0, self.alert.findData(alarm)))
        self._alarm0 = alarm if editing else "new"
        self._instance = instance
        self._repeat0 = (repeat or "") if editing else None
        g.addWidget(QLabel(tr("alert")), 5, 0)
        g.addWidget(self.alert, 5, 1, 1, 2)
        g.setColumnStretch(1, 1)
        lay.addLayout(g)
        self.notes = QPlainTextEdit(f.get("description", ""))
        self.notes.setPlaceholderText(tr("notes"))
        self.notes.setFixedHeight(90)
        lay.addWidget(self.notes)
        b = QHBoxLayout()
        if editing:
            d = QPushButton(tr("delete"))
            d.setObjectName("Danger")
            d.clicked.connect(self._delete)
            b.addWidget(d)
        b.addStretch(1)
        c = QPushButton(tr("cancel"))
        c.clicked.connect(self.reject)
        ok = QPushButton(tr("save"))
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self._ok)
        ok.setEnabled(bool(cals))
        b.addWidget(c)
        b.addWidget(ok)
        lay.addLayout(b)
        self._dur = (datetime.combine(pyd(self.ed.date()), self.et.time().toPyTime()) -
                     datetime.combine(pyd(self.sd.date()), self.st.time().toPyTime()))
        self.sd.dateChanged.connect(self._shift)
        self.st.timeChanged.connect(self._shift)
        self.allday.toggled.connect(self._allday)
        self._allday(self.allday.isChecked())
        self.title.setFocus()
        self.title.selectAll()

    def _shift(self, *_):
        s = datetime.combine(pyd(self.sd.date()), self.st.time().toPyTime())
        e = s + self._dur
        for w in (self.ed, self.et):
            w.blockSignals(True)
        self.ed.setDate(qd(e.date()))
        self.et.setTime(QTime(e.hour, e.minute))
        for w in (self.ed, self.et):
            w.blockSignals(False)

    def _allday(self, on):
        self.st.setVisible(not on)
        self.et.setVisible(not on)

    def _delete(self):
        self.deleted = True
        self.accept()

    def _ok(self):
        s = datetime.combine(pyd(self.sd.date()), self.st.time().toPyTime())
        e = datetime.combine(pyd(self.ed.date()), self.et.time().toPyTime())
        if self.allday.isChecked():
            if e.date() < s.date():
                e = s
            e = datetime.combine(e.date() + timedelta(days=1), time(0))
            s = datetime.combine(s.date(), time(0))
        elif e <= s:
            e = s + timedelta(hours=1)
        self.accept()
        self.result_fields = {
            "summary": self.title.text().strip() or tr("untitled"),
            "location": self.location.text().strip(),
            "description": self.notes.toPlainText().strip(),
            "allday": self.allday.isChecked(),
            "start": s.replace(tzinfo=model.LOCAL_TZ), "end": e.replace(tzinfo=model.LOCAL_TZ),
            "alarm": self.alert.currentData() if self.alert.currentData() != self._alarm0 else None,
            "repeat": (self.repeat.currentData() if not self._instance and self.repeat.currentData() != self._repeat0
                       else None),
        }
        self.result_cal = self.cal.currentData()

    def alarm_always(self):
        return self.alert.currentData()


def ask_choice(parent, text, options):
    """Simple button choice dialog -> index or -1."""
    d = QDialog(parent)
    d.setWindowTitle(tr("app"))
    lay = QVBoxLayout(d)
    lay.setContentsMargins(22, 18, 22, 16)
    l = QLabel(text)
    l.setWordWrap(True)
    l.setMinimumWidth(320)
    lay.addWidget(l)
    b = QHBoxLayout()
    b.addStretch(1)
    res = [-1]
    c = QPushButton(tr("cancel"))
    c.clicked.connect(d.reject)
    b.addWidget(c)
    for i, (label, primary) in enumerate(options):
        btn = QPushButton(label)
        if primary:
            btn.setObjectName("Primary")
        btn.clicked.connect(lambda _=False, i=i: (res.__setitem__(0, i), d.accept()))
        b.addWidget(btn)
    lay.addLayout(b)
    d.exec()
    return res[0]


# ---------------------------------------------------------------- popup
class EventPopup(QFrame):
    editRequested = pyqtSignal(object)
    deleteRequested = pyqtSignal(object)

    def __init__(self, occ, store, theme, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.occ = occ
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("Popup")
        outer.addWidget(card)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(7)
        sub = theme.c["sub"]
        top = QHBoxLayout()
        bar = QFrame()
        bar.setFixedSize(4, 24)
        bar.setStyleSheet(f"background:{occ.color}; border-radius:2px;")
        top.addWidget(bar)
        t = QLabel(occ.summary or tr("untitled"))
        t.setWordWrap(True)
        t.setStyleSheet("font-size: 13pt; font-weight: 700;")
        t.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        top.addWidget(t, 1)
        lay.addLayout(top)

        def row(icon, text, selectable=False, link=False):
            h = QHBoxLayout()
            h.setSpacing(8)
            ic = QLabel()
            ic.setPixmap(glyph(icon, sub, 16).pixmap(16, 16))
            ic.setFixedWidth(18)
            ic.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
            h.addWidget(ic)
            l = QLabel(text)
            l.setWordWrap(True)
            l.setMaximumWidth(330)
            if selectable:
                l.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
                l.setOpenExternalLinks(True)
            h.addWidget(l, 1)
            lay.addLayout(h)
        sd, ed = occ.start.date(), (occ.end - timedelta(seconds=1)).date()
        if occ.allday:
            when = fmt_date_long(sd) if sd == ed else f"{fmt_date_long(sd)} –\n{fmt_date_long(ed)}"
        elif sd == ed or occ.end == occ.start:
            when = f"{fmt_date_long(sd)}\n{fmt_time(occ.start)} – {fmt_time(occ.end)}"
        else:
            when = f"{fmt_date_long(sd)} {fmt_time(occ.start)} –\n{fmt_date_long(ed)} {fmt_time(occ.end)}"
        row("clock", when)
        if occ.recurring:
            raw = store.raw(occ.cal_url, occ.href)
            ri = model.rrule_info(store.parsed(occ.href, raw[1])) if raw else ""
            lab = dict(REPEATS).get(ri)
            row("repeat", tr(lab) if lab else tr("custom").split(" (")[0])
        if occ.location:
            loc = occ.location
            url = "https://www.openstreetmap.org/search?query=" + QUrl.toPercentEncoding(loc).data().decode()
            row("pin", f"<a href='{url}'>{_esc(loc)}</a>", selectable=True)
        if occ.kind == "birthday" and occ.description:
            row("cake", occ.description)
        if occ.alarms and occ.kind != "birthday":
            m = int((occ.start - min(occ.alarms)).total_seconds() // 60)
            row("bell", alert_label(m))
        if occ.description and occ.kind != "birthday":
            row("note", _linkify(occ.description), selectable=True)
        cal = store.calendars.get(occ.cal_url)
        cname = cal.name if cal else (tr("birthdays") if occ.kind == "birthday" else "")
        h = QHBoxLayout()
        dot = QLabel()
        dot.setPixmap(color_dot(occ.color, 10).pixmap(10, 10))
        h.addWidget(dot)
        cl = QLabel(cname + (f"  ·  {tr('readonly')}" if occ.readonly and occ.kind != "birthday" else ""))
        cl.setObjectName("Muted")
        h.addWidget(cl, 1)
        if not occ.readonly:
            de = QToolButton()
            de.setIcon(glyph("trash", "#FF3B30", 18))
            de.setToolTip(tr("delete"))
            de.clicked.connect(lambda: (self.close(), self.deleteRequested.emit(occ)))
            h.addWidget(de)
            ed_ = QPushButton(tr("edit"))
            ed_.clicked.connect(lambda: (self.close(), self.editRequested.emit(occ)))
            h.addWidget(ed_)
        lay.addSpacing(4)
        lay.addLayout(h)
        self.setMinimumWidth(300)
        self.setMaximumWidth(400)

    def show_at(self, gp: QPoint):
        self.adjustSize()
        scr = QGuiApplication.screenAt(gp) or QGuiApplication.primaryScreen()
        g = scr.availableGeometry()
        x = gp.x() + 12
        y = gp.y() - 20
        if x + self.width() > g.right():
            x = gp.x() - self.width() - 12
        if y + self.height() > g.bottom():
            y = g.bottom() - self.height() - 8
        self.move(max(g.left(), x), max(g.top(), y))
        self.show()


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _linkify(s):
    import re
    s = _esc(s)
    s = re.sub(r"(https?://[^\s<]+)", r"<a href='\1'>\1</a>", s)
    return s.replace("\n", "<br>")


# ------------------------------------------------------------------ todo
class TodoDialog(QDialog):
    def __init__(self, store, parent=None, todo=None, list_url=None):
        super().__init__(parent)
        self.setWindowTitle(tr("edit_task") if todo else tr("new_task").rstrip("…"))
        self.setMinimumWidth(420)
        self.deleted = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        self.title = QLineEdit(todo.summary if todo else "")
        self.title.setObjectName("BigEdit")
        lay.addWidget(self.title)
        g = QGridLayout()
        self.has_due = QCheckBox(tr("due"))
        self.dd, self.dt = _date_edit(), _time_edit()
        due = todo.due if todo and todo.due else model.now_local().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        self.has_due.setChecked(bool(todo and todo.due))
        self.dd.setDate(qd(due.date()))
        self.dt.setTime(QTime(due.hour, due.minute))
        self.allday = QCheckBox(tr("all_day"))
        self.allday.setChecked(bool(todo and todo.due_allday))
        g.addWidget(self.has_due, 0, 0)
        g.addWidget(self.dd, 0, 1)
        g.addWidget(self.dt, 0, 2)
        g.addWidget(self.allday, 1, 1)
        self.prio = QComboBox()
        for v, k in ((0, "prio_none"), (9, "prio_low"), (5, "prio_med"), (1, "prio_high")):
            self.prio.addItem(tr(k), v)
        if todo:
            pv = 0 if not todo.priority else (1 if todo.priority <= 4 else 5 if todo.priority == 5 else 9)
            self.prio.setCurrentIndex(max(0, self.prio.findData(pv)))
        g.addWidget(QLabel(tr("priority")), 2, 0)
        g.addWidget(self.prio, 2, 1, 1, 2)
        g.setColumnStretch(1, 1)
        lay.addLayout(g)
        self.notes = QPlainTextEdit(todo.description if todo else "")
        self.notes.setPlaceholderText(tr("notes"))
        self.notes.setFixedHeight(80)
        lay.addWidget(self.notes)
        b = QHBoxLayout()
        if todo:
            d = QPushButton(tr("delete"))
            d.setObjectName("Danger")
            d.clicked.connect(lambda: (setattr(self, "deleted", True), self.accept()))
            b.addWidget(d)
        b.addStretch(1)
        c = QPushButton(tr("cancel"))
        c.clicked.connect(self.reject)
        ok = QPushButton(tr("save"))
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        b.addWidget(c)
        b.addWidget(ok)
        lay.addLayout(b)

        def upd():
            on = self.has_due.isChecked()
            self.dd.setEnabled(on)
            self.dt.setEnabled(on and not self.allday.isChecked())
            self.allday.setEnabled(on)
        self.has_due.toggled.connect(upd)
        self.allday.toggled.connect(upd)
        upd()

    def values(self):
        due = None
        if self.has_due.isChecked():
            due = datetime.combine(pyd(self.dd.date()), self.dt.time().toPyTime() if not self.allday.isChecked() else time(0),
                                   model.LOCAL_TZ)
        return dict(summary=self.title.text().strip() or "—", due=due, due_allday=self.allday.isChecked(),
                    description=self.notes.toPlainText().strip(), priority=self.prio.currentData())


# --------------------------------------------------------------- contact
class _Rows(QWidget):
    def __init__(self, labels, items, placeholder, add_text):
        super().__init__()
        self.labels = labels
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(6)
        self.rows = []
        self.placeholder = placeholder
        for lab, val in items:
            self.add(lab, val)
        self.addbtn = QPushButton(add_text)
        self.addbtn.clicked.connect(lambda: self.add(labels[0], ""))
        self.lay.addWidget(self.addbtn, 0, Qt.AlignmentFlag.AlignLeft)

    def add(self, lab, val):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        cb = QComboBox()
        labs = list(self.labels)
        if lab not in labs:
            labs.append(lab)
        for l in labs:
            cb.addItem(tr("lbl_" + l) if ("lbl_" + l) in _labels_known() else l, l)
        cb.setCurrentIndex(labs.index(lab))
        cb.setFixedWidth(110)
        e = QLineEdit(val)
        e.setPlaceholderText(self.placeholder)
        rm = QToolButton()
        rm.setIcon(glyph("close", "#8E8E93", 14))
        h.addWidget(cb)
        h.addWidget(e, 1)
        h.addWidget(rm)
        row = (w, cb, e)
        self.rows.append(row)
        rm.clicked.connect(lambda: (self.rows.remove(row), w.deleteLater()))
        self.lay.insertWidget(len(self.rows) - 1, w)
        if not val:
            e.setFocus()

    def values(self):
        return [(cb.currentData(), e.text().strip()) for w, cb, e in self.rows if e.text().strip()]


def _labels_known():
    from .i18n import _T
    return _T


class ContactDialog(QDialog):
    def __init__(self, store, parent=None, contact=None):
        super().__init__(parent)
        from .contacts import EMAIL_LABELS, PHONE_LABELS
        self.setWindowTitle(tr("edit_contact") if contact else tr("new_contact"))
        self.setMinimumWidth(460)
        self.deleted = False
        ct = contact
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        g = QGridLayout()
        g.setVerticalSpacing(8)
        self.first = QLineEdit(ct.first if ct else "")
        self.last = QLineEdit(ct.last if ct else "")
        self.org = QLineEdit(ct.org if ct else "")
        self.jt = QLineEdit(ct.title if ct else "")
        for i, (lab, w) in enumerate(((tr("first_name"), self.first), (tr("last_name"), self.last),
                                      (tr("company"), self.org), (tr("job_title"), self.jt))):
            w.setPlaceholderText(lab)
            g.addWidget(QLabel(lab), i, 0)
            g.addWidget(w, i, 1)
        lay.addLayout(g)
        lay.addWidget(_section(tr("phone")))
        self.phones = _Rows(PHONE_LABELS, ct.phones if ct else [], "+48 …", tr("add_phone"))
        lay.addWidget(self.phones)
        lay.addWidget(_section(tr("email")))
        self.emails = _Rows(EMAIL_LABELS, ct.emails if ct else [], "name@example.com", tr("add_email"))
        lay.addWidget(self.emails)
        h = QHBoxLayout()
        self.has_bday = QCheckBox(tr("birthday"))
        self.bday = _date_edit()
        self.bday.setDisplayFormat("d MMM yyyy" if lang() == "pl" else "MMM d, yyyy")
        b = ct.birthday if ct and ct.birthday else date(1990, 1, 1)
        self.bday.setDate(qd(b))
        self.has_bday.setChecked(bool(ct and ct.birthday))
        self.bday.setEnabled(self.has_bday.isChecked())
        self.has_bday.toggled.connect(self.bday.setEnabled)
        h.addWidget(self.has_bday)
        h.addWidget(self.bday, 1)
        lay.addLayout(h)
        self.note = QPlainTextEdit(ct.note if ct else "")
        self.note.setPlaceholderText(tr("notes"))
        self.note.setFixedHeight(70)
        lay.addWidget(self.note)
        bl = QHBoxLayout()
        if ct:
            d = QPushButton(tr("delete"))
            d.setObjectName("Danger")
            d.clicked.connect(lambda: (setattr(self, "deleted", True), self.accept()))
            bl.addWidget(d)
        bl.addStretch(1)
        c = QPushButton(tr("cancel"))
        c.clicked.connect(self.reject)
        ok = QPushButton(tr("save"))
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        bl.addWidget(c)
        bl.addWidget(ok)
        lay.addLayout(bl)
        self._orig = (ct.phones if ct else [], ct.emails if ct else [])

    def values(self):
        ph, em = self.phones.values(), self.emails.values()
        return dict(first=self.first.text().strip(), last=self.last.text().strip(), org=self.org.text().strip(),
                    title=self.jt.text().strip(),
                    phones=ph if ph != list(self._orig[0]) else None,
                    emails=em if em != list(self._orig[1]) else None,
                    note=self.note.toPlainText().strip(),
                    birthday=pyd(self.bday.date()) if self.has_bday.isChecked() else None)


def _section(text):
    l = QLabel(text.upper())
    l.setObjectName("Section")
    return l
