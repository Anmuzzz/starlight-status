# Starlight Status

Linux server monitoring for Windows and Android, with a VPS status dashboard on the web.

- `windows/` — SSH and SFTP client built with Python and Qt.
- `android/` — Android client built with Java.
- `web/` — local metrics collector, SQLite history and MD3 interface.

Client build instructions are available in their respective directories. Run the web collector with `python3 collector.py`. It listens only on 127.0.0.1:8790. To publish it, serve the static files and `/metrics` through an authenticated HTTPS proxy. The systemd service in `web/` expects the collector at `/opt/starlight-status/collector.py`.

The web dashboard displays metrics for the machine running the collector. SSH connections and SFTP are available in the desktop and mobile clients.

## Public dashboard

The public workspace dashboard and Linux agent are in [web/public/](web/public/README.md). Each workspace uses separate read and write keys. The original local collector remains in web/.
