"""아무거나 웹·공용 서버 저장소 — PostgreSQL(DATABASE_URL) 우선, 없으면 SQLite 자동 폴백.

개인 데이터(계정·대화·기억·설정)는 user_id 로만 조회해서 다른 계정이 절대 볼 수 없게 합니다.
공용 데이터(가르친 Q&A 승인분·위키 지식 캐시)는 모든 Web/Windows 클라이언트가 함께 씁니다.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
import uuid

from core.common import clean

try:  # PostgreSQL (Neon 등) — DATABASE_URL 이 있을 때만 필요
    import psycopg2
    import psycopg2.extras
    import psycopg2.pool
except Exception:  # noqa: BLE001
    psycopg2 = None

SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_DKLEN = 2 ** 14, 8, 1, 32
PBKDF2_ITERS = 120_000
MIN_PW, MAX_PW = 4, 128

DEFAULT_SETTINGS = {
    "auto_wiki": True,
    "show_thinking": True,
    "young_kk": True,
    "theme": "light",
    "font_size": 12,
    "temperature": 0.4,
}
ALLOWED_SETTINGS = set(DEFAULT_SETTINGS)

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        name_key TEXT NOT NULL UNIQUE,
        password_hash TEXT,
        provider TEXT NOT NULL DEFAULT 'local',
        email TEXT,
        picture TEXT,
        is_admin INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        admin_authed INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS settings (
        user_id TEXT PRIMARY KEY,
        data TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS conversations (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        title TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS messages (
        id TEXT PRIMARY KEY,
        conv_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        seq INTEGER NOT NULL DEFAULT 0,
        role TEXT NOT NULL,
        text TEXT NOT NULL,
        data TEXT NOT NULL DEFAULT '{}',
        ts TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS memories (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        pos INTEGER NOT NULL DEFAULT 0,
        key TEXT NOT NULL,
        value TEXT NOT NULL,
        source TEXT,
        created_at TEXT,
        updated_at TEXT,
        count INTEGER NOT NULL DEFAULT 1,
        previous TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS taught (
        id TEXT PRIMARY KEY,
        q TEXT NOT NULL,
        a TEXT NOT NULL,
        qclean TEXT NOT NULL,
        author_id TEXT,
        author_name TEXT,
        kind TEXT NOT NULL DEFAULT 'teach',
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        decided_at TEXT,
        decided_by TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS knowledge (
        title TEXT PRIMARY KEY,
        text TEXT,
        full TEXT,
        url TEXT,
        fetched TEXT,
        fetched_by TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS kv (
        k TEXT PRIMARY KEY,
        v TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conv_id, seq)",
    "CREATE INDEX IF NOT EXISTS idx_conv_user ON conversations(user_id, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_mem_user ON memories(user_id, pos)",
    "CREATE INDEX IF NOT EXISTS idx_taught_status ON taught(status, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_sess_user ON sessions(user_id)",
]


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def _new_id(prefix):
    return prefix + secrets.token_hex(6)


# ---------------- 비밀번호 (v2 accounts.py 와 같은 방식: scrypt → 없으면 pbkdf2) ----------------

def hash_password(password, algo="scrypt", salt_hex=None, iters=None, n=None, r=None, p=None):
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    pw = password.encode("utf-8")
    if algo == "scrypt":
        try:
            dk = hashlib.scrypt(pw, salt=salt, n=n or SCRYPT_N, r=r or SCRYPT_R, p=p or SCRYPT_P,
                                dklen=SCRYPT_DKLEN, maxmem=128 * 1024 * 1024)
            return {"algo": "scrypt", "salt": salt.hex(), "hash": dk.hex(),
                    "n": n or SCRYPT_N, "r": r or SCRYPT_R, "p": p or SCRYPT_P}
        except (ValueError, AttributeError, TypeError):
            algo = "pbkdf2_sha256"
    dk = hashlib.pbkdf2_hmac("sha256", pw, salt, iters or PBKDF2_ITERS, dklen=32)
    return {"algo": "pbkdf2_sha256", "salt": salt.hex(), "hash": dk.hex(), "iters": iters or PBKDF2_ITERS}


def verify_password(password, record):
    try:
        rec = hash_password(password, algo=record.get("algo", "scrypt"), salt_hex=record["salt"],
                            iters=record.get("iters"), n=record.get("n"), r=record.get("r"), p=record.get("p"))
    except (KeyError, ValueError, TypeError):
        return False
    return hmac.compare_digest(rec["hash"], record.get("hash", ""))


class StoreError(ValueError):
    pass


def clean_name(name):
    name = unicodedata.normalize("NFC", (name or "")).strip()
    name = re.sub(r"\s+", " ", name)
    if not name:
        raise StoreError("이름을 적어주세요.")
    if len(name) > 16:
        raise StoreError("이름은 16자 이하로 적어주세요.")
    if re.search(r"[|/\\<>:\"*?\x00-\x1f]", name):
        raise StoreError("이름에 쓸 수 없는 글자가 있어요.")
    return name


def token_id(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, database_url=None, sqlite_path=None):
        self.lock = threading.RLock()
        self.database_url = (database_url or "").strip()
        self.pool = None
        if self.database_url:
            if psycopg2 is None:
                raise StoreError("DATABASE_URL 이 있지만 psycopg2 가 설치되어 있지 않아요.")
            url = self.database_url
            if url.startswith("postgres://"):
                url = "postgresql://" + url[len("postgres://"):]
            self.pool = psycopg2.pool.ThreadedConnectionPool(1, 4, dsn=url)
            self.kind = "postgres"
        else:
            self.sqlite_path = sqlite_path or os.path.join(os.getcwd(), "data", "anything.db")
            os.makedirs(os.path.dirname(os.path.abspath(self.sqlite_path)), exist_ok=True)
            self._conn = sqlite3.connect(self.sqlite_path, check_same_thread=False, timeout=30)
            self._conn.row_factory = sqlite3.Row
            try:
                self._conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.Error:
                pass
            self.kind = "sqlite"
        self._migrate()

    # ---------------- 저수준 SQL ----------------
    def _sql(self, sql):
        return sql.replace("?", "%s") if self.kind == "postgres" else sql

    def _exec(self, sql, params=(), fetch=False, ret_id=False):
        with self.lock:
            if self.kind == "sqlite":
                cur = self._conn.execute(sql, tuple(params))
                if fetch:
                    rows = [dict(r) for r in cur.fetchall()]
                    cur.close()
                    return rows
                self._conn.commit()
                rc = cur.rowcount
                cur.close()
                return rc
            conn = self.pool.getconn()
            try:
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute(self._sql(sql), tuple(params))
                    if fetch:
                        return [dict(r) for r in cur.fetchall()]
                    conn.commit()
                    return cur.rowcount
            except Exception:
                conn.rollback()
                raise
            finally:
                self.pool.putconn(conn)

    def query(self, sql, params=()):
        return self._exec(sql, params, fetch=True)

    def one(self, sql, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql, params=()):
        return self._exec(sql, params)

    def _migrate(self):
        with self.lock:
            for stmt in SCHEMA:
                self._exec(stmt)

    # ---------------- kv ----------------
    def kv_get(self, k, default=None):
        row = self.one("SELECT v FROM kv WHERE k=?", (k,))
        return row["v"] if row else default

    def kv_set(self, k, v):
        if self.kind == "postgres":
            self.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT (k) DO UPDATE SET v=EXCLUDED.v", (k, str(v)))
        else:
            self.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))

    # ---------------- 사용자 ----------------
    def get_user(self, uid):
        return self.one("SELECT * FROM users WHERE id=?", (uid,))

    def find_user_by_name(self, name):
        return self.one("SELECT * FROM users WHERE name_key=?", (unicodedata.normalize("NFC", name or "").strip().casefold(),))

    def find_user_by_email(self, email):
        if not email:
            return None
        return self.one("SELECT * FROM users WHERE LOWER(email)=LOWER(?) ORDER BY created_at LIMIT 1", (email,))

    def count_users(self):
        row = self.one("SELECT COUNT(*) AS n FROM users")
        return int(row["n"]) if row else 0

    def create_local_user(self, name, password, password2=None, admin_emails=None, is_admin=False):
        name = clean_name(name)
        if password is None or len(password) < MIN_PW:
            raise StoreError(f"비밀번호는 {MIN_PW}자 이상으로 정해 주세요.")
        if len(password) > MAX_PW:
            raise StoreError("비밀번호가 너무 길어요.")
        if password2 is not None and password != password2:
            raise StoreError("비밀번호가 두 번 다르게 적혔어요.")
        if self.find_user_by_name(name):
            raise StoreError("이미 있는 이름이에요. 다른 이름을 쓰거나 로그인해 주세요.")
        uid = "u-" + secrets.token_hex(8)
        rec = hash_password(password)
        flag = 1 if (is_admin or self._is_admin_identity(name, None, admin_emails)) else 0
        self.execute("INSERT INTO users(id,name,name_key,password_hash,provider,is_admin,created_at) VALUES(?,?,?,?,?,?,?)",
                     (uid, name, name.casefold(), json.dumps(rec), "local", flag, now_iso()))
        return self.get_user(uid)

    @staticmethod
    def _is_admin_identity(name, email, admin_emails):
        if not admin_emails:
            return False
        items = {x.strip().casefold() for x in admin_emails if x and x.strip()}
        cands = set()
        if name:
            cands.add(name.casefold())
        if email:
            cands.add(email.casefold())
        return bool(items & cands)

    def verify_login(self, name, password):
        user = self.find_user_by_name(name)
        if not user or not user.get("password_hash"):
            return None
        try:
            rec = json.loads(user["password_hash"])
        except ValueError:
            return None
        if not verify_password(password or "", rec):
            return None
        return user

    def create_oauth_user(self, provider, provider_uid, name, email=None, picture=None, admin_emails=None):
        uid = f"{provider}:{provider_uid}"
        user = self.get_user(uid)
        if user:
            # 이름·사진·이메일 최신화
            nm = clean_name(name)[:16] if name else user["name"]
            flag = user["is_admin"] or (1 if self._is_admin_identity(nm, email, admin_emails) else 0)
            self.execute("UPDATE users SET name=?, email=?, picture=?, is_admin=? WHERE id=?",
                         (nm, email, picture, 1 if flag else 0, uid))
            return self.get_user(uid)
        # 같은 이름이 이미 있으면 뒤에 (G)/(D) 붙여 구분
        base = clean_name(name)[:14] if name else "친구"
        nm, k = base, 1
        while self.find_user_by_name(nm):
            k += 1
            nm = f"{base[:12]}{'구글' if provider == 'google' else '디코'}{k if k > 2 else ''}"
        flag = 1 if self._is_admin_identity(nm, email, admin_emails) else 0
        self.execute("INSERT INTO users(id,name,name_key,password_hash,provider,email,picture,is_admin,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                     (uid, nm, nm.casefold(), None, provider, email, picture, flag, now_iso()))
        return self.get_user(uid)

    def set_password(self, uid, password):
        if len(password or "") < MIN_PW:
            raise StoreError(f"비밀번호는 {MIN_PW}자 이상으로 정해 주세요.")
        self.execute("UPDATE users SET password_hash=? WHERE id=?", (json.dumps(hash_password(password)), uid))

    # ---------------- 세션 ----------------
    def create_session(self, user_id, kind="cookie", days=30):
        token = secrets.token_urlsafe(32)
        sid = token_id(token)
        exp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() + days * 86400))
        self.execute("INSERT INTO sessions(id,user_id,kind,admin_authed,created_at,expires_at) VALUES(?,?,?,?,?,?)",
                     (sid, user_id, kind, 0, now_iso(), exp))
        return token

    def get_session(self, token):
        if not token:
            return None
        row = self.one("SELECT * FROM sessions WHERE id=?", (token_id(token),))
        if not row:
            return None
        if row["expires_at"] < now_iso():
            self.execute("DELETE FROM sessions WHERE id=?", (row["id"],))
            return None
        return row

    def set_session_admin(self, sid):
        self.execute("UPDATE sessions SET admin_authed=1 WHERE id=?", (sid,))

    def delete_session(self, token):
        if token:
            self.execute("DELETE FROM sessions WHERE id=?", (token_id(token),))

    def delete_user_sessions(self, uid):
        self.execute("DELETE FROM sessions WHERE user_id=?", (uid,))

    # ---------------- 설정 ----------------
    def get_settings(self, uid):
        data = dict(DEFAULT_SETTINGS)
        row = self.one("SELECT data FROM settings WHERE user_id=?", (uid,))
        if row:
            try:
                loaded = json.loads(row["data"])
                if isinstance(loaded, dict):
                    for k, v in loaded.items():
                        if k in ALLOWED_SETTINGS:
                            data[k] = v
            except ValueError:
                pass
        return data

    def save_settings(self, uid, data):
        clean_data = {k: v for k, v in data.items() if k in ALLOWED_SETTINGS}
        s = json.dumps(clean_data, ensure_ascii=False)
        if self.kind == "postgres":
            self.execute("INSERT INTO settings(user_id,data) VALUES(?,?) ON CONFLICT (user_id) DO UPDATE SET data=EXCLUDED.data", (uid, s))
        else:
            self.execute("INSERT INTO settings(user_id,data) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET data=excluded.data", (uid, s))

    # ---------------- 대화 ----------------
    def list_conversations(self, uid):
        rows = self.query("SELECT id,title,created_at,updated_at FROM conversations WHERE user_id=? ORDER BY updated_at DESC, created_at DESC", (uid,))
        return [{"id": r["id"], "title": r["title"], "created": r["created_at"], "updated": r["updated_at"]} for r in rows]

    def create_conversation(self, uid, title="새 대화"):
        cid = _new_id("c-")
        ts = now_iso()
        self.execute("INSERT INTO conversations(id,user_id,title,created_at,updated_at) VALUES(?,?,?,?,?)",
                     (cid, uid, (title or "새 대화")[:40], ts, ts))
        return {"id": cid, "title": (title or "새 대화")[:40], "created": ts, "updated": ts, "messages": []}

    def get_conversation(self, uid, cid, with_messages=True):
        row = self.one("SELECT * FROM conversations WHERE id=? AND user_id=?", (cid, uid))
        if not row:
            return None
        conv = {"id": row["id"], "title": row["title"], "created": row["created_at"], "updated": row["updated_at"]}
        if with_messages:
            conv["messages"] = self.list_messages(uid, cid)
        return conv

    def list_messages(self, uid, cid):
        rows = self.query("SELECT * FROM messages WHERE conv_id=? AND user_id=? ORDER BY seq ASC", (cid, uid))
        out = []
        for r in rows:
            try:
                data = json.loads(r["data"] or "{}")
            except ValueError:
                data = {}
            m = {"id": r["id"], "role": r["role"], "text": r["text"], "ts": r["ts"]}
            m.update(data)
            out.append(m)
        return out

    def rename_conversation(self, uid, cid, title):
        title = (title or "새 대화").strip()[:40] or "새 대화"
        self.execute("UPDATE conversations SET title=?, updated_at=? WHERE id=? AND user_id=?", (title, now_iso(), cid, uid))
        return self.get_conversation(uid, cid, with_messages=False)

    def delete_conversation(self, uid, cid):
        self.execute("DELETE FROM messages WHERE conv_id=? AND user_id=?", (cid, uid))
        n = self.execute("DELETE FROM conversations WHERE id=? AND user_id=?", (cid, uid))
        return n > 0

    def add_message(self, uid, cid, role, text, data=None):
        mid = _new_id("m-")
        ts = now_iso()
        row = self.one("SELECT COALESCE(MAX(seq),0) AS m FROM messages WHERE conv_id=?", (cid,))
        seq = int(row["m"]) + 1 if row else 1
        payload = json.dumps(data or {}, ensure_ascii=False)
        self.execute("INSERT INTO messages(id,conv_id,user_id,seq,role,text,data,ts) VALUES(?,?,?,?,?,?,?,?)",
                     (mid, cid, uid, seq, role, text, payload, ts))
        self.execute("UPDATE conversations SET updated_at=? WHERE id=? AND user_id=?", (ts, cid, uid))
        m = {"id": mid, "role": role, "text": text, "ts": ts}
        m.update(data or {})
        return m

    def get_message(self, uid, mid):
        row = self.one("SELECT * FROM messages WHERE id=? AND user_id=?", (mid, uid))
        if not row:
            return None
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            data = {}
        m = {"id": row["id"], "conv_id": row["conv_id"], "role": row["role"], "text": row["text"], "ts": row["ts"]}
        m.update(data)
        return m

    def update_message(self, uid, mid, **fields):
        row = self.one("SELECT * FROM messages WHERE id=? AND user_id=?", (mid, uid))
        if not row:
            return None
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            data = {}
        text = row["text"]
        for k, v in fields.items():
            if k == "text":
                text = v
            else:
                data[k] = v
        self.execute("UPDATE messages SET text=?, data=? WHERE id=? AND user_id=?",
                     (text, json.dumps(data, ensure_ascii=False), mid, uid))
        m = {"id": mid, "role": row["role"], "text": text, "ts": row["ts"]}
        m.update(data)
        return m

    def last_ai_message(self, uid, cid):
        msgs = self.list_messages(uid, cid)
        for i in range(len(msgs) - 1, -1, -1):
            if msgs[i]["role"] == "ai":
                prev_user = None
                for j in range(i - 1, -1, -1):
                    if msgs[j]["role"] == "user":
                        prev_user = msgs[j]
                        break
                return msgs[i], prev_user
        return None, None

    # ---------------- 개인 기억 (MemoryStore 목록 통째로 저장) ----------------
    def load_memories(self, uid):
        rows = self.query("SELECT * FROM memories WHERE user_id=? ORDER BY pos ASC", (uid,))
        out = []
        for r in rows:
            e = {"id": r["id"], "key": r["key"], "value": r["value"], "source": r["source"],
                 "created": r["created_at"], "updated": r["updated_at"], "count": int(r["count"] or 1)}
            if r.get("previous"):
                e["previous"] = r["previous"]
            out.append(e)
        return out

    def save_memories(self, uid, entries):
        with self.lock:
            self.execute("DELETE FROM memories WHERE user_id=?", (uid,))
            for i, e in enumerate(entries):
                self.execute("INSERT INTO memories(id,user_id,pos,key,value,source,created_at,updated_at,count,previous) VALUES(?,?,?,?,?,?,?,?,?,?)",
                             (e["id"], uid, i, e["key"], e["value"], e.get("source"), e.get("created"), e.get("updated"),
                              int(e.get("count", 1)), e.get("previous")))

    # ---------------- 공용: 가르치기 승인 대기열 ----------------
    def submit_taught(self, q, a, author_id, author_name, kind="teach"):
        q = clean((q or "").replace("|", " "))
        a = (a or "").replace("|", " ").strip()
        if not q or not a or len(q) + len(a) > 120:
            raise StoreError("질문과 답을 모두 적어주세요 (합쳐서 120자 이하).")
        ts = now_iso()
        with self.lock:
            row = self.one("SELECT * FROM taught WHERE qclean=? AND author_id=? AND status='pending' ORDER BY updated_at DESC LIMIT 1", (q, author_id))
            if row:
                self.execute("UPDATE taught SET q=?, a=?, kind=?, updated_at=? WHERE id=?", (q, a, kind, ts, row["id"]))
                return self.get_taught(row["id"])
            tid = _new_id("t-")
            self.execute("INSERT INTO taught(id,q,a,qclean,author_id,author_name,kind,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (tid, q, a, q, author_id, author_name, kind, "pending", ts, ts))
            return self.get_taught(tid)

    def get_taught(self, tid):
        return self.one("SELECT * FROM taught WHERE id=?", (tid,))

    def list_taught(self, status=None, author_id=None):
        sql, params = "SELECT * FROM taught WHERE 1=1", []
        if status and status != "all":
            sql += " AND status=?"
            params.append(status)
        if author_id:
            sql += " AND author_id=?"
            params.append(author_id)
        sql += " ORDER BY updated_at DESC"
        return self.query(sql, params)

    def approved_taught(self, since=None):
        sql, params = "SELECT * FROM taught WHERE status='approved'", []
        if since:
            sql += " AND updated_at>?"
            params.append(since)
        sql += " ORDER BY updated_at ASC"
        return self.query(sql, params)

    def pending_taught_for(self, uid):
        return self.query("SELECT * FROM taught WHERE author_id=? AND status='pending' ORDER BY updated_at ASC", (uid,))

    def approve_taught(self, tid, admin_name):
        with self.lock:
            row = self.get_taught(tid)
            if not row:
                return None
            ts = now_iso()
            # 같은 질문의 이전 승인본은 새 승인본으로 교체
            self.execute("DELETE FROM taught WHERE qclean=? AND status='approved' AND id<>?", (row["qclean"], tid))
            self.execute("UPDATE taught SET status='approved', decided_at=?, decided_by=?, updated_at=? WHERE id=?",
                         (ts, admin_name, ts, tid))
            return self.get_taught(tid)

    def reject_taught(self, tid, admin_name):
        row = self.get_taught(tid)
        if not row:
            return None
        ts = now_iso()
        self.execute("UPDATE taught SET status='rejected', decided_at=?, decided_by=?, updated_at=? WHERE id=?",
                     (ts, admin_name, ts, tid))
        return self.get_taught(tid)

    def delete_taught(self, tid):
        return self.execute("DELETE FROM taught WHERE id=?", (tid,)) > 0

    def taught_signature(self):
        rows = self.query("SELECT status, COUNT(*) AS n, COALESCE(MAX(updated_at),'') AS mx, COALESCE(MAX(id),'') AS mid FROM taught GROUP BY status")
        return tuple(sorted((r["status"], int(r["n"]), r["mx"], r["mid"]) for r in rows))

    # ---------------- 공용: 위키 지식 캐시 ----------------
    def knowledge_all(self):
        rows = self.query("SELECT title,text,full,url,fetched FROM knowledge ORDER BY fetched DESC")
        return {r["title"]: {"title": r["title"], "text": r["text"] or "", "full": r["full"] or "",
                             "url": r["url"] or "", "fetched": r["fetched"] or ""} for r in rows if r["title"]}

    def knowledge_store_full(self, data, by=None):
        """knowledge.store() 대체: 사전 전체를 받아 DB와 같게 맞춥니다."""
        unique = {}
        for v in (data or {}).values():
            if isinstance(v, dict) and v.get("title"):
                unique[v["title"]] = v
        with self.lock:
            existing = {r["title"] for r in self.query("SELECT title FROM knowledge")}
            for title, info in unique.items():
                if title in existing:
                    self.execute("UPDATE knowledge SET text=?, full=?, url=?, fetched=?, fetched_by=COALESCE(?, fetched_by) WHERE title=?",
                                 (info.get("text"), info.get("full"), info.get("url"), info.get("fetched"), by, title))
                else:
                    self.execute("INSERT INTO knowledge(title,text,full,url,fetched,fetched_by) VALUES(?,?,?,?,?,?)",
                                 (title, info.get("text"), info.get("full"), info.get("url"), info.get("fetched"), by))
            for title in existing - set(unique):
                self.execute("DELETE FROM knowledge WHERE title=?", (title,))

    def knowledge_upsert(self, info, by=None):
        title = info.get("title")
        if not title:
            return
        with self.lock:
            if self.one("SELECT title FROM knowledge WHERE title=?", (title,)):
                self.execute("UPDATE knowledge SET text=?, full=?, url=?, fetched=?, fetched_by=? WHERE title=?",
                             (info.get("text"), info.get("full"), info.get("url"), info.get("fetched"), by, title))
            else:
                self.execute("INSERT INTO knowledge(title,text,full,url,fetched,fetched_by) VALUES(?,?,?,?,?,?)",
                             (title, info.get("text"), info.get("full"), info.get("url"), info.get("fetched"), by))

    def knowledge_since(self, since=None):
        sql, params = "SELECT title,text,full,url,fetched FROM knowledge", []
        if since:
            sql += " WHERE fetched>?"
            params.append(since)
        sql += " ORDER BY fetched DESC"
        return self.query(sql, params)

    def knowledge_delete(self, title):
        return self.execute("DELETE FROM knowledge WHERE title=?", (title,)) > 0
