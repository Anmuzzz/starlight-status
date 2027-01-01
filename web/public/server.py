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
    """)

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
        except (ValueError,TypeError,KeyError,OverflowError):return self.reply(400,{'error':'Invalid sample'})
        now=int(time.time())
        with connect() as db:
            space=self.space(db,'writer')
            if space is None:return self.reply(401,{'error':'Unauthorized'})
            last=db.execute('SELECT MAX(time) FROM samples WHERE space=? AND host=?',(space,host)).fetchone()[0]
            if last and now-last<20:return self.reply(429,{'error':'Too frequent'})
            hosts=db.execute('SELECT COUNT(DISTINCT host) FROM samples WHERE space=?',(space,)).fetchone()[0]
            if not last and hosts>=20:return self.reply(409,{'error':'Server limit reached'})
            db.execute('INSERT INTO samples VALUES (?,?,?,?,?,?,?,?)',(space,host,name,now,*values,uptime))
            db.execute('DELETE FROM samples WHERE time<?',(now-86400,))
        return self.reply(200,{'ok':True})
    def do_GET(self):
        if self.path!='/api/metrics':return self.reply(404,{'error':'Not found'})
        now=int(time.time())
        with connect() as db:
            space=self.space(db,'reader')
            if space is None:return self.reply(401,{'error':'Unauthorized'})
            rows=db.execute("""
                SELECT s.* FROM samples s JOIN
                (SELECT host, MAX(time) t FROM samples WHERE space=? AND time>? GROUP BY host, time/300) b
                ON s.host=b.host AND s.time=b.t WHERE s.space=? ORDER BY s.time
            """,(space,now-86400,space)).fetchall()
        hosts={}
        for row in rows:
            host=hosts.setdefault(row['host'],{'id':row['host'],'name':row['name'],'samples':[]})
            host['name']=row['name']
            host['samples'].append({k:row[k] for k in ('time','cpu','memory','disk','uptime')})
        return self.reply(200,{'hosts':list(hosts.values()),'now':now})
    def log_message(self,*args):pass

ThreadingHTTPServer(('127.0.0.1',8791),Handler).serve_forever()
