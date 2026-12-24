#!/bin/sh
set -e
V=$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$(dirname "$0")/src/lic/app.py")  # single source: src/lic/app.py
P=linux-icloud-calendar
cd "$(dirname "$0")"
R=build/${P}_${V}_all
rm -rf build && mkdir -p $R/DEBIAN $R/usr/bin $R/usr/lib/$P $R/usr/share/applications \
  $R/usr/share/icons/hicolor/scalable/apps $R/usr/share/doc/$P
cp -r src/lic src/main.py $R/usr/lib/$P/
find $R -name __pycache__ -prune -exec rm -rf {} +
printf '#!/bin/sh\nexec /usr/bin/python3 /usr/lib/%s/main.py "$@"\n' $P > $R/usr/bin/$P
chmod 755 $R/usr/bin/$P $R/usr/lib/$P/main.py
cp assets/$P.svg $R/usr/share/icons/hicolor/scalable/apps/
cat > $R/usr/share/applications/$P.desktop <<D
[Desktop Entry]
Type=Application
Name=Linux iCloud Calendar
GenericName=Calendar
GenericName[pl]=Kalendarz
Comment=iCloud calendar, tasks and contacts
Comment[pl]=Kalendarz, zadania i kontakty iCloud
Exec=$P %U
Icon=$P
Terminal=false
MimeType=text/calendar;
Categories=Office;Calendar;ContactManagement;Qt;
Keywords=icloud;calendar;caldav;carddav;contacts;apple;kalendarz;kontakty;
StartupWMClass=$P
StartupNotify=true
SingleMainWindow=true
Actions=new-event;

[Desktop Action new-event]
Name=New event
Name[pl]=Nowe wydarzenie
Exec=$P
D
mkdir -p $R/usr/lib/systemd/user/timers.target.wants
cat > $R/usr/lib/systemd/user/$P-icon.service <<U
[Unit]
Description=Linux iCloud Calendar: update the dock icon with today's date

[Service]
Type=oneshot
ExecStart=/usr/bin/$P --update-icon
U
cat > $R/usr/lib/systemd/user/$P-icon.timer <<U
[Unit]
Description=Linux iCloud Calendar: daily dock icon update

[Timer]
OnStartupSec=3
OnCalendar=*-*-* 00:00:05
AccuracySec=1s
Persistent=true

[Install]
WantedBy=timers.target
U
ln -s ../$P-icon.timer $R/usr/lib/systemd/user/timers.target.wants/$P-icon.timer
cp README.md LICENSE $R/usr/share/doc/$P/
cp LICENSE $R/usr/share/doc/$P/copyright
SIZE=$(du -sk $R/usr | cut -f1)
cat > $R/DEBIAN/control <<C
Package: $P
Version: $V
Section: utils
Priority: optional
Architecture: all
Installed-Size: $SIZE
Maintainer: Jaro <jaroslawguza83@gmail.com>
Homepage: https://github.com/jgu-linux-apps/linux-icloud-calendar
Depends: python3 (>= 3.10), python3-pyqt6, python3-requests, python3-icalendar, python3-dateutil, python3-vobject, python3-keyring, python3-secretstorage, python3-gi, libnotify-bin
Recommends: evolution-data-server, gnome-shell-extension-appindicator, alsa-utils
Description: Fast iCloud Calendar, Tasks and Contacts client for Ubuntu
 Linux iCloud Calendar talks directly to Apple's official CalDAV and CardDAV
 servers (caldav.icloud.com, contacts.icloud.com) using an app-specific
 password. Month, week, day and list views, drag and drop, repeating events,
 alerts as desktop notifications, contacts with birthdays, CalDAV task lists,
 tray icon with today's date, light/dark theme following the system,
 Polish and English UI.
C
cat > $R/DEBIAN/postinst <<'S'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
exit 0
S
cp $R/DEBIAN/postinst $R/DEBIAN/postrm
cat >> $R/DEBIAN/postinst <<'S'
S
# start the icon timer right away for users who are logged in now (best effort)
sed -i '$d' $R/DEBIAN/postinst
cat >> $R/DEBIAN/postinst <<'S'
if command -v loginctl >/dev/null; then
  for u in $(loginctl list-users --no-legend 2>/dev/null | awk '{print $2}'); do
    systemctl --user -M "$u@" daemon-reload >/dev/null 2>&1 || true
    systemctl --user -M "$u@" start linux-icloud-calendar-icon.timer linux-icloud-calendar-icon.service >/dev/null 2>&1 || true
  done
fi
exit 0
S
chmod 755 $R/DEBIAN/postinst $R/DEBIAN/postrm
dpkg-deb --root-owner-group --build $R build/ >/dev/null
echo build/${P}_${V}_all.deb
