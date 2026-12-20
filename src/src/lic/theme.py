"""Light / dark theme following the system, plus the dynamic calendar icon."""
from __future__ import annotations

from datetime import date

from PyQt6.QtCore import QRectF, Qt, QObject, pyqtSignal, QSize
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPalette, QPixmap, QPainterPath
from PyQt6.QtWidgets import QApplication

from .i18n import lang

ACCENT = "#FF3B30"
# UWAGA: 8-cyfrowe kolory w Qt to #AARRGGBB (przezroczystość NA POCZĄTKU), także w arkuszu stylów.

LIGHT = dict(bg="#FFFFFF", side="#F5F5F7", panel="#FFFFFF", text="#1D1D1F", sub="#6E6E73", faint="#AEAEB2",
             grid="#E5E5EA", grid2="#F2F2F7", other="#FAFAFB", hover="#0D000000", sel="#007AFF",
             today_bg="#FFF5F4", today_fg="#D70015", btn="#FFFFFF", btn_border="#D2D2D7", field="#FFFFFF", chip_text="#1D1D1F")
DARK = dict(bg="#1C1C1E", side="#232325", panel="#2C2C2E", text="#F5F5F7", sub="#A1A1A6", faint="#636366",
            grid="#38383A", grid2="#2A2A2C", other="#19191B", hover="#14FFFFFF", sel="#0A84FF",
            today_bg="#2E1E1D", today_fg="#FF6961", btn="#3A3A3C", btn_border="#48484A", field="#2C2C2E", chip_text="#F5F5F7")

# Aurora: wspólny motyw serii (jasny = lawendowe szkło, ciemny = granat z zorzą); jasny/ciemny według systemu
AURORA_LIGHT = dict(bg="#FBFAFF", side="#F1EDFF", panel="#FFFFFF", text="#1F1A3A", sub="#6B6590", faint="#ACA7C8",
                    grid="#E6E1FA", grid2="#F2EFFF", other="#F7F5FF", hover="#147C5CFF", sel="#7C5CFF",
                    today_bg="#EFEBFF", today_fg="#6D4DFF", btn="#FFFFFF", btn_border="#DCD5F7", field="#FFFFFF",
                    chip_text="#1F1A3A", accent="#7C5CFF", accent2="#22B8E6", today_mark="#7C5CFF")
AURORA_DARK = dict(bg="#0E1020", side="#0B0D1A", panel="#161A2E", text="#ECEBFF", sub="#A3A1C8", faint="#5E5C80",
                   grid="#252A45", grid2="#151931", other="#0C0E1B", hover="#1F22D3EE", sel="#8B5CF6",
                   today_bg="#1E1838", today_fg="#22D3EE", btn="#1A1E36", btn_border="#2C3150", field="#13162A",
                   chip_text="#ECEBFF", accent="#A855F7", accent2="#22D3EE", today_mark="#8B5CF6")
THEMES = ("system", "aurora")

AURORA_QSS = """
#Sidebar {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {side}, stop:1 {grid2}); }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton#Primary {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {accent2});
    border: 1px solid {accent}; color: white; }}
QPushButton#Primary:hover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent2}, stop:1 {accent}); }}
QPushButton#Danger {{ color: #E5484D; }}
QPushButton#Today {{ background: {today_bg}; border: 2px solid {today_fg}; color: {today_fg}; }}
QPushButton#Today:hover, QPushButton#Today:pressed {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 {accent}, stop:1 {accent2}); border-color: {accent}; color: white; }}
#Seg QToolButton:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {accent2});
    border: 1px solid {accent}; color: white; }}
#Mode QToolButton:checked {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {accent2});
    color: white; border: 1px solid {accent}; }}
QListWidget::item:selected, QMenu::item:selected {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 {accent}, stop:1 {accent2}); color: white; }}
QLineEdit:focus, QPlainTextEdit:focus, QDateEdit:focus, QTimeEdit:focus, QComboBox:focus,
QLineEdit#Search:focus, QLineEdit#QuickAdd:focus {{ border: 1px solid {accent}; }}
QCalendarWidget QAbstractItemView {{ selection-background-color: {accent}; }}
#Card, #Popup {{ border: 1px solid {btn_border}; }}
"""


def _saved_theme():
    from PyQt6.QtCore import QSettings
    v = QSettings("linux-icloud-calendar", "linux-icloud-calendar").value("theme", "system", str)
    return v if v in THEMES else "system"


class Theme(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.dark = False
        self.name = _saved_theme()
        hints = QGuiApplication.styleHints()
        try:
            hints.colorSchemeChanged.connect(lambda *_: self._maybe_refresh())
        except AttributeError:
            pass
        self._monitors = []
        self._start_monitor()
        self.refresh(emit=False)

    def _start_monitor(self):
        """Watch GNOME's color-scheme / gtk-theme so the app follows the system live."""
        import shutil
        from PyQt6.QtCore import QProcess, QTimer
        if not shutil.which("gsettings"):
            return
        for key in ("color-scheme", "gtk-theme"):
            pr = QProcess(self)
            pr.readyReadStandardOutput.connect(lambda pr=pr: (pr.readAllStandardOutput(),
                                                              QTimer.singleShot(150, self._maybe_refresh)))
            pr.start("gsettings", ["monitor", "org.gnome.desktop.interface", key])
            self._monitors.append(pr)
        app = QApplication.instance()
        if app and not getattr(self, "_quit_hooked", False):
            self._quit_hooked = True
            app.aboutToQuit.connect(lambda: [(m.kill(), m.waitForFinished(500)) for m in self._monitors])

    def _maybe_refresh(self):
        if self._detect() != self.dark:
            self.refresh()

    @property
    def c(self):
        if self.name == "aurora":
            return AURORA_DARK if self.dark else AURORA_LIGHT
        return DARK if self.dark else LIGHT

    @property
    def accent(self):
        return self.c.get("accent", ACCENT)

    def today_color(self):
        """Znacznik „dziś” i linia „teraz”: czerwień Apple, w Aurorze akcent motywu."""
        return QColor(self.c.get("today_mark", "#FF3B30"))

    def set_name(self, name):
        """'system' albo 'aurora'; zapamiętywane i stosowane od razu."""
        from PyQt6.QtCore import QSettings
        self.name = name if name in THEMES else "system"
        QSettings("linux-icloud-calendar", "linux-icloud-calendar").setValue("theme", self.name)
        self.apply()
        self.changed.emit()

    def color(self, k):
        return QColor(self.c[k])

    def _detect(self):
        import os
        forced = os.environ.get("LIC_THEME")
        if forced in ("dark", "light"):
            return forced == "dark"
        g = _gnome_dark()
        if g is not None:
            return g
        try:
            cs = QGuiApplication.styleHints().colorScheme()
            if cs == Qt.ColorScheme.Dark:
                return True
            if cs == Qt.ColorScheme.Light:
                return False
        except AttributeError:
            pass
        return QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def refresh(self, emit=True):
        self.dark = self._detect()
        self.apply()
        install_dock_icon(self.dark)
        if emit:
            self.changed.emit()

    def apply(self):
        c = self.c
        app = QApplication.instance()
        app.setStyle("Fusion")
        p = QPalette()
        p.setColor(QPalette.ColorRole.Window, QColor(c["bg"]))
        p.setColor(QPalette.ColorRole.WindowText, QColor(c["text"]))
        p.setColor(QPalette.ColorRole.Base, QColor(c["field"]))
        p.setColor(QPalette.ColorRole.AlternateBase, QColor(c["side"]))
        p.setColor(QPalette.ColorRole.Text, QColor(c["text"]))
        p.setColor(QPalette.ColorRole.Button, QColor(c["btn"]))
        p.setColor(QPalette.ColorRole.ButtonText, QColor(c["text"]))
        p.setColor(QPalette.ColorRole.Highlight, QColor(c["sel"]))
        p.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
        p.setColor(QPalette.ColorRole.ToolTipBase, QColor(c["panel"]))
        p.setColor(QPalette.ColorRole.ToolTipText, QColor(c["text"]))
        p.setColor(QPalette.ColorRole.PlaceholderText, QColor(c["faint"]))
        p.setColor(QPalette.ColorRole.Link, QColor(c["sel"]))
        p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(c["faint"]))
        p.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(c["faint"]))
        app.setPalette(p)
        arrow = self._arrow(c["sub"])
        base = {k: v for k, v in c.items() if k not in ("accent", "accent2", "today_mark")}
        qss = STYLE.format(accent=self.accent, arrow=arrow, **base)
        if self.name == "aurora":
            qss += AURORA_QSS.format(**c)
        app.setStyleSheet(qss)

    def _arrow(self, color):
        import os, tempfile
        d = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir(), "linux-icloud-calendar")
        os.makedirs(d, exist_ok=True)
        f = os.path.join(d, "arrow-%s.png" % color.strip("#"))
        if not os.path.exists(f):
            from PyQt6.QtGui import QPen
            from PyQt6.QtCore import QPointF
            pm = QPixmap(24, 24)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(color), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([QPointF(6, 9), QPointF(12, 15), QPointF(18, 9)])
            p.end()
            pm.save(f)
        return f


def _gnome_dark():
    from .dockicon import gnome_dark
    return gnome_dark()


def install_dock_icon(dark: bool):
    from . import dockicon
    dockicon.install(dark)


STYLE = """
QWidget {{ font-size: 10pt; }}
QMainWindow, QDialog {{ background: {bg}; }}
#Sidebar {{ background: {side}; border-right: 1px solid {grid}; }}
#Toolbar {{ background: {bg}; border-bottom: 1px solid {grid}; }}
#Title {{ font-size: 17pt; font-weight: 700; color: {text}; }}
#TitleSub {{ font-size: 17pt; font-weight: 300; color: {sub}; }}
#Section {{ color: {sub}; font-weight: 700; font-size: 9pt; padding: 6px 2px 2px 2px; }}
#Version {{ color: {faint}; font-size: 8pt; }}
#Status {{ color: {sub}; font-size: 8.5pt; }}
#Muted {{ color: {sub}; }}
#Big {{ font-size: 16pt; font-weight: 700; }}
QPushButton {{ background: {btn}; border: 1px solid {btn_border}; border-radius: 6px; padding: 4px 12px; color: {text}; }}
QPushButton:hover {{ border-color: {faint}; }}
QPushButton:pressed {{ background: {grid}; }}
QPushButton:disabled {{ color: {faint}; }}
QPushButton#Primary {{ background: {accent}; border: 1px solid {accent}; color: white; font-weight: 600; }}
QPushButton#Primary:hover {{ background: #FF5147; }}
QPushButton#Danger {{ color: {accent}; }}
QToolButton {{ background: transparent; border: none; border-radius: 6px; padding: 4px; color: {text}; }}
QToolButton:hover {{ background: {hover}; }}
QToolButton:checked {{ background: {hover}; }}
QToolButton::menu-indicator {{ image: none; }}
QPushButton#Today {{ background: {today_bg}; border: 2px solid {today_fg}; border-radius: 7px; color: {today_fg};
    font-weight: 700; padding: 4px 14px; }}
QPushButton#Today:hover {{ background: {accent}; color: white; }}
QPushButton#Today:pressed {{ background: #D70015; border-color: #D70015; color: white; }}
#Seg {{ background: {grid2}; border-radius: 7px; }}
#Seg QToolButton {{ padding: 3px 12px; border-radius: 5px; color: {text}; font-weight: 600; border: 1px solid transparent; }}
#Seg QToolButton:checked {{ background: {btn}; border: 1px solid {btn_border}; }}
#Seg QToolButton:hover:!checked {{ background: {hover}; }}
QToolButton#ViewMenu {{ background: {grid2}; border-radius: 7px; padding: 4px 12px; font-weight: 600; color: {text}; }}
QToolButton#ViewMenu:hover {{ background: {btn}; }}
#Mode QToolButton {{ padding: 5px 2px; border-radius: 6px; color: {sub}; font-weight: 600; border: 1px solid transparent; }}
#Mode QToolButton:checked {{ background: {bg}; color: {text}; border: 1px solid {grid}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QDateEdit, QTimeEdit, QComboBox, QDateTimeEdit, QSpinBox {{
    background: {field}; border: 1px solid {btn_border}; border-radius: 6px; padding: 4px 6px; color: {text};
    selection-background-color: {sel}; }}
QLineEdit:focus, QPlainTextEdit:focus, QDateEdit:focus, QTimeEdit:focus, QComboBox:focus {{ border: 1px solid {sel}; }}
QLineEdit#Search, QLineEdit#QuickAdd {{ border-radius: 8px; padding: 4px 8px; background: {grid2}; border: 1px solid transparent; }}
QLineEdit#Search:focus, QLineEdit#QuickAdd:focus {{ border: 1px solid {sel}; background: {field}; }}
QLineEdit#BigEdit {{ font-size: 14pt; font-weight: 600; border: none; border-bottom: 1px solid {grid}; border-radius: 0; background: transparent; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 22px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url({arrow}); width: 12px; height: 12px; }}
QTimeEdit::up-button, QTimeEdit::down-button {{ width: 0px; border: none; }}
QComboBox QAbstractItemView {{ background: {panel}; color: {text}; selection-background-color: {sel}; border: 1px solid {grid}; }}
QListWidget, QTreeWidget {{ background: transparent; border: none; color: {text}; outline: 0; }}
QListWidget::item {{ padding: 3px 4px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {sel}; color: white; }}
QListWidget::item:hover:!selected {{ background: {hover}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {faint}; border-radius: 4px; min-height: 30px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {faint}; border-radius: 4px; min-width: 30px; margin: 2px; }}
QMenu {{ background: {panel}; color: {text}; border: 1px solid {grid}; border-radius: 8px; padding: 4px; }}
QMenu::item {{ padding: 5px 22px 5px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: {sel}; color: white; }}
QMenu::separator {{ height: 1px; background: {grid}; margin: 4px 8px; }}
QCheckBox {{ color: {text}; spacing: 7px; }}
#Popup {{ background: {panel}; border: 1px solid {grid}; border-radius: 12px; }}
#Card {{ background: {panel}; border: 1px solid {grid}; border-radius: 12px; }}
#Banner {{ background: {grid2}; border-radius: 12px; }}
QCalendarWidget QWidget {{ alternate-background-color: {side}; }}
QCalendarWidget QAbstractItemView {{ background: {side}; color: {text}; selection-background-color: {accent}; selection-color: white; outline: 0; }}
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {side}; }}
QCalendarWidget QToolButton {{ color: {text}; font-weight: 600; }}
QCalendarWidget QSpinBox {{ background: {field}; }}
QSplitter::handle {{ background: {grid}; }}
#VoiceBubble {{ background: {panel}; border: 1px solid {grid}; border-radius: 10px; }}
#VoiceBubble QLabel {{ color: {text}; background: transparent; }}
QToolTip {{ background: {panel}; color: {text}; border: 1px solid {grid}; padding: 4px; border-radius: 6px; }}
"""


def _weekday_abbr(d: date):
    pl = ["PON", "WT", "ŚR", "CZW", "PT", "SOB", "NDZ"]
    en = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    return (pl if lang() == "pl" else en)[d.weekday()]


def calendar_pixmap(size: int, dark: bool, d: date | None = None, badge: bool = False) -> QPixmap:
    """iCloud-Calendar-like icon showing today's day number."""
    d = d or date.today()
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    m = size * 0.06
    r = QRectF(m, m, size - 2 * m, size - 2 * m)
    rad = size * 0.22
    path = QPainterPath()
    path.addRoundedRect(r, rad, rad)
    if dark:
        # series dark style: deep navy tile (the same as the other apps of the series)
        p.fillPath(path, QColor("#151827"))
    else:
        p.fillPath(path, QColor("#FFFFFF"))
        p.setPen(QColor(0, 0, 0, 40))
        p.drawPath(path)
    p.setPen(QColor(ACCENT if not dark else "#FF5A5F"))
    f = QFont()
    f.setBold(True)
    f.setPixelSize(max(6, int(size * 0.17)))
    p.setFont(f)
    if size >= 32:
        p.drawText(QRectF(r.left(), r.top() + size * 0.08, r.width(), size * 0.2),
                   Qt.AlignmentFlag.AlignCenter, _weekday_abbr(d))
        f.setPixelSize(int(size * 0.5))
        f.setWeight(QFont.Weight.Light if size >= 96 else QFont.Weight.Normal)
        p.setFont(f)
        p.setPen(QColor("#FFFFFF") if dark else QColor("#1D1D1F"))
        p.drawText(QRectF(r.left(), r.top() + size * 0.24, r.width(), size * 0.66),
                   Qt.AlignmentFlag.AlignCenter, str(d.day))
    else:
        # small tray size: red top strip + bold number
        strip = QPainterPath()
        strip.addRoundedRect(QRectF(r.left(), r.top(), r.width(), r.height() * 0.3), rad, rad)
        strip.addRect(QRectF(r.left(), r.top() + r.height() * 0.15, r.width(), r.height() * 0.15))
        p.fillPath(strip.simplified(), QColor(ACCENT))
        f.setPixelSize(int(size * 0.56))
        p.setFont(f)
        p.setPen(QColor("#FFFFFF") if dark else QColor("#1D1D1F"))
        p.drawText(QRectF(r.left(), r.top() + r.height() * 0.28, r.width(), r.height() * 0.72),
                   Qt.AlignmentFlag.AlignCenter, str(d.day))
    if badge:
        br = size * 0.17
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT))
        p.drawEllipse(QRectF(size - 2 * br - m * 0.2, m * 0.2, 2 * br, 2 * br))
    p.end()
    return pm


def app_icon(dark: bool, badge=False) -> QIcon:
    ic = QIcon()
    for s in (16, 22, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(calendar_pixmap(s, dark, badge=badge))
    return ic
