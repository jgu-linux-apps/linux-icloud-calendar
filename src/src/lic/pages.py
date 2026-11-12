"""Tasks and Contacts pages + sidebar widgets."""
from __future__ import annotations

from datetime import date, timedelta

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QImage
from PyQt6.QtWidgets import (QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QPushButton, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from . import model
from .dialogs import glyph, _section
from .i18n import tr
from .views import fmt_date_long, fmt_time


# ------------------------------------------------------- sidebar: calendars
class CalendarRow(QWidget):
    toggled = pyqtSignal(str, bool)

    def __init__(self, url, name, color, checked, theme, extra=""):
        super().__init__()
        self.url, self.name, self.color, self.checked, self.theme, self.extra = url, name, color, checked, theme, extra
        self.setFixedHeight(28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(name + (f" — {extra}" if extra else ""))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(self.color)
        r = QRectF(6, (self.height() - 16) / 2, 16, 16)
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.theme.color("hover"))
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 6, 6)
        if self.checked:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(r, 4.5, 4.5)
            pen = QPen(QColor("white"), 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPointF(r.left() + 4, r.center().y()), QPointF(r.left() + 7, r.center().y() + 3),
                            QPointF(r.right() - 3.5, r.top() + 4.5)])
        else:
            p.setPen(QPen(col, 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)
        p.setPen(self.theme.color("text"))
        fm = QFontMetrics(self.font())
        tx = QRectF(30, 0, self.width() - 36, self.height())
        p.drawText(tx, Qt.AlignmentFlag.AlignVCenter, fm.elidedText(self.name, Qt.TextElideMode.ElideRight, int(tx.width())))
        p.end()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mouseReleaseEvent(self, e):
        self.checked = not self.checked
        self.update()
        self.toggled.emit(self.url, self.checked)


# ---------------------------------------------------------------- tasks
class TaskRow(QWidget):
    toggled = pyqtSignal(object, bool)
    opened = pyqtSignal(object)

    def __init__(self, todo, color, theme):
        super().__init__()
        self.todo, self.color, self.theme = todo, color, theme
        self.setMinimumHeight(52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):
        return QSize(400, 56 if self.todo.description or self.todo.due else 44)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.theme
        t = self.todo
        col = QColor(self.color)
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c.color("hover"))
            p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 8, 8)
        cr = QRectF(10, 12, 20, 20)
        p.setPen(QPen(col if not t.completed else col, 1.6))
        p.setBrush(col if t.completed else Qt.BrushStyle.NoBrush)
        p.drawEllipse(cr)
        if t.completed:
            p.setPen(QPen(QColor("white"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPolyline([QPointF(cr.left() + 5.5, cr.center().y()), QPointF(cr.left() + 8.5, cr.center().y() + 3),
                            QPointF(cr.right() - 5, cr.top() + 6)])
        f = QFont(self.font())
        p.setFont(f)
        p.setPen(c.color("faint") if t.completed else c.color("text"))
        prio = "!!! " if t.priority and t.priority <= 4 else "!! " if t.priority == 5 else "! " if t.priority else ""
        fm = QFontMetrics(f)
        x = 42
        if prio:
            p.setPen(QColor("#FF9500"))
            p.drawText(QRectF(x, 8, 40, 20), Qt.AlignmentFlag.AlignVCenter, prio.strip())
            x += fm.horizontalAdvance(prio)
            p.setPen(c.color("faint") if t.completed else c.color("text"))
        p.drawText(QRectF(x, 8, self.width() - x - 10, 20), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(t.summary, Qt.TextElideMode.ElideRight, int(self.width() - x - 10)))
        sub = []
        overdue = False
        if t.due:
            overdue = not t.completed and t.due < model.now_local()
            sub.append(fmt_date_long(t.due.date()) + ("" if t.due_allday else ", " + fmt_time(t.due)))
        if t.description:
            sub.append(t.description.replace("\n", " "))
        if sub:
            fs = QFont(f)
            fs.setPointSizeF(f.pointSizeF() * 0.88)
            p.setFont(fs)
            p.setPen(QColor("#FF3B30") if overdue else c.color("sub"))
            p.drawText(QRectF(42, 28, self.width() - 52, 18), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(fs).elidedText("  ·  ".join(sub), Qt.TextElideMode.ElideRight, int(self.width() - 52)))
        p.setPen(QPen(c.color("grid"), 1))
        p.drawLine(QPointF(42, self.height() - 0.5), QPointF(self.width(), self.height() - 0.5))
        p.end()

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()

    def mouseReleaseEvent(self, e):
        if e.position().x() < 38:
            self.toggled.emit(self.todo, not self.todo.completed)
        else:
            self.opened.emit(self.todo)


class TasksPage(QWidget):
    addRequested = pyqtSignal(str, str)  # list_url, summary
    toggleRequested = pyqtSignal(object, bool)
    openRequested = pyqtSignal(object)

    def __init__(self, store, theme):
        super().__init__()
        self.store, self.theme = store, theme
        self.list_url = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 18, 28, 12)
        lay.setSpacing(8)
        self.head = QLabel()
        self.head.setStyleSheet("font-size: 20pt; font-weight: 800;")
        lay.addWidget(self.head)
        self.count = QLabel()
        self.count.setObjectName("Muted")
        self.count.hide()
        self.add = QLineEdit()
        self.add.setPlaceholderText(tr("new_task"))
        self.add.returnPressed.connect(self._add)
        lay.addWidget(self.add)
        self.show_done = QCheckBox(tr("show_completed"))
        self.show_done.setChecked(store.opt("show_completed", False))
        self.show_done.toggled.connect(lambda v: (store.set_opt("show_completed", v), self.refresh()))
        lay.addWidget(self.show_done, 0, Qt.AlignmentFlag.AlignRight)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.il = QVBoxLayout(self.inner)
        self.il.setContentsMargins(0, 0, 0, 0)
        self.il.setSpacing(0)
        self.scroll.setWidget(self.inner)
        lay.addWidget(self.scroll, 1)
        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        bl = QVBoxLayout(self.banner)
        bl.setContentsMargins(22, 18, 22, 18)
        bt = QLabel(tr("no_task_lists"))
        bt.setStyleSheet("font-weight: 700; font-size: 12pt;")
        bt.setWordWrap(True)
        bi = QLabel(tr("no_task_lists_info"))
        bi.setWordWrap(True)
        bi.setObjectName("Muted")
        bl.addWidget(bt)
        bl.addWidget(bi)
        lay.addWidget(self.banner)
        lay.addStretch(0)

    def set_list(self, url):
        self.list_url = url
        self.refresh()

    def refresh(self):
        lists = self.store.task_lists()
        has = bool(lists)
        for w in (self.head, self.add, self.show_done, self.scroll):
            w.setVisible(has)
        self.banner.setVisible(not has)
        if not has:
            return
        if self.list_url not in [l.url for l in lists]:
            self.list_url = lists[0].url
        cal = self.store.calendars[self.list_url]
        self.head.setText(cal.name)
        self.head.setStyleSheet(f"font-size: 20pt; font-weight: 800; color: {cal.color};")
        self.add.setEnabled(not cal.readonly)
        while self.il.count():
            it = self.il.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        todos = [t for t in self.store.todos() if t.cal_url == self.list_url]
        open_n = sum(1 for t in todos if not t.completed)
        self.count.setText(f"{open_n}")
        if not self.show_done.isChecked():
            todos = [t for t in todos if not t.completed]
        far = model.now_local() + timedelta(days=36500)
        todos.sort(key=lambda t: (t.completed, t.due or far, (t.priority or 10), t.summary.lower()))
        for t in todos:
            r = TaskRow(t, cal.color, self.theme)
            r.toggled.connect(self.toggleRequested)
            r.opened.connect(self.openRequested)
            self.il.addWidget(r)
        if not todos:
            l = QLabel(tr("tasks_empty"))
            l.setObjectName("Muted")
            l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            l.setMinimumHeight(80)
            self.il.addWidget(l)
        self.il.addStretch(1)

    def _add(self):
        s = self.add.text().strip()
        if s and self.list_url:
            self.add.clear()
            self.addRequested.emit(self.list_url, s)


# -------------------------------------------------------------- contacts
def avatar(ct, size, theme):
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addEllipse(QRectF(0, 0, size, size))
    img = None
    if ct.photo:
        img = QImage()
        if not img.loadFromData(ct.photo):
            img = None
    if img is not None:
        p.setClipPath(path)
        side = min(img.width(), img.height())
        src = QRectF((img.width() - side) / 2, (img.height() - side) / 2, side, side)
        p.drawImage(QRectF(0, 0, size, size), img, src)
    else:
        from PyQt6.QtGui import QLinearGradient
        g = QLinearGradient(0, 0, 0, size)
        g.setColorAt(0, QColor("#A5ABB8"))
        g.setColorAt(1, QColor("#858994"))
        p.fillPath(path, g)
        f = QFont()
        f.setPixelSize(int(size * 0.4))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, ct.initials)
    p.end()
    return pm


class ContactsSidebar(QWidget):
    selected = pyqtSignal(object)
    newRequested = pyqtSignal()

    def __init__(self, store, theme):
        super().__init__()
        self.store, self.theme = store, theme
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        h = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText(tr("search_contacts"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        h.addWidget(self.search, 1)
        self.addb = QToolButton()
        self.addb.setToolTip(tr("new_contact"))
        self.addb.clicked.connect(self.newRequested)
        h.addWidget(self.addb)
        lay.addLayout(h)
        self.list = QListWidget()
        self.list.setIconSize(QSize(26, 26))
        self.list.currentItemChanged.connect(self._sel)
        lay.addWidget(self.list, 1)
        self.count = QLabel()
        self.count.setObjectName("Version")
        self.count.hide()
        self.current_uid = None
        self.restyle()

    def restyle(self):
        self.addb.setIcon(glyph("plus", self.theme.c["text"], 18))

    def refresh(self):
        q = self.search.text().strip().lower()
        cts = self.store.contacts()
        if q:
            cts = [c for c in cts if q in (c.fn + " " + c.org + " " + " ".join(v for _, v in c.phones + c.emails)).lower()
                   or q.replace(" ", "") in "".join(v for _, v in c.phones).replace(" ", "")]
        self.list.blockSignals(True)
        self.list.clear()
        letter = None
        sel_item = None
        from PyQt6.QtGui import QIcon
        for c in cts:
            k = (c.last or c.fn or c.org or "#")[:1].upper()
            if not k.isalpha():
                k = "#"
            if k != letter and not q:
                letter = k
                hi = QListWidgetItem(k)
                hi.setFlags(Qt.ItemFlag.NoItemFlags)
                f = hi.font()
                f.setBold(True)
                hi.setFont(f)
                hi.setForeground(self.theme.color("sub"))
                self.list.addItem(hi)
            it = QListWidgetItem(QIcon(avatar(c, 26, self.theme)), c.fn or c.org or "?")
            it.setData(Qt.ItemDataRole.UserRole, c)
            it.setSizeHint(QSize(0, 34))
            self.list.addItem(it)
            if c.uid == self.current_uid:
                sel_item = it
        self.list.blockSignals(False)
        if sel_item:
            self.list.setCurrentItem(sel_item)
        self.count.setText(tr("contacts_count", n=len(self.store.contacts())))

    def _sel(self, it, prev=None):
        if it is None:
            return
        c = it.data(Qt.ItemDataRole.UserRole)
        if c is not None:
            self.current_uid = c.uid
            self.selected.emit(c)


class ContactDetail(QWidget):
    editRequested = pyqtSignal(object)

    def __init__(self, store, theme):
        super().__init__()
        self.store, self.theme = store, theme
        self.contact = None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.lay.addWidget(self.scroll)
        self.show_contact(None)

    def show_contact(self, ct):
        self.contact = ct
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(40, 30, 40, 30)
        v.setSpacing(6)
        if ct is None:
            l = QLabel(tr("no_contact"))
            l.setObjectName("Muted")
            l.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addStretch(1)
            v.addWidget(l)
            v.addStretch(1)
            self.scroll.setWidget(w)
            return
        top = QHBoxLayout()
        av = QLabel()
        av.setPixmap(avatar(ct, 96, self.theme))
        top.addWidget(av)
        nm = QVBoxLayout()
        n = QLabel(ct.fn or ct.org)
        n.setStyleSheet("font-size: 20pt; font-weight: 800;")
        n.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        nm.addStretch(1)
        nm.addWidget(n)
        sub = " · ".join(x for x in (ct.title, ct.org if ct.org != ct.fn else "") if x)
        if sub:
            s = QLabel(sub)
            s.setObjectName("Muted")
            nm.addWidget(s)
        nm.addStretch(1)
        top.addSpacing(14)
        top.addLayout(nm, 1)
        if not getattr(self.store.books.get(ct.book_url), "readonly", False):
            e = QPushButton(tr("edit"))
            e.clicked.connect(lambda: self.editRequested.emit(ct))
            top.addWidget(e, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(top)
        v.addSpacing(16)

        def field(label, value, link=None, icon=None):
            card = QFrame()
            card.setObjectName("Card")
            h = QHBoxLayout(card)
            h.setContentsMargins(14, 8, 10, 8)
            if icon:
                ic = QLabel()
                ic.setPixmap(glyph(icon, self.theme.c["sub"], 18).pixmap(18, 18))
                h.addWidget(ic)
            col = QVBoxLayout()
            col.setSpacing(1)
            lab = QLabel(label)
            lab.setObjectName("Muted")
            lab.setStyleSheet("font-size: 8.5pt;")
            col.addWidget(lab)
            val = QLabel(f"<a href='{link}' style='text-decoration:none'>{_esc(value)}</a>" if link else _esc(value).replace("\n", "<br>"))
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            val.setOpenExternalLinks(True)
            val.setWordWrap(True)
            col.addWidget(val)
            h.addLayout(col, 1)
            cp = QToolButton()
            cp.setText(tr("copy"))
            cp.setStyleSheet("font-size: 8.5pt;")
            cp.clicked.connect(lambda: (QApplication.clipboard().setText(value), cp.setText(tr("copied"))))
            h.addWidget(cp)
            v.addWidget(card)

        def lbl(l):
            k = "lbl_" + l
            from .i18n import _T
            return tr(k) if k in _T else l
        for l, val in ct.phones:
            field(lbl(l), val, "tel:" + val.replace(" ", ""), "phone")
        for l, val in ct.emails:
            field(lbl(l), val, "mailto:" + val, "mail")
        for l, val in ct.addresses:
            field(lbl(l), val, None, "pin")
        if ct.birthday:
            b = ct.birthday
            txt = fmt_date_long(b) if b.year > 1700 else f"{b.day}.{b.month:02d}"
            if b.year > 1700:
                txt = f"{b.day}.{b.month:02d}.{b.year}"
            field(tr("birthday"), txt, None, "cake")
        if ct.note:
            field(tr("notes"), ct.note, None, "note")
        v.addStretch(1)
        self.scroll.setWidget(w)


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
