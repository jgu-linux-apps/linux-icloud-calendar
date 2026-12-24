"""PL / EN strings. Polish when the system language is Polish, else English."""
import locale
import os

_T = {
    "app": ("Linux iCloud Calendar", "Linux iCloud Calendar"),
    "calendar": ("Kalendarz", "Calendar"),
    "tasks": ("Zadania", "Tasks"),
    "contacts": ("Kontakty", "Contacts"),
    "today": ("Dziś", "Today"),
    "day": ("Dzień", "Day"),
    "week": ("Tydzień", "Week"),
    "month": ("Miesiąc", "Month"),
    "list": ("Lista", "List"),
    "quick_add_ph": ("+ Dentysta piątek 15:00", "+ Dentist Friday 3pm"),
    "quick_add_tip": ("Wpisz wydarzenie zwykłym zdaniem i naciśnij Enter, np. „Dentysta piątek 15:00”, „Kino jutro 19:30–21:30 @ Helios”, „Urodziny mamy 24 grudnia”.",
                      "Type an event as a plain sentence and press Enter, e.g. “Dentist Friday 3pm”, “Cinema tomorrow 7:30pm-9:30pm @ Odeon”, “Mom's birthday December 24”."),
    "voice_tip": ("Dodaj wydarzenie głosowo (PL / EN)", "Add an event by voice (PL / EN)"),
    "voice_listening": ("Słucham… powiedz np. „Dentysta w piątek o piętnastej”", "Listening… say e.g. “Dentist on Friday at 3 pm”"),
    "voice_recognizing": ("Rozpoznaję…", "Recognizing…"),
    "voice_first_model": ("Rozpoznaję… (za pierwszym razem pobieram model mowy, ok. 470 MB)", "Recognizing… (first time: downloading the speech model, about 470 MB)"),
    "voice_installing": ("Instaluję silnik rozpoznawania mowy…", "Installing the speech recognition engine…"),
    "voice_not_heard": ("Nic nie usłyszałem. Spróbuj jeszcze raz.", "I didn't hear anything. Please try again."),
    "voice_no_mic": ("Nie mogę użyć mikrofonu (brak programu arecord z pakietu alsa-utils albo brak dostępu).", "Can't use the microphone (arecord from alsa-utils is missing or access was denied)."),
    "voice_failed": ("Rozpoznawanie mowy nie powiodło się: {e}", "Speech recognition failed: {e}"),
    "voice_install_q": ("Do rozpoznawania mowy potrzebny jest silnik faster-whisper (działa offline, nagrania nie opuszczają komputera). Zostanie pobrany do ~/.local/share/linux-icloud-calendar — razem ok. 0,6 GB. Zainstalować teraz?",
                        "Voice input needs the faster-whisper engine (it works offline; recordings never leave your computer). It will be downloaded to ~/.local/share/linux-icloud-calendar — about 0.6 GB in total. Install it now?"),
    "voice_install": ("Zainstaluj", "Install"),
    "new_event": ("Nowe wydarzenie", "New event"),
    "import_failed": ("Nie udało się odczytać wydarzenia z pliku .ics.", "Could not read an event from the .ics file."),
    "import_no_calendar": ("Brak kalendarza, do którego można dodać wydarzenie.", "There is no calendar you can add the event to."),
    "edit_event": ("Edytuj wydarzenie", "Edit event"),
    "sync": ("Synchronizuj", "Sync"),
    "sync_now": ("Synchronizuj teraz", "Sync now"),
    "syncing": ("Synchronizacja…", "Syncing…"),
    "synced": ("Zsynchronizowano {t}", "Synced {t}"),
    "offline": ("Brak połączenia — pokazuję zapisane dane", "Offline — showing cached data"),
    "calendars": ("Kalendarze", "Calendars"),
    "birthdays": ("Urodziny", "Birthdays"),
    "birthday_of": ("Urodziny: {n}", "{n}'s birthday"),
    "all_day": ("Cały dzień", "All-day"),
    "title": ("Tytuł", "Title"),
    "location": ("Miejsce", "Location"),
    "starts": ("Początek", "Starts"),
    "ends": ("Koniec", "Ends"),
    "repeat": ("Powtarzaj", "Repeat"),
    "alert": ("Alert", "Alert"),
    "notes": ("Notatki", "Notes"),
    "save": ("Zapisz", "Save"),
    "cancel": ("Anuluj", "Cancel"),
    "delete": ("Usuń", "Delete"),
    "edit": ("Edytuj", "Edit"),
    "close": ("Zamknij", "Close"),
    "never": ("Nigdy", "Never"),
    "daily": ("Codziennie", "Every day"),
    "weekly": ("Co tydzień", "Every week"),
    "monthly": ("Co miesiąc", "Every month"),
    "yearly": ("Co roku", "Every year"),
    "custom": ("Niestandardowo (bez zmian)", "Custom (unchanged)"),
    "none": ("Brak", "None"),
    "at_time": ("W chwili wydarzenia", "At time of event"),
    "min_before": ("{n} min przed", "{n} min before"),
    "hour_before": ("1 godz. przed", "1 hour before"),
    "hours_before": ("{n} godz. przed", "{n} hours before"),
    "day_before": ("1 dzień przed", "1 day before"),
    "days_before": ("{n} dni przed", "{n} days before"),
    "week_before": ("1 tydzień przed", "1 week before"),
    "only_this": ("Tylko to wydarzenie", "Only this event"),
    "all_events": ("Wszystkie wydarzenia", "All events"),
    "recurring_edit_q": ("To wydarzenie się powtarza. Co zmienić?", "This is a repeating event. What do you want to change?"),
    "recurring_del_q": ("To wydarzenie się powtarza. Co usunąć?", "This is a repeating event. What do you want to delete?"),
    "delete_q": ("Usunąć „{n}”?", "Delete “{n}”?"),
    "readonly": ("Tylko do odczytu", "Read-only"),
    "untitled": ("Nowe wydarzenie", "New Event"),
    "more": ("+{n} więcej", "+{n} more"),
    "no_events": ("Brak wydarzeń", "No events"),
    "search": ("Szukaj", "Search"),
    "search_events": ("Szukaj wydarzeń…", "Search events…"),
    "search_contacts": ("Szukaj kontaktów…", "Search contacts…"),
    "show": ("Pokaż", "Show"),
    "quit": ("Zakończ", "Quit"),
    "gnome_cal": ("Pokazuj w kalendarzu GNOME", "Show in GNOME calendar"),
    "gnome_cal_tip": ("Wydarzenia z widocznych kalendarzy pojawią się w okienku pod zegarem. Tylko podgląd.",
                      "Events from the visible calendars appear in the popover under the clock. View only."),
    "gnome_cal_failed": ("Nie udało się połączyć z kalendarzem GNOME: {e}", "Could not reach the GNOME calendar: {e}"),
    "autostart": ("Uruchamiaj przy starcie systemu", "Start with the system"),
    "theme": ("Motyw", "Theme"),
    "theme_system": ("Systemowy (jasny / ciemny)", "System (light / dark)"),
    "theme_aurora": ("Aurora (jasny / ciemny)", "Aurora (light / dark)"),
    "notifications": ("Powiadomienia", "Notifications"),
    "sign_out": ("Wyloguj", "Sign out"),
    "about": ("O programie", "About"),
    "menu": ("Menu", "Menu"),
    "notify_no_alert": ("Powiadamiaj o wydarzeniach bez alertu", "Notify about events without an alert"),
    "snooze": ("Odłóż 10 min", "Snooze 10 min"),
    "open": ("Otwórz", "Open"),
    "now": ("teraz", "now"),
    "in_min": ("za {n} min", "in {n} min"),
    "started": ("rozpoczęte", "started"),
    "next_event": ("Następne: {e}", "Next: {e}"),
    "nothing_today": ("Brak wydarzeń dziś", "Nothing today"),
    # login
    "login_title": ("Zaloguj się do iCloud", "Sign in to iCloud"),
    "apple_id": ("Apple ID (e-mail)", "Apple ID (email)"),
    "app_password": ("Hasło dla aplikacji", "App-specific password"),
    "login_info": ("Apple wymaga hasła dla aplikacji (nie Twojego hasła Apple ID). "
                   "Utwórz je na <a href='https://account.apple.com/account/manage'>account.apple.com</a> → "
                   "Logowanie i bezpieczeństwo → Hasła dla aplikacji.",
                   "Apple requires an app-specific password (not your Apple ID password). "
                   "Create one at <a href='https://account.apple.com/account/manage'>account.apple.com</a> → "
                   "Sign-In and Security → App-Specific Passwords."),
    "login_privacy": ("Dane trafiają wyłącznie do serwerów Apple (caldav/contacts.icloud.com). "
                      "Hasło jest w systemowym pęku kluczy.",
                      "Data goes only to Apple's servers (caldav/contacts.icloud.com). "
                      "The password is kept in the system keyring."),
    "sign_in": ("Zaloguj", "Sign in"),
    "signing_in": ("Logowanie…", "Signing in…"),
    "login_failed": ("Nieprawidłowy Apple ID lub hasło dla aplikacji.", "Wrong Apple ID or app-specific password."),
    "conn_failed": ("Nie można połączyć z iCloud: {e}", "Can't connect to iCloud: {e}"),
    "session_expired": ("Hasło dla aplikacji przestało działać — zaloguj się ponownie.",
                        "The app-specific password stopped working — please sign in again."),
    # tasks
    "new_task": ("Nowe zadanie…", "New task…"),
    "add": ("Dodaj", "Add"),
    "due": ("Termin", "Due"),
    "no_due": ("Bez terminu", "No due date"),
    "priority": ("Priorytet", "Priority"),
    "prio_none": ("Brak", "None"),
    "prio_low": ("Niski", "Low"),
    "prio_med": ("Średni", "Medium"),
    "prio_high": ("Wysoki", "High"),
    "show_completed": ("Pokaż ukończone", "Show completed"),
    "edit_task": ("Edytuj zadanie", "Edit task"),
    "overdue": ("Po terminie", "Overdue"),
    "no_task_lists": ("Brak list zadań CalDAV na tym koncie",
                      "No CalDAV task lists on this account"),
    "no_task_lists_info": (
        "Apple od iOS 13 przechowuje uaktualnione Przypomnienia poza CalDAV, więc żadna aplikacja spoza Apple "
        "(także DAVx⁵ czy Thunderbird) nie ma do nich dostępu.\n\n"
        "Tu zobaczysz listy zadań CalDAV, jeśli istnieją na koncie. Na przypomnienia o terminach "
        "użyj wydarzeń z alertem — dostaniesz powiadomienie na Ubuntu i na iPhonie.",
        "Since iOS 13 Apple keeps upgraded Reminders outside CalDAV, so no non-Apple app "
        "(DAVx⁵, Thunderbird, …) can reach them.\n\n"
        "CalDAV task lists show up here if the account has any. For timed reminders use "
        "events with an alert — you'll be notified on Ubuntu and on your iPhone."),
    "tasks_empty": ("Brak zadań", "No tasks"),
    # contacts
    "new_contact": ("Nowy kontakt", "New contact"),
    "edit_contact": ("Edytuj kontakt", "Edit contact"),
    "first_name": ("Imię", "First name"),
    "last_name": ("Nazwisko", "Last name"),
    "company": ("Firma", "Company"),
    "job_title": ("Stanowisko", "Job title"),
    "phone": ("Telefon", "Phone"),
    "email": ("E-mail", "Email"),
    "address": ("Adres", "Address"),
    "birthday": ("Urodziny", "Birthday"),
    "add_phone": ("+ telefon", "+ phone"),
    "add_email": ("+ e-mail", "+ email"),
    "no_contact": ("Wybierz kontakt", "Select a contact"),
    "contacts_count": ("{n} kontaktów", "{n} contacts"),
    "copy": ("Kopiuj", "Copy"),
    "copied": ("Skopiowano", "Copied"),
    "lbl_mobile": ("komórka", "mobile"), "lbl_iPhone": ("iPhone", "iPhone"), "lbl_home": ("dom", "home"),
    "lbl_work": ("praca", "work"), "lbl_main": ("główny", "main"), "lbl_other": ("inny", "other"),
    "error": ("Błąd", "Error"),
    "save_failed": ("Nie udało się zapisać: {e}", "Couldn't save: {e}"),
    "conflict": ("Wydarzenie zmieniło się na innym urządzeniu — odświeżono, spróbuj ponownie.",
                 "The item changed on another device — refreshed, please try again."),
    "about_text": ("<b>Linux iCloud Calendar</b> {v}<br>Kalendarz, zadania i kontakty iCloud dla Ubuntu.<br>"
                   "Protokoły CalDAV / CardDAV, bez pośredników.<br><br>Created by: JGu<br>Supported by Claude",
                   "<b>Linux iCloud Calendar</b> {v}<br>iCloud calendar, tasks and contacts for Ubuntu.<br>"
                   "CalDAV / CardDAV, no middlemen.<br><br>Created by: JGu<br>Supported by Claude"),
    "tray_hint": ("Aplikacja działa w zasobniku. Zakończ z menu ikony.",
                  "The app keeps running in the tray. Quit from the icon menu."),
    "week_short": ("tydz. {n}", "W{n}"),
    "calendar_lbl": ("Kalendarz", "Calendar"),
    "go_to_date": ("Idź do daty", "Go to date"),
}

_lang = None


def lang():
    global _lang
    if _lang is None:
        v = os.environ.get("LIC_LANG")
        if not v:
            for k in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
                if os.environ.get(k):
                    v = os.environ[k]
                    break
        if not v:
            try:
                v = locale.getlocale()[0] or ""
            except Exception:
                v = ""
        _lang = "pl" if v.lower().startswith("pl") else "en"
    return _lang


def tr(key, **kw):
    pair = _T.get(key)
    s = key if pair is None else pair[0 if lang() == "pl" else 1]
    return s.format(**kw) if kw else s
