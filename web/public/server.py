import hashlib, json, math, os, secrets, sqlite3, time, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

state=Path(os.environ.get('STATE_DIRECTORY','./state'))
state.mkdir(parents=True,exist_ok=True)
database=state/'public.sqlite3'
lock=threading.Lock()
attempts={}
def digest(token):return hashlib.sha256(token.encode()).hexdigest()
def connect():
    db=sqlite3.connect(database,timeout=10)
    db.row_factory=sqlite3.Row
    return db
with connect() as db:
    db.executescript("""
    CREATE TABLE IF NOT EXISTS spaces (id INTEGER PRIMARY KEY, reader TEXT UNIQUE, writer TEXT UNIQUE, created INTEGER);
    CREATE TABLE IF NOT EXISTS samples (space INTEGER, host TEXT, name TEXT, time INTEGER, cpu REAL, memory REAL, disk REAL, uptime INTEGER, PRIMARY KEY(space,host,time));
    CREATE INDEX IF NOT EXISTS sample_lookup ON samples(space,host,time);
    CREATE TABLE IF NOT EXISTS hosts (
      space INTEGER, host TEXT, name TEXT, first_seen INTEGER, last_seen INTEGER,
      boot_time INTEGER, boot_id TEXT, reboots INTEGER DEFAULT 0,
      PRIMARY KEY(space,host)
    );
    CREATE TABLE IF NOT EXISTS reboots (
      space INTEGER, host TEXT, detected INTEGER, boot_time INTEGER,
      PRIMARY KEY(space,host,detected)
    );
    """)
    # Recover existing hosts from the latest sample without discarding history.
    for row in db.execute("""
      SELECT s.* FROM samples s JOIN
      (SELECT space,host,MIN(time) first_seen,MAX(time) last_seen FROM samples GROUP BY space,host) x
      ON s.space=x.space AND s.host=x.host AND s.time=x.last_seen
    """).fetchall():
        first=db.execute('SELECT MIN(time) FROM samples WHERE space=? AND host=?',(row['space'],row['host'])).fetchone()[0]
        db.execute('INSERT OR IGNORE INTO hosts VALUES (?,?,?,?,?,?,?,?)',
          (row['space'],row['host'],row['name'],first,row['time'],row['time']-row['uptime'],None,0))

def coverage(times,start,end):
    # Each report covers the next 90 seconds, allowing for network jitter.
    covered=0;right=start
    for stamp in times:
        left=max(start,stamp);stop=min(end,stamp+90)
        if stop>max(left,right):covered+=stop-max(left,right)
        right=max(right,stop)
    return round(100*covered/max(1,end-start),1)

class Handler(BaseHTTPRequestHandler):
    def reply(self,status,data):
        raw=json.dumps(data,separators=(',',':')).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
    def token(self):
        value=self.headers.get('Authorization','')
        return value[7:] if value.startswith('Bearer ') and len(value)<=120 else ''
    def space(self,db,column):
        token=self.token()
        if not token:return None
        row=db.execute('SELECT id FROM spaces WHERE '+column+'=?',(digest(token),)).fetchone()
        return row['id'] if row else None
    def do_POST(self):
        if self.path=='/api/create':
            ip=self.headers.get('X-Forwarded-For',self.client_address[0]).split(',')[0].strip()
            now=time.time()
            with lock:
                for k in list(attempts):
                    if now-attempts[k][0]>3600:del attempts[k]
                start,count=attempts.get(ip,(now,0))
                if count>=10 or len(attempts)>20000:return self.reply(429,{'error':'Too many requests'})
                attempts[ip]=(start,count+1)
            reader=secrets.token_urlsafe(32);writer=secrets.token_urlsafe(32)
            with connect() as db:
                if db.execute('SELECT COUNT(*) FROM spaces').fetchone()[0]>=10000:return self.reply(503,{'error':'Capacity reached'})
                db.execute('INSERT INTO spaces(reader,writer,created) VALUES (?,?,?)',(digest(reader),digest(writer),int(now)))
            return self.reply(201,{'reader':reader,'writer':writer})
        if self.path!='/api/ingest':return self.reply(404,{'error':'Not found'})
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=8192:raise ValueError()
            data=json.loads(self.rfile.read(size))
            host=data['id'];name=data['name']
            if not isinstance(host,str) or not 8<=len(host)<=64 or not host.isalnum():raise ValueError()
            if not isinstance(name,str) or not 1<=len(name)<=80 or not name.isprintable():raise ValueError()
            values=[float(data[k]) for k in ('cpu','memory','disk')]
            if not all(math.isfinite(v) and 0<=v<=100 for v in values):raise ValueError()
            uptime=int(data['uptime'])
            if not 0<=uptime<=10**12:raise ValueError()
            boot_id=data.get('boot_id')
            if boot_id is not None and (not isinstance(boot_id,str) or not 1<=len(boot_id)<=80 or not all(c.isalnum() or c=='-' for c in boot_id)):raise ValueError()
        except (ValueError,TypeError,KeyError,OverflowError):return self.reply(400,{'error':'Invalid sample'})
        now=int(time.time())
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            space=self.space(db,'writer')
            if space is None:return self.reply(401,{'error':'Unauthorized'})
            prior=db.execute('SELECT * FROM hosts WHERE space=? AND host=?',(space,host)).fetchone()
            last=prior['last_seen'] if prior else None
            if last and now-last<20:return self.reply(429,{'error':'Too frequent'})
            hosts=db.execute('SELECT COUNT(*) FROM hosts WHERE space=?',(space,)).fetchone()[0]
            if not prior and hosts>=20:return self.reply(409,{'error':'Server limit reached'})
            boot=now-uptime
            if prior:
                changed=(boot_id!=prior['boot_id']) if boot_id and prior['boot_id'] else abs(boot-prior['boot_time'])>90
                if changed:
                    db.execute('INSERT OR IGNORE INTO reboots VALUES (?,?,?,?)',(space,host,now,boot))
                db.execute('UPDATE hosts SET name=?,last_seen=?,boot_time=?,boot_id=CASE WHEN ? THEN ? ELSE COALESCE(?,boot_id) END,reboots=reboots+? WHERE space=? AND host=?',
                  (name,now,boot,int(changed),boot_id,boot_id,int(changed),space,host))
            else:
                db.execute('INSERT INTO hosts VALUES (?,?,?,?,?,?,?,?)',(space,host,name,now,now,boot,boot_id,0))
            db.execute('INSERT INTO samples VALUES (?,?,?,?,?,?,?,?)',(space,host,name,now,*values,uptime))
            db.execute('DELETE FROM samples WHERE time<?',(now-86400,))
            db.execute('DELETE FROM reboots WHERE detected<?',(now-30*86400,))
        return self.reply(200,{'ok':True})
    def do_GET(self):
        if self.path!='/api/metrics':return self.reply(404,{'error':'Not found'})
        now=int(time.time())
        with connect() as db:
            space=self.space(db,'reader')
            if space is None:return self.reply(401,{'error':'Unauthorized'})
            inventory=db.execute('SELECT * FROM hosts WHERE space=? ORDER BY name',(space,)).fetchall()
            summaries={}
            for host in inventory:
                start=max(host['first_seen'],now-86400)
                stamps=[r[0] for r in db.execute('SELECT time FROM samples WHERE space=? AND host=? AND time>=? ORDER BY time',(space,host['host'],max(0,start-90)))]
                events=[dict(r) for r in db.execute('SELECT detected,boot_time FROM reboots WHERE space=? AND host=? ORDER BY detected DESC LIMIT 20',(space,host['host']))]
                summaries[host['host']]={'id':host['host'],'name':host['name'],'samples':[],
                  'first_seen':host['first_seen'],'last_seen':host['last_seen'],'boot_time':host['boot_time'],
                  'reboots':host['reboots'],'events':events,
                  'coverage':coverage(stamps,start,now) if now>start else None}
            rows=db.execute("""
                SELECT s.* FROM samples s JOIN
                (SELECT host, MAX(time) t FROM samples WHERE space=? AND time>? GROUP BY host, time/300) b
                ON s.host=b.host AND s.time=b.t WHERE s.space=? ORDER BY s.time
            """,(space,now-86400,space)).fetchall()
        for row in rows:
            if row['host'] in summaries:
                summaries[row['host']]['samples'].append({k:row[k] for k in ('time','cpu','memory','disk','uptime')})
        return self.reply(200,{'hosts':list(summaries.values()),'now':now})
    def log_message(self,*args):pass

ThreadingHTTPServer(('127.0.0.1',8791),Handler).serve_forever()
