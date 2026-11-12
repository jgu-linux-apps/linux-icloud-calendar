"""Account, background sync, local cache and write operations."""
from __future__ import annotations

import json
import os
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QSettings, QThreadPool, pyqtSignal, QTimer

from . import contacts as cmod
from . import dav, model

APP_ID = "linux-icloud-calendar"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / APP_ID
CONF_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_ID


# ------------------------------------------------------------- credentials
def _kr():
    try:
        import keyring
        return keyring
    except Exception:
        return None


def get_password(user):
    kr = _kr()
    if kr:
        try:
            pw = kr.get_password(APP_ID, user)
            if pw:
                return pw
        except Exception:
            pass
    f = CONF_DIR / "secret"
    if f.exists():
        try:
            d = json.loads(f.read_text())
            return d.get(user)
        except Exception:
            return None
    return None


def set_password(user, pw):
    kr = _kr()
    if kr:
        try:
            kr.set_password(APP_ID, user, pw)
            return
        except Exception:
            pass
    CONF_DIR.mkdir(parents=True, exist_ok=True)
    f = CONF_DIR / "secret"
    f.write_text(json.dumps({user: pw}))
    os.chmod(f, 0o600)


def delete_password(user):
    kr = _kr()
    if kr:
        try:
            kr.delete_password(APP_ID, user)
        except Exception:
            pass
    f = CONF_DIR / "secret"
    if f.exists():
        f.unlink()


# ------------------------------------------------------------------ worker
class _Sig(QObject):
    done = pyqtSignal(object)
    fail = pyqtSignal(object)


class _Job(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.sig = _Sig()

    def run(self):
        try:
            r = self.fn()
        except Exception as e:  # noqa
            if not isinstance(e, dav.DavError):
                traceback.print_exc()
            self.sig.fail.emit(e)
            return
        self.sig.done.emit(r)


_jobs = set()


def run_async(fn, ok=None, err=None):
    j = _Job(fn)
    _jobs.add(j)

    def _ok(r):
        _jobs.discard(j)
        ok and ok(r)

    def _err(e):
        _jobs.discard(j)
        err and err(e)
    j.sig.done.connect(_ok)
    j.sig.fail.connect(_err)
    j.setAutoDelete(False)
    QThreadPool.globalInstance().start(j)


# ------------------------------------------------------------------- store
class Store(QObject):
    changed = pyqtSignal()
    status = pyqtSignal(str, str)  # kind (syncing|ok|offline|error), text
    auth_failed = pyqtSignal()
    message = pyqtSignal(str)

    BIRTHDAYS = "birthdays://"

    def __init__(self):
        super().__init__()
        self.settings = QSettings(APP_ID, APP_ID)
        self.user = self.settings.value("apple_id", "", str)
        self.client: dav.DavClient | None = None
        self.calendars: dict[str, dav.Collection] = {}
        self.objects: dict[str, dict[str, list]] = {}  # cal_url -> href -> [etag, text]
        self.books: dict[str, dav.Collection] = {}
        self.cards: dict[str, dict[str, list]] = {}
        self.window = None  # (start, end) aware datetimes
        self._parsed = {}
        self._contacts = None
        self._occ_cache = {}
        self.syncing = False
        self.last_sync = None
        self._pending_full = False
        self.load_cache()

    # -------------------------------------------------------- settings
    def hidden(self) -> set:
        v = self.settings.value("hidden_calendars", [], list) or []
        return set(v if isinstance(v, list) else [v])

    def set_visible(self, url, visible):
        h = self.hidden()
        (h.discard if visible else h.add)(url)
        self.settings.setValue("hidden_calendars", sorted(h))
        self._occ_cache.clear()
        self.changed.emit()

    def opt(self, key, default):
        return self.settings.value(key, default, type(default))

    def set_opt(self, key, v):
        self.settings.setValue(key, v)

    # ----------------------------------------------------------- cache
    def _cache_file(self):
        return CACHE_DIR / "cache.json"

    def load_cache(self):
        f = self._cache_file()
        if not f.exists() or not self.user:
            return
        try:
            d = json.loads(f.read_text())
            if d.get("user") != self.user:
                return
            self.calendars = {u: dav.Collection(**c) for u, c in d.get("calendars", {}).items()}
            self.books = {u: dav.Collection(**c) for u, c in d.get("books", {}).items()}
            self.objects = d.get("objects", {})
            self.cards = d.get("cards", {})
            w = d.get("window")
            if w:
                self.window = (datetime.fromisoformat(w[0]), datetime.fromisoformat(w[1]))
        except Exception:
            traceback.print_exc()

    def save_cache(self):
        if not self.user:
            return
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        d = {
            "user": self.user,
            "calendars": {u: c.__dict__ for u, c in self.calendars.items()},
            "books": {u: c.__dict__ for u, c in self.books.items()},
            "objects": self.objects, "cards": self.cards,
            "window": [self.window[0].isoformat(), self.window[1].isoformat()] if self.window else None,
        }
        f = self._cache_file()
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        os.chmod(tmp, 0o600)
        tmp.replace(f)

    def clear(self):
        self.calendars, self.objects, self.books, self.cards = {}, {}, {}, {}
        self.window = None
        self._invalidate()
        try:
            self._cache_file().unlink()
        except OSError:
            pass

    def _invalidate(self):
        self._parsed.clear()
        self._contacts = None
        self._occ_cache.clear()

    # ----------------------------------------------------------- account
    def has_account(self):
        return bool(self.user and get_password(self.user))

    def connect_account(self):
        pw = get_password(self.user)
        if not pw:
            return False
        self.client = dav.DavClient(self.user, pw)
        return True

    def sign_in(self, user, pw, ok, err):
        def work():
            c = dav.DavClient(user, pw)
            c.verify()
            return c

        def done(c):
            if user != self.user:
                self.clear()
            self.user = user
            self.settings.setValue("apple_id", user)
            set_password(user, pw)
            self.client = c
            ok()
        run_async(work, done, err)

    def sign_out(self):
        if self.user:
            delete_password(self.user)
        self.settings.remove("apple_id")
        self.settings.remove("cal_home")
        self.settings.remove("card_home")
        self.user = ""
        self.client = None
        self.clear()
        self.changed.emit()

    # -------------------------------------------------------------- sync
    def default_window(self):
        n = model.now_local().replace(hour=0, minute=0, second=0, microsecond=0)
        return (n - timedelta(days=200), n + timedelta(days=550))

    def ensure_range(self, start: datetime, end: datetime):
        if not self.window:
            return
        ws, we = self.window
        if start >= ws and end <= we:
            return
        ns = min(ws, start - timedelta(days=90))
        ne = max(we, end + timedelta(days=90))
        self.window = (ns, ne)
        self._pending_full = True
        self.sync()

    def sync(self, force=False):
        if not self.client:
            return
        if self.syncing:
            self._pending_full = self._pending_full or force
            return
        self.syncing = True
        full = force or self._pending_full
        self._pending_full = False
        if not self.window:
            self.window = self.default_window()
            full = True
        window = self.window
        old_ctags = {u: c.ctag for u, c in self.calendars.items()}
        have = set(self.objects)
        old_book_tags = {u: c.ctag for u, c in self.books.items()}
        have_books = set(self.cards)
        client = self.client
        settings = self.settings
        cal_home = settings.value("cal_home", "", str)
        card_home = settings.value("card_home", "", str)
        self.status.emit("syncing", "")

        def work():
            res = {"cal_home": cal_home, "card_home": card_home, "cals": [], "objs": {}, "books": [], "cards": {}}
            if not res["cal_home"]:
                res["cal_home"] = client.calendar_home()
            try:
                cals = client.list_calendars(res["cal_home"])
            except dav.DavError as e:
                if isinstance(e, dav.AuthError):
                    raise
                res["cal_home"] = client.calendar_home()
                cals = client.list_calendars(res["cal_home"])
            res["cals"] = cals
            for c in cals:
                if not full and c.url in have and old_ctags.get(c.url) == c.ctag and c.ctag:
                    continue
                objs = {}
                if "VEVENT" in c.components:
                    for r in client.fetch_calendar(c.url, "VEVENT", window[0], window[1]):
                        objs[r.href] = [r.etag, r.data]
                if "VTODO" in c.components:
                    for r in client.fetch_calendar(c.url, "VTODO"):
                        objs[r.href] = [r.etag, r.data]
                res["objs"][c.url] = objs
            try:
                if not res["card_home"]:
                    res["card_home"] = client.addressbook_home()
                books = client.list_addressbooks(res["card_home"])
                res["books"] = books
                for b in books:
                    if not full and b.url in have_books and old_book_tags.get(b.url) == b.ctag and b.ctag:
                        continue
                    res["cards"][b.url] = {r.href: [r.etag, r.data] for r in client.fetch_addressbook(b.url)}
            except dav.AuthError:
                raise
            except dav.DavError:
                res["books"] = None
            return res

        def done(res):
            self.syncing = False
            self.settings.setValue("cal_home", res["cal_home"])
            if res["card_home"]:
                self.settings.setValue("card_home", res["card_home"])
            self.calendars = {c.url: c for c in res["cals"]}
            for u in list(self.objects):
                if u not in self.calendars:
                    del self.objects[u]
            self.objects.update(res["objs"])
            if res["books"] is not None:
                self.books = {b.url: b for b in res["books"]}
                for u in list(self.cards):
                    if u not in self.books:
                        del self.cards[u]
                self.cards.update(res["cards"])
            changed = bool(res["objs"]) or bool(res["cards"])
            if changed or full:
                self._invalidate()
            self.last_sync = datetime.now()
            self.save_cache()
            self.status.emit("ok", self.last_sync.strftime("%H:%M"))
            self.changed.emit()
            if self._pending_full:
                QTimer.singleShot(0, self.sync)

        def fail(e):
            self.syncing = False
            if isinstance(e, dav.AuthError):
                self.status.emit("error", "")
                self.auth_failed.emit()
            else:
                self.status.emit("offline", str(e))
        run_async(work, done, fail)

    # ----------------------------------------------------------- queries
    def parsed(self, href, text):
        p = self._parsed.get(href)
        if p is None or p[0] is not text:
            p = (text, model.parse(text))
            self._parsed[href] = p
        return p[1]

    def event_calendars(self):
        return [c for c in self.calendars.values() if "VEVENT" in c.components]

    def task_lists(self):
        return [c for c in self.calendars.values() if "VTODO" in c.components and "VEVENT" not in c.components]

    def writable_calendars(self):
        return [c for c in self.event_calendars() if not c.readonly]

    def default_calendar(self):
        u = self.settings.value("default_calendar", "", str)
        ws = self.writable_calendars()
        for c in ws:
            if c.url == u:
                return c
        hid = self.hidden()
        for c in ws:
            if c.url not in hid:
                return c
        return ws[0] if ws else None

    def occurrences(self, start: datetime, end: datetime, include_hidden=False):
        key = (start, end, include_hidden)
        if key in self._occ_cache:
            return self._occ_cache[key]
        hid = set() if include_hidden else self.hidden()
        out = []
        for c in self.event_calendars():
            if c.url in hid:
                continue
            for href, (etag, text) in self.objects.get(c.url, {}).items():
                if "VEVENT" not in text:
                    continue
                try:
                    out.extend(model.expand(self.parsed(href, text), href, c.url, start, end, c.color, c.readonly))
                except Exception:
                    traceback.print_exc()
        if self.opt("show_birthdays", True) and (include_hidden or self.BIRTHDAYS not in hid):
            out.extend(self.birthdays(start, end))
        out.sort(key=lambda o: (o.start, not o.allday, o.end))
        if len(self._occ_cache) > 40:
            self._occ_cache.clear()
        self._occ_cache[key] = out
        return out

    def birthdays(self, start, end):
        from .i18n import tr
        out = []
        for ct in self.contacts():
            b = ct.birthday
            if not b:
                continue
            for y in range(start.year, end.year + 1):
                try:
                    d = b.replace(year=y)
                except ValueError:
                    d = date(y, 3, 1)
                s = model.to_local(d)
                if start <= s < end or (s < end and s + timedelta(days=1) > start):
                    out.append(model.Occurrence(
                        uid="bday-" + ct.uid, href=ct.href, cal_url=self.BIRTHDAYS,
                        summary=tr("birthday_of", n=ct.fn), start=s, end=s + timedelta(days=1), allday=True,
                        color="#8E8E93", readonly=True, kind="birthday",
                        description=(str(y - b.year) if b.year > 1700 else ""),
                        alarms=[s + timedelta(hours=9)]))
        return out

    def todos(self):
        out = []
        for c in self.calendars.values():
            if "VTODO" not in c.components:
                continue
            for href, (etag, text) in self.objects.get(c.url, {}).items():
                if "VTODO" in text:
                    out.extend(model.parse_todos(self.parsed(href, text), href, c.url))
        return out

    def contacts(self):
        if self._contacts is None:
            out = []
            for bu, items in self.cards.items():
                for href, (etag, text) in items.items():
                    ct = cmod.parse_contact(text, href, bu)
                    if ct and not ct.is_group and (ct.fn or ct.phones or ct.emails):
                        out.append(ct)
            out.sort(key=lambda c: c.sort_key)
            self._contacts = out
        return self._contacts

    def raw(self, cal_url, href):
        return (self.objects.get(cal_url, {}).get(href) or self.cards.get(cal_url, {}).get(href))

    # ------------------------------------------------------------ writes
    def _write(self, coll_url, href, text, etag, kind="cal", ok=None, delete_from=None):
        client = self.client
        if not client:
            return
        ctype = "text/calendar; charset=utf-8" if kind == "cal" else "text/vcard; charset=utf-8"
        self.status.emit("syncing", "")

        def work():
            if text is None:
                client.delete(href, etag)
                res = None
            else:
                client.put(href, text, etag or None, ctype)
                try:
                    res = client.get(href)
                except dav.DavError:
                    res = dav.Resource(href, "", text)
            if delete_from:
                client.delete(delete_from[1], delete_from[2])
            return res

        def done(res):
            store = self.objects if kind == "cal" else self.cards
            if delete_from:
                store.get(delete_from[0], {}).pop(delete_from[1], None)
            if res is None:
                store.get(coll_url, {}).pop(href, None)
            else:
                store.setdefault(coll_url, {})[href] = [res.etag, res.data]
            self._invalidate()
            self.save_cache()
            self.status.emit("ok", datetime.now().strftime("%H:%M"))
            self.changed.emit()
            ok and ok()

        def fail(e):
            from .i18n import tr
            if isinstance(e, dav.AuthError):
                self.auth_failed.emit()
            elif isinstance(e, dav.DavError) and e.status == 412:
                self.message.emit(tr("conflict"))
                self.sync(force=True)
            else:
                self.message.emit(tr("save_failed", e=e))
                self.status.emit("offline", str(e))
        run_async(work, done, fail)

    def save_event(self, cal_url, href, text, etag=None, move_from=None, ok=None):
        """move_from: (old_cal_url, old_href, old_etag) to delete after creating."""
        self._write(cal_url, href, text, etag, "cal", ok, move_from)

    def delete_object(self, coll_url, href, etag, kind="cal", ok=None):
        self._write(coll_url, href, None, etag, kind, ok)

    def new_href(self, coll_url, uid, ext="ics"):
        return coll_url.rstrip("/") + "/" + uid + "." + ext
