# Starlight Status public dashboard

The public dashboard creates a private workspace in the browser. A reader key grants access to that workspace's metrics, and a separate writer key lets agents submit metrics. Keys are stored in browser local storage. Download a backup with the dashboard's **Save keys** button.

## Connect a Linux server

Create a workspace and copy the command shown in the dashboard to the server. The Python 3 agent reads Linux CPU, memory, disk and uptime metrics and sends them every 60 seconds over HTTPS. Keep the writer key private. The agent runs in the foreground.

## Deploy

- Serve `index.html`, `style.css`, `app.js` and `agent.py` as static files over HTTPS.
- Run `python3 server.py` behind the same-origin reverse proxy. Forward `/api/*` to `127.0.0.1:8791`.
- Set `STATE_DIRECTORY` to a writable directory for SQLite storage. The systemd unit expects the server script at `/opt/starlight-public-status/server.py`.

The dashboard has no account recovery service. Keep the workspace backup private and safe. The server retains up to 24 hours of metrics.

## Statistics

The dashboard shows the last reported uptime, estimated boot time, observed reboot count, recent reboot events and a 24-hour resource chart. Coverage estimates the share of time covered by reports, allowing 90 seconds per report. It does not measure outages that occurred before the agent was installed. Reboot events are retained for 30 days.

Download and restart the agent to enable boot-ID reporting. Older agents continue to work using estimated boot times.
