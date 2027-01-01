"""SSH monitoring and file operations for Pulse. Times are local Unix timestamps in seconds."""
from __future__ import annotations

import base64
import contextlib
import ctypes
import hashlib
import hmac
import json
import math
import os
import posixpath
import socket
import sqlite3
import stat
import tempfile
import threading
import time
import uuid
from pathlib import Path

import paramiko


class PulseError(Exception):
    """An error that can be shown to the user."""


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def _dpapi(raw: bytes, decrypt: bool = False) -> bytes:
    """Encrypt or decrypt for the current Windows user using CryptProtectData."""
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_string_buffer(raw)
    source = _Blob(len(raw), ctypes.cast(buffer, ctypes.c_void_p))
    output = _Blob()
    operation = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    operation.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_Blob)]
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise PulseError("Windows не удалось открыть хранилище паролей.") from ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.memset(output.data, 0, output.size)
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree(output.data)


METRICS_COMMAND = r"""
export LC_ALL=C
cpu_sample() {
    awk '/^cpu /{printf "%.0f %.0f\n",$2+$3+$4+$5+$6+$7+$8+$9,$5+$6;exit}' /proc/stat
}
set -- $(cpu_sample)
first_total=$1
first_idle=$2
printf 'boot=%s\n' "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)"
printf 'up=%s\n' "$(cut -d. -f1 /proc/uptime)"
printf 'os=%s\n' "$(if [ -r /etc/os-release ]; then . /etc/os-release; printf '%s' "$PRETTY_NAME"; fi)"
printf 'kernel=%s\nnode=%s\n' "$(uname -rm)" "$(uname -n)"
awk -F ': *' '/^model name[[:space:]]*:|^Hardware[[:space:]]*:/{print "model=" $2;exit}' /proc/cpuinfo
printf 'cores=%s\n' "$(getconf _NPROCESSORS_ONLN)"
awk '{print "load=" $1 " " $2 " " $3}' /proc/loadavg
awk '/^MemTotal:/{printf "ram=%.0f\n",$2*1024}
     /^MemAvailable:/{printf "free=%.0f\n",$2*1024}
     /^SwapTotal:/{printf "swap=%.0f\n",$2*1024}
     /^SwapFree:/{printf "sf=%.0f\n",$2*1024}' /proc/meminfo
df -Pk / | awk 'NR==2{printf "disk=%.0f\nused=%.0f\n",$(NF-4)*1024,$(NF-3)*1024}'
awk 'NR>2&&$1!="lo:"{r+=$2;s+=$10}END{printf "rx=%.0f\ntx=%.0f\n",r,s}' /proc/net/dev
sleep 1
set -- $(cpu_sample)
awk -v t="$1" -v i="$2" -v t0="$first_total" -v i0="$first_idle" \
    'BEGIN{if(t>t0)printf "cpu=%.1f\n",100*(1-(i-i0)/(t-t0))}'
"""


def _parse_metrics(data):
    lines = dict(line.split("=", 1) for line in data.splitlines() if "=" in line)
    required = ("up", "ram", "free", "disk", "used")
    try:
        numbers = {key: int(lines[key]) for key in required}
        numbers.update({key: int(lines.get(key) or 0) for key in ("cores", "swap", "sf", "rx", "tx")})
        cpu = float(lines["cpu"])
        if any(value < 0 for value in numbers.values()) or not math.isfinite(cpu):
            raise ValueError()
        if not numbers["ram"] or not numbers["disk"]:
            raise ValueError()
    except (ValueError, KeyError) as exc:
        raise PulseError("Сервер не вернул метрики Linux. Проверьте /proc, df, awk и права SSH.") from exc
    labels = {key: lines.get(key, "")[:500] for key in ("boot", "os", "kernel", "node", "model", "load")}
    return dict(numbers, **labels, cpu=max(0.0, min(100.0, cpu)))


@contextlib.contextmanager
def _channel_request_timeout(transport, seconds=12):
    # SSH channel requests may wait beyond the socket I/O timeout.
    timeout = threading.Timer(seconds, transport.close)
    timeout.daemon = True
    timeout.start()
    try:
        yield
    finally:
        timeout.cancel()


def _collect(transport):
    with transport.open_session(timeout=7) as channel:
        channel.settimeout(8)
        channel.set_combine_stderr(True)
        with _channel_request_timeout(transport):
            channel.exec_command(METRICS_COMMAND)
        deadline = time.monotonic() + 16
        data = bytearray()
        while time.monotonic() < deadline:
            if channel.recv_ready():
                data.extend(channel.recv(8192))
                if len(data) > 65536:
                    raise PulseError("Ответ сервера превышает лимит сбора метрик.")
            elif channel.eof_received or channel.closed:
                return _parse_metrics(data.decode("utf-8", "replace"))
            else:
                time.sleep(0.02)
        raise PulseError("Сервер не успел вернуть метрики.")


def _endpoint(host, port):
    name = str(host).strip()
    if name.startswith("[") and name.endswith("]"):
        name = name[1:-1]
    if not name or len(name) > 253 or any(c in "/\\@" or c.isspace() or ord(c) < 32 for c in name):
        raise PulseError("Введите IP-адрес или имя узла.")
    try:
        port = int(port)
        if not 1 <= port <= 65535:
            raise ValueError()
    except (ValueError, TypeError) as exc:
        raise PulseError("Порт должен быть числом от 1 до 65535.") from exc
    return name, port


def _fingerprint(transport):
    digest = hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


@contextlib.contextmanager
def _handshake(sock):
    transport = paramiko.Transport(sock)
    try:
        transport.banner_timeout = 8
        transport.auth_timeout = 10
        transport.start_client(timeout=10)
        yield transport
    finally:
        transport.close()


def _authorize(transport, account, password, pin):
    if not pin or not hmac.compare_digest(_fingerprint(transport), pin):
        raise PulseError("Ключ SSH не совпадает с сохранённым отпечатком.")
    try:
        transport.auth_password(account, password)
    except paramiko.AuthenticationException as exc:
        raise PulseError("SSH отклонил логин или пароль.") from exc


def _pending():
    return {"time": 0, "ms": None, "state": "pending", "metrics": {}, "event": "", "error": ""}


def _snapshot(row):
    if row is None:
        return _pending()
    return dict(time=row["time"], ms=row["ms"], state=row["state"],
                metrics=json.loads(row["metrics"]), event=row["event"], error=row["error"])


class Engine:
    """Thread-safe data access; network methods are blocking and belong in worker threads."""

    def __init__(self, data_dir=None):
        directory = Path(data_dir) if data_dir else Path(os.environ["LOCALAPPDATA"]) / "PulseMonitor"
        directory.mkdir(parents=True, exist_ok=True)
        self.database = directory / "pulse.sqlite3"
        self._busy = set()
        self._lock = threading.Lock()
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS hosts (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, host TEXT NOT NULL, port INTEGER NOT NULL,
                    user TEXT NOT NULL, password BLOB NOT NULL, pin TEXT NOT NULL, revision TEXT NOT NULL,
                    good TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS checks (
                    seq INTEGER PRIMARY KEY, server TEXT NOT NULL REFERENCES hosts(id) ON DELETE CASCADE,
                    time REAL NOT NULL, ms INTEGER, state TEXT NOT NULL, error TEXT NOT NULL,
                    metrics TEXT NOT NULL, event TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS by_server_seq ON checks(server,seq);
            """)

    @contextlib.contextmanager
    def _db(self):
        with contextlib.closing(sqlite3.connect(self.database, timeout=8)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db

    @staticmethod
    def _profile(db, server):
        row = db.execute("SELECT * FROM hosts WHERE id=?", (server,)).fetchone()
        if row is None:
            raise PulseError("Подключение удалено.")
        return row

    def _password(self, host, port, user, password, server):
        if password:
            return password
        with self._db() as db:
            row = self._profile(db, server) if server else None
        if row and (row["host"], row["port"], row["user"]) == (host, port, user):
            return _dpapi(row["password"], decrypt=True).decode("utf-8")
        raise PulseError("Введите пароль для этого подключения.")

    def fingerprint(self, host, port):
        with socket.create_connection(_endpoint(host, port), timeout=6) as sock, _handshake(sock) as transport:
            return _fingerprint(transport)

    def verify(self, host, port, user, password, pin, id=None):
        host, port = _endpoint(host, port)
        user = user.strip()
        password = self._password(host, port, user, password, id)
        with socket.create_connection((host, port), timeout=6) as sock, _handshake(sock) as transport:
            _authorize(transport, user, password, pin)

    def save(self, name, host, port, user, password, pin="", id=None):
        host, port = _endpoint(host, port)
        name, user = name.strip() or host, user.strip()
        if not user or not pin.startswith("SHA256:"):
            raise PulseError("Проверьте логин и подтвердите ключ SSH.")
        secret = _dpapi(self._password(host, port, user, password, id).encode("utf-8"))
        revision = uuid.uuid4().hex
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            if id is None:
                id = uuid.uuid4().hex
                db.execute("INSERT INTO hosts(id,name,host,port,user,password,pin,revision) VALUES(?,?,?,?,?,?,?,?)",
                           (id, name, host, port, user, secret, pin, revision))
            else:
                prev = self._profile(db, id)
                if (prev["host"], prev["port"], prev["pin"]) != (host, port, pin):
                    db.execute("DELETE FROM checks WHERE server=?", (id,))
                    db.execute("UPDATE hosts SET good='{}' WHERE id=?", (id,))
                db.execute("UPDATE hosts SET name=?,host=?,port=?,user=?,password=?,pin=?,revision=? WHERE id=?",
                           (name, host, port, user, secret, pin, revision, id))
        return id

    def rename(self, id, name):
        if not name.strip():
            raise PulseError("Введите название.")
        with self._db() as db:
            db.execute("UPDATE hosts SET name=? WHERE id=?", (name.strip(), id))

    def delete(self, id):
        with self._db() as db:
            db.execute("DELETE FROM hosts WHERE id=?", (id,))

    def hosts(self):
        result = []
        with self._db() as db:
            db.execute("BEGIN")
            for row in db.execute("SELECT id,name,host,port,user,pin,good FROM hosts ORDER BY rowid"):
                host = dict(row)
                host["last_good"] = json.loads(host.pop("good")) or _pending()
                server = host["id"]
                host["latest"] = _snapshot(db.execute("SELECT * FROM checks WHERE server=? ORDER BY seq DESC LIMIT 1", (server,)).fetchone())
                host["availability"] = db.execute("SELECT 100.0 * count(ms)/nullif(count(*),0) FROM checks WHERE server=?", (server,)).fetchone()[0]
                result.append(host)
        return result

    def history(self, id, limit=1440):
        with self._db() as db:
            return [_snapshot(row) for row in db.execute("SELECT * FROM checks WHERE server=? ORDER BY seq DESC LIMIT ?", (id, max(0, min(limit, 1440))))][::-1]

    def events(self, id=None, limit=100):
        with self._db() as db:
            return [dict(row) for row in db.execute("""
                SELECT h.id,h.name,h.host,c.time,c.state,c.event,c.error,c.ms
                FROM checks c JOIN hosts h ON c.server=h.id
                WHERE c.event<>'' AND (? IS NULL OR c.server=?) ORDER BY c.seq DESC LIMIT ?
            """, (id, id, max(0, min(limit, 10000))))]

    def probe(self, id):
        with self._lock:
            if id in self._busy:
                history = self.history(id, 1)
                return history[-1] if history else _pending()
            self._busy.add(id)
        try:
            with self._db() as db:
                profile = self._profile(db, id)
            result = _pending()
            result["time"] = time.time()
            result["state"] = "down"
            start = time.monotonic()
            try:
                with socket.create_connection((profile["host"], profile["port"]), timeout=6) as sock:
                    result["ms"] = round(1000 * (time.monotonic() - start))
                    result["state"] = "error"
                    with _handshake(sock) as transport:
                        _authorize(transport, profile["user"], _dpapi(profile["password"], True).decode(), profile["pin"])
                        result["metrics"] = _collect(transport)
                        result["state"] = "ok"
            except Exception as exc:
                result["error"] = (str(exc) or type(exc).__name__)[:500]
            return self._record(id, profile["revision"], result)
        finally:
            with self._lock:
                self._busy.discard(id)

    def _record(self, server, revision, result):
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT good FROM hosts WHERE id=? AND revision=?", (server, revision)).fetchone()
            if row is None:
                return _pending()
            previous = _snapshot(db.execute("SELECT * FROM checks WHERE server=? ORDER BY seq DESC LIMIT 1", (server,)).fetchone())
            good = json.loads(row["good"]).get("metrics") or {}
            state = result["state"]
            events = []
            if state != previous["state"]:
                label = {"ok": "Связь восстановлена", "error": "Ошибка SSH или метрик", "down": "Порт недоступен"}[state]
                events.append("Первый успешный опрос" if previous["state"] == "pending" and state == "ok" else label)
            if state == "ok" and good:
                new = result["metrics"]
                if (good.get("boot") and new.get("boot") and good["boot"] != new["boot"]) or new["up"] < good["up"]:
                    events.append("Перезагрузка сервера")
            result["event"] = " · ".join(events)
            if state == "ok":
                db.execute("UPDATE hosts SET good=? WHERE id=?", (json.dumps(result, ensure_ascii=False), server))
            db.execute("INSERT INTO checks(server,time,ms,state,error,metrics,event) VALUES(?,?,?,?,?,?,?)",
                       (server, result["time"], result["ms"], state, result["error"], json.dumps(result["metrics"]), result["event"]))
            db.execute("""DELETE FROM checks WHERE server=? AND seq <=
                          (SELECT seq FROM checks WHERE server=? ORDER BY seq DESC LIMIT 1 OFFSET 1440)""", (server, server))
        return result

    @contextlib.contextmanager
    def _sftp(self, server):
        with self._db() as db:
            profile = self._profile(db, server)
        with socket.create_connection((profile["host"], profile["port"]), timeout=6) as sock, _handshake(sock) as transport:
            _authorize(transport, profile["user"], _dpapi(profile["password"], True).decode(), profile["pin"])
            with _channel_request_timeout(transport):
                client = paramiko.SFTPClient.from_transport(transport)
            with client:
                client.get_channel().settimeout(25)
                yield client

    def listdir(self, id, path="."):
        with self._sftp(id) as sftp:
            base = sftp.normalize(path)
            rows = []
            for entry in sftp.listdir_iter(base):
                name = entry.filename
                if name in {".", ".."} or "/" in name or "\x00" in name:
                    continue
                mode = entry.st_mode or 0
                kind = "dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode) else "link" if stat.S_ISLNK(mode) else "other"
                rows.append(dict(name=name, type=kind, size=entry.st_size or 0,
                                 mtime=entry.st_mtime or 0, mode=stat.filemode(mode)))
            return base, sorted(rows, key=lambda x: (x["type"] != "dir", x["name"].casefold()))

    def mkdir(self, id, path):
        with self._sftp(id) as sftp:
            sftp.mkdir(path)

    def rename_file(self, id, src, dst):
        with self._sftp(id) as sftp:
            sftp.rename(src, dst)

    def remove(self, id, path):
        with self._sftp(id) as sftp:
            if stat.S_ISDIR(sftp.lstat(path).st_mode):
                sftp.rmdir(path)
            else:
                sftp.remove(path)

    def upload(self, id, local, remote):
        with self._sftp(id) as sftp, open(local, "rb") as source:
            temp = posixpath.join(posixpath.dirname(remote), ".pulse-" + uuid.uuid4().hex + ".tmp")
            handle = sftp.open(temp, "wx")
            try:
                with handle:
                    while block := source.read(131072):
                        handle.write(block)
                # Standard SFTP rename rejects an existing destination.
                sftp.rename(temp, remote)
            except Exception:
                with contextlib.suppress(Exception):
                    sftp.remove(temp)
                raise

    def download(self, id, remote, local):
        target = Path(local)
        if target.exists():
            raise PulseError("Файл с таким именем уже существует.")
        with self._sftp(id) as sftp:
            if not stat.S_ISREG(sftp.lstat(remote).st_mode):
                raise PulseError("Выберите обычный файл для скачивания.")
            temp = tempfile.NamedTemporaryFile(dir=target.parent, prefix=".pulse-", suffix=".tmp", delete=False)
            try:
                with temp:
                    sftp.getfo(remote, temp, prefetch=False)
                # Windows rename preserves an existing destination, including in a race.
                os.rename(temp.name, target)
            finally:
                Path(temp.name).unlink(missing_ok=True)

