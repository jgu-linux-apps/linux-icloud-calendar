"""Custom painted calendar views: month, week/day time grid, agenda list."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal, QTimer, QSize, QLocale
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QCursor
from PyQt6.QtWidgets import QScrollArea, QVBoxLayout, QWidget, QFrame

from . import model
from .i18n import lang, tr

HOUR_H = 52
GUTTER = 58
SNAP = 15


# --------------------------------------------------------------- formatting
def qloc():
    return QLocale(QLocale.Language.Polish if lang() == "pl" else QLocale.Language.English,
                   QLocale.Country.Poland if lang() == "pl" else QLocale.Country.UnitedStates)


def use_24h():
    if lang() == "pl":
        return True
    fmt = QLocale.system().timeFormat(QLocale.FormatType.ShortFormat)
    return "AP" not in fmt.upper()


def fmt_time(dt: datetime, short=False):
    if use_24h():
        return dt.strftime("%H:%M")
    h = dt.hour % 12 or 12
    ap = "AM" if dt.hour < 12 else "PM"
    if short and dt.minute == 0:
        return f"{h} {ap}"
    return f"{h}:{dt.minute:02d} {ap}"


def fmt_hour(h):
    if use_24h():
        return f"{h:02d}:00"
    return f"{h % 12 or 12} {'AM' if h < 12 else 'PM'}"


def month_name(m, standalone=True):
    loc = qloc()
    n = loc.standaloneMonthName(m) if standalone else loc.monthName(m)
    return n[:1].upper() + n[1:]


def day_name(d: date, short=True):
    n = qloc().dayName(d.isoweekday(), QLocale.FormatType.ShortFormat if short else QLocale.FormatType.LongFormat)
    n = n.rstrip(".")
    return n[:1].upper() + n[1:]


def fmt_date_long(d: date):
    return f"{day_name(d, False)}, {d.day} {qloc().monthName(d.month, QLocale.FormatType.LongFormat)} {d.year}" \
        if lang() == "pl" else f"{day_name(d, False)}, {month_name(d.month)} {d.day}, {d.year}"


def first_weekday():
    if lang() == "pl":
        return 1
    return QLocale.system().firstDayOfWeek().value


def week_start(d: date):
    fw = first_weekday()  # 1=Mon .. 7=Sun
    return d - timedelta(days=(d.isoweekday() - fw) % 7)


def day_start(d: date) -> datetime:
    return datetime.combine(d, time(0, 0), model.LOCAL_TZ)


def ev_colors(theme, color: str):
    base = QColor(color)
    if theme.dark:
        fill = QColor(base)
        fill.setAlphaF(0.30)
        text = base.lighter(150)
        if text.lightness() < 160:
            text = QColor("#F5F5F7")
    else:
        fill = QColor(base)
        fill.setAlphaF(0.16)
        text = base.darker(170)
    return base, fill, text


def is_span(o):
    return o.allday or (o.end - o.start) >= timedelta(hours=24)


def occ_days(o):
    """Dates covered by an occurrence (end exclusive)."""
    s = o.start.date()
    e = (o.end - timedelta(seconds=1)).date() if o.end > o.start else s
    return s, max(s, e)


class _Base(QWidget):
    eventClicked = pyqtSignal(object, object)  # occ, QPoint global
    eventDoubleClicked = pyqtSignal(object)
    createRequested = pyqtSignal(object, object, bool)  # start, end, allday
    eventMoved = pyqtSignal(object, object, object)  # occ, new start, new end
    dateActivated = pyqtSignal(object)  # go to day view
    navigate = pyqtSignal(int)

    def __init__(self, store, theme, parent=None):
        super().__init__(parent)
        self.store, self.theme = store, theme
        self.setMouseTracking(True)
        self.hits = []
        self.selected_occ_key = None

    def hit(self, pos):
        for r, o in reversed(self.hits):
            if r.contains(QPointF(pos)):
                return r, o
        return None, None


# =================================================================== month
class MonthView(_Base):
    dateSelected = pyqtSignal(object)

    def __init__(self, store, theme, parent=None):
        super().__init__(store, theme, parent)
        self.anchor = date.today().replace(day=1)
        self.selected = date.today()
        self.more_hits = []
        self._press = None
        self._drag = None
        self._drop_day = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_month(self, d: date):
        self.anchor = d.replace(day=1)
        self.update()

    def grid_start(self):
        return week_start(self.anchor)

    def range(self):
        s = self.grid_start()
        return day_start(s), day_start(s + timedelta(days=42))

    def _geom(self):
        head = 28
        w, h = self.width(), self.height() - head
        return head, w / 7.0, h / 6.0

    def day_at(self, pos):
        head, cw, ch = self._geom()
        if pos.y() < head:
            return None
        c = min(6, max(0, int(pos.x() // cw)))
        r = min(5, max(0, int((pos.y() - head) // ch)))
        return self.grid_start() + timedelta(days=r * 7 + c)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.theme
        p.fillRect(self.rect(), c.color("bg"))
        head, cw, ch = self._geom()
        gs = self.grid_start()
        today = date.today()
        f = self.font()
        # header
        fh = QFont(f)
        fh.setPointSizeF(f.pointSizeF() * 0.92)
        fh.setBold(True)
        p.setFont(fh)
        for i in range(7):
            d = gs + timedelta(days=i)
            p.setPen(c.color("sub"))
            p.drawText(QRectF(i * cw + 8, 0, cw - 16, head), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       day_name(d).upper())
        # cells
        grid_pen = QPen(c.color("grid"))
        grid_pen.setWidthF(1)
        for r in range(6):
            for i in range(7):
                d = gs + timedelta(days=r * 7 + i)
                rect = QRectF(i * cw, head + r * ch, cw, ch)
                if d.month != self.anchor.month:
                    p.fillRect(rect, c.color("other"))
                if d.isoweekday() in (6, 7) and d.month == self.anchor.month:
                    p.fillRect(rect, c.color("grid2") if not c.dark else c.color("other"))
                if self._drag and self._drop_day == d:
                    hl = QColor(c.c["sel"])
                    hl.setAlphaF(0.12)
                    p.fillRect(rect, hl)
        p.setPen(grid_pen)
        p.drawLine(QPointF(0, head - 0.5), QPointF(self.width(), head - 0.5))
        for r in range(1, 6):
            y = head + r * ch
            p.drawLine(QPointF(0, y), QPointF(self.width(), y))
        for i in range(1, 7):
            x = i * cw
            p.drawLine(QPointF(x, head), QPointF(x, self.height()))
        # day numbers
        fn = QFont(f)
        fn.setPointSizeF(f.pointSizeF() * 1.02)
        for r in range(6):
            for i in range(7):
                d = gs + timedelta(days=r * 7 + i)
                x, y = i * cw, head + r * ch
                label = str(d.day)
                if d.day == 1:
                    label = f"{qloc().monthName(d.month, QLocale.FormatType.ShortFormat).rstrip('.')} {d.day}" \
                        if lang() != "pl" else f"{d.day} {qloc().monthName(d.month, QLocale.FormatType.ShortFormat).rstrip('.')}"
                fn.setBold(d == today or d.day == 1)
                p.setFont(fn)
                fm = QFontMetrics(fn)
                tw = fm.horizontalAdvance(label)
                tr_ = QRectF(x + cw - tw - 12, y + 4, tw + 6, 20)
                if d == today:
                    pill = QRectF(x + cw - max(tw + 12, 24) - 6, y + 3, max(tw + 12, 24), 22)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(self.theme.today_color())
                    p.drawRoundedRect(pill, 11, 11)
                    p.setPen(QColor("white"))
                    p.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)
                    continue
                if d == self.selected:
                    pill = QRectF(x + cw - max(tw + 12, 24) - 6, y + 3, max(tw + 12, 24), 22)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(c.color("grid"))
                    p.drawRoundedRect(pill, 11, 11)
                    p.setPen(c.color("text"))
                    p.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)
                    continue
                p.setPen(c.color("text") if d.month == self.anchor.month else c.color("faint"))
                p.drawText(tr_, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
        # events
        self.hits, self.more_hits = [], []
        s, e = self.range()
        occs = self.store.occurrences(s, e)
        fe = QFont(f)
        fe.setPointSizeF(f.pointSizeF() * 0.9)
        p.setFont(fe)
        fm = QFontMetrics(fe)
        lh = max(17, fm.height() + 3)
        top_pad = 28
        max_lines = max(1, int((ch - top_pad - 2) // lh))
        for r in range(6):
            wk0 = gs + timedelta(days=r * 7)
            wk1 = wk0 + timedelta(days=6)
            spans, singles = [], {i: [] for i in range(7)}
            for o in occs:
                a, b = occ_days(o)
                if b < wk0 or a > wk1:
                    continue
                if o.allday or a != b:
                    spans.append((max(a, wk0), min(b, wk1), o, a < wk0, b > wk1))
                else:
                    singles[(a - wk0).days].append(o)
            spans.sort(key=lambda t: (t[0], -(t[1] - t[0]).days))
            lanes = []  # list of list of (a,b)
            placed = []
            for a, b, o, cl, cr in spans:
                li = 0
                while True:
                    if li >= len(lanes):
                        lanes.append([])
                    if all(b < x or a > y for x, y in lanes[li]):
                        lanes[li].append((a, b))
                        break
                    li += 1
                placed.append((li, a, b, o, cl, cr))
            used = {i: [] for i in range(7)}
            for li, a, b, o, cl, cr in placed:
                for k in range((a - wk0).days, (b - wk0).days + 1):
                    used[k].append(li)
            y0 = head + r * ch + top_pad
            # how many lines each day can show
            hidden = {i: 0 for i in range(7)}
            for i in range(7):
                total = (max(used[i]) + 1 if used[i] else 0) + len(singles[i])
                if total > max_lines:
                    hidden[i] = total - (max_lines - 1)
            for li, a, b, o, cl, cr in placed:
                i0, i1 = (a - wk0).days, (b - wk0).days
                if li >= max_lines - (1 if any(hidden[k] for k in range(i0, i1 + 1)) else 0):
                    continue
                rect = QRectF(i0 * cw + (2 if cl else 4), y0 + li * lh, (i1 - i0 + 1) * cw - (2 if cl else 4) - (2 if cr else 4), lh - 2)
                base, fill, text = ev_colors(c, o.color)
                p.setPen(Qt.PenStyle.NoPen)
                sel = self.selected_occ_key == o.key
                p.setBrush(base if sel else fill)
                p.drawRoundedRect(rect, 4, 4)
                p.setPen(QColor("white") if sel else text)
                p.drawText(rect.adjusted(6, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter,
                           fm.elidedText(o.summary or tr("untitled"), Qt.TextElideMode.ElideRight, int(rect.width() - 10)))
                self.hits.append((rect, o))
            for i in range(7):
                start_line = (max(used[i]) + 1) if used[i] else 0
                avail = max_lines - start_line - (1 if hidden[i] else 0)
                shown = singles[i][:max(0, avail)]
                for k, o in enumerate(shown):
                    rect = QRectF(i * cw + 4, y0 + (start_line + k) * lh, cw - 8, lh - 2)
                    base, fill, text = ev_colors(c, o.color)
                    sel = self.selected_occ_key == o.key
                    if sel:
                        p.setPen(Qt.PenStyle.NoPen)
                        p.setBrush(base)
                        p.drawRoundedRect(rect, 4, 4)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("white") if sel else base)
                    p.drawEllipse(QRectF(rect.left() + 4, rect.center().y() - 3.5, 7, 7))
                    tstr = fmt_time(o.start, True)
                    p.setPen(QColor("white") if sel else c.color("sub"))
                    tw = fm.horizontalAdvance(tstr)
                    p.drawText(QRectF(rect.right() - tw - 4, rect.top(), tw + 2, rect.height()),
                               Qt.AlignmentFlag.AlignVCenter, tstr)
                    p.setPen(QColor("white") if sel else c.color("text"))
                    p.drawText(QRectF(rect.left() + 15, rect.top(), rect.width() - tw - 24, rect.height()),
                               Qt.AlignmentFlag.AlignVCenter,
                               fm.elidedText(o.summary or tr("untitled"), Qt.TextElideMode.ElideRight, int(rect.width() - tw - 26)))
                    self.hits.append((rect, o))
                n_hidden = len(singles[i]) - len(shown) + sum(
                    1 for li, a, b, o, cl, cr in placed
                    if (a - wk0).days <= i <= (b - wk0).days and li >= max_lines - (1 if hidden[i] else 0))
                if n_hidden > 0:
                    rect = QRectF(i * cw + 6, y0 + (max_lines - 1) * lh, cw - 12, lh - 2)
                    p.setPen(c.color("sub"))
                    fb = QFont(fe)
                    fb.setBold(True)
                    p.setFont(fb)
                    p.drawText(rect, Qt.AlignmentFlag.AlignVCenter, tr("more", n=n_hidden))
                    p.setFont(fe)
                    self.more_hits.append((rect, wk0 + timedelta(days=i)))
        p.end()

    # interaction
    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() != Qt.MouseButton.LeftButton:
            return
        r, o = self.hit(e.position())
        self._press = (e.position(), o)
        for rect, d in self.more_hits:
            if rect.contains(e.position()):
                self.dateActivated.emit(d)
                self._press = None
                return
        if o is None:
            d = self.day_at(e.position())
            if d:
                self.selected = d
                self.selected_occ_key = None
                self.dateSelected.emit(d)
                self.update()

    def mouseMoveEvent(self, e):
        if self._press and self._press[1] is not None and not self._press[1].readonly:
            if (e.position() - self._press[0]).manhattanLength() > 6:
                self._drag = self._press[1]
                self._drop_day = self.day_at(e.position())
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()
                return
        r, o = self.hit(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if o else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, e):
        press, self._press = self._press, None
        if self._drag:
            o, d = self._drag, self.day_at(e.position())
            self._drag = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            if d and d != o.start.date():
                delta = timedelta(days=(d - o.start.date()).days)
                self.eventMoved.emit(o, o.start + delta, o.end + delta)
            self.update()
            return
        if press and press[1] is not None:
            o = press[1]
            self.selected_occ_key = o.key
            self.update()
            self.eventClicked.emit(o, e.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, e):
        r, o = self.hit(e.position())
        if o is not None:
            self.eventDoubleClicked.emit(o)
            return
        d = self.day_at(e.position())
        if d:
            s = day_start(d).replace(hour=9)
            self.createRequested.emit(s, s + timedelta(hours=1), False)

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if abs(dy) >= 60:
            self.navigate.emit(-1 if dy > 0 else 1)


# ============================================================== time grid
def _layout_columns(items):
    """items: list of (start_min, end_min, occ) -> list of (col, ncols, item)."""
    items = sorted(items, key=lambda t: (t[0], -t[1]))
    out, cluster, cols, cl_end = [], [], [], -1

    def flush():
        n = len(cols)
        for col, it in cluster:
            out.append((col, n, it))
    for it in items:
        s, e, o = it
        if s >= cl_end and cluster:
            flush()
            cluster, cols = [], []
        placed = False
        for ci, last in enumerate(cols):
            if last <= s:
                cols[ci] = e
                cluster.append((ci, it))
                placed = True
                break
        if not placed:
            cols.append(e)
            cluster.append((len(cols) - 1, it))
        cl_end = max(cl_end, e)
    if cluster:
        flush()
    return out


class _GridBody(_Base):
    def __init__(self, owner):
        super().__init__(owner.store, owner.theme, owner)
        self.owner = owner
        self.setMinimumHeight(HOUR_H * 24 + 1)
        self._mode = None
        self._press = None
        self._sel = None  # (day_index, start_min, end_min)
        self._ghost = None  # (occ, day_idx, start_min, end_min)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update)
        self.timer.start(60_000)

    def col_w(self):
        return (self.width() - GUTTER) / max(1, self.owner.ndays)

    def pos_to(self, pos):
        cw = self.col_w()
        di = int((pos.x() - GUTTER) // cw)
        di = min(self.owner.ndays - 1, max(0, di))
        mins = max(0, min(24 * 60, pos.y() / HOUR_H * 60))
        return di, mins

    @staticmethod
    def snap(m):
        return int(round(m / SNAP) * SNAP)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.theme
        p.fillRect(self.rect(), c.color("bg"))
        cw = self.col_w()
        d0 = self.owner.start
        today = date.today()
        f = self.font()
        fs = QFont(f)
        fs.setPointSizeF(f.pointSizeF() * 0.82)
        for i in range(self.owner.ndays):
            d = d0 + timedelta(days=i)
            if d.isoweekday() in (6, 7):
                p.fillRect(QRectF(GUTTER + i * cw, 0, cw, self.height()), c.color("other"))
        # hour lines
        for h in range(25):
            y = h * HOUR_H
            p.setPen(QPen(c.color("grid"), 1))
            p.drawLine(QPointF(GUTTER - 6, y + 0.5), QPointF(self.width(), y + 0.5))
            nowm = model.now_local()
            near_now = (d0 <= today < d0 + timedelta(days=self.owner.ndays)) and abs(nowm.hour * 60 + nowm.minute - h * 60) < 14
            if 0 < h < 24 and not near_now:
                p.setFont(fs)
                p.setPen(c.color("sub"))
                p.drawText(QRectF(0, y - 9, GUTTER - 10, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, fmt_hour(h))
            pen = QPen(c.color("grid2"), 1, Qt.PenStyle.DotLine)
            p.setPen(pen)
            p.drawLine(QPointF(GUTTER, y + HOUR_H / 2 + 0.5), QPointF(self.width(), y + HOUR_H / 2 + 0.5))
        p.setPen(QPen(c.color("grid"), 1))
        for i in range(self.owner.ndays + 1):
            x = GUTTER + i * cw
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        # events
        self.hits = []
        s, e = day_start(d0), day_start(d0 + timedelta(days=self.owner.ndays))
        occs = [o for o in self.store.occurrences(s, e) if not is_span(o)]
        fe = QFont(f)
        fe.setPointSizeF(f.pointSizeF() * 0.88)
        fb = QFont(fe)
        fb.setBold(True)
        fm, fmb = QFontMetrics(fe), QFontMetrics(fb)
        for i in range(self.owner.ndays):
            d = d0 + timedelta(days=i)
            ds = day_start(d)
            items = []
            for o in occs:
                if self._ghost and o.key == self._ghost[0].key:
                    continue
                st = max(o.start, ds)
                en = min(o.end, ds + timedelta(days=1))
                if en <= ds or st >= ds + timedelta(days=1) or (o.start == o.end and not (ds <= o.start < ds + timedelta(days=1))):
                    continue
                sm = (st - ds).total_seconds() / 60
                em = max(sm + 20, (en - ds).total_seconds() / 60)
                items.append((sm, em, o))
            for col, n, (sm, em, o) in _layout_columns(items):
                w = (cw - 6) / n
                rect = QRectF(GUTTER + i * cw + 2 + col * w, sm / 60 * HOUR_H + 1, w - 2, (em - sm) / 60 * HOUR_H - 2)
                self._draw_block(p, rect, o, fe, fb, fm, fmb)
                self.hits.append((rect, o))
        if self._ghost:
            o, di, sm, em = self._ghost
            rect = QRectF(GUTTER + di * cw + 2, sm / 60 * HOUR_H + 1, cw - 6, (em - sm) / 60 * HOUR_H - 2)
            self._draw_block(p, rect, o, fe, fb, fm, fmb, ghost=(sm, em))
        if self._sel:
            di, a, b = self._sel
            a, b = min(a, b), max(a, b)
            rect = QRectF(GUTTER + di * cw + 2, a / 60 * HOUR_H + 1, cw - 6, max(SNAP, b - a) / 60 * HOUR_H - 2)
            col = QColor(c.c["sel"])
            col.setAlphaF(0.22)
            p.setPen(QPen(QColor(c.c["sel"]), 1))
            p.setBrush(col)
            p.drawRoundedRect(rect, 5, 5)
            p.setFont(fb)
            p.setPen(c.color("text"))
            base = day_start(d0 + timedelta(days=di))
            p.drawText(rect.adjusted(6, 3, -4, 0), Qt.AlignmentFlag.AlignTop,
                       f"{fmt_time(base + timedelta(minutes=a))} – {fmt_time(base + timedelta(minutes=max(a + SNAP, b)))}")
        # now line
        now = model.now_local()
        if d0 <= today < d0 + timedelta(days=self.owner.ndays):
            i = (today - d0).days
            y = (now.hour * 60 + now.minute) / 60 * HOUR_H
            red = self.theme.today_color()
            p.setPen(QPen(red, 1.6))
            p.drawLine(QPointF(GUTTER + i * cw, y), QPointF(GUTTER + (i + 1) * cw, y))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(red)
            p.drawEllipse(QPointF(GUTTER + i * cw, y), 4.5, 4.5)
            p.setFont(fs)
            lbl = fmt_time(now)
            p.setPen(red)
            p.drawText(QRectF(0, y - 9, GUTTER - 10, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, lbl)
        p.end()

    def _draw_block(self, p, rect, o, fe, fb, fm, fmb, ghost=None):
        c = self.theme
        base, fill, text = ev_colors(c, o.color)
        sel = self.selected_occ_key == o.key or ghost is not None
        path = QPainterPath()
        path.addRoundedRect(rect, 5, 5)
        if ghost is None:
            p.fillPath(path, c.color("bg"))
        p.fillPath(path, base if sel else fill)
        p.save()
        p.setClipPath(path)
        p.fillRect(QRectF(rect.left(), rect.top(), 3.5, rect.height()), base if not sel else base.darker(130))
        p.restore()
        tc = QColor("white") if sel else text
        x, w = rect.left() + 8, rect.width() - 11
        y = rect.top() + 3
        p.setFont(fb)
        p.setPen(tc)
        lines = []
        if ghost:
            dsm = ghost
            ds = o.start.replace(hour=0, minute=0)
            t = f"{fmt_time(ds + timedelta(minutes=dsm[0]))} – {fmt_time(ds + timedelta(minutes=dsm[1]))}"
        else:
            t = fmt_time(o.start)
        if rect.height() < fmb.height() * 2 + 4:
            p.drawText(QRectF(x, rect.top(), w, rect.height()), Qt.AlignmentFlag.AlignVCenter,
                       fmb.elidedText(f"{o.summary or tr('untitled')}  ", Qt.TextElideMode.ElideRight, int(w)))
            return
        p.drawText(QRectF(x, y, w, fmb.height()), Qt.AlignmentFlag.AlignTop,
                   fmb.elidedText(o.summary or tr("untitled"), Qt.TextElideMode.ElideRight, int(w)))
        y += fmb.height()
        p.setFont(fe)
        for extra in (t, o.location):
            if not extra or y + fm.height() > rect.bottom() - 1:
                continue
            p.drawText(QRectF(x, y, w, fm.height()), Qt.AlignmentFlag.AlignTop,
                       fm.elidedText(extra, Qt.TextElideMode.ElideRight, int(w)))
            y += fm.height()

    # ---- mouse
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        r, o = self.hit(e.position())
        di, m = self.pos_to(e.position())
        if o is not None:
            mode = "move"
            if r.bottom() - e.position().y() < 6 and not o.readonly:
                mode = "resize"
            ds = day_start(self.owner.start + timedelta(days=di))
            self._press = (e.position(), o, mode, di, m, ((o.start - ds).total_seconds() / 60), (o.end - o.start).total_seconds() / 60)
        else:
            self._press = (e.position(), None, "create", di, self.snap(m - SNAP / 2 if m % 60 else m), 0, 0)

    def mouseMoveEvent(self, e):
        if not self._press:
            r, o = self.hit(e.position())
            if o is not None and not o.readonly and r.bottom() - e.position().y() < 6:
                self.setCursor(Qt.CursorShape.SizeVerCursor)
            else:
                self.setCursor(Qt.CursorShape.PointingHandCursor if o else Qt.CursorShape.ArrowCursor)
            return
        pos0, o, mode, di0, m0, off, dur = self._press
        di, m = self.pos_to(e.position())
        if (e.position() - pos0).manhattanLength() < 5 and not self._mode:
            return
        self._mode = mode
        if mode == "create":
            a = int(m0 // SNAP * SNAP)
            b = self.snap(m)
            if b <= a:
                a, b = self.snap(m), a + SNAP
            self._sel = (di0, a, b)
        elif o is not None and not o.readonly:
            if mode == "move":
                ns = self.snap(off + (m - m0))
                ns = max(0, min(24 * 60 - SNAP, ns))
                self._ghost = (o, di, ns, ns + max(dur, SNAP))
            else:
                ds_min = off
                ne = max(ds_min + SNAP, self.snap(m))
                self._ghost = (o, di0, ds_min, ne)
        self.update()

    def mouseReleaseEvent(self, e):
        press, self._press = self._press, None
        mode, self._mode = self._mode, None
        if not press:
            return
        pos0, o, pmode, di0, m0, off, dur = press
        if mode == "create" and self._sel:
            di, a, b = self._sel
            self._sel = None
            ds = day_start(self.owner.start + timedelta(days=di))
            self.update()
            self.owner.createRequested.emit(ds + timedelta(minutes=a), ds + timedelta(minutes=b), False)
            return
        if self._ghost:
            g, self._ghost = self._ghost, None
            o, di, sm, em = g
            ds = day_start(self.owner.start + timedelta(days=di))
            ns, ne = ds + timedelta(minutes=sm), ds + timedelta(minutes=em)
            self.update()
            if ns != o.start or ne != o.end:
                self.owner.eventMoved.emit(o, ns, ne)
            return
        if o is not None:
            self.owner.select(o.key)
            self.owner.eventClicked.emit(o, e.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, e):
        r, o = self.hit(e.position())
        if o is not None:
            self.owner.eventDoubleClicked.emit(o)
            return
        di, m = self.pos_to(e.position())
        ds = day_start(self.owner.start + timedelta(days=di))
        st = ds + timedelta(minutes=int(m // 30 * 30))
        self.owner.createRequested.emit(st, st + timedelta(hours=1), False)


class _GridHeader(_Base):
    def __init__(self, owner):
        super().__init__(owner.store, owner.theme, owner)
        self.owner = owner
        self.day_hits = []

    def compute_height(self):
        lanes = self._lanes()[1]
        return 46 + max(2 if lang() == "pl" else 1, lanes) * 21 + 4

    def _lanes(self):
        d0, n = self.owner.start, self.owner.ndays
        s, e = day_start(d0), day_start(d0 + timedelta(days=n))
        occs = [o for o in self.store.occurrences(s, e) if is_span(o)]
        lanes, placed = [], []
        d1 = d0 + timedelta(days=n - 1)
        for o in occs:
            a, b = occ_days(o)
            a, b = max(a, d0), min(b, d1)
            if b < a:
                continue
            li = 0
            while True:
                if li >= len(lanes):
                    lanes.append([])
                if all(b < x or a > y for x, y in lanes[li]):
                    lanes[li].append((a, b))
                    break
                li += 1
            placed.append((li, a, b, o))
        return placed, len(lanes)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.theme
        p.fillRect(self.rect(), c.color("bg"))
        n = self.owner.ndays
        cw = (self.width() - GUTTER - self.owner.scroll_w()) / n
        f = self.font()
        today = date.today()
        self.day_hits = []
        for i in range(n):
            d = self.owner.start + timedelta(days=i)
            x = GUTTER + i * cw
            fd = QFont(f)
            fd.setPointSizeF(f.pointSizeF() * 0.95)
            p.setFont(fd)
            p.setPen(c.color("sub"))
            name = day_name(d, short=n > 1)
            fbig = QFont(f)
            fbig.setPointSizeF(f.pointSizeF() * 1.45)
            fbig.setBold(d == today)
            fmn, fmb = QFontMetrics(fd), QFontMetrics(fbig)
            tw = fmn.horizontalAdvance(name) + 6 + max(fmb.horizontalAdvance(str(d.day)) + 12, 30)
            sx = x + (cw - tw) / 2 if n > 1 else x + 10
            p.drawText(QRectF(sx, 4, fmn.horizontalAdvance(name) + 2, 34), Qt.AlignmentFlag.AlignVCenter, name)
            bx = sx + fmn.horizontalAdvance(name) + 6
            numw = max(fmb.horizontalAdvance(str(d.day)) + 12, 30)
            r = QRectF(bx, 6, numw, 30)
            p.setFont(fbig)
            if d == today:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self.theme.today_color())
                p.drawRoundedRect(r, 15, 15)
                p.setPen(QColor("white"))
            else:
                p.setPen(c.color("text"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(d.day))
            self.day_hits.append((QRectF(x, 0, cw, 42), d))
        p.setFont(QFont(f))
        fs = QFont(f)
        fs.setPointSizeF(f.pointSizeF() * 0.8)
        p.setFont(fs)
        p.setPen(c.color("sub"))
        fs.setPointSizeF(f.pointSizeF() * 0.72)
        p.setFont(fs)
        p.drawText(QRectF(2, 43, GUTTER - 8, 34), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                   tr("all_day").lower())
        p.setPen(QPen(c.color("grid"), 1))
        p.drawLine(QPointF(0, self.height() - 0.5), QPointF(self.width(), self.height() - 0.5))
        for i in range(n + 1):
            x = GUTTER + i * cw
            p.drawLine(QPointF(x, 42), QPointF(x, self.height()))
        self.hits = []
        fe = QFont(f)
        fe.setPointSizeF(f.pointSizeF() * 0.88)
        p.setFont(fe)
        fm = QFontMetrics(fe)
        for li, a, b, o in self._lanes()[0]:
            i0, i1 = (a - self.owner.start).days, (b - self.owner.start).days
            rect = QRectF(GUTTER + i0 * cw + 2, 44 + li * 21, (i1 - i0 + 1) * cw - 5, 19)
            base, fill, text = ev_colors(c, o.color)
            sel = self.selected_occ_key == o.key
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base if sel else fill)
            p.drawRoundedRect(rect, 4, 4)
            p.setPen(QColor("white") if sel else text)
            p.drawText(rect.adjusted(6, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(o.summary or tr("untitled"), Qt.TextElideMode.ElideRight, int(rect.width() - 10)))
            self.hits.append((rect, o))
        p.end()

    def mouseReleaseEvent(self, e):
        r, o = self.hit(e.position())
        if o is not None:
            self.owner.select(o.key)
            self.owner.eventClicked.emit(o, e.globalPosition().toPoint())
            return
        for rect, d in self.day_hits:
            if rect.contains(e.position()) and self.owner.ndays > 1:
                self.owner.dateActivated.emit(d)
                return

    def mouseDoubleClickEvent(self, e):
        r, o = self.hit(e.position())
        if o is not None:
            self.owner.eventDoubleClicked.emit(o)
            return
        if e.position().y() > 42:
            cw = (self.width() - GUTTER - self.owner.scroll_w()) / self.owner.ndays
            i = int((e.position().x() - GUTTER) // cw)
            if 0 <= i < self.owner.ndays:
                d = self.owner.start + timedelta(days=i)
                self.owner.createRequested.emit(day_start(d), day_start(d + timedelta(days=1)), True)


class TimeGridView(QWidget):
    eventClicked = pyqtSignal(object, object)
    eventDoubleClicked = pyqtSignal(object)
    createRequested = pyqtSignal(object, object, bool)
    eventMoved = pyqtSignal(object, object, object)
    dateActivated = pyqtSignal(object)
    navigate = pyqtSignal(int)

    def __init__(self, store, theme, ndays=7, parent=None):
        super().__init__(parent)
        self.store, self.theme, self.ndays = store, theme, ndays
        self.start = week_start(date.today()) if ndays == 7 else date.today()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.header = _GridHeader(self)
        self.body = _GridBody(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.body)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lay.addWidget(self.header)
        lay.addWidget(self.scroll, 1)
        self._scrolled = False

    def scroll_w(self):
        sb = self.scroll.verticalScrollBar()
        return sb.width() if sb.isVisible() else 0

    def set_start(self, d):
        self.start = week_start(d) if self.ndays == 7 else d
        self.refresh()

    def range(self):
        return day_start(self.start), day_start(self.start + timedelta(days=self.ndays))

    def select(self, key):
        self.header.selected_occ_key = key
        self.body.selected_occ_key = key
        self.header.update()
        self.body.update()

    def refresh(self):
        self.header.setFixedHeight(self.header.compute_height())
        self.header.update()
        self.body.update()

    def showEvent(self, e):
        super().showEvent(e)
        if not self._scrolled:
            self._scrolled = True
            QTimer.singleShot(0, self.scroll_to_now)

    def scroll_to_now(self):
        n = model.now_local()
        y = max(0, int((max(7, n.hour) - 1.5) * HOUR_H))
        self.scroll.verticalScrollBar().setValue(min(y, 15 * HOUR_H))



# ================================================================== agenda
class AgendaView(_Base):
    def __init__(self, store, theme, parent=None):
        super().__init__(store, theme, parent)
        self.start = date.today()
        self.days = 120
        self.query = ""
        self.rows = []
        self.setMinimumHeight(200)

    def range(self):
        if self.query:
            w = self.store.window or (day_start(self.start), day_start(self.start + timedelta(days=self.days)))
            return w[0], w[1]
        return day_start(self.start), day_start(self.start + timedelta(days=self.days))

    def build(self):
        s, e = self.range()
        occs = self.store.occurrences(s, e)
        q = self.query.lower().strip()
        if q:
            occs = [o for o in occs if q in (o.summary + " " + o.location + " " + o.description).lower()]
        rows, cur = [], None
        for o in occs:
            d = max(o.start.date(), s.date())
            if d != cur:
                rows.append(("day", d))
                cur = d
            rows.append(("ev", o))
        self.rows = rows
        h = 20 + sum(34 if k == "day" else 44 for k, _ in rows) + 40
        self.setMinimumHeight(max(h, 200))
        self.updateGeometry()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.theme
        p.fillRect(self.rect(), c.color("bg"))
        f = self.font()
        fb = QFont(f)
        fb.setBold(True)
        fs = QFont(f)
        fs.setPointSizeF(f.pointSizeF() * 0.88)
        y = 10
        self.hits = []
        w = min(self.width() - 40, 820)
        x0 = (self.width() - w) / 2
        if not self.rows:
            p.setPen(c.color("sub"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("no_events"))
        today = date.today()
        for kind, v in self.rows:
            if kind == "day":
                y += 6
                p.setFont(fb)
                p.setPen(self.theme.today_color() if v == today else c.color("text"))
                label = fmt_date_long(v)
                if v == today:
                    label = f"{tr('today')} · {label}"
                p.drawText(QRectF(x0, y, w, 24), Qt.AlignmentFlag.AlignVCenter, label)
                p.setPen(QPen(c.color("grid"), 1))
                p.drawLine(QPointF(x0, y + 26.5), QPointF(x0 + w, y + 26.5))
                y += 28
                continue
            o = v
            rect = QRectF(x0, y + 2, w, 40)
            base, fill, text = ev_colors(c, o.color)
            sel = self.selected_occ_key == o.key
            if sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c.color("hover"))
                p.drawRoundedRect(rect, 8, 8)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base)
            p.drawRoundedRect(QRectF(x0 + 8, y + 8, 4, 28), 2, 2)
            p.setFont(fs)
            p.setPen(c.color("sub"))
            if o.allday:
                t1, t2 = tr("all_day"), ""
            else:
                t1, t2 = fmt_time(o.start), fmt_time(o.end)
            p.drawText(QRectF(x0 + 22, y + 5, 90, 17), Qt.AlignmentFlag.AlignVCenter, t1)
            p.drawText(QRectF(x0 + 22, y + 22, 90, 17), Qt.AlignmentFlag.AlignVCenter, t2)
            p.setFont(fb)
            p.setPen(c.color("text"))
            fmb = QFontMetrics(fb)
            p.drawText(QRectF(x0 + 120, y + 5, w - 130, 18), Qt.AlignmentFlag.AlignVCenter,
                       fmb.elidedText(o.summary or tr("untitled"), Qt.TextElideMode.ElideRight, int(w - 130)))
            p.setFont(fs)
            p.setPen(c.color("sub"))
            p.drawText(QRectF(x0 + 120, y + 22, w - 130, 17), Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(fs).elidedText(o.location, Qt.TextElideMode.ElideRight, int(w - 130)))
            self.hits.append((rect, o))
            y += 44
        p.end()

    def mouseReleaseEvent(self, e):
        r, o = self.hit(e.position())
        if o is not None:
            self.selected_occ_key = o.key
            self.update()
            self.eventClicked.emit(o, e.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, e):
        r, o = self.hit(e.position())
        if o is not None:
            self.eventDoubleClicked.emit(o)

    def mouseMoveEvent(self, e):
        r, o = self.hit(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if o else Qt.CursorShape.ArrowCursor)


# ============================================================ mini month
class MiniMonth(QWidget):
    dateClicked = pyqtSignal(object)

    def __init__(self, store, theme, parent=None):
        super().__init__(parent)
        self.store, self.theme = store, theme
        self.anchor = date.today().replace(day=1)
        self.selected = date.today()
        self.setFixedHeight(30 + 22 + 6 * 27 + 4)
        self.setMouseTracking(True)
        self._hits = []
        self._nav = []

    def set_selected(self, d):
        self.selected = d
        self.anchor = d.replace(day=1)
        self.update()

    def shift(self, n):
        m = self.anchor.month - 1 + n
        self.anchor = date(self.anchor.year + m // 12, m % 12 + 1, 1)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.theme
        f = self.font()
        fb = QFont(f)
        fb.setBold(True)
        p.setFont(fb)
        p.setPen(c.color("text"))
        p.drawText(QRectF(6, 0, self.width() - 70, 28), Qt.AlignmentFlag.AlignVCenter,
                   f"{month_name(self.anchor.month)} {self.anchor.year}")
        self._nav = []
        pen = QPen(c.color("sub"), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        for i, d in enumerate((-1, 1)):
            r = QRectF(self.width() - 58 + i * 28, 2, 24, 24)
            self._nav.append((r, d))
            p.setPen(pen)
            cx, cy = r.center().x(), r.center().y()
            k = 3 * d
            p.drawPolyline([QPointF(cx - k, cy - 5), QPointF(cx + k, cy), QPointF(cx - k, cy + 5)])
        cw = self.width() / 7
        gs = week_start(self.anchor)
        fs = QFont(f)
        fs.setPointSizeF(f.pointSizeF() * 0.78)
        fs.setBold(True)
        p.setFont(fs)
        p.setPen(c.color("faint"))
        for i in range(7):
            d = gs + timedelta(days=i)
            p.drawText(QRectF(i * cw, 30, cw, 20), Qt.AlignmentFlag.AlignCenter, day_name(d)[:1].upper() if lang() != "pl"
                       else ["P", "W", "Ś", "C", "P", "S", "N"][d.weekday()])
        s, e = day_start(gs), day_start(gs + timedelta(days=42))
        busy = set()
        for o in self.store.occurrences(s, e):
            a, b = occ_days(o)
            k = a
            while k <= b and k < gs + timedelta(days=42):
                busy.add(k)
                k += timedelta(days=1)
        fd = QFont(f)
        fd.setPointSizeF(f.pointSizeF() * 0.92)
        today = date.today()
        self._hits = []
        for r in range(6):
            for i in range(7):
                d = gs + timedelta(days=r * 7 + i)
                cell = QRectF(i * cw, 52 + r * 27, cw, 27)
                self._hits.append((cell, d))
                circ = QRectF(cell.center().x() - 12, cell.top() + 1, 24, 24)
                fd.setBold(d == today)
                p.setFont(fd)
                if d == today:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(self.theme.today_color())
                    p.drawEllipse(circ)
                    p.setPen(QColor("white"))
                elif d == self.selected:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(c.color("grid"))
                    p.drawEllipse(circ)
                    p.setPen(c.color("text"))
                else:
                    p.setPen(c.color("text") if d.month == self.anchor.month else c.color("faint"))
                p.drawText(circ, Qt.AlignmentFlag.AlignCenter, str(d.day))
                if d in busy and d != today:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(c.color("faint"))
                    p.drawEllipse(QPointF(cell.center().x(), cell.top() + 24.5), 1.6, 1.6)
        p.end()

    def mouseReleaseEvent(self, e):
        for r, d in self._nav:
            if r.contains(e.position()):
                self.shift(d)
                return
        for r, d in self._hits:
            if r.contains(e.position()):
                self.selected = d
                if d.month != self.anchor.month:
                    self.anchor = d.replace(day=1)
                self.update()
                self.dateClicked.emit(d)
                return

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if abs(dy) >= 60:
            self.shift(-1 if dy > 0 else 1)
