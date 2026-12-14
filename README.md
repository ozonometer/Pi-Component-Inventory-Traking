# Raspberry Pi Electronics Inventory

A small Flask and SQLite inventory app for Integrated Circuits, Miscellaneous, Transistors, Diodes, Tubes, and Modules. It uses only Python's built-in SQLite support and is suitable for a Raspberry Pi 3.

## Quick Notes

After pushing changes to Pi restart server

```sh
sudo systemctl restart pi-webapp.service
```

Monitor logs on Pi

```sh
sudo journalctl -u pi-webapp.service -f
```

## Install and run

Use Python 3.8 or newer. From the project directory on Raspberry Pi OS:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

The app listens on Flask's local development address by default. To access it from another device on your network, run it with:

```sh
flask --app app run --host=0.0.0.0
```

Open the Raspberry Pi's address on port 5000 in a browser. For use beyond a trusted local network, run Flask behind an appropriate production WSGI server and configure network access securely.

## Deploy updates to Raspberry Pi

1. On the Pi, find the application directory /home/mykola/pi-webapp, Python environment, and any database configuration used by the existing service:

   ```sh
   sudo systemctl cat pi-webapp.service
   sudo systemctl show pi-webapp.service -p WorkingDirectory -p ExecStart -p Environment -p EnvironmentFiles
   ```

   Check any listed environment files as well. If `PI_INVENTORY_DATABASE` is not set, the database is `app.db` beside the deployed `app.py`.

2. Back up the Pi's database before deploying. The following uses SQLite's online backup API, which also handles an active write-ahead log. Replace both paths; choose a new backup filename that does not already exist:

   ```sh
   python3 - /path/to/actual/app.db /path/to/new/backup.db <<'PY'
   import sqlite3
   import sys
   from pathlib import Path

   source = Path(sys.argv[1]).resolve(strict=True)
   destination = Path(sys.argv[2])
   if destination.exists():
       raise SystemExit('Backup file already exists; choose a new filename')
   with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as db:
       with sqlite3.connect(destination) as backup:
           db.backup(backup)
   PY
   ```

   **The first startup of this version creates the Miscellaneous table and deletes the legacy `notes` table.** Keep the backup if you need those notes. Do not upload or overwrite the Pi's database when copying application files.

3. From PowerShell in the Windows project directory, upload the application files. Replace `pi@raspberrypi.local` and `/home/pi/pi-webapp/` with your Pi's login, address, and service application directory:

   ```powershell
   scp .\app.py .\requirements.txt pi@raspberrypi.local:/home/pi/pi-webapp/
   scp -r .\templates .\static pi@raspberrypi.local:/home/pi/pi-webapp/
   ```

   If `requirements.txt` changed, install it on the Pi using the Python environment identified in `ExecStart`, for example `/path/to/venv/bin/python -m pip install -r /path/to/app/requirements.txt`.

4. On the Pi, restart the service and check its status:

   ```sh
   sudo systemctl restart pi-webapp.service
   sudo systemctl status pi-webapp.service --no-pager -l
   sudo journalctl -u pi-webapp.service -n 50 --no-pager
   ```

   Open the app and hard-refresh the browser (`Ctrl+Shift+R`). If the old page remains, check the service directory, Pi address, and port.

## Database

The SQLite database defaults to `app.db` beside `app.py`. Set `PI_INVENTORY_DATABASE` to use a different file, for example:

```sh
PI_INVENTORY_DATABASE=/path/to/inventory.db python app.py
```

On startup, the app creates the six inventory tables if needed and removes the legacy `notes` table. Existing inventory records are preserved, and startup adds missing columns to older inventory tables without deleting their data. Each category contains `id`, `name`, `description`, `location`, `notes`, `quantity`, `created`, and `updated`; integrated circuits, miscellaneous, transistors, and diodes also have a `package` column with `Through-Hole` and `Surface Mount` selections. Tubes and Modules have the same columns and do not have a package field. The Miscellaneous table uses the same columns as Integrated Circuits. Existing records receive an empty package value until you edit them. New records get `created` and `updated` UTC timestamps; editing a record changes only `updated`. The `created` timestamp is stored for recordkeeping but is not shown in the UI or included in search. The `updated` timestamp is stored in UTC and appears in each category and global search result as **Last Modified** in the Raspberry Pi/server's configured local timezone, with its UTC offset shown; it can be sorted in either direction. Records with unknown `updated` values (`NULL`) display as **Unknown** and sort first ascending or last descending. Existing records retain unknown timestamp values after migration; their `updated` value is populated on the next successful edit. Description, location, and notes are optional for every category; package is optional where supported. Name and quantity are required, and quantity must be a nonnegative whole number. Category search checks name, description, location, notes, and package where supported, but not ID or quantity. The homepage search checks the same fields across all six tables and identifies the source table in each result. Category and global search result column headings sort by Name, Description, Location, Last Modified, or Package when available; select a heading again to switch between ascending and descending order. Global results sort package-less records as empty Package values.

The page header's width button shows **Compact** for the 1200px maximum and **Full Screen** for unlimited width; click it to switch between them. The selection is saved in browser storage and carries across pages and reloads; if browser storage is disabled, the button still works for the current page.

## Automatic database backup to NAS

The following setup mounts the NAS share `\\192.168.1.200\Public` at `/mnt/pi-nas` and saves daily backups in its `data/database-backup` directory. SQLite's online backup API safely includes committed data from an active database and its write-ahead log.

**Security:** A NAS password was shared in the earlier conversation; change it before configuring this backup. Do not put the password in this README, the backup script, or a command line. Store the new password only in the root-readable credentials file below. The database backups contain inventory data, so restrict access to the NAS directory.

### 1. Find the database file

On the Pi, inspect the service configuration and any referenced environment files:

```sh
sudo systemctl cat pi-webapp.service
sudo systemctl show pi-webapp.service -p WorkingDirectory -p ExecStart -p Environment -p EnvironmentFiles
```

Use the configured `PI_INVENTORY_DATABASE` path if set. Otherwise, the database is `app.db` beside the deployed `app.py`. Record its absolute path for the backup script.

### 2. Mount the NAS share

Install CIFS support and create the mount and credentials locations:

```sh
sudo apt update
sudo apt install -y cifs-utils
sudo mkdir -p /etc/samba /mnt/pi-nas
sudo touch /etc/samba/pi-inventory-nas.credentials
sudo chmod 600 /etc/samba/pi-inventory-nas.credentials
sudo nano /etc/samba/pi-inventory-nas.credentials
```

Enter the NAS username and your **new** password in the credentials file, then save it:

```text
username=mykola
password=YOUR_NEW_PASSWORD
```

Add this line to `/etc/fstab` using `sudo nano /etc/fstab`:

```text
//192.168.1.200/Public /mnt/pi-nas cifs credentials=/etc/samba/pi-inventory-nas.credentials,vers=3.0,_netdev,nofail 0 0
```

Mount the share and create the destination directory. Confirm the mount before creating the directory so it is not accidentally created on the Pi's local filesystem:

```sh
sudo systemctl daemon-reload
sudo mount /mnt/pi-nas
findmnt /mnt/pi-nas
sudo mkdir -p /mnt/pi-nas/data/database-backup
```

If mounting fails, resolve that first. The NAS account must have write access to `Public/data/database-backup`.

### 3. Install the backup script

Create `/usr/local/sbin/pi-inventory-backup` with `sudo nano`. Replace `/home/mykola/pi-webapp/app.db` with the database path found in step 1:

```sh
#!/bin/sh
set -eu

DB=/home/mykola/pi-webapp/app.db
MOUNT=/mnt/pi-nas
DEST="$MOUNT/data/database-backup"

# Do not write to the Pi's local mount directory if the NAS is unavailable.
test "$(findmnt -rn -M "$MOUNT" -o FSTYPE)" = cifs
test -d "$DEST"

umask 077
tmp=$(mktemp /var/tmp/pi-inventory-XXXXXXXX.db)
remote=
cleanup() {
    rm -f -- "$tmp"
    if [ -n "$remote" ]; then rm -f -- "$remote"; fi
}
trap cleanup EXIT

python3 - "$DB" "$tmp" <<'PY'
import sqlite3
import sys
from pathlib import Path

source = Path(sys.argv[1]).resolve(strict=True)
with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as db:
    with sqlite3.connect(sys.argv[2]) as backup:
        db.backup(backup)
        if backup.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
            raise SystemExit('Backup integrity check failed')
PY

remote=$(mktemp "$DEST/.inventory-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX")
cp -- "$tmp" "$remote"
name=${remote##*/}
mv -- "$remote" "$DEST/${name#.}.db"
remote=
```

Save the file, then make it executable:

```sh
sudo chmod 700 /usr/local/sbin/pi-inventory-backup
```

The script checks that the NAS is mounted as CIFS, creates a consistent SQLite backup in a temporary local file, runs an integrity check, and only then copies it to the NAS under a timestamped filename. If copying fails, its incomplete temporary NAS file is removed.

### 4. Schedule a daily backup

Create `/etc/systemd/system/pi-inventory-backup.service` with `sudo nano /etc/systemd/system/pi-inventory-backup.service`:

```ini
[Unit]
Description=Back up Pi inventory database to NAS
Wants=network-online.target
After=network-online.target
RequiresMountsFor=/mnt/pi-nas

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/pi-inventory-backup
```

Create `/etc/systemd/system/pi-inventory-backup.timer` with `sudo nano /etc/systemd/system/pi-inventory-backup.timer`:

```ini
[Unit]
Description=Daily Pi inventory database backup

[Timer]
OnCalendar=*-*-* 02:00:00
Persistent=true

[Install]
WantedBy=timers.target
```

Reload systemd, enable the daily timer, and run a backup now to verify the setup:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now pi-inventory-backup.timer
sudo systemctl start pi-inventory-backup.service
sudo systemctl status pi-inventory-backup.service --no-pager -l
sudo journalctl -u pi-inventory-backup.service -n 50 --no-pager
sudo ls -lh /mnt/pi-nas/data/database-backup
systemctl list-timers pi-inventory-backup.timer
```

The timer runs daily at 02:00 Pi local time; `Persistent=true` runs a missed backup after the Pi comes back online. If a backup fails, inspect the service journal and confirm the NAS is mounted and writable. Backups accumulate indefinitely, so monitor NAS storage and periodically test restoring a backup to a separate database file.

If the backup service reports `status=203/EXEC` and `Permission denied`, make the script executable and try again:

```sh
sudo chmod 700 /usr/local/sbin/pi-inventory-backup
sudo systemctl start pi-inventory-backup.service
sudo systemctl status pi-inventory-backup.service --no-pager -l
sudo ls -lh /mnt/pi-nas/data/database-backup
```

This permission assumes the service runs as root, as configured above. A successful one-shot service may show `inactive (dead)` with `status=0/SUCCESS`; confirm that a new `.db` file appears in the backup directory. If it still fails, inspect the service journal and check the script's directory permissions and filesystem mount options.

## Tests

Run the isolated Flask and SQLite tests with:

```sh
python -m unittest discover -s tests -v
```