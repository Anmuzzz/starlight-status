import json, os, shutil, socket, sqlite3, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATE=Path(os.environ.get('STATE_DIRECTORY','./state'))
STATE.mkdir(parents=True,exist_ok=True)
DB=STATE/'metrics.sqlite3'
SERVICES={'Starlight API':8787,'Caddy HTTPS':443}
def sample():
    prev=None
    while True:
        try:
            fields=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
            total=sum(fields); idle=fields[3]+fields[4]
            cpu=round(100*(1-(idle-prev[1])/(total-prev[0])),1) if prev and total>prev[0] else 0
            prev=(total,idle)
            mem={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines() if ':' in line}
            disk=shutil.disk_usage('/')
            checks={}
            for name,port in SERVICES.items():
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=2): checks[name]=True
                except OSError: checks[name]=False
            row={'time':int(time.time()),'cpu':max(0,min(100,cpu)),'memory':round(100*(1-mem['MemAvailable']/mem['MemTotal']),1),'disk':round(100*disk.used/disk.total,1),'uptime':int(float(Path('/proc/uptime').read_text().split()[0])),'services':checks}
            with sqlite3.connect(DB) as db:
                db.execute('CREATE TABLE IF NOT EXISTS samples (time INTEGER PRIMARY KEY, data TEXT NOT NULL)')
                db.execute('INSERT OR REPLACE INTO samples VALUES (?,?)',(row['time'],json.dumps(row)))
                db.execute('DELETE FROM samples WHERE time < ?',(row['time']-86400,))
        except Exception as exc: print('Collection failed:',exc,flush=True)
        time.sleep(60)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/metrics': self.send_error(404);return
        try:
            with sqlite3.connect(DB) as db: rows=[json.loads(r[0]) for r in db.execute('SELECT data FROM samples ORDER BY time')]
            data=json.dumps({'host':'Starlight VPS','samples':rows}).encode()
        except sqlite3.Error:
            self.send_error(503);return
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def log_message(self,*args): pass

if __name__=='__main__':
    threading.Thread(target=sample,daemon=True).start()
    ThreadingHTTPServer(('127.0.0.1',8790),Handler).serve_forever()
