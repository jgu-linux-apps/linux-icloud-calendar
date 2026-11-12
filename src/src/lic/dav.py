"""Minimal CalDAV / CardDAV client tuned for iCloud.

Only talks to the servers given (caldav.icloud.com / contacts.icloud.com by
default). Nothing is sent anywhere else.
"""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests

NS = {
    "d": "DAV:",
    "c": "urn:ietf:params:xml:ns:caldav",
    "card": "urn:ietf:params:xml:ns:carddav",
    "cs": "http://calendarserver.org/ns/",
    "ic": "http://apple.com/ns/ical/",
}
for _p, _u in NS.items():
    ET.register_namespace(_p, _u)

CALDAV_ROOT = os.environ.get("LIC_CALDAV_URL", "https://caldav.icloud.com/")
CARDDAV_ROOT = os.environ.get("LIC_CARDDAV_URL", "https://contacts.icloud.com/")
USER_AGENT = "LinuxICloudCalendar/1.0"


class DavError(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


class AuthError(DavError):
    pass


def _q(tag: str) -> str:
    p, t = tag.split(":", 1)
    return "{%s}%s" % (NS[p], t)


@dataclass
class Collection:
    url: str
    name: str
    color: str = "#1E88E5"
    ctag: str = ""
    components: list = field(default_factory=list)  # VEVENT / VTODO
    readonly: bool = False
    order: int = 0
    kind: str = "calendar"  # calendar | addressbook


@dataclass
class Resource:
    href: str  # absolute url
    etag: str
    data: str


class DavClient:
    def __init__(self, username: str, password: str, timeout: int = 30):
        self.s = requests.Session()
        self.s.auth = (username, password)
        self.s.headers["User-Agent"] = USER_AGENT
        self.timeout = timeout

    # ---------------------------------------------------------------- http
    def _req(self, method, url, body=None, headers=None, ok=(200, 201, 204, 207)):
        h = {"Content-Type": "application/xml; charset=utf-8"}
        if headers:
            h.update(headers)
        for _ in range(6):
            try:
                r = self.s.request(method, url, data=body.encode("utf-8") if isinstance(body, str) else body,
                                   headers=h, timeout=self.timeout, allow_redirects=False)
            except requests.RequestException as e:
                raise DavError(str(e)) from e
            if r.status_code in (301, 302, 307, 308) and "Location" in r.headers:
                url = urljoin(url, r.headers["Location"])
                continue
            break
        if r.status_code == 401:
            raise AuthError("unauthorized", 401)
        if r.status_code not in ok:
            raise DavError(f"{method} {urlparse(url).path} -> HTTP {r.status_code}", r.status_code)
        r.final_url = url
        return r

    def _multistatus(self, r):
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError as e:
            raise DavError(f"bad XML: {e}") from e
        out = []
        for resp in root.findall(_q("d:response")):
            href_el = resp.find(_q("d:href"))
            if href_el is None or not href_el.text:
                continue
            href = urljoin(r.final_url, href_el.text.strip())
            props = {}
            for ps in resp.findall(_q("d:propstat")):
                st = ps.find(_q("d:status"))
                if st is not None and st.text and " 200" not in st.text:
                    continue
                prop = ps.find(_q("d:prop"))
                if prop is None:
                    continue
                for child in prop:
                    props[child.tag] = child
            out.append((href, props))
        return out

    def propfind(self, url, props_xml, depth="0"):
        body = ('<?xml version="1.0" encoding="utf-8"?>'
                '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" '
                'xmlns:card="urn:ietf:params:xml:ns:carddav" xmlns:cs="http://calendarserver.org/ns/" '
                'xmlns:ic="http://apple.com/ns/ical/"><d:prop>%s</d:prop></d:propfind>' % props_xml)
        r = self._req("PROPFIND", url, body, {"Depth": depth})
        return self._multistatus(r)

    def report(self, url, body, depth="1"):
        r = self._req("REPORT", url, body, {"Depth": depth})
        return self._multistatus(r)

    @staticmethod
    def _text(props, tag):
        el = props.get(_q(tag))
        if el is None:
            return ""
        return (el.text or "").strip()

    @staticmethod
    def _href(props, tag, base):
        el = props.get(_q(tag))
        if el is None:
            return None
        h = el.find(_q("d:href"))
        if h is None or not h.text:
            return None
        return urljoin(base, h.text.strip())

    # ------------------------------------------------------------ discovery
    def _principal(self, root):
        res = self.propfind(root, "<d:current-user-principal/>")
        for href, props in res:
            p = self._href(props, "d:current-user-principal", href)
            if p:
                return p
        raise DavError("no principal")

    def calendar_home(self):
        p = self._principal(CALDAV_ROOT)
        for href, props in self.propfind(p, "<c:calendar-home-set/>"):
            h = self._href(props, "c:calendar-home-set", href)
            if h:
                return h
        raise DavError("no calendar-home-set")

    def addressbook_home(self):
        p = self._principal(CARDDAV_ROOT)
        for href, props in self.propfind(p, "<card:addressbook-home-set/>"):
            h = self._href(props, "card:addressbook-home-set", href)
            if h:
                return h
        raise DavError("no addressbook-home-set")

    def verify(self):
        """Raises AuthError on bad credentials."""
        self._principal(CALDAV_ROOT)

    # ---------------------------------------------------------- calendars
    def list_calendars(self, home):
        props = ("<d:displayname/><d:resourcetype/><cs:getctag/><d:sync-token/>"
                 "<c:supported-calendar-component-set/><ic:calendar-color/><ic:calendar-order/>"
                 "<d:current-user-privilege-set/>")
        out = []
        for href, p in self.propfind(home, props, "1"):
            rt = p.get(_q("d:resourcetype"))
            if rt is None or rt.find(_q("c:calendar")) is None:
                continue
            comps = []
            scs = p.get(_q("c:supported-calendar-component-set"))
            if scs is not None:
                comps = [c.get("name", "").upper() for c in scs.findall(_q("c:comp"))]
            if not comps:
                comps = ["VEVENT", "VTODO"]
            if "VEVENT" not in comps and "VTODO" not in comps:
                continue
            color = self._text(p, "ic:calendar-color") or "#1E88E5"
            if len(color) == 9 and color.startswith("#"):
                color = color[:7]
            readonly = False
            privs = p.get(_q("d:current-user-privilege-set"))
            if privs is not None:
                names = {child.tag for pr in privs.findall(_q("d:privilege")) for child in pr}
                if names and not ({_q("d:write"), _q("d:write-content"), _q("d:all")} & names):
                    readonly = True
            try:
                order = int(self._text(p, "ic:calendar-order") or 0)
            except ValueError:
                order = 0
            name = self._text(p, "d:displayname") or urlparse(href).path.rstrip("/").split("/")[-1]
            ctag = self._text(p, "cs:getctag") or self._text(p, "d:sync-token")
            out.append(Collection(href, name, color, ctag, comps, readonly, order))
        out.sort(key=lambda c: (c.order, c.name.lower()))
        return out

    @staticmethod
    def _utc(dt: datetime) -> str:
        return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def fetch_calendar(self, url, comp="VEVENT", start: datetime | None = None, end: datetime | None = None):
        tr = ""
        if start and end:
            tr = '<c:time-range start="%s" end="%s"/>' % (self._utc(start), self._utc(end))
        body = ('<?xml version="1.0" encoding="utf-8"?>'
                '<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
                '<d:prop><d:getetag/><c:calendar-data/></d:prop>'
                '<c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="%s">%s</c:comp-filter>'
                '</c:comp-filter></c:filter></c:calendar-query>' % (comp, tr))
        out = []
        for href, p in self.report(url, body):
            data = self._text(p, "c:calendar-data")
            if not data:
                continue
            out.append(Resource(href, self._text(p, "d:getetag"), data))
        return out

    # -------------------------------------------------------- addressbooks
    def list_addressbooks(self, home):
        out = []
        for href, p in self.propfind(home, "<d:displayname/><d:resourcetype/><cs:getctag/><d:sync-token/>", "1"):
            rt = p.get(_q("d:resourcetype"))
            if rt is None or rt.find(_q("card:addressbook")) is None:
                continue
            name = self._text(p, "d:displayname") or "Contacts"
            ctag = self._text(p, "cs:getctag") or self._text(p, "d:sync-token")
            out.append(Collection(href, name, "#8E8E93", ctag, [], False, 0, "addressbook"))
        return out

    def fetch_addressbook(self, url):
        listing = self.propfind(url, "<d:getetag/><d:resourcetype/>", "1")
        hrefs = []
        for href, p in listing:
            if href.rstrip("/") == url.rstrip("/"):
                continue
            rt = p.get(_q("d:resourcetype"))
            if rt is not None and len(list(rt)):
                continue
            hrefs.append(href)
        out = []
        for i in range(0, len(hrefs), 100):
            chunk = hrefs[i:i + 100]
            body = ('<?xml version="1.0" encoding="utf-8"?>'
                    '<card:addressbook-multiget xmlns:d="DAV:" xmlns:card="urn:ietf:params:xml:ns:carddav">'
                    '<d:prop><d:getetag/><card:address-data/></d:prop>%s</card:addressbook-multiget>'
                    % "".join("<d:href>%s</d:href>" % _xml_escape(urlparse(h).path) for h in chunk))
            for href, p in self.report(url, body):
                data = self._text(p, "card:address-data")
                if data:
                    out.append(Resource(href, self._text(p, "d:getetag"), data))
        return out

    # --------------------------------------------------------------- write
    def put(self, url, data: str, etag: str | None = None, content_type="text/calendar; charset=utf-8"):
        h = {"Content-Type": content_type}
        if etag:
            h["If-Match"] = etag
        else:
            h["If-None-Match"] = "*"
        r = self._req("PUT", url, data, h, ok=(200, 201, 204))
        return r.headers.get("ETag", "")

    def delete(self, url, etag: str | None = None):
        h = {}
        if etag:
            h["If-Match"] = etag
        self._req("DELETE", url, None, h, ok=(200, 204, 404))

    def get(self, url):
        r = self._req("GET", url, None, {}, ok=(200,))
        return Resource(url, r.headers.get("ETag", ""), r.text)


def _xml_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
