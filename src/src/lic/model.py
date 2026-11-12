"""iCalendar handling: parsing, recurrence expansion, building and editing."""
from __future__ import annotations

import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from dateutil import rrule as du_rrule
import icalendar

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

PRODID = "-//Linux iCloud Calendar//EN"


# ------------------------------------------------------------------ time zone
def local_zone_name() -> str:
    tz = os.environ.get("TZ")
    if tz and "/" in tz:
        return tz.lstrip(":")
    try:
        p = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in p:
            return p.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    try:
        with open("/etc/timezone") as f:
            return f.read().strip()
    except OSError:
        return "UTC"


def local_tz():
    if ZoneInfo:
        try:
            return ZoneInfo(local_zone_name())
        except Exception:
            pass
    return datetime.now().astimezone().tzinfo


LOCAL_TZ = local_tz()


def to_local(v) -> datetime:
    """date / naive / aware -> aware local datetime."""
    if isinstance(v, datetime):
        if v.tzinfo is None:
            return v.replace(tzinfo=LOCAL_TZ)
        return v.astimezone(LOCAL_TZ)
    return datetime.combine(v, time(0, 0), LOCAL_TZ)


def now_local() -> datetime:
    return datetime.now(LOCAL_TZ)


# ------------------------------------------------------------------- objects
@dataclass
class Occurrence:
    uid: str
    href: str
    cal_url: str
    summary: str
    start: datetime  # aware local
    end: datetime  # aware local (exclusive)
    allday: bool
    location: str = ""
    description: str = ""
    url: str = ""
    recurring: bool = False
    recurrence_id: datetime | None = None  # original start of this instance (aware)
    alarms: list = field(default_factory=list)  # list of aware datetimes
    color: str = "#1E88E5"
    readonly: bool = False
    kind: str = "event"  # event | birthday

    @property
    def key(self):
        return f"{self.href}|{self.start.isoformat()}"


@dataclass
class Todo:
    uid: str
    href: str
    cal_url: str
    summary: str
    completed: bool
    due: datetime | None
    due_allday: bool
    priority: int
    description: str
    created: datetime | None
    alarms: list = field(default_factory=list)


def parse(text: str):
    try:
        return icalendar.Calendar.from_ical(text)
    except Exception:
        return None


def _val(comp, name, default=None):
    v = comp.get(name)
    if v is None:
        return default
    return getattr(v, "dt", v)


def _str(comp, name):
    v = comp.get(name)
    return str(v) if v is not None else ""


def _duration(comp, start):
    end = _val(comp, "DTEND")
    if end is not None:
        try:
            if isinstance(start, datetime) != isinstance(end, datetime):
                return timedelta(days=1) if not isinstance(start, datetime) else timedelta(hours=1)
            if isinstance(start, datetime) and (start.tzinfo is None) != (end.tzinfo is None):
                return to_local(end) - to_local(start)
            return end - start
        except Exception:
            return timedelta(hours=1)
    dur = _val(comp, "DURATION")
    if isinstance(dur, timedelta):
        return dur
    return timedelta(days=1) if not isinstance(start, datetime) else timedelta(0)


def _norm(v):
    """Comparable key for recurrence ids / exdates."""
    if isinstance(v, datetime):
        if v.tzinfo is None:
            return v.replace(tzinfo=LOCAL_TZ).astimezone(timezone.utc).replace(tzinfo=None)
        return v.astimezone(timezone.utc).replace(tzinfo=None)
    return datetime.combine(v, time(0, 0))


def _attach_tz(naive: datetime, tz):
    if tz is None:
        return naive
    loc = getattr(tz, "localize", None)  # pytz
    if loc:
        return loc(naive)
    return naive.replace(tzinfo=tz)


def _rrule_string(rule, dtstart_naive: datetime, tz):
    s = rule.to_ical().decode() if hasattr(rule, "to_ical") else str(rule)
    m = re.search(r"UNTIL=(\d{8})(T(\d{6})(Z?))?", s)
    if m:
        d = datetime.strptime(m.group(1), "%Y%m%d")
        if m.group(2):
            d = datetime.strptime(m.group(1) + m.group(3), "%Y%m%d%H%M%S")
            if m.group(4) == "Z" and tz is not None:
                d = d.replace(tzinfo=timezone.utc).astimezone(tz).replace(tzinfo=None)
            elif m.group(4) == "Z":
                d = d.replace(tzinfo=timezone.utc).astimezone(LOCAL_TZ).replace(tzinfo=None)
        else:
            d = d.replace(hour=23, minute=59, second=59)
        s = s[:m.start()] + "UNTIL=" + d.strftime("%Y%m%dT%H%M%S") + s[m.end():]
    return s


def _alarms(comp, start: datetime, end: datetime):
    out = []
    for a in comp.walk("VALARM"):
        trig = a.get("TRIGGER")
        if trig is None:
            continue
        dt = getattr(trig, "dt", None)
        if isinstance(dt, timedelta):
            related = trig.params.get("RELATED", "START") if hasattr(trig, "params") else "START"
            base = end if related == "END" else start
            out.append(base + dt)
        elif isinstance(dt, datetime):
            out.append(to_local(dt))
    return out


def expand(cal, href, cal_url, rstart: datetime, rend: datetime, color="#1E88E5", readonly=False):
    """Expand VEVENTs of one resource into occurrences overlapping [rstart, rend)."""
    if cal is None:
        return []
    masters, overrides = [], {}
    for ev in cal.walk("VEVENT"):
        if ev.get("RECURRENCE-ID") is not None:
            overrides[_norm(_val(ev, "RECURRENCE-ID"))] = ev
        else:
            masters.append(ev)
    out = []

    def make(ev, s, e, rec, rid):
        allday = not isinstance(_val(ev, "DTSTART"), datetime)
        ls, le = to_local(s), to_local(e)
        if le <= ls:
            le = ls + (timedelta(days=1) if allday else timedelta(0))
        return Occurrence(
            uid=_str(ev, "UID"), href=href, cal_url=cal_url, summary=_str(ev, "SUMMARY"),
            start=ls, end=le, allday=allday, location=_str(ev, "LOCATION"),
            description=_str(ev, "DESCRIPTION"), url=_str(ev, "URL"), recurring=rec,
            recurrence_id=to_local(rid) if rid is not None else None,
            alarms=_alarms(ev, ls, le), color=color, readonly=readonly)

    def overlaps(s, e):
        ls, le = to_local(s), to_local(e)
        if le == ls:
            return rstart <= ls < rend
        return ls < rend and le > rstart

    for ev in masters:
        start = _val(ev, "DTSTART")
        if start is None:
            continue
        dur = _duration(ev, start)
        rule = ev.get("RRULE")
        if rule is None and ev.get("RDATE") is None:
            if overlaps(start, start + dur):
                out.append(make(ev, start, start + dur, False, None))
            continue
        is_dt = isinstance(start, datetime)
        tz = start.tzinfo if is_dt else None
        naive = start.replace(tzinfo=None) if is_dt else datetime.combine(start, time(0, 0))
        rs = du_rrule.rruleset()
        if rule is not None:
            rules = rule if isinstance(rule, list) else [rule]
            for r in rules:
                try:
                    rs.rrule(du_rrule.rrulestr(_rrule_string(r, naive, tz), dtstart=naive))
                except Exception:
                    pass
        rs.rdate(naive)
        for key in ("RDATE", "EXDATE"):
            vals = ev.get(key)
            if vals is None:
                continue
            vals = vals if isinstance(vals, list) else [vals]
            for vl in vals:
                for d in getattr(vl, "dts", []):
                    dv = d.dt
                    if isinstance(dv, tuple):
                        dv = dv[0]
                    if isinstance(dv, datetime):
                        if dv.tzinfo is not None and tz is not None:
                            dv = dv.astimezone(tz)
                        elif dv.tzinfo is not None:
                            dv = dv.astimezone(LOCAL_TZ)
                        dv = dv.replace(tzinfo=None)
                    else:
                        dv = datetime.combine(dv, time(0, 0))
                    (rs.rdate if key == "RDATE" else rs.exdate)(dv)
        # range in master's wall clock
        lo = (rstart - dur - timedelta(days=1))
        hi = rend + timedelta(days=1)
        lo_n = lo.astimezone(tz).replace(tzinfo=None) if tz else lo.astimezone(LOCAL_TZ).replace(tzinfo=None)
        hi_n = hi.astimezone(tz).replace(tzinfo=None) if tz else hi.astimezone(LOCAL_TZ).replace(tzinfo=None)
        count = 0
        for occ in rs.between(lo_n, hi_n, inc=True):
            count += 1
            if count > 2000:
                break
            s = _attach_tz(occ, tz) if is_dt else occ.date()
            key = _norm(s)
            if key in overrides:
                continue
            if overlaps(s, s + dur):
                out.append(make(ev, s, s + dur, True, s))
    for key, ev in overrides.items():
        start = _val(ev, "DTSTART")
        if start is None:
            continue
        dur = _duration(ev, start)
        if overlaps(start, start + dur):
            out.append(make(ev, start, start + dur, True, _val(ev, "RECURRENCE-ID")))
    return out


def master_of(cal):
    for ev in cal.walk("VEVENT"):
        if ev.get("RECURRENCE-ID") is None:
            return ev
    evs = cal.walk("VEVENT")
    return evs[0] if evs else None


def rrule_info(cal):
    """Return simple freq name ('', DAILY, WEEKLY, MONTHLY, YEARLY, CUSTOM)."""
    m = master_of(cal)
    if m is None or m.get("RRULE") is None:
        return ""
    r = m.get("RRULE")
    r = r[0] if isinstance(r, list) else r
    keys = {k.upper() for k in r.keys()}
    freq = (r.get("FREQ") or [""])[0]
    interval = (r.get("INTERVAL") or [1])[0]
    if keys - {"FREQ", "INTERVAL", "WKST", "UNTIL", "COUNT"} or int(interval) != 1:
        if freq == "WEEKLY" and keys - {"FREQ", "WKST", "BYDAY", "UNTIL", "COUNT"} == set() and int(interval) == 1:
            return "WEEKLY"
        return "CUSTOM"
    return freq


# ------------------------------------------------------------------ building
def _dt_for_write(v: datetime | date, allday: bool):
    if allday:
        return v.date() if isinstance(v, datetime) else v
    v = to_local(v)
    return v.replace(tzinfo=LOCAL_TZ) if ZoneInfo else v.astimezone(timezone.utc)


def _set_alarm(comp, minutes):
    """minutes: None = keep, -1 = none, otherwise minutes before."""
    if minutes is None:
        return
    for sub in list(comp.subcomponents):
        if sub.name == "VALARM":
            comp.subcomponents.remove(sub)
    if minutes < 0:
        return
    a = icalendar.Alarm()
    a.add("ACTION", "DISPLAY")
    a.add("DESCRIPTION", "Reminder")
    a.add("TRIGGER", timedelta(minutes=-minutes))
    a.add("UID", str(uuid.uuid4()).upper())
    a.add("X-WR-ALARMUID", str(uuid.uuid4()).upper())
    comp.add_component(a)


def first_alarm_minutes(cal, rid=None):
    ev = find_component(cal, rid)
    if ev is None:
        return -1
    start = _val(ev, "DTSTART")
    for a in ev.walk("VALARM"):
        t = a.get("TRIGGER")
        dt = getattr(t, "dt", None)
        if isinstance(dt, timedelta):
            return int(-dt.total_seconds() // 60)
        if isinstance(dt, datetime) and start is not None:
            return int((to_local(start) - to_local(dt)).total_seconds() // 60)
    return -1


def find_component(cal, rid=None):
    if rid is None:
        return master_of(cal)
    key = _norm(rid)
    for ev in cal.walk("VEVENT"):
        r = ev.get("RECURRENCE-ID")
        if r is not None and _norm(r.dt) == key:
            return ev
    return None


def _apply_fields(ev, f):
    for k in ("SUMMARY", "LOCATION", "DESCRIPTION", "DTSTART", "DTEND", "DURATION", "LAST-MODIFIED", "DTSTAMP"):
        if k in ev:
            del ev[k]
    ev.add("SUMMARY", f["summary"])
    if f.get("location"):
        ev.add("LOCATION", f["location"])
    if f.get("description"):
        ev.add("DESCRIPTION", f["description"])
    s, e, allday = f["start"], f["end"], f["allday"]
    if allday:
        sd = s.date() if isinstance(s, datetime) else s
        ed = e.date() if isinstance(e, datetime) else e
        if ed <= sd:
            ed = sd + timedelta(days=1)
        ev.add("DTSTART", sd)
        ev.add("DTEND", ed)
    else:
        ev.add("DTSTART", _dt_for_write(s, False))
        ev.add("DTEND", _dt_for_write(e, False))
    now = datetime.now(timezone.utc).replace(microsecond=0)
    ev.add("DTSTAMP", now)
    ev.add("LAST-MODIFIED", now)
    seq = int(ev.get("SEQUENCE", 0) or 0)
    if "SEQUENCE" in ev:
        del ev["SEQUENCE"]
    ev.add("SEQUENCE", seq + 1)
    _set_alarm(ev, f.get("alarm"))


def _set_rrule(ev, freq):
    if freq is None or freq == "CUSTOM":
        return
    if "RRULE" in ev:
        del ev["RRULE"]
    if freq:
        ev.add("RRULE", {"FREQ": freq})


_VTZ_CACHE = {}


def _vtimezone_text(name):
    """Build a VTIMEZONE (1970-2037 transitions as RDATEs) using zoneinfo."""
    if name in _VTZ_CACHE:
        return _VTZ_CACHE[name]
    tz = ZoneInfo(name)
    utc = timezone.utc
    t = datetime(1970, 1, 1, tzinfo=utc)
    end = datetime(2038, 1, 1, tzinfo=utc)
    prev = t.astimezone(tz).utcoffset()
    trans = []
    step = timedelta(days=1)
    while t < end:
        n = t + step
        off = n.astimezone(tz).utcoffset()
        if off != prev:
            lo, hi = t, n
            while hi - lo > timedelta(minutes=1):
                mid = lo + (hi - lo) / 2
                if mid.astimezone(tz).utcoffset() == prev:
                    lo = mid
                else:
                    hi = mid
            hi = hi.replace(second=0, microsecond=0)
            dst = bool(hi.astimezone(tz).dst())
            trans.append((hi, prev, off, dst, hi.astimezone(tz).tzname()))
            prev = off
        t = n

    def fo(o):
        m = int(o.total_seconds() // 60)
        sign = "+" if m >= 0 else "-"
        m = abs(m)
        return f"{sign}{m // 60:02d}{m % 60:02d}"
    lines = ["BEGIN:VTIMEZONE", f"TZID:{name}"]
    if not trans:
        off = datetime(2026, 1, 1, tzinfo=utc).astimezone(tz).utcoffset()
        lines += ["BEGIN:STANDARD", "DTSTART:19700101T000000", f"TZOFFSETFROM:{fo(off)}", f"TZOFFSETTO:{fo(off)}",
                  "END:STANDARD"]
    groups = {}
    for hi, a, b, dst, nm in trans:
        groups.setdefault((a, b, dst, nm), []).append((hi + a).replace(tzinfo=None))
    for (a, b, dst, nm), dts in groups.items():
        kind = "DAYLIGHT" if dst else "STANDARD"
        lines += [f"BEGIN:{kind}", "DTSTART:" + dts[0].strftime("%Y%m%dT%H%M%S")]
        for i in range(1, len(dts), 8):
            lines.append("RDATE:" + ",".join(d.strftime("%Y%m%dT%H%M%S") for d in dts[i:i + 8]))
        lines += [f"TZNAME:{nm or name}", f"TZOFFSETFROM:{fo(a)}", f"TZOFFSETTO:{fo(b)}", f"END:{kind}"]
    lines.append("END:VTIMEZONE")
    txt = "\r\n".join(lines) + "\r\n"
    _VTZ_CACHE[name] = txt
    return txt


def _finish(cal):
    if ZoneInfo and hasattr(cal, "add_missing_timezones"):
        try:
            cal.add_missing_timezones()
        except Exception:
            pass
    text = cal.to_ical().decode("utf-8")
    if ZoneInfo:
        have = set(re.findall(r"^TZID:(.+?)\r?$", text, re.M))
        need = set(re.findall(r";TZID=([^:;]+)[:;]", text)) - have
        extra = ""
        for name in sorted(need):
            try:
                extra += _vtimezone_text(name.strip('"'))
            except Exception:
                pass
        if extra:
            i = text.find("BEGIN:VEVENT")
            j = text.find("BEGIN:VTODO")
            k = min(x for x in (i, j) if x >= 0) if max(i, j) >= 0 else -1
            if k >= 0:
                text = text[:k] + extra + text[k:]
    return text


def new_event(f) -> tuple[str, str]:
    """Returns (uid, ics text)."""
    cal = icalendar.Calendar()
    cal.add("PRODID", PRODID)
    cal.add("VERSION", "2.0")
    ev = icalendar.Event()
    uid = str(uuid.uuid4()).upper()
    ev.add("UID", uid)
    ev.add("CREATED", datetime.now(timezone.utc).replace(microsecond=0))
    _apply_fields(ev, f)
    if "SEQUENCE" in ev:
        del ev["SEQUENCE"]
    ev.add("SEQUENCE", 0)
    _set_rrule(ev, f.get("repeat"))
    cal.add_component(ev)
    return uid, _finish(cal)


def edit_series(text, f) -> str:
    cal = parse(text)
    ev = master_of(cal)
    _apply_fields(ev, f)
    _set_rrule(ev, f.get("repeat"))
    if f.get("repeat") == "":
        # no longer recurring: drop overrides + exdates
        for k in ("EXDATE", "RDATE"):
            if k in ev:
                del ev[k]
        for sub in list(cal.subcomponents):
            if sub.name == "VEVENT" and sub.get("RECURRENCE-ID") is not None:
                cal.subcomponents.remove(sub)
    return _finish(cal)


def edit_instance(text, rid: datetime, f) -> str:
    """Create or update an override for a single occurrence."""
    cal = parse(text)
    ov = find_component(cal, rid)
    master = master_of(cal)
    if ov is None:
        ov = icalendar.Event()
        for k in ("UID", "SUMMARY", "LOCATION", "DESCRIPTION", "URL", "CLASS", "TRANSP", "STATUS"):
            if master.get(k) is not None:
                ov.add(k, master.get(k))
        mstart = _val(master, "DTSTART")
        if isinstance(mstart, datetime):
            r = rid.astimezone(mstart.tzinfo) if mstart.tzinfo else rid.replace(tzinfo=None)
        else:
            r = rid.date()
        ov.add("RECURRENCE-ID", r)
        for a in master.walk("VALARM"):
            ov.add_component(a)
        cal.add_component(ov)
    _apply_fields(ov, f)
    return _finish(cal)


def delete_instance(text, rid: datetime) -> str:
    cal = parse(text)
    master = master_of(cal)
    ov = find_component(cal, rid)
    if ov is not None:
        cal.subcomponents.remove(ov)
    mstart = _val(master, "DTSTART")
    if isinstance(mstart, datetime):
        ex = rid.astimezone(mstart.tzinfo) if mstart.tzinfo else rid.replace(tzinfo=None)
    else:
        ex = rid.date()
    master.add("EXDATE", ex)
    return _finish(cal)


def fields_of(cal, rid=None):
    return fields_of_component(find_component(cal, rid) or master_of(cal))


def fields_of_component(ev):
    s = _val(ev, "DTSTART")
    allday = not isinstance(s, datetime)
    e = s + _duration(ev, s)
    return {
        "summary": _str(ev, "SUMMARY"), "location": _str(ev, "LOCATION"),
        "description": _str(ev, "DESCRIPTION"), "allday": allday,
        "start": to_local(s), "end": to_local(e),
    }


# --------------------------------------------------------------------- todos
def parse_todos(cal, href, cal_url):
    out = []
    if cal is None:
        return out
    for t in cal.walk("VTODO"):
        due = _val(t, "DUE")
        allday = due is not None and not isinstance(due, datetime)
        dl = to_local(due) if due is not None else None
        status = _str(t, "STATUS").upper()
        try:
            prio = int(t.get("PRIORITY", 0) or 0)
        except (TypeError, ValueError):
            prio = 0
        created = _val(t, "CREATED")
        out.append(Todo(
            uid=_str(t, "UID"), href=href, cal_url=cal_url, summary=_str(t, "SUMMARY"),
            completed=status == "COMPLETED" or t.get("COMPLETED") is not None, due=dl,
            due_allday=allday, priority=prio, description=_str(t, "DESCRIPTION"),
            created=to_local(created) if created is not None else None,
            alarms=_alarms(t, dl, dl) if dl else []))
    return out


def new_todo(summary, due=None, due_allday=False, description="", priority=0):
    cal = icalendar.Calendar()
    cal.add("PRODID", PRODID)
    cal.add("VERSION", "2.0")
    t = icalendar.Todo()
    uid = str(uuid.uuid4()).upper()
    t.add("UID", uid)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    t.add("CREATED", now)
    t.add("DTSTAMP", now)
    cal.add_component(t)
    return uid, edit_todo(cal.to_ical().decode(), summary=summary, due=due, due_allday=due_allday,
                          description=description, priority=priority)


def edit_todo(text, summary=None, due=False, due_allday=False, description=None, priority=None, completed=None):
    cal = parse(text)
    t = cal.walk("VTODO")[0]
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if summary is not None:
        if "SUMMARY" in t:
            del t["SUMMARY"]
        t.add("SUMMARY", summary)
    if due is not False:
        if "DUE" in t:
            del t["DUE"]
        for sub in list(t.subcomponents):
            if sub.name == "VALARM":
                t.subcomponents.remove(sub)
        if due is not None:
            t.add("DUE", due.date() if due_allday else _dt_for_write(due, False))
            if not due_allday:
                a = icalendar.Alarm()
                a.add("ACTION", "DISPLAY")
                a.add("DESCRIPTION", "Reminder")
                a.add("TRIGGER", timedelta(0))
                t.add_component(a)
    if description is not None:
        if "DESCRIPTION" in t:
            del t["DESCRIPTION"]
        if description:
            t.add("DESCRIPTION", description)
    if priority is not None:
        if "PRIORITY" in t:
            del t["PRIORITY"]
        if priority:
            t.add("PRIORITY", priority)
    if completed is not None:
        for k in ("STATUS", "COMPLETED", "PERCENT-COMPLETE"):
            if k in t:
                del t[k]
        if completed:
            t.add("STATUS", "COMPLETED")
            t.add("COMPLETED", now)
            t.add("PERCENT-COMPLETE", 100)
        else:
            t.add("STATUS", "NEEDS-ACTION")
    for k in ("LAST-MODIFIED", "DTSTAMP"):
        if k in t:
            del t[k]
    t.add("LAST-MODIFIED", now)
    t.add("DTSTAMP", now)
    return _finish(cal)
