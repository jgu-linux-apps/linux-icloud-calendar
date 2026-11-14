"""Dynamic launcher (dock) icon: today's weekday + day, light/dark. No Qt needed.

Written to ~/.local/share/icons/hicolor/scalable/apps/, which overrides the system
icon. Run by the app itself and by a systemd user timer at midnight / login, so the
date is right even when the app is closed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from datetime import date
from pathlib import Path

APP_ID = "linux-icloud-calendar"

WD_PL = ["PON", "WT", "ŚR", "CZW", "PT", "SOB", "NDZ"]
WD_EN = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def gnome_dark():
    """True/False from GNOME settings (Ubuntu), None if unknown."""
    if not shutil.which("gsettings"):
        return None

    def get(key):
        try:
            r = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", key],
                               capture_output=True, text=True, timeout=2)
            return r.stdout.strip().strip("'").lower() if r.returncode == 0 else ""
        except Exception:
            return ""
    cs = get("color-scheme")
    if "dark" in cs:
        return True
    if "light" in cs:
        return False
    gt = get("gtk-theme")
    if gt:
        return "dark" in gt
    return False if cs == "default" else None


def svg(dark: bool, d: date | None = None, lang: str | None = None) -> str:
    d = d or date.today()
    if lang is None:
        from .i18n import lang as _lang
        lang = _lang()
    wd = (WD_PL if lang == "pl" else WD_EN)[d.weekday()]
    if dark:
        bg1, bg2, red, num, shadow, edge = "#3A3A3C", "#1C1C1E", "#FF453A", "#F5F5F7", "0.45", "#48484A"
    else:
        bg1, bg2, red, num, shadow, edge = "#FFFFFF", "#F2F2F5", "#FF3B30", "#1D1D1F", "0.22", "#E5E5EA"
    font = "Ubuntu, Cantarell, 'Noto Sans', 'DejaVu Sans', sans-serif"
    size = 132 if d.day < 10 else 124
    if dark:
        # series dark style: deep navy tile (the same as the other apps of the series)
        return f"""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <rect x="10" y="10" width="236" height="236" rx="58" fill="#151827"/>
  <text x="128" y="84" text-anchor="middle" font-family="{font}" font-size="42" font-weight="700" letter-spacing="2" fill="#FF5A5F">{wd}</text>
  <text x="128" y="204" text-anchor="middle" font-family="{font}" font-size="{size - 8}" font-weight="400" fill="#F5F5F7">{d.day}</text>
</svg>
"""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{bg1}"/><stop offset="1" stop-color="{bg2}"/></linearGradient>
    <filter id="sh" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="4" stdDeviation="5" flood-color="#000" flood-opacity="{shadow}"/></filter>
  </defs>
  <g filter="url(#sh)"><rect x="18" y="18" width="220" height="220" rx="50" fill="url(#bg)" stroke="{edge}" stroke-width="1.5"/></g>
  <text x="128" y="78" text-anchor="middle" font-family="{font}" font-size="44" font-weight="700" letter-spacing="1" fill="{red}">{wd}</text>
  <text x="128" y="206" text-anchor="middle" font-family="{font}" font-size="{size}" font-weight="400" fill="{num}">{d.day}</text>
</svg>
"""


def icon_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg"


def install(dark: bool | None = None) -> bool:
    """Write the icon if it changed. Returns True when the file was updated."""
    try:
        if dark is None:
            dark = bool(gnome_dark())
        f = icon_path()
        data = svg(dark)
        if f.exists() and f.read_text(encoding="utf-8") == data:
            return False
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(data, encoding="utf-8")
        tmp.replace(f)
        # bump directory mtimes so GNOME Shell's icon theme notices the change
        p = f.parent
        for _ in range(4):
            os.utime(p, None)
            p = p.parent
        return True
    except Exception:
        return False
