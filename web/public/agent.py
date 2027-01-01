#!/usr/bin/env python3
"""Send Linux host metrics to a Starlight Status workspace."""
import argparse, hashlib, json, os, secrets, shutil, socket, time, urllib.request
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('--url',required=True,help='HTTPS address of Starlight Status')
parser.add_argument('--token',default=os.environ.get('STARLIGHT_STATUS_TOKEN'),help='Workspace agent token')
parser.add_argument('--name',default=socket.gethostname())
args=parser.parse_args()
if not args.token or not args.url.startswith('https://'):parser.error('HTTPS URL and token are required')
identity=Path.home()/'.starlight-status-id'
if not identity.exists():
    identity.write_text(secrets.token_hex(16))
    identity.chmod(0o600)
host=identity.read_text().strip()
try:boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
except OSError:boot_id=None
def cpu_ticks():
    fields=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
    return sum(fields),fields[3]+fields[4]

def cpu_percent():
    # Measure two snapshots even on the first report after startup.
    total_before,idle_before=cpu_ticks()
    time.sleep(1)
    total_after,idle_after=cpu_ticks()
    elapsed=total_after-total_before
    if elapsed<=0:raise RuntimeError('CPU counters unavailable')
    return max(0,min(100,100*(1-(idle_after-idle_before)/elapsed)))

while True:
    try:
        cpu=cpu_percent()
        mem={s.split(':')[0]:int(s.split()[1]) for s in Path('/proc/meminfo').read_text().splitlines() if ':' in s}
        disk=shutil.disk_usage('/')
        sample={'id':host,'name':args.name[:80],'cpu':round(max(0,min(100,cpu)),1),'memory':round(100*(1-mem['MemAvailable']/mem['MemTotal']),1),'disk':round(100*disk.used/disk.total,1),'uptime':int(float(Path('/proc/uptime').read_text().split()[0])),'boot_id':boot_id}
        req=urllib.request.Request(args.url.rstrip('/')+'/api/ingest',data=json.dumps(sample).encode(),headers={'Authorization':'Bearer '+args.token,'Content-Type':'application/json'},method='POST')
        with urllib.request.urlopen(req,timeout=15) as response:response.read()
        print('Metrics sent',flush=True)
    except Exception as exc:print('Report failed:',type(exc).__name__,flush=True)
    time.sleep(60)
