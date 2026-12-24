# Linux iCloud Calendar

**Version 1.1.0 (2026-12-24)**

A fast, native iCloud Calendar and Contacts app for Ubuntu. It talks directly to Apple's official CalDAV and CardDAV servers. There's no browser wrapper and no third-party service in between.

## Features

- iCloud calendars over the officially supported CalDAV protocol
- Month, week, day and list views
- **Quick add** with a plain sentence (Polish or English): type e.g. “Dentysta piątek 15:00”, “Lunch with Anna tomorrow 1pm-2:30pm @ Bistro” or “Urodziny mamy 24 grudnia” in the field above the mini calendar and press Enter; the New event window opens already filled in, ready to save
- **Voice quick add** (PL / EN): click the microphone next to the field and say the event, e.g. “Dentysta w piątek o piętnastej”; recording stops by itself when you stop talking. Speech is recognised offline with faster-whisper; recordings never leave your computer (see “Voice input” below)
- Drag events to move them, drag the bottom edge to resize, drag on empty space to create
- Create, edit and delete events: title, location, all-day, start/end, calendar, repeat, alert, notes
- Repeating events: edit or delete "only this event" or "all events"
- Show or hide individual calendars; shared read-only calendars are respected
- Mini month calendar with busy-day dots
- Search across events
- Alerts as Ubuntu desktop notifications, with "Open" and "Snooze 10 min" buttons
- Global on/off switch for notifications (menu → "Notifications")
- Optional notifications for events without an alert, 0–60 min before (menu → "Notify about events without an alert")
- Birthdays calendar built from your iCloud contacts
- iCloud contacts over CardDAV: browse, search, add, edit, delete, click to call or email, copy fields
- Tray icon showing today's date, upcoming events in the tray menu, close-to-tray
- Light and dark theme following the Ubuntu setting live, with matching light or dark icons in the window, tray and dock
- Two themes (menu → Theme): **System** and **Aurora**, the shared look of the JGu Linux Apps series (lavender / deep navy, violet-to-cyan gradients); both follow light and dark
- Dynamic dock icon showing today's weekday and day, like on macOS; a small systemd user timer updates it at midnight and at login, even when the app is closed
- Polish or English UI, picked automatically from the system language
- Offline cache: the app starts instantly and shows your data without a network connection
- Syncs every 5 minutes, on network reconnect and after resume from suspend
- Optional **Show in GNOME calendar** (menu, off by default): events from the calendars visible in the app also appear in the popover under the top-bar clock. Clicking them there opens this app
- Optional start with the system (menu → "Start with the system")
- Single instance: launching it again brings the window back
- Import a calendar invitation: `linux-icloud-calendar --import invite.ics` opens the New event window filled from the file (used by Linux iCloud Mail's **Add to Calendar**); nothing is saved until you pick a calendar and click Save
- Keyboard shortcuts: Ctrl+N new, Ctrl+R sync, Ctrl+T today, Ctrl+F search, Ctrl+1…4 views, PgUp/PgDn navigate, Ctrl+W hide, Ctrl+Q quit

## Voice input

The speech engine is not inside the .deb because it is large. The first click on the microphone asks to install it: faster-whisper goes into `~/.local/share/linux-icloud-calendar/speech` (about 130 MB), and the first recognition downloads the multilingual Whisper “small” model (about 470 MB). If Linux Español Learning from the same series already installed faster-whisper, its engine and model are reused and nothing is downloaded. Recording uses `arecord` (package `alsa-utils`, installed on Ubuntu by default). To remove the engine, delete `~/.local/share/linux-icloud-calendar/speech`.

What quick add understands (Polish and English): today / tomorrow / pojutrze, weekdays (“piątek”, “w przyszły wtorek”, “next Monday”), dates (“24.12”, “24 grudnia”, “Dec 31”, “2027-01-05”), “za 3 dni” / “in 3 days”, times (“15:00”, “o 15”, “3pm”, “o piętnastej trzydzieści”, “wieczorem”), ranges (“15-16”, “od 10 do 12”, “from 3 to 5pm”), durations (“przez 2 godziny”, “for 30 minutes”) and a place after `@`. Without a time the event is all-day. Everything else becomes the title.

## Install (Ubuntu)

1. Download the newest `linux-icloud-calendar_<version>_all.deb` from the [Releases page](https://github.com/jgu-linux-apps/linux-icloud-calendar/releases/latest).
2. Install it:
   ```
   sudo apt install ./linux-icloud-calendar_<version>_all.deb
   ```
3. Create an app-specific password (see below).
4. Start **Linux iCloud Calendar** from the app grid. Sign in with your Apple ID email and the app-specific password.

## App-specific password

Your normal Apple ID password does not work here. Apple's CalDAV and CardDAV servers can't handle two-factor sign-in codes, so every non-Apple app (Thunderbird, DAVx⁵, this app) needs its own app-specific password.

1. Sign in at https://account.apple.com (with your usual code from the iPhone).
2. Go to **Sign-In and Security → App-Specific Passwords** and click **"+"**.
3. Give it a name, for example "Linux Calendar", and copy the password (`xxxx-xxxx-xxxx-xxxx`). Apple shows it only once.
4. In the app, enter your Apple ID email and paste this password. Dashes are optional.

Good to know:
- Use a separate password for each app, so you can revoke them independently.
- Changing your main Apple ID password revokes all app-specific passwords. The app then asks you to sign in again with a new one.

To update, install the newer .deb the same way. To remove it:
```
sudo apt remove linux-icloud-calendar
```

## Privacy

- Data goes only to `caldav.icloud.com` and `contacts.icloud.com` (and the iCloud servers they redirect to).
- The app-specific password is stored in the system keyring (GNOME Keyring).
- The local cache is kept in `~/.cache/linux-icloud-calendar/`, readable only by your user.
- With **Show in GNOME calendar** on, titles, times and places of events from the visible calendars are copied to `~/.local/share/linux-icloud-calendar/gnome-calendar/` and registered in Evolution Data Server as read-only calendars, so other apps that use it can read them too. Nothing is sent back to iCloud, GNOME gets no password, and alerts are not copied. Turning the switch off or signing out removes the copy; do this before uninstalling the app.
- You can revoke the app-specific password at account.apple.com at any time.

## About Reminders

Since iOS 13, Apple stores upgraded Reminders in a private format that is no longer available over CalDAV. No non-Apple app can reach them, including DAVx⁵, Thunderbird and BusyCal. That is why the app has no Tasks tab. For timed reminders, use an event with an alert: you get a notification on Ubuntu and on your iPhone.

## Building from source

The source code is in the `src/` folder of this repository; the `.deb` packages are not kept in git but attached to [GitHub Releases](https://github.com/jgu-linux-apps/linux-icloud-calendar/releases). Inside `src/`, `sh build_deb.sh` builds `build/linux-icloud-calendar_<version>_all.deb` (the version comes from `VERSION` in `src/lic/app.py`). Pushing a tag `vX.Y.Z` with the same version makes GitHub Actions (`.github/workflows/release.yml`) build the package and publish the release.

## Version history

- 1.1.0 (2026-12-24): **Show in GNOME calendar** (menu, off by default): events from the visible calendars appear in the popover under the top-bar clock, as a local read-only copy. The app now also opens `.ics` files.
- 1.0.0 (2026-12-20): first stable release. **Quick add** with a plain sentence (“Dentysta piątek 15:00”) and **voice quick add** with a microphone button (Polish / English, offline speech recognition with faster-whisper, installed on first use). The Tasks tab is gone: iCloud Reminders are not reachable over CalDAV, so it was always empty.
- 0.1.13 (2026-11-21): the Aurora title bar is now see-through like in the GTK apps of the series: the window's cyan and violet glow shows through it (also when maximised) instead of a flat dark strip.
- 0.1.12 (2026-11-14): new dark icon in the series style: today's date on a deep navy tile (window, tray and dock), the same as the other apps of the series.
- 0.1.10 (2026-11-14): in **Aurora** the window title bar is in the theme colours too (it stayed white): an own bar with the title and round minimise / maximise / close buttons; drag it to move the window, double-click to maximise, drag the edges to resize. **System** keeps the normal title bar.
- 0.1.9 (2026-11-14): new **Aurora** theme (menu → Theme), the same look as the other apps in the series; light and dark follow the system. In Aurora the “today” marker and the current-time line are violet instead of red.
- 0.1.8 (2026-11-13): the **Today** button sits right before the Day / Week / Month / List switcher and stands out (red outline, bold), readable in both light and dark themes; in a narrow window the four view buttons fold into one drop-down (e.g. “Month ▾”) instead of overlapping; fixed the hover highlight (bright yellow in the dark theme, invisible in the light one – Qt reads 8-digit colours as #AARRGGBB); project link in About and in the package.
- 0.1.7 (2026-11-12): `--import` with several events in one file (e.g. a flight there and back from Linux-SkyTrack) opens the New event window for each of them in turn (1/2, 2/2).
- 0.1.6 (2026-11-12): `--import FILE.ics` opens the New event window filled from an invitation (also when the app is already running); used by Linux iCloud Mail 0.2.0.
- 0.1.5 (2026-11-12): license: the app is now published under the Freeware License (No Modifications), see `LICENSE`; free to use and share unmodified, modification is not permitted. No other changes in the app.
- 0.1.4 (2026-11-12): no changes in the app. The repository now keeps the source code in `src/`, and the `.deb` is published on the GitHub Releases page (built by GitHub Actions for every version tag). README: installation from Releases, building from source.
- 0.1.3 (2026-11-06) and earlier: see the git history.

## License

Free of charge for anyone to use and redistribute unmodified. Modification is not permitted. See `LICENSE`.

Created by: JGu  
Supported by Claude
