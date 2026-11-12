"""vCard parsing / editing that keeps everything it does not understand."""
from __future__ import annotations

import base64
import re
import uuid
from dataclasses import dataclass, field
from datetime import date

import vobject

PHONE_LABELS = ["mobile", "iPhone", "home", "work", "main", "other"]
EMAIL_LABELS = ["home", "work", "other"]


@dataclass
class Contact:
    href: str
    book_url: str
    uid: str
    fn: str
    first: str = ""
    last: str = ""
    org: str = ""
    title: str = ""
    phones: list = field(default_factory=list)  # (label, value)
    emails: list = field(default_factory=list)
    addresses: list = field(default_factory=list)  # (label, text)
    birthday: date | None = None
    note: str = ""
    photo: bytes | None = None
    is_group: bool = False

    @property
    def sort_key(self):
        k = (self.last or self.fn or self.org or "").strip().lower()
        return (k == "", k, (self.first or "").lower())

    @property
    def initials(self):
        a = (self.first[:1] + self.last[:1]) or (self.fn[:2] if self.fn else "?")
        return a.upper()


def _label(prop, groups_labels, default="other"):
    grp = getattr(prop, "group", None)
    if grp and grp.lower() in groups_labels:
        lab = groups_labels[grp.lower()]
        m = re.match(r"_\$!<(.+)>!\$_", lab)
        return (m.group(1) if m else lab).lower() if m else lab
    types = [t.lower() for t in prop.params.get("TYPE", [])]
    types = [x for t in types for x in t.split(",")]
    if "iphone" in types:
        return "iPhone"
    if "cell" in types:
        return "mobile"
    for t in ("home", "work", "main"):
        if t in types:
            return t
    return default


def _parse_bday(v: str):
    v = v.strip()
    m = re.match(r"^(\d{4}|--)-?(\d{2})-?(\d{2})", v)
    if not m:
        return None
    y = 1604 if m.group(1) == "--" else int(m.group(1))
    try:
        return date(y, int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def parse_contact(text, href, book_url) -> Contact | None:
    try:
        card = vobject.readOne(text, ignoreUnreadable=True)
    except Exception:
        return None
    c = card.contents
    kind = ""
    for k in ("x-addressbookserver-kind", "kind"):
        if k in c:
            kind = str(c[k][0].value).lower()
    labels = {}
    if "x-ablabel" in c:
        for p in c["x-ablabel"]:
            if getattr(p, "group", None):
                labels[p.group.lower()] = str(p.value)
    first = last = ""
    if "n" in c:
        n = c["n"][0].value
        first, last = (n.given or "").strip(), (n.family or "").strip()
    fn = str(c["fn"][0].value).strip() if "fn" in c else (" ".join(x for x in (first, last) if x))
    org = ""
    if "org" in c:
        v = c["org"][0].value
        org = (v[0] if isinstance(v, list) and v else str(v)).strip()
    if not fn:
        fn = org
    ct = Contact(href=href, book_url=book_url, uid=str(c["uid"][0].value) if "uid" in c else "",
                 fn=fn, first=first, last=last, org=org, is_group=kind == "group")
    if "title" in c:
        ct.title = str(c["title"][0].value)
    for p in c.get("tel", []):
        ct.phones.append((_label(p, labels, "other"), str(p.value).strip()))
    for p in c.get("email", []):
        ct.emails.append((_label(p, labels, "home"), str(p.value).strip()))
    for p in c.get("adr", []):
        a = p.value
        parts = [a.street, " ".join(x for x in (a.code, a.city) if x), a.region, a.country]
        txt = "\n".join(x if isinstance(x, str) else " ".join(x) for x in parts if x)
        if txt.strip():
            ct.addresses.append((_label(p, labels, "home"), txt.strip()))
    if "bday" in c:
        ct.birthday = _parse_bday(str(c["bday"][0].value))
    if "note" in c:
        ct.note = str(c["note"][0].value)
    if "photo" in c:
        v = c["photo"][0].value
        if isinstance(v, bytes):
            ct.photo = v
        elif isinstance(v, str) and v.startswith("data:") and "," in v:
            try:
                ct.photo = base64.b64decode(v.split(",", 1)[1])
            except Exception:
                pass
    return ct


_TYPE_FOR = {"mobile": "CELL", "iPhone": "IPHONE", "home": "HOME", "work": "WORK", "main": "MAIN", "other": "OTHER"}


def _remove(card, name):
    while name in card.contents and card.contents[name]:
        card.remove(card.contents[name][0])


def _remove_grouped_labels(card, groups):
    for p in list(card.contents.get("x-ablabel", [])):
        if getattr(p, "group", None) and p.group.lower() in groups:
            card.remove(p)


def build_contact(existing_text: str | None, d: dict) -> tuple[str, str]:
    """d: first,last,org,title,phones,emails,note,birthday(date|None). Returns (uid, text)."""
    if existing_text:
        card = vobject.readOne(existing_text, ignoreUnreadable=True)
        uid = str(card.uid.value) if "uid" in card.contents else str(uuid.uuid4()).upper()
    else:
        card = vobject.vCard()
        card.add("version").value = "3.0"
        uid = str(uuid.uuid4()).upper()
        card.add("uid").value = uid
        card.add("prodid").value = "-//Linux iCloud Calendar//EN"
    _remove(card, "n")
    card.add("n").value = vobject.vcard.Name(family=d.get("last", ""), given=d.get("first", ""))
    fn = " ".join(x for x in (d.get("first", ""), d.get("last", "")) if x) or d.get("org", "") or "?"
    _remove(card, "fn")
    card.add("fn").value = fn
    _remove(card, "org")
    if d.get("org"):
        card.add("org").value = [d["org"]]
    _remove(card, "title")
    if d.get("title"):
        card.add("title").value = d["title"]
    for name, items in (("tel", d.get("phones")), ("email", d.get("emails"))):
        if items is None:
            continue
        groups = {p.group.lower() for p in card.contents.get(name, []) if getattr(p, "group", None)}
        _remove_grouped_labels(card, groups)
        _remove(card, name)
        for label, value in items:
            if not value.strip():
                continue
            p = card.add(name)
            p.value = value.strip()
            t = _TYPE_FOR.get(label, "OTHER")
            p.params["TYPE"] = ["INTERNET", t] if name == "email" else ["VOICE", t] if t != "IPHONE" else ["CELL", "VOICE", "IPHONE"]
    _remove(card, "note")
    if d.get("note"):
        card.add("note").value = d["note"]
    _remove(card, "bday")
    if d.get("birthday"):
        card.add("bday").value = d["birthday"].strftime("%Y-%m-%d")
    return uid, card.serialize()
