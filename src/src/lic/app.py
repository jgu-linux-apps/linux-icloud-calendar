"""Linux iCloud Calendar — main window, tray, notifications."""
from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from PyQt6.QtCore import QDate, QLocale, QObject, QProcess, QSize, Qt, QThreadPool, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFont, QIcon, QKeySequence, QShortcut, QTextCharFormat
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCalendarWidget, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSplitter, QStackedWidget,
                             QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget, QListWidget, QListWidgetItem)

from . import contacts as cmod
from . import gnomecal
from . import model
from .dialogs import (ContactDialog, EventDialog, EventPopup, LoginDialog, TodoDialog, ask_choice, color_dot, glyph,
                      _section)
from .aurora_titlebar import TitleBar
from .i18n import lang, tr
from . import quickadd
from .voice import VoiceInput, recorder_available, MODELS as VOICE_MODELS, MODEL_SIZE as VOICE_SIZE, engine as voice_engine
from .pages import CalendarRow, ContactDetail, ContactsSidebar, TasksPage
from .store import APP_ID, CACHE_DIR, Store, run_async
from .theme import Theme, app_icon, calendar_pixmap
from .views import AgendaView, MiniMonth, MonthView, TimeGridView, day_start, fmt_time, month_name, qloc, week_start, fmt_date_long

VERSION = "1.1.0"
BUILD_DATE = "2026-12-24"
SYNC_MS = 5 * 60 * 1000


# ------------------------------------------------------------- notifier
class Notifier:
    def __init__(self, win):
        self.win = win
        self.store = win.store
        self.fired_file = CACHE_DIR / "fired.json"
        try:
            self.fired = set(json.loads(self.fired_file.read_text()))
        except Exception:
            self.fired = set()
        self.snoozed = []  # (when, title, body, date)
        self.procs = set()
        self.timer = QTimer()
        self.timer.timeout.connect(self.check)
        self.timer.start(20_000)
        self.has_notify_send = shutil.which("notify-send") is not None

    def enabled(self):
        return self.store.opt("notifications", True)

    def check(self):
        if not self.enabled() or not self.store.user:
            return
        now = model.now_local()
        lo = now - timedelta(minutes=15)
        occs = self.store.occurrences(day_start(now.date() - timedelta(days=1)), day_start(now.date() + timedelta(days=9)))
        fb = self.store.opt("fallback_alert", -1)
        for o in occs:
            alarms = o.alarms
            if not alarms and fb >= 0 and o.kind == "event" and not o.allday:
                alarms = [o.start - timedelta(minutes=fb)]
            for a in alarms:
                if lo <= a <= now:
                    key = f"{o.key}|{a.isoformat()}"
                    if key in self.fired:
                        continue
                    self.fired.add(key)
                    self.notify_occ(o)
        for t in self.store.todos():
            if t.completed or not t.due:
                continue
            for a in t.alarms:
                if lo <= a <= now:
                    key = f"todo|{t.href}|{a.isoformat()}"
                    if key not in self.fired:
                        self.fired.add(key)
                        self.send(t.summary, tr("due") + ": " + fmt_time(t.due), t.due.date())
        for s in list(self.snoozed):
            if s[0] <= now:
                self.snoozed.remove(s)
                self.send(s[1], s[2], s[3])
        if len(self.fired) > 3000:
            self.fired = set(sorted(self.fired)[-1500:])
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            self.fired_file.write_text(json.dumps(sorted(self.fired)))
        except OSError:
            pass

    def notify_occ(self, o):
        now = model.now_local()
        if o.allday:
            body = tr("all_day")
        else:
            mins = int((o.start - now).total_seconds() // 60)
            when = tr("now") if -1 <= mins <= 0 else tr("in_min", n=mins) if mins > 0 else tr("started")
            body = f"{fmt_time(o.start)} – {fmt_time(o.end)} ({when})"
        if o.location:
            body += "\n" + o.location
        self.send(o.summary or tr("untitled"), body, o.start.date())

    def send(self, title, body, d):
        icon_path = CACHE_DIR / "notify-icon.png"
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            calendar_pixmap(128, self.win.theme.dark).save(str(icon_path))
        except Exception:
            pass
        if self.has_notify_send:
            p = QProcess()
            args = ["-a", tr("app"), "-i", str(icon_path), "-h", "string:desktop-entry:" + APP_ID,
                    "-A", "open=" + tr("open"), "-A", "snooze=" + tr("snooze"), "--wait", title, body]
            self.procs.add(p)

            def fin(*_):
                out = bytes(p.readAllStandardOutput()).decode(errors="ignore").strip()
                self.procs.discard(p)
                if out == "snooze":
                    self.snoozed.append((model.now_local() + timedelta(minutes=10), title, body, d))
                elif out in ("open", "default"):
                    self.win.show_date(d)
            p.finished.connect(fin)
            p.start("notify-send", args)
        elif self.win.tray:
            self.win.tray.showMessage(title, body, self.win.windowIcon(), 10000)


# --------------------------------------------------------- GNOME calendar
class GnomeMirror(QObject):
    """Keeps the read-only copy in the GNOME calendar (see gnomecal.py) in step with the store.

    Off by default. All D-Bus and file work runs in a worker, one job at a time."""
    failed = pyqtSignal(str)
    KEY = "gnome_calendar"

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.busy = False
        self.again = False
        self.sig = None                  # what the mirror holds now; None = unknown
        self.timer = QTimer(self, singleShot=True, interval=1200, timeout=self.push)
        store.changed.connect(self.schedule)
        self.schedule()

    def enabled(self):
        return self.store.opt(self.KEY, False)

    def set_enabled(self, on):
        self.store.set_opt(self.KEY, on)
        self.sig = None
        self.timer.stop()
        self.push(report=True)

    def schedule(self):
        if self.enabled():
            self.timer.start()

    def _snapshot(self):
        st = self.store
        hid = st.hidden()
        start, end = gnomecal.window(model.now_local())
        cals = [c for c in st.event_calendars() if c.url not in hid]
        objs = {c.url: dict(st.objects.get(c.url, {})) for c in cals}
        extra = []
        if st.opt("show_birthdays", True) and st.BIRTHDAYS not in hid:
            occs = st.birthdays(start, end)
            if occs:
                extra.append((st.BIRTHDAYS, tr("birthdays"), "#8E8E93", occs))
        sig = hash((st.user, start, model.local_zone_name(),
                    tuple((c.url, c.name, c.color, tuple((h, v[1]) for h, v in objs[c.url].items())) for c in cals),
                    tuple((o.uid, o.summary, o.start) for x in extra for o in x[3])))
        return cals, objs, extra, start, end, sig

    def push(self, report=False):
        if self.busy:
            self.again = True
            return
        on = self.enabled()
        user = self.store.user
        if on and user:
            if not self.store.calendars:
                return                   # nothing synced yet: keep what GNOME already shows
            cals, objs, extra, start, end, sig = self._snapshot()
            if sig == self.sig:
                return

            def work():
                gnomecal.apply(user, gnomecal.collect(cals, objs, start, end) + extra)
        else:
            sig, work = None, gnomecal.remove_all
        self.busy = True

        def finish():
            self.busy = False
            if self.again:
                self.again = False
                self.push()

        def ok(_r):
            self.sig = sig
            finish()

        def err(e):
            self.sig = None              # try again with the next change or sync
            if report:
                self.failed.emit(str(e))
            finish()
        run_async(work, ok, err)

    def remove_now(self):
        """Sign-out: the app may quit right after, so do not leave this to a worker."""
        self.timer.stop()
        QThreadPool.globalInstance().waitForDone(20_000)
        self.sig = None
        try:
            gnomecal.remove_all()
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


# ------------------------------------------------------------ main window
class VoiceBubble(QFrame):
    """Speech bubble under the microphone button: hint, state and a live input level."""

    def __init__(self, parent):
        super().__init__(parent, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("VoiceBubble")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 9, 12, 9)
        v.setSpacing(6)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(240)
        self.label.setMaximumWidth(320)
        v.addWidget(self.label)
        self.meter = QFrame()
        self.meter.setFixedHeight(4)
        v.addWidget(self.meter)
        self.sticky = False
        self.timer = QTimer(self, singleShot=True, timeout=self._timeout)

    def _timeout(self):
        self.sticky = False
        self.hide()

    def show_text(self, text, anchor, ms=0, meter=False):
        self.label.setText(text)
        self.meter.setVisible(meter)
        self.set_level(0)
        self.sticky = bool(ms)
        self.adjustSize()
        g = anchor.mapToGlobal(anchor.rect().bottomRight())
        self.move(max(0, g.x() - self.width() + 8), g.y() + 6)
        self.show()
        self.raise_()
        if ms:
            self.timer.start(ms)
        else:
            self.timer.stop()

    def set_level(self, v):
        pct = max(0.02, min(1.0, v))
        self.meter.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8b5cf6, "
            f"stop:{pct:.3f} #22d3ee, stop:{min(1.0, pct + 0.001):.3f} rgba(128,128,128,60), stop:1 rgba(128,128,128,60));"
            " border-radius: 2px;")


class MainWindow(QMainWindow):
    def __init__(self, store: Store, theme: Theme, hidden=False):
        super().__init__()
        self.store, self.theme = store, theme
        self.quitting = False
        self.tray = None
        self.view = store.opt("view", "month")
        self.cur = date.today()
        self.mode = "calendar"
        self.setWindowTitle(tr("app"))
        self.resize(1240, 820)
        self.setMinimumSize(900, 560)
        self.mirror = GnomeMirror(store, self)
        self._build()
        # Aurora: own title bar in the theme colours (Qt's own decoration cannot be styled)
        self.tbar = TitleBar(self, tr("app"))
        self._shortcuts()
        self._tray()
        self.theme.changed.connect(self.on_theme)
        store.changed.connect(self.on_data)
        store.status.connect(self.on_status)
        store.auth_failed.connect(self.on_auth_failed)
        store.message.connect(lambda m: QMessageBox.warning(self, tr("app"), m))
        self.notifier = Notifier(self)
        self.mirror.failed.connect(self.on_mirror_failed)
        self.sync_timer = QTimer(self)
        self.sync_timer.timeout.connect(self._tick_sync)
        self.sync_timer.start(SYNC_MS)
        self._last_tick = datetime.now()
        self.minute = QTimer(self)
        self.minute.timeout.connect(self._minute)
        self.minute.start(60_000)
        self._today = date.today()
        try:
            from PyQt6.QtNetwork import QNetworkInformation
            if QNetworkInformation.loadDefaultBackend():
                ni = QNetworkInformation.instance()
                ni.reachabilityChanged.connect(
                    lambda r: r == QNetworkInformation.Reachability.Online and QTimer.singleShot(2000, self.store.sync))
        except Exception:
            pass
        self.on_theme()
        self.set_view(self.view)
        self.on_data()

    # ---------------------------------------------------------- building
    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        hl = QHBoxLayout(root)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        self.split = QSplitter()
        self.split.setHandleWidth(1)
        hl.addWidget(self.split)
        # sidebar
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setMinimumWidth(250)
        side.setMaximumWidth(380)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 12, 12, 8)
        sl.setSpacing(8)
        modebar = QFrame()
        modebar.setObjectName("Mode")
        ml = QHBoxLayout(modebar)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.setSpacing(2)
        self.mode_group = QButtonGroup(self)
        self.mode_btns = {}
        for key in ("calendar", "contacts"):            # the Tasks tab was removed in 1.0.0
            b = QToolButton()
            b.setText(tr(key))
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            b.setSizePolicy(b.sizePolicy().horizontalPolicy().Expanding, b.sizePolicy().verticalPolicy())
            self.mode_group.addButton(b)
            self.mode_btns[key] = b
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            ml.addWidget(b, 1)
        self.mode_btns["calendar"].setChecked(True)
        sl.addWidget(modebar)
        self.side_stack = QStackedWidget()
        sl.addWidget(self.side_stack, 1)
        # calendar sidebar
        cs = QWidget()
        csl = QVBoxLayout(cs)
        csl.setContentsMargins(0, 0, 0, 0)
        csl.setSpacing(4)
        # quick add: a plain sentence ("Dentysta piątek 15:00") or the microphone
        qa = QHBoxLayout()
        qa.setContentsMargins(0, 0, 0, 4)
        qa.setSpacing(4)
        self.quick = QLineEdit()
        self.quick.setObjectName("QuickAdd")
        self.quick.setPlaceholderText(tr("quick_add_ph"))
        self.quick.setToolTip(tr("quick_add_tip"))
        self.quick.setClearButtonEnabled(True)
        self.quick.returnPressed.connect(lambda: self.quick_add(self.quick.text()))
        qa.addWidget(self.quick, 1)
        self.mic_btn = QToolButton()
        self.mic_btn.setObjectName("Mic")
        self.mic_btn.setCheckable(True)
        self.mic_btn.setToolTip(tr("voice_tip"))
        self.mic_btn.clicked.connect(self.on_mic)
        qa.addWidget(self.mic_btn)
        csl.addLayout(qa)
        self.voice = VoiceInput(lang(), self)
        self.voice.stateChanged.connect(self._voice_state)
        self.voice.level.connect(lambda v: self.bubble.set_level(v))
        self.voice.recognized.connect(self._voice_text)
        self.voice.failed.connect(self._voice_failed)
        self.voice.installLog.connect(lambda t: self.bubble.show_text(tr("voice_installing") + "\n" + t, self.mic_btn))
        self.bubble = VoiceBubble(self)
        self.mini = MiniMonth(self.store, self.theme)
        self.mini.dateClicked.connect(self.go_to)
        csl.addWidget(self.mini)
        csl.addWidget(_section(tr("calendars")))
        self.cal_scroll = QScrollArea()
        self.cal_scroll.setWidgetResizable(True)
        self.cal_list = QWidget()
        self.cal_list_l = QVBoxLayout(self.cal_list)
        self.cal_list_l.setContentsMargins(0, 0, 0, 0)
        self.cal_list_l.setSpacing(0)
        self.cal_scroll.setWidget(self.cal_list)
        self.cal_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        csl.addWidget(self.cal_scroll, 1)
        self.side_stack.addWidget(cs)
        # tasks sidebar
        ts = QWidget()
        tsl = QVBoxLayout(ts)
        tsl.setContentsMargins(0, 0, 0, 0)
        tsl.addWidget(_section(tr("tasks")))
        self.task_lists = QListWidget()
        self.task_lists.setIconSize(QSize(12, 12))
        self.task_lists.currentItemChanged.connect(
            lambda it, _p=None: it and self.tasks.set_list(it.data(Qt.ItemDataRole.UserRole)))
        tsl.addWidget(self.task_lists, 1)
        self.side_stack.addWidget(ts)
        # contacts sidebar
        self.contacts_side = ContactsSidebar(self.store, self.theme)
        self.side_stack.addWidget(self.contacts_side)
        foot = QHBoxLayout()
        self.version = QLabel(f"v{VERSION} · {BUILD_DATE}")
        self.version.setObjectName("Version")
        foot.addWidget(self.version)
        foot.addStretch(1)
        sl.addLayout(foot)
        self.split.addWidget(side)
        # main
        main = QWidget()
        mvl = QVBoxLayout(main)
        mvl.setContentsMargins(0, 0, 0, 0)
        mvl.setSpacing(0)
        tb = QFrame()
        tb.setObjectName("Toolbar")
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(14, 8, 10, 8)
        tl.setSpacing(6)
        self.today_btn = QPushButton(tr("today"))
        self.today_btn.setObjectName("Today")             # wyróżniony – czytelny w jasnym i ciemnym motywie
        self.today_btn.setToolTip(tr("today") + " (Ctrl+T)")
        self.today_btn.clicked.connect(lambda: self.go_to(date.today()))
        self.prev_btn, self.next_btn = QToolButton(), QToolButton()
        self.prev_btn.clicked.connect(lambda: self.step(-1))
        self.next_btn.clicked.connect(lambda: self.step(1))
        self.title = QLabel()
        self.title.setObjectName("Title")
        self.title_sub = QLabel()
        self.title_sub.setObjectName("TitleSub")
        tl.addWidget(self.prev_btn)
        tl.addWidget(self.next_btn)
        tl.addSpacing(8)
        tl.addWidget(self.title)
        tl.addWidget(self.title_sub)
        tl.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText(tr("search_events"))
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(120)
        self.search.setMaximumWidth(220)
        self.toolbar = tb
        self.search.textChanged.connect(self.on_search)
        tl.addWidget(self.search)
        seg = QFrame()
        seg.setObjectName("Seg")
        sgl = QHBoxLayout(seg)
        sgl.setContentsMargins(2, 2, 2, 2)
        sgl.setSpacing(2)
        self.view_group = QButtonGroup(self)
        self.view_btns = {}
        for k in ("day", "week", "month", "list"):
            b = QToolButton()
            b.setText(tr(k))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: self.set_view(k))
            self.view_group.addButton(b)
            self.view_btns[k] = b
            bf = QFont(b.font())
            bf.setBold(True)
            from PyQt6.QtGui import QFontMetrics
            b.setMinimumWidth(QFontMetrics(bf).horizontalAdvance(tr(k)) + 30)
            sgl.addWidget(b)
        self.seg = seg
        # wąskie okno: cztery przyciski zwijają się w jeden z rozwijaną listą widoków
        self.view_menu_btn = QToolButton()
        self.view_menu_btn.setObjectName("ViewMenu")
        self.view_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        vm = QMenu(self.view_menu_btn)
        self.view_actions = {}
        for k in ("day", "week", "month", "list"):
            a = vm.addAction(tr(k))
            a.setCheckable(True)
            a.triggered.connect(lambda _=False, k=k: self.set_view(k))
            self.view_actions[k] = a
        self.view_menu_btn.setMenu(vm)
        self.view_menu_btn.hide()
        self.view_menu_btn.setText(tr(getattr(self, "view", "month")) + "  ▾")
        tl.addSpacing(4)
        tl.addWidget(self.today_btn)                       # „Dziś” tuż przed przełącznikiem widoków
        tl.addSpacing(4)
        tl.addWidget(seg)
        tl.addWidget(self.view_menu_btn)
        tl.addSpacing(4)
        self.status = QLabel()
        self.status.setObjectName("Status")
        tl.addWidget(self.status)
        self.add_btn, self.sync_btn, self.menu_btn = QToolButton(), QToolButton(), QToolButton()
        self.add_btn.setToolTip(tr("new_event") + " (Ctrl+N)")
        self.add_btn.clicked.connect(self.new_item)
        self.sync_btn.setToolTip(tr("sync_now") + " (Ctrl+R)")
        self.sync_btn.clicked.connect(lambda: self.store.sync(force=True))
        self.menu_btn.setToolTip(tr("menu"))
        self.menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menu()
        for b in (self.add_btn, self.sync_btn, self.menu_btn):
            b.setIconSize(QSize(18, 18))
            tl.addWidget(b)
        mvl.addWidget(tb)
        self.stack = QStackedWidget()
        mvl.addWidget(self.stack, 1)
        # calendar views
        self.cal_stack = QStackedWidget()
        self.month = MonthView(self.store, self.theme)
        self.weekv = TimeGridView(self.store, self.theme, 7)
        self.dayv = TimeGridView(self.store, self.theme, 1)
        self.agenda = AgendaView(self.store, self.theme)
        self.agenda_scroll = QScrollArea()
        self.agenda_scroll.setWidgetResizable(True)
        self.agenda_scroll.setWidget(self.agenda)
        for v in (self.month, self.weekv, self.dayv, self.agenda):
            v.eventClicked.connect(self.on_event_clicked)
            v.eventDoubleClicked.connect(self.edit_event)
            v.createRequested.connect(self.create_event)
            v.eventMoved.connect(self.move_event)
            v.dateActivated.connect(lambda d: (self.go_to(d), self.set_view("day")))
            v.navigate.connect(self.step)
        self.month.dateSelected.connect(lambda d: setattr(self, "cur", d) or self._sync_mini())
        self.cal_stack.addWidget(self.month)
        self.cal_stack.addWidget(self.weekv)
        self.cal_stack.addWidget(self.dayv)
        self.cal_stack.addWidget(self.agenda_scroll)
        self.stack.addWidget(self.cal_stack)
        self.tasks = TasksPage(self.store, self.theme)
        self.tasks.addRequested.connect(self.add_task)
        self.tasks.toggleRequested.connect(self.toggle_task)
        self.tasks.openRequested.connect(self.edit_task)
        self.stack.addWidget(self.tasks)
        self.contact_detail = ContactDetail(self.store, self.theme)
        self.contact_detail.editRequested.connect(self.edit_contact)
        self.contacts_side.selected.connect(self.contact_detail.show_contact)
        self.contacts_side.newRequested.connect(lambda: self.edit_contact(None))
        self.stack.addWidget(self.contact_detail)
        self.split.addWidget(main)
        self.split.setStretchFactor(1, 1)
        self.split.splitterMoved.connect(lambda *_: self._fit_toolbar())
        self.split.setSizes([272, 968])

    def _menu(self):
        m = QMenu(self)
        m.addAction(tr("sync_now"), lambda: self.store.sync(force=True))
        m.addSeparator()
        self.act_notif = m.addAction(tr("notifications"))
        self.act_notif.setCheckable(True)
        self.act_notif.setChecked(self.store.opt("notifications", True))
        self.act_notif.toggled.connect(lambda v: (self.store.set_opt("notifications", v), self.fb_menu.setEnabled(v)))
        from .dialogs import alert_label
        self.fb_menu = m.addMenu(tr("notify_no_alert"))
        grp = QActionGroup(self)
        cur = self.store.opt("fallback_alert", -1)
        for mins in (-1, 0, 5, 10, 15, 30, 60):
            act = self.fb_menu.addAction(tr("never") if mins < 0 else alert_label(mins))
            act.setCheckable(True)
            act.setChecked(mins == cur)
            grp.addAction(act)
            act.triggered.connect(lambda _=False, mins=mins: self.store.set_opt("fallback_alert", mins))
        self.fb_menu.setEnabled(self.act_notif.isChecked())
        looks = m.addMenu(tr("theme"))
        tgrp = QActionGroup(self)
        for key in ("system", "aurora"):
            act = looks.addAction(tr("theme_" + key))
            act.setCheckable(True)
            act.setChecked(self.theme.name == key)
            tgrp.addAction(act)
            act.triggered.connect(lambda _=False, key=key: self.theme.set_name(key))
        self.act_gnome = m.addAction(tr("gnome_cal"))
        self.act_gnome.setCheckable(True)
        self.act_gnome.setToolTip(tr("gnome_cal_tip"))
        self.act_gnome.setChecked(self.mirror.enabled())
        self.act_gnome.toggled.connect(self.mirror.set_enabled)
        m.setToolTipsVisible(True)
        self.act_auto = m.addAction(tr("autostart"))
        self.act_auto.setCheckable(True)
        self.act_auto.setChecked(autostart_file().exists())
        self.act_auto.toggled.connect(set_autostart)
        m.addSeparator()
        self.act_account = m.addAction(self.store.user or "—")
        self.act_account.setEnabled(False)
        m.addAction(tr("sign_out"), self.sign_out)
        m.addAction(tr("about"), self.about)
        m.addSeparator()
        m.addAction(tr("quit"), self.quit)
        self.menu_btn.setMenu(m)
        m.aboutToShow.connect(lambda: self.act_account.setText(self.store.user or "—"))

    def _shortcuts(self):
        def sc(seq, fn):
            s = QShortcut(QKeySequence(seq), self)
            s.activated.connect(fn)
        sc("Ctrl+N", self.new_item)
        sc("Ctrl+R", lambda: self.store.sync(force=True))
        sc("F5", lambda: self.store.sync(force=True))
        sc("Ctrl+F", self._focus_search)
        sc("Ctrl+T", lambda: self.go_to(date.today()))
        sc("Ctrl+Q", self.quit)
        sc("Ctrl+W", self.hide)
        sc("Ctrl+Left", lambda: self.step(-1))
        sc("Ctrl+Right", lambda: self.step(1))
        sc("PgUp", lambda: self.step(-1))
        sc("PgDown", lambda: self.step(1))
        for i, k in enumerate(("day", "week", "month", "list"), 1):
            sc(f"Ctrl+{i}", lambda k=k: (self.set_mode("calendar"), self.set_view(k)))

    def _tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable() and not os.environ.get("LIC_FORCE_TRAY"):
            return
        self.tray = QSystemTrayIcon(self)
        m = QMenu()
        self.tray_show = m.addAction(tr("show"), self.toggle)
        m.addAction(tr("new_event"), lambda: (self.bring_up(), self.set_mode("calendar"), self.new_item()))
        m.addAction(tr("sync_now"), lambda: self.store.sync(force=True))
        m.addSeparator()
        self.tray_next = []
        for _ in range(3):
            a = m.addAction("")
            a.setVisible(False)
            a.triggered.connect(lambda _=False, a=a: self.show_date(a.data()) if a.data() else None)
            self.tray_next.append(a)
        self.tray_sep = m.addSeparator()
        m.addAction(tr("quit"), self.quit)
        m.aboutToShow.connect(self._tray_menu_upd)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: r in (QSystemTrayIcon.ActivationReason.Trigger,
                                                     QSystemTrayIcon.ActivationReason.DoubleClick) and self.toggle())
        self.tray.show()

    def _tray_menu_upd(self):
        now = model.now_local()
        occs = [o for o in self.store.occurrences(day_start(now.date()), day_start(now.date() + timedelta(days=7)))
                if o.end > now][:3]
        for a, o in zip(self.tray_next, occs + [None] * 3):
            if o is None:
                a.setVisible(False)
                continue
            when = (tr("today") if o.start.date() == now.date() else fmt_date_long(o.start.date()).split(",")[0])
            if not o.allday:
                when += " " + fmt_time(o.start)
            a.setText(f"{when} — {o.summary}")
            a.setIcon(color_dot(o.color))
            a.setData(o.start.date())
            a.setVisible(True)
        self.tray_show.setText(tr("show"))

    def _tray_tooltip(self):
        if not self.tray:
            return
        now = model.now_local()
        occs = [o for o in self.store.occurrences(day_start(now.date()), day_start(now.date() + timedelta(days=2)))
                if o.end > now and not o.allday]
        if occs:
            o = occs[0]
            self.tray.setToolTip(tr("app") + "\n" + tr("next_event", e=f"{fmt_time(o.start)} {o.summary}"))
        else:
            self.tray.setToolTip(tr("app"))

    # ---------------------------------------------------------- theme
    def on_theme(self):
        dark = self.theme.dark
        self.tbar.set_active(self.theme.name == "aurora", dark)
        from . import dockicon
        dockicon.install(dark)
        ic = app_icon(dark)
        self.setWindowIcon(ic)
        QApplication.instance().setWindowIcon(ic)
        if self.tray:
            self.tray.setIcon(ic)
        col = self.theme.c["text"]
        self.prev_btn.setIcon(glyph("left", col))
        self.next_btn.setIcon(glyph("right", col))
        self.add_btn.setIcon(glyph("plus", col))
        self.sync_btn.setIcon(glyph("sync", col))
        self.menu_btn.setIcon(glyph("menu", col))
        self.mic_btn.setIcon(glyph("mic", col))
        self.contacts_side.restyle()
        self._mark_mini()
        self.rebuild_sidebar()
        for v in (self.month, self.agenda):
            v.update()
        for v in (self.weekv, self.dayv):
            v.refresh()
        if self.mode == "tasks":
            self.tasks.refresh()
        if self.mode == "contacts":
            self.contacts_side.refresh()
            self.contact_detail.show_contact(self.contact_detail.contact)

    # ------------------------------------------------------------ data
    def on_data(self):
        self.rebuild_sidebar()
        self.refresh_views()
        self._mark_mini()
        self._tray_tooltip()
        if self.mode == "tasks":
            self.tasks.refresh()
        elif self.mode == "contacts":
            self.contacts_side.refresh()
            ct = self.contact_detail.contact
            if ct:
                new = next((c for c in self.store.contacts() if c.uid == ct.uid), None)
                self.contact_detail.show_contact(new)

    def rebuild_sidebar(self):
        while self.cal_list_l.count():
            it = self.cal_list_l.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        hid = self.store.hidden()
        for c in self.store.event_calendars():
            r = CalendarRow(c.url, c.name, c.color, c.url not in hid, self.theme, tr("readonly") if c.readonly else "")
            r.toggled.connect(self.store.set_visible)
            self.cal_list_l.addWidget(r)
        if self.store.opt("show_birthdays", True) and any(ct.birthday for ct in self.store.contacts()):
            r = CalendarRow(Store.BIRTHDAYS, tr("birthdays"), "#8E8E93", Store.BIRTHDAYS not in hid, self.theme)
            r.toggled.connect(self.store.set_visible)
            self.cal_list_l.addWidget(r)
        self.cal_list_l.addStretch(1)
        cur = self.task_lists.currentItem()
        cur_url = cur.data(Qt.ItemDataRole.UserRole) if cur else None
        self.task_lists.blockSignals(True)
        self.task_lists.clear()
        todos = self.store.todos()
        for c in self.store.task_lists():
            n = sum(1 for t in todos if t.cal_url == c.url and not t.completed)
            it = QListWidgetItem(color_dot(c.color), f"{c.name}  ({n})")
            it.setData(Qt.ItemDataRole.UserRole, c.url)
            self.task_lists.addItem(it)
            if c.url == cur_url:
                self.task_lists.setCurrentItem(it)
        if self.task_lists.currentItem() is None and self.task_lists.count():
            self.task_lists.setCurrentRow(0)
            self.tasks.list_url = self.task_lists.currentItem().data(Qt.ItemDataRole.UserRole)
        self.task_lists.blockSignals(False)

    def on_status(self, kind, text):
        if kind == "syncing":
            self.status.setText(tr("syncing"))
        elif kind == "ok":
            self.status.setText("✓ " + text)
            self.status.setToolTip(tr("synced", t=text))
        elif kind == "offline":
            self.status.setText("⚠ " + tr("offline").split(" — ")[0])
            self.status.setToolTip(tr("offline") + "\n" + text)
        else:
            self.status.setText("")

    def on_mirror_failed(self, e):
        if self.mirror.enabled():        # could not turn it on: do not pretend that it works
            self.store.set_opt(GnomeMirror.KEY, False)
            self.act_gnome.blockSignals(True)
            self.act_gnome.setChecked(False)
            self.act_gnome.blockSignals(False)
        QMessageBox.warning(self, tr("app"), tr("gnome_cal_failed", e=e))

    def on_auth_failed(self):
        if getattr(self, "_auth_dialog", False):
            return
        self._auth_dialog = True
        self.bring_up()
        d = LoginDialog(self.store, self.windowIcon(), self, tr("session_expired"))
        ok = d.exec()
        self._auth_dialog = False
        if ok:
            self.store.sync(force=True)

    # -------------------------------------------------------- navigation
    def set_mode(self, mode):
        self.mode = mode
        self.mode_btns[mode].setChecked(True)
        idx = {"calendar": 0, "tasks": 1, "contacts": 2}[mode]
        self.side_stack.setCurrentIndex(idx)
        self.stack.setCurrentIndex(idx)
        cal = mode == "calendar"
        for w in (self.today_btn, self.prev_btn, self.next_btn, self.seg):
            w.setVisible(cal)
        self.view_menu_btn.setVisible(False)
        self._fit_toolbar()
        self.add_btn.setToolTip({"calendar": tr("new_event"), "tasks": tr("new_task").rstrip("…"),
                                 "contacts": tr("new_contact")}[mode] + " (Ctrl+N)")
        if mode == "tasks":
            self.title.setText(tr("tasks"))
            self.tasks.refresh()
            self.add_btn.setEnabled(bool(self.store.task_lists()))
        elif mode == "contacts":
            self.title.setText(tr("contacts"))
            self.contacts_side.refresh()
            self.add_btn.setEnabled(bool(self.store.books))
        else:
            self.add_btn.setEnabled(True)
            self.update_title()

    def set_view(self, v):
        self.view = v
        self.store.set_opt("view", v)
        self.view_btns[v].setChecked(True)
        if hasattr(self, "view_actions"):
            for k, a in self.view_actions.items():
                a.setChecked(k == v)
            self.view_menu_btn.setText(tr(v) + "  ▾")
        self.cal_stack.setCurrentIndex({"month": 0, "week": 1, "day": 2, "list": 3}[v])
        self.refresh_views()

    def go_to(self, d):
        self.cur = d
        self.month.selected = d
        self.refresh_views()

    def show_date(self, d):
        self.bring_up()
        self.set_mode("calendar")
        if self.view == "list":
            self.set_view("day")
        self.go_to(d)

    def step(self, n):
        d = self.cur
        if self.view == "month":
            m = d.month - 1 + n
            y = d.year + m // 12
            m = m % 12 + 1
            d = date(y, m, 1)
        elif self.view == "week":
            d = d + timedelta(days=7 * n)
        elif self.view == "day":
            d = d + timedelta(days=n)
        else:
            d = d + timedelta(days=30 * n)
        self.go_to(d)

    def refresh_views(self):
        v = self.view
        if v == "month":
            self.month.set_month(self.cur)
            rng = self.month.range()
        elif v == "week":
            self.weekv.set_start(self.cur)
            rng = self.weekv.range()
        elif v == "day":
            self.dayv.set_start(self.cur)
            rng = self.dayv.range()
        else:
            self.agenda.start = self.cur if self.cur >= date.today() - timedelta(days=60) else self.cur
            self.agenda.build()
            self.agenda.update()
            rng = self.agenda.range()
        self.store.ensure_range(*rng)
        self.update_title()
        self._sync_mini()

    def update_title(self):
        if self.mode != "calendar":
            return
        d = self.cur
        if self.view == "month":
            self.title.setText(month_name(d.month))
            self.title_sub.setText(str(d.year))
        elif self.view == "week":
            s = week_start(d)
            e = s + timedelta(days=6)
            if s.month == e.month:
                self.title.setText(month_name(s.month))
            else:
                short = lambda m: qloc().standaloneMonthName(m, QLocale.FormatType.ShortFormat).rstrip(".").capitalize()
                self.title.setText(f"{short(s.month)} – {short(e.month)}")
            self.title_sub.setText(str(e.year))
        elif self.view == "day":
            self.title.setText(f"{d.day} {qloc().monthName(d.month)}" if lang() == "pl" else f"{month_name(d.month)} {d.day}")
            self.title_sub.setText(f"{d.year}")
        else:
            self.title.setText(tr("list"))
            self.title_sub.setText("")

    def _sync_mini(self):
        self.mini.set_selected(self.cur)

    def _mark_mini(self):
        if hasattr(self, "mini"):
            self.mini.update()

    def on_search(self, text):
        self.agenda.query = text
        if text and self.view != "list":
            self._view_before_search = self.view
            self.set_view("list")
        elif not text and getattr(self, "_view_before_search", None):
            v, self._view_before_search = self._view_before_search, None
            self.set_view(v)
        else:
            self.refresh_views()

    # ------------------------------------------------------------ events
    def on_event_clicked(self, occ, gp):
        pop = EventPopup(occ, self.store, self.theme, self)
        pop.editRequested.connect(self.edit_event)
        pop.deleteRequested.connect(self.delete_event)
        pop.show_at(gp)

    def new_item(self):
        if self.mode == "tasks":
            if self.store.task_lists():
                self.tasks.add.setFocus()
            return
        if self.mode == "contacts":
            self.edit_contact(None)
            return
        now = model.now_local()
        d = self.cur
        start = (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)) if d == now.date() \
            else day_start(d).replace(hour=9)
        self.create_event(start, start + timedelta(hours=1), False)

    def create_event(self, start, end, allday, fields=None, title_suffix=""):
        if not self.store.writable_calendars():
            return
        f = dict(fields) if fields else {"summary": "", "start": start, "end": end, "allday": allday}
        d = EventDialog(self.store, self, f, alarm=-1 if allday else self.store.opt("default_alert", 15))
        if title_suffix:
            d.setWindowTitle(f"{d.windowTitle()} {title_suffix}")
        if not d.exec():
            return
        rf = d.result_fields
        if rf["alarm"] is None:
            rf["alarm"] = d.alarm_always()
        if not allday and rf["alarm"] is not None:
            self.store.set_opt("default_alert", int(rf["alarm"]))
        uid, text = model.new_event(rf)
        cal = d.result_cal
        self.store.settings.setValue("default_calendar", cal)
        self.store.save_event(cal, self.store.new_href(cal, uid), text)

    # ------------------------------------------------------------ quick add
    def quick_add(self, text):
        text = text.strip()
        if not text:
            return
        p = quickadd.parse(text, model.now_local().date(), model.now_local().replace(tzinfo=None))
        tz = model.LOCAL_TZ
        if p["allday"]:
            s = datetime.combine(p["start"], datetime.min.time()).replace(tzinfo=tz)
            e = datetime.combine(p["end"], datetime.min.time()).replace(tzinfo=tz)
        else:
            s, e = p["start"].replace(tzinfo=tz), p["end"].replace(tzinfo=tz)
        f = {"summary": p["summary"], "location": p["location"], "start": s, "end": e, "allday": p["allday"]}
        self.quick.clear()
        self.go_to(s.date())
        self.create_event(s, e, p["allday"], fields=f)

    def on_mic(self):
        self.mic_btn.setChecked(False)
        st = self.voice.state
        if st == "listening":
            self.voice.stop()
            return
        if st != "idle":
            return
        if not recorder_available():
            self.bubble.show_text(tr("voice_no_mic"), self.mic_btn, 6000)
            return
        if self.voice.needs_install():
            b = QMessageBox(QMessageBox.Icon.Question, tr("voice_tip"), tr("voice_install_q"), parent=self)
            ok = b.addButton(tr("voice_install"), QMessageBox.ButtonRole.AcceptRole)
            b.addButton(tr("cancel"), QMessageBox.ButtonRole.RejectRole)
            b.exec()
            if b.clickedButton() is ok:
                self.voice.install()
            return
        self.voice.start()

    def _voice_state(self, st):
        self.mic_btn.setChecked(st == "listening")
        if st == "listening":
            self.bubble.show_text(tr("voice_listening"), self.mic_btn, meter=True)
        elif st == "recognizing":
            eng = voice_engine()
            first = eng and not (Path(eng[1]) / f"models--Systran--faster-whisper-{VOICE_SIZE}").exists()
            self.bubble.show_text(tr("voice_first_model" if first else "voice_recognizing"), self.mic_btn)
        elif st == "installing":
            self.bubble.show_text(tr("voice_installing"), self.mic_btn)
        elif st == "idle" and self.bubble.isVisible() and not self.bubble.sticky:
            self.bubble.hide()

    def _voice_text(self, text, _lang):
        self.bubble.hide()
        self.quick.setText(text)
        self.quick_add(text)

    def _voice_failed(self, err):
        if not err:
            msg = tr("voice_not_heard")
        elif err == "microphone":
            msg = tr("voice_no_mic")
        else:
            msg = tr("voice_failed", e=err)
        self.bubble.show_text(msg, self.mic_btn, 5000)

    def _raw(self, occ):
        r = self.store.raw(occ.cal_url, occ.href)
        if not r:
            return None, None
        return r[0], r[1]

    def edit_event(self, occ):
        if occ.kind == "birthday":
            self.set_mode("contacts")
            ct = next((c for c in self.store.contacts() if c.href == occ.href), None)
            self.contact_detail.show_contact(ct)
            return
        if occ.readonly:
            return
        etag, text = self._raw(occ)
        if text is None:
            return
        instance = False
        if occ.recurring:
            i = ask_choice(self, tr("recurring_edit_q"), [(tr("only_this"), False), (tr("all_events"), True)])
            if i < 0:
                return
            instance = i == 0
        cal = self.store.parsed(occ.href, text)
        rid = occ.recurrence_id if instance else None
        f = model.fields_of(cal, rid) if not instance or model.find_component(cal, rid) else {
            "summary": occ.summary, "location": occ.location, "description": occ.description,
            "allday": occ.allday, "start": occ.start, "end": occ.end}
        if not instance and occ.recurring:
            pass
        d = EventDialog(self.store, self, f, occ.cal_url, model.rrule_info(cal),
                        model.first_alarm_minutes(cal, rid if rid and model.find_component(cal, rid) else None),
                        editing=True, instance=instance)
        if not d.exec():
            return
        if d.deleted:
            self._delete(occ, instance, ask=False)
            return
        rf = d.result_fields
        if instance:
            new = model.edit_instance(text, occ.recurrence_id, rf)
        else:
            new = model.edit_series(text, rf)
        target = d.result_cal
        if target and target != occ.cal_url:
            self.store.save_event(target, self.store.new_href(target, occ.uid or os.urandom(8).hex()), new, None,
                                  move_from=(occ.cal_url, occ.href, etag))
        else:
            self.store.save_event(occ.cal_url, occ.href, new, etag)

    def move_event(self, occ, ns, ne):
        if occ.readonly or occ.kind == "birthday":
            return
        etag, text = self._raw(occ)
        if text is None:
            return
        cal = self.store.parsed(occ.href, text)
        instance = False
        if occ.recurring:
            i = ask_choice(self, tr("recurring_edit_q"), [(tr("only_this"), False), (tr("all_events"), True)])
            if i < 0:
                self.refresh_views()
                return
            instance = i == 0
        if instance:
            ov = model.find_component(cal, occ.recurrence_id)
            f = model.fields_of(cal, occ.recurrence_id) if ov is not None else {
                "summary": occ.summary, "location": occ.location, "description": occ.description, "allday": occ.allday}
            f.update(start=ns, end=ne, alarm=None, allday=occ.allday)
            new = model.edit_instance(text, occ.recurrence_id, f)
        else:
            f = model.fields_of(cal, None)
            delta = ns - occ.start
            f.update(start=f["start"] + delta, end=f["start"] + delta + (ne - ns), alarm=None, repeat=None)
            new = model.edit_series(text, f)
        self.store.save_event(occ.cal_url, occ.href, new, etag)

    def delete_event(self, occ):
        self._delete(occ, None, ask=True)

    def _delete(self, occ, instance, ask=True):
        etag, text = self._raw(occ)
        if text is None:
            return
        if occ.recurring and instance is None:
            i = ask_choice(self, tr("recurring_del_q"), [(tr("only_this"), False), (tr("all_events"), True)])
            if i < 0:
                return
            instance = i == 0
        elif ask:
            i = ask_choice(self, tr("delete_q", n=occ.summary or tr("untitled")), [(tr("delete"), True)])
            if i < 0:
                return
        if occ.recurring and instance:
            self.store.save_event(occ.cal_url, occ.href, model.delete_instance(text, occ.recurrence_id), etag)
        else:
            self.store.delete_object(occ.cal_url, occ.href, etag)

    # ------------------------------------------------------------- tasks
    def add_task(self, list_url, summary):
        uid, text = model.new_todo(summary)
        self.store.save_event(list_url, self.store.new_href(list_url, uid), text)

    def toggle_task(self, t, done):
        r = self.store.raw(t.cal_url, t.href)
        if not r:
            return
        self.store.save_event(t.cal_url, t.href, model.edit_todo(r[1], completed=done), r[0])

    def edit_task(self, t):
        r = self.store.raw(t.cal_url, t.href)
        if not r:
            return
        d = TodoDialog(self.store, self, t)
        if not d.exec():
            return
        if d.deleted:
            self.store.delete_object(t.cal_url, t.href, r[0])
            return
        v = d.values()
        self.store.save_event(t.cal_url, t.href, model.edit_todo(r[1], **v), r[0])

    # ---------------------------------------------------------- contacts
    def edit_contact(self, ct):
        if not self.store.books:
            return
        d = ContactDialog(self.store, self, ct)
        if not d.exec():
            return
        if ct and d.deleted:
            r = self.store.raw(ct.book_url, ct.href)
            i = ask_choice(self, tr("delete_q", n=ct.fn), [(tr("delete"), True)])
            if i < 0:
                return
            self.store.delete_object(ct.book_url, ct.href, r[0] if r else None, kind="card",
                                     ok=lambda: self.contact_detail.show_contact(None))
            return
        v = d.values()
        if ct:
            r = self.store.raw(ct.book_url, ct.href)
            uid, text = cmod.build_contact(r[1] if r else None, v)
            self.store._write(ct.book_url, ct.href, text, r[0] if r else None, "card")
        else:
            book = next(iter(self.store.books.values()))
            if v["phones"] is None:
                v["phones"] = []
            if v["emails"] is None:
                v["emails"] = []
            uid, text = cmod.build_contact(None, v)
            self.contacts_side.current_uid = uid
            self.store._write(book.url, self.store.new_href(book.url, uid, "vcf"), text, None, "card")

    # ------------------------------------------------------------- misc
    def _tick_sync(self):
        self._last_tick = datetime.now()
        self.store.sync()

    def _minute(self):
        now = datetime.now()
        if (now - self._last_tick).total_seconds() > SYNC_MS / 1000 * 1.5 + 60:
            # resumed from suspend
            self._last_tick = now
            self.store.sync()
        if date.today() != self._today:
            self._today = date.today()
            self.mirror.schedule()
            self.on_theme()
            self.refresh_views()
        self._tray_tooltip()

    def toggle(self):
        if self.isVisible() and self.isActiveWindow():
            self.hide()
        else:
            self.bring_up()

    def import_ics(self, path):
        """--import FILE.ics (e.g. an invitation from Linux iCloud Mail): opens the New event dialog
        filled from the file. Nothing is saved until the user picks a calendar and clicks Save."""
        self.bring_up()
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            QMessageBox.warning(self, tr("app"), tr("import_failed"))
            return
        cal = model.parse(text)
        events = []
        for ev in (cal.walk("VEVENT") if cal is not None else []):
            if ev.get("RECURRENCE-ID") is not None:
                continue                      # changed occurrences of a series: the master is enough
            try:
                events.append(model.fields_of_component(ev))
            except Exception:  # noqa
                continue
        if not events:
            QMessageBox.warning(self, tr("app"), tr("import_failed"))
            return
        if not self.store.writable_calendars():
            QMessageBox.warning(self, tr("app"), tr("import_no_calendar"))
            return
        # several events (e.g. a flight there and back from Linux-SkyTrack): one dialog after another
        n = len(events)
        for k, f in enumerate(events, 1):
            self.create_event(f["start"], f["end"], f["allday"], fields=f,
                              title_suffix=f"({k}/{n})" if n > 1 else "")

    def bring_up(self):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.raise_()
        self.activateWindow()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.ActivationChange and self.isActiveWindow() and self.store.last_sync:
            if (datetime.now() - self.store.last_sync).total_seconds() > 120:
                self.store.sync()

    def _fit_toolbar(self):
        if not hasattr(self, "toolbar"):
            return
        w = self.toolbar.width()
        cal = self.mode == "calendar"
        self.search.setVisible(cal and (w >= 900 or bool(self.search.text()) or self.search.hasFocus()))
        self.title_sub.setVisible(cal and w >= 760)
        if not cal:
            return
        # przełącznik widoków: pełny (4 przyciski), a gdy się nie mieści – jeden przycisk z listą
        self.seg.setVisible(True)
        self.view_menu_btn.setVisible(False)
        self.toolbar.layout().activate()
        if self.toolbar.layout().sizeHint().width() > w:
            self.seg.setVisible(False)
            self.view_menu_btn.setVisible(True)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit_toolbar)

    def _focus_search(self):
        if self.mode == "contacts":
            self.contacts_side.search.setFocus()
            return
        self.set_mode("calendar")
        self.search.show()
        self.search.setFocus()

    def closeEvent(self, e):
        if self.quitting or not self.tray:
            self.store.save_cache()
            e.accept()
            QApplication.instance().quit()
            return
        e.ignore()
        self.hide()
        if not self.store.opt("tray_hint_shown", False):
            self.store.set_opt("tray_hint_shown", True)
            self.tray.showMessage(tr("app"), tr("tray_hint"), self.windowIcon(), 5000)

    def quit(self):
        self.voice.shutdown()
        self.quitting = True
        self.store.save_cache()
        QApplication.instance().quit()

    def sign_out(self):
        if ask_choice(self, tr("sign_out") + "?", [(tr("sign_out"), True)]) < 0:
            return
        if self.mirror.enabled():
            self.mirror.remove_now()
        self.store.sign_out()
        d = LoginDialog(self.store, self.windowIcon(), self)
        if d.exec():
            self.store.sync(force=True)
        else:
            self.quit()

    def about(self):
        b = QMessageBox(self)
        b.setWindowTitle(tr("about"))
        b.setIconPixmap(calendar_pixmap(96, self.theme.dark))
        b.setTextFormat(Qt.TextFormat.RichText)
        url = "https://github.com/jgu-linux-apps/linux-icloud-calendar"
        b.setText(tr("about_text", v=f"{VERSION} ({BUILD_DATE})").replace("\n", "<br>")
                  + f'<br><br><a href="{url}">{url.replace("https://", "")}</a>')
        b.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        b.exec()


# --------------------------------------------------------------- autostart
def autostart_file():
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / f"{APP_ID}.desktop"


def set_autostart(on):
    f = autostart_file()
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("[Desktop Entry]\nType=Application\nName=Linux iCloud Calendar\n"
                     f"Exec={APP_ID} --hidden\nIcon={APP_ID}\nX-GNOME-Autostart-enabled=true\n"
                     "X-GNOME-Autostart-Delay=8\n")
    elif f.exists():
        f.unlink()


# ------------------------------------------------------------------ main
def main():
    hidden = "--hidden" in sys.argv
    imp = None
    if "--import" in sys.argv:
        i = sys.argv.index("--import")
        if i + 1 < len(sys.argv):
            imp = os.path.abspath(sys.argv[i + 1])
    else:                                # an .ics file opened from the file manager (path or file:// URI)
        for a in sys.argv[1:]:
            p = QUrl(a).toLocalFile() if a.startswith("file:") else a
            if p.lower().endswith((".ics", ".ical")):
                imp = os.path.abspath(p)
                break
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName("Linux iCloud Calendar")
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    sock_name = f"{APP_ID}-{os.getuid()}"
    s = QLocalSocket()
    s.connectToServer(sock_name)
    if s.waitForConnected(400):
        s.write(("import:" + imp).encode("utf-8") if imp else b"show")
        s.flush()
        s.waitForBytesWritten(400)
        return 0
    QLocalServer.removeServer(sock_name)
    server = QLocalServer()
    server.listen(sock_name)
    theme = Theme()
    store = Store()
    if not store.has_account():
        d = LoginDialog(store, app_icon(theme.dark))
        if not d.exec():
            return 0
    else:
        store.connect_account()
    win = MainWindow(store, theme)

    def on_message(c):
        msg = bytes(c.readAll()).decode("utf-8", "replace")
        if msg.startswith("import:"):
            QTimer.singleShot(0, lambda p=msg[7:]: win.import_ics(p))
        else:
            win.bring_up()

    def on_conn():
        c = server.nextPendingConnection()
        c.readyRead.connect(lambda c=c: on_message(c))
    server.newConnection.connect(on_conn)
    if not hidden or not win.tray or imp:
        win.show()
    if imp:
        QTimer.singleShot(600, lambda: win.import_ics(imp))
    QTimer.singleShot(300, store.sync)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
