"""One-way mirror of the visible calendars into the GNOME calendar (the popover under the top-bar clock).

GNOME Shell reads events from Evolution Data Server (EDS). For every visible calendar this module writes one
local .ics file and registers it in EDS as a read-only "local" source. EDS watches the file and reloads it when
it is replaced. Nothing here talks to iCloud: data flows only from our cache to the files.

Repeating events are written already expanded, one plain event per occurrence, so GNOME shows exactly what our
own views show (exceptions, moved instances, time zones). Alarms are left out: this app sends the notifications.

Only sources whose id starts with PREFIX are ever written or removed. No Qt in here, so it can run in a worker."""
from __future__ import annotations

import hashlib
import os
from datetime import timedelta, timezone
from pathlib import Path

from . import model

PREFIX = "linux-icloud-calendar-"
DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "linux-icloud-calendar" / "gnome-calendar"

BUS = "org.gnome.evolution.dataserver.Sources5"
ROOT = "/org/gnome/evolution/dataserver/SourceManager"
IFACE = "org.gnome.evolution.dataserver"
TIMEOUT = 15_000


class MirrorError(Exception):
    pass


# ----------------------------------------------------------------- ICS text
def _esc(s):
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    return "".join(ch for ch in s if ch >= " " or ch == "\t")


def _fold(line):
    """Fold to 75 octets per line (RFC 5545) without cutting a UTF-8 character."""
    out, cur, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8", "replace"))
        if size + n > 74:
            out.append(cur)
            cur, size = " ", 1
        cur += ch
        size += n
    out.append(cur)
    return "\r\n".join(out)


def to_ics(occs):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:" + model.PRODID]
    seen = set()
    for o in sorted(occs, key=lambda o: (o.start, o.uid, o.href)):
        ident = o.recurrence_id or o.start
        uid = hashlib.sha1(f"{o.href}|{o.uid}|{ident.astimezone(timezone.utc).isoformat()}".encode()).hexdigest()
        if uid in seen:
            continue
        seen.add(uid)
        lines += ["BEGIN:VEVENT", f"UID:{uid}@linux-icloud-calendar", "DTSTAMP:19700101T000000Z"]
        if o.allday:
            lines += [f"DTSTART;VALUE=DATE:{o.start:%Y%m%d}", f"DTEND;VALUE=DATE:{o.end:%Y%m%d}"]
        else:
            lines += [f"DTSTART:{o.start.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}",
                      f"DTEND:{o.end.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"]
        lines.append("SUMMARY:" + _esc(o.summary))
        if o.location:
            lines.append("LOCATION:" + _esc(o.location))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def source_uid(user, cal_url):
    return PREFIX + hashlib.sha1(f"{user}|{cal_url}".encode()).hexdigest()[:20]


def _key_value(s):
    return s.replace("\\", "\\\\").replace("\n", " ").replace("\r", " ").strip()


def source_data(name, color, path):
    color = color[:7] if color.startswith("#") else "#1E88E5"
    return (f"[Data Source]\nDisplayName={_key_value(name) or 'iCloud'}\nEnabled=true\nParent=local-stub\n\n"
            f"[Calendar]\nBackendName=local\nColor={color}\nSelected=true\n\n"
            f"[Local Backend]\nCustomFile={path.as_uri()}\nWritable=false\n\n"
            "[Alarms]\nIncludeMe=false\n\n[Offline]\nStaySynchronized=false\n")


# -------------------------------------------------------------------- D-Bus
class _Registry:
    """The few calls we need from the EDS source registry."""

    def __init__(self):
        try:
            from gi.repository import Gio, GLib
        except ImportError as e:
            raise MirrorError("python3-gi is not installed") from e
        self.Gio, self.GLib = Gio, GLib
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as e:
            raise MirrorError(e.message) from e

    def _call(self, path, iface, method, args=None):
        try:
            return self.bus.call_sync(BUS, path, iface, method, args, None, self.Gio.DBusCallFlags.NONE,
                                      TIMEOUT, None).unpack()
        except self.GLib.Error as e:
            raise MirrorError(e.message) from e

    def ours(self):
        """uid -> (object path, key file text) of the sources created by this app."""
        objs = self._call(ROOT, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")[0]
        out = {}
        for path, ifaces in objs.items():
            src = ifaces.get(IFACE + ".Source")
            if src and src.get("UID", "").startswith(PREFIX):
                out[src["UID"]] = (path, src.get("Data", ""))
        return out

    def create(self, sources):
        self._call(ROOT, IFACE + ".SourceManager", "CreateSources", self.GLib.Variant("(a{ss})", (sources,)))

    def write(self, path, data):
        self._call(path, IFACE + ".Source.Writable", "Write", self.GLib.Variant("(s)", (data,)))

    def remove(self, path):
        self._call(path, IFACE + ".Source.Removable", "Remove")


def _props(data):
    """The settings we care about, for comparing key files (EDS adds its own keys to ours)."""
    out, group = {}, ""
    for line in data.splitlines():
        if line.startswith("["):
            group = line.strip()
        elif "=" in line:
            k, v = line.split("=", 1)
            if (group, k) in (("[Data Source]", "DisplayName"), ("[Data Source]", "Enabled"), ("[Calendar]", "Color"),
                              ("[Calendar]", "Selected"), ("[Local Backend]", "CustomFile"), ("[Local Backend]", "Writable")):
                out[k] = v.strip()
    return out


# --------------------------------------------------------------------- API
def _write_file(path, text):
    data = text.encode("utf-8", "replace")
    try:
        if path.read_bytes() == data:
            return
    except OSError:
        pass
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    tmp.replace(path)


def collect(calendars, objects, start, end):
    """[(Collection, {href: [etag, text]})] -> [(url, name, color, occurrences)]; parses on its own, thread-safe."""
    out = []
    for c in calendars:
        occs = []
        for href, (_etag, text) in objects.get(c.url, {}).items():
            if "VEVENT" not in text:
                continue
            try:
                occs += model.expand(model.parse(text), href, c.url, start, end)
            except Exception:  # noqa: BLE001 - one broken event must not stop the mirror
                continue
        out.append((c.url, c.name, c.color, occs))
    return out


def apply(user, cals):
    """Make EDS hold exactly these calendars: [(url, name, color, occurrences)]."""
    reg = _Registry()
    have = reg.ours()
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    want, new = set(), {}
    for url, name, color, occs in cals:
        uid = source_uid(user, url)
        want.add(uid)
        path = DIR / (uid + ".ics")
        _write_file(path, to_ics(occs))      # before the source exists, so EDS never sees a missing file
        data = source_data(name, color, path)
        if uid not in have:
            new[uid] = data
        elif not _props(data).items() <= _props(have[uid][1]).items():
            reg.write(have[uid][0], data)
    if new:
        reg.create(new)
    _drop(reg, {u: v for u, v in have.items() if u not in want}, keep=want)


def remove_all():
    """Remove every source this app created, and its files."""
    reg = _Registry()
    _drop(reg, reg.ours(), keep=set())


def _drop(reg, sources, keep):
    for path, _data in sources.values():
        reg.remove(path)
    if DIR.is_dir():
        for f in DIR.iterdir():
            if f.name.startswith(PREFIX) and f.stem not in keep:
                f.unlink(missing_ok=True)


def window(now):
    """Range written to the mirror; the same span the app keeps in sync by default."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return day - timedelta(days=200), day + timedelta(days=550)
