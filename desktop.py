"""아무거나 v3 데스크톱 런처 — tkinter 없이 웹 엔진(HTML/CSS/JS) UI 를 네이티브 앱 창으로 띄웁니다.

- 이 파일 옆의 app.py(Flask) 를 127.0.0.1 의 빈 포트에 로컬 서버로 띄우고,
  pywebview(있으면) → Edge/Chrome `--app=` 전용 창 → 기본 브라우저 순서로 엽니다.
- 데이터는 이 폴더의 data/anything.db (SQLite) 에만 저장돼요. 인터넷이 없어도 그대로 동작해요.
- v2(tkinter 판)의 data.txt · knowledge.json · accounts/ · anything.pt 는 건드리지 않고,
  처음 한 번만 계정·대화·기억·지식·가르친 내용을 로컬 DB 로 안전하게 옮겨 와요(원본 유지).
- 바깥 서버(https://amugeona.onrender.com)의 /healthz · /api/shared/sync 로 온라인 여부와
  공용 가르침·지식을 조용히 동기화해요. 오프라인이면 아무 일 없이 로컬 DB 로 동작해요.

명령줄:
  python desktop.py                 # 로컬 서버 + 앱 창
  python desktop.py --no-window     # 서버만 (테스트용, 준비되면 ANYTHING_DESKTOP_URL=... 출력)
  python desktop.py --selfcheck     # 임시 DB 로 두뇌·로그인·대화·가르치기 자가 점검 후 종료
  python desktop.py --port 0 --cloud-url https://amugeona.onrender.com --no-sync
"""
import argparse
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

APP_VERSION = "3.0.0-desktop"
DEFAULT_CLOUD_URL = "https://amugeona.onrender.com"
HEARTBEAT_TIMEOUT = 22.0     # 이 시간 동안 하트비트가 없으면 서버를 스스로 종료
BYE_GRACE = 4.0              # 창을 닫았을 때 정리할 때까지 주는 여유(새로고침 대비)
SYNC_INTERVAL = 900.0        # 15분마다 온라인 동기화 시도

_LOG_LOCK = threading.Lock()
_LOG_PATH = None


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        if sys.stdout is not None:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass
    if _LOG_PATH:
        try:
            with _LOG_LOCK:
                if os.path.exists(_LOG_PATH) and os.path.getsize(_LOG_PATH) > 512 * 1024:
                    try:
                        os.replace(_LOG_PATH, _LOG_PATH + ".old")
                    except OSError:
                        pass
                with open(_LOG_PATH, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except Exception:  # noqa: BLE001
            pass


# ------------------------------------------------------------------ 앱 준비

def data_paths(base_dir):
    data_dir = os.path.join(base_dir, "data")
    os.makedirs(data_dir, exist_ok=True)
    return {
        "data": data_dir,
        "db": os.path.join(data_dir, "anything.db"),
        "secret": os.path.join(data_dir, "desktop_secret.txt"),
        "profile": os.path.join(data_dir, "window-profile"),
        "weights": os.path.join(base_dir, "core", "anything_weights.npz"),
        "log": os.path.join(data_dir, "desktop.log"),
    }


def load_secret(path):
    try:
        with open(path, encoding="utf-8") as f:
            s = f.read().strip()
        if len(s) >= 32:
            return s
    except OSError:
        pass
    s = os.urandom(32).hex()
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(s)
    except OSError:
        pass
    return s


def build_app(base_dir, db_path, weights_path, secret, cloud_url):
    """로컬 데스크톱 설정으로 Flask 앱을 만듭니다(외부 AI API 0%, NumPy 두뇌)."""
    import app as web_app

    # 환경변수에 DATABASE_URL 같은 게 있어도 데스크톱은 항상 로컬 SQLite 를 써요.
    cfg = {
        "DESKTOP": True, "DATABASE_URL": "", "SQLITE_PATH": db_path, "SECRET_KEY": secret,
        "WEIGHTS": weights_path, "SEED_TAUGHT": True,
        "ADMIN_TOKEN": "", "ADMIN_EMAILS": "",
        "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "", "GOOGLE_REDIRECT_URI": "",
        "DISCORD_CLIENT_ID": "", "DISCORD_CLIENT_SECRET": "", "DISCORD_REDIRECT_URI": "",
        "PUBLIC_URL": "",
    }
    flask_app = web_app.create_app(cfg)
    store = flask_app.anything_store
    flask_app.anything["cloud_url"] = (cloud_url or "").rstrip("/")
    flask_app.anything["base_dir"] = base_dir
    flask_app.anything["app_version"] = APP_VERSION
    return flask_app, store


# ------------------------------------------------------------------ v2 자료 이전 (원본 유지)

def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def migrate_legacy_v2(store, base_dir, now_fn):
    """v2(tkinter 판)이 남긴 가르친 내용·계정·대화·기억·지식을 로컬 DB 로 한 번만 복사합니다."""
    if store.kv_get("legacy_v2_migrated"):
        try:
            return json.loads(store.kv_get("legacy_v2_report") or "{}")
        except ValueError:
            return {}
    rep = {"users": 0, "conversations": 0, "messages": 0, "memories": 0, "knowledge": 0, "taught": 0, "skipped": []}
    ts = now_fn()
    try:
        import common
    except Exception:  # noqa: BLE001
        common = None

    # 1) knowledge.json → knowledge 테이블
    kb = _read_json(os.path.join(base_dir, "knowledge.json"))
    if isinstance(kb, dict):
        for v in kb.values():
            if isinstance(v, dict) and v.get("title"):
                try:
                    store.knowledge_upsert({"title": v["title"], "text": v.get("text", ""), "full": v.get("full", ""),
                                            "url": v.get("url", ""), "fetched": v.get("fetched", "")}, by="v2에서 가져옴")
                    rep["knowledge"] += 1
                except Exception as e:  # noqa: BLE001
                    rep["skipped"].append("knowledge:%s (%s)" % (v.get("title"), e))

    # 2) data.txt (직접 편집한 질문|답) → 승인된 taught
    data_txt = os.path.join(base_dir, "data.txt")
    if os.path.exists(data_txt):
        pairs = []
        if common is not None:
            try:
                pairs = common.load_user_pairs(data_txt) or []
            except Exception:  # noqa: BLE001
                pairs = []
        if not pairs:
            try:
                with open(data_txt, encoding="utf-8") as f:
                    for raw in f:
                        line = raw.strip()
                        if not line or line.startswith("#") or "|" not in line:
                            continue
                        q, _, a = line.partition("|")
                        if q.strip() and a.strip():
                            pairs.append((q.strip(), a.strip()))
            except OSError:
                pairs = []
        for q, a in pairs:
            try:
                qc = common.clean(q) if common is not None else q.strip().casefold()
                if len(qc) + len(a) > 120:
                    rep["skipped"].append("data.txt:%s (120자 초과)" % q[:20])
                    continue
                if store.one("SELECT id FROM taught WHERE qclean=? AND status='approved'", (qc,)):
                    continue
                store.execute(
                    "INSERT INTO taught(id,q,a,qclean,author_id,author_name,kind,status,created_at,updated_at,decided_at,decided_by) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    ("t-v2-" + os.urandom(4).hex(), q, a, qc, None, "v2에서 가져옴", "legacy", "approved", ts, ts, ts, "v2 이전"))
                rep["taught"] += 1
            except Exception as e:  # noqa: BLE001
                rep["skipped"].append("data.txt:%s (%s)" % (q[:20], e))

    # 3) accounts/users.json → users(+ 계정별 기억·설정·대화)
    acc_root = os.path.join(base_dir, "accounts")
    users_json = _read_json(os.path.join(acc_root, "users.json"))
    if isinstance(users_json, dict) and isinstance(users_json.get("users"), list):
        for u in users_json["users"]:
            try:
                nm = u.get("name")
                if not nm or not u.get("id") or not isinstance(u.get("pw"), dict):
                    continue
                if store.find_user_by_name(nm):
                    continue
                uid = str(u["id"])
                if store.get_user(uid):
                    continue
                store.execute(
                    "INSERT INTO users(id,name,name_key,password_hash,provider,is_admin,created_at) VALUES(?,?,?,?,?,?,?)",
                    (uid, nm, nm.casefold(), json.dumps(u["pw"]), "local", 1 if store.kv_get("legacy_v2_first_admin") else 0,
                     u.get("created") or ts))
                rep["users"] += 1
                home = os.path.join(acc_root, uid)
                # 기억
                mem = _read_json(os.path.join(home, "memory.json"))
                if isinstance(mem, dict) and isinstance(mem.get("entries"), list) and not store.load_memories(uid):
                    for i, e in enumerate(mem["entries"]):
                        if not isinstance(e, dict) or not e.get("key"):
                            continue
                        store.execute(
                            "INSERT INTO memories(id,user_id,pos,key,value,source,created_at,updated_at,count,previous) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (e.get("id") or ("m-v2-" + os.urandom(4).hex()), uid, i, e.get("key"), e.get("value", ""),
                             e.get("source"), e.get("created") or ts, e.get("updated") or ts, int(e.get("count", 1)), e.get("previous")))
                        rep["memories"] += 1
                # 설정
                st = _read_json(os.path.join(home, "settings.json"))
                if isinstance(st, dict) and not store.one("SELECT user_id FROM settings WHERE user_id=?", (uid,)):
                    import db as db_mod
                    merged = dict(db_mod.DEFAULT_SETTINGS)
                    for k in db_mod.ALLOWED_SETTINGS:
                        if k in st:
                            merged[k] = st[k]
                    store.execute("INSERT INTO settings(user_id,data) VALUES(?,?)", (uid, json.dumps(merged, ensure_ascii=False)))
                # 대화
                chats = _read_json(os.path.join(home, "chats.json"))
                if isinstance(chats, dict) and isinstance(chats.get("conversations"), list) and not store.list_conversations(uid):
                    for c in chats["conversations"]:
                        cid = c.get("id")
                        if not cid:
                            continue
                        if store.one("SELECT id FROM conversations WHERE id=?", (cid,)):
                            continue
                        store.execute("INSERT INTO conversations(id,user_id,title,created_at,updated_at) VALUES(?,?,?,?,?)",
                                      (cid, uid, c.get("title") or "새 대화", c.get("created") or ts, c.get("updated") or c.get("created") or ts))
                        rep["conversations"] += 1
                        seq = 0
                        for m in c.get("messages", []):
                            seq += 1
                            if not isinstance(m, dict) or m.get("role") not in ("user", "ai") or not isinstance(m.get("text"), str):
                                continue
                            data = {k: m[k] for k in ("thinking", "source", "source_kind", "topic", "extra", "intent") if k in m}
                            store.execute("INSERT INTO messages(id,conv_id,user_id,seq,role,text,data,ts) VALUES(?,?,?,?,?,?,?,?)",
                                          (m.get("id") or ("m-v2-" + os.urandom(5).hex()), cid, uid, seq, m["role"], m["text"],
                                           json.dumps(data, ensure_ascii=False), m.get("ts") or ts))
                            rep["messages"] += 1
            except Exception as e:  # noqa: BLE001
                rep["skipped"].append("account:%s (%s)" % (u.get("name"), e))
        if rep["users"]:
            store.kv_set("legacy_v2_first_admin", "1")

    if rep["skipped"]:
        rep["skipped"] = rep["skipped"][:30]
    store.kv_set("legacy_v2_migrated", ts)
    store.kv_set("legacy_v2_report", json.dumps(rep, ensure_ascii=False))
    if any(rep.get(k) for k in ("users", "conversations", "messages", "memories", "knowledge", "taught")):
        log("v2 자료를 로컬 DB 로 옮겼어요: " + json.dumps({k: rep[k] for k in ("users", "conversations", "messages", "memories", "knowledge", "taught")}, ensure_ascii=False))
    return rep


# ------------------------------------------------------------------ 온라인 동기화 (오프라인 안전)

def _http_json(url, timeout=8, data=None, headers=None):
    h = {"Accept": "application/json", "User-Agent": "AmugeonaDesktop/3.0 (+https://amugeona.onrender.com)"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(2_000_000).decode("utf-8", "replace"))


def check_online(cloud_url, timeout=6):
    """바깥 서버 /healthz 확인. 오프라인이면 None (조용히 로컬로 계속)."""
    if not cloud_url:
        return None
    try:
        h = _http_json(cloud_url + "/healthz", timeout=timeout)
        return h if isinstance(h, dict) and h.get("status") == "ok" else None
    except Exception:  # noqa: BLE001
        return None


def cloud_sync(store, cloud_url, now_fn, timeout=8):
    """공용 서버의 승인된 가르침·위키 지식을 로컬 DB 로 합칩니다(읽기 전용, 실패하면 오프라인)."""
    if not cloud_url:
        return {"ok": False, "error": "offline", "message": "오프라인이라 동기화를 건너뛰었어요."}
    try:
        d = _http_json(cloud_url + "/api/shared/sync", timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": "offline", "message": "공용 서버에 연결하지 못했어요. 인터넷이 될 때 다시 시도해 주세요. (%s)" % type(e).__name__}
    if not isinstance(d, dict) or not d.get("ok"):
        return {"ok": False, "error": "bad_response", "message": "공용 서버 응답이 올바르지 않아요."}
    n_t = n_k = 0
    server_time = d.get("server_time") or now_fn()
    for t in d.get("taught", []):
        try:
            q, a = (t.get("q") or "").strip(), (t.get("a") or "").strip()
            if not q or not a:
                continue
            import common
            qc = common.clean(q)
            ts = t.get("updated_at") or server_time
            row = store.get_taught(t.get("id")) if t.get("id") else None
            same = store.one("SELECT * FROM taught WHERE qclean=? AND status='approved'", (qc,))
            if row:
                if (row.get("updated_at") or "") < ts and row.get("status") == "approved":
                    store.execute("UPDATE taught SET q=?,a=?,qclean=?,updated_at=? WHERE id=?", (q, a, qc, ts, row["id"]))
                    n_t += 1
            elif same:
                if (same.get("updated_at") or "") < ts:
                    store.execute("UPDATE taught SET q=?,a=?,qclean=?,author_name=?,kind=?,updated_at=? WHERE id=?",
                                  (q, a, qc, t.get("author") or "공용", t.get("kind") or "teach", ts, same["id"]))
                    n_t += 1
            else:
                tid = t.get("id") or ("t-cloud-" + os.urandom(4).hex())
                if store.get_taught(tid):
                    tid = "t-cloud-" + os.urandom(4).hex()
                store.execute(
                    "INSERT INTO taught(id,q,a,qclean,author_id,author_name,kind,status,created_at,updated_at,decided_at,decided_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (tid, q, a, qc, None, t.get("author") or "공용", t.get("kind") or "teach", "approved", ts, ts, ts, "공용 동기화"))
                n_t += 1
        except Exception as e:  # noqa: BLE001
            log("동기화-taught 건너뜀: %s" % e)
    for k in d.get("knowledge", []):
        try:
            if isinstance(k, dict) and k.get("title"):
                store.knowledge_upsert({"title": k["title"], "text": k.get("text", ""), "full": k.get("full", ""),
                                        "url": k.get("url", ""), "fetched": k.get("fetched", "")}, by="공용 동기화")
                n_k += 1
        except Exception as e:  # noqa: BLE001
            log("동기화-knowledge 건너뜀: %s" % e)
    store.kv_set("cloud_last_sync", server_time)
    return {"ok": True, "taught": n_t, "knowledge": n_k, "serverTime": server_time,
            "remoteVersion": d.get("version")}


# ------------------------------------------------------------------ 앱 창

def find_app_browser():
    """Edge → Chrome 순서로 --app= 창을 띄울 브라우저 실행 파일을 찾습니다."""
    cands = []
    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", os.path.expanduser(r"~\AppData\Local"))
        for base in (pf86, pf, local):
            cands.append(("edge", os.path.join(base, r"Microsoft\Edge\Application\msedge.exe")))
        for base in (pf, pf86, local):
            cands.append(("chrome", os.path.join(base, r"Google\Chrome\Application\chrome.exe")))
    else:
        for name, kind in (("microsoft-edge", "edge"), ("msedge", "edge"), ("google-chrome", "chrome"),
                           ("google-chrome-stable", "chrome"), ("chromium", "chrome"), ("chromium-browser", "chrome")):
            p = shutil.which(name)
            if p:
                cands.append((kind, p))
    for kind, path in cands:
        if path and os.path.exists(path):
            return kind, path
    return None


class Desktop:
    def __init__(self, flask_app, store, port, base_dir, cloud_url, sync_enabled, log_path):
        self.app = flask_app
        self.store = store
        self.port = port
        self.base_dir = base_dir
        self.cloud_url = cloud_url
        self.sync_enabled = sync_enabled
        self.log_path = log_path
        self.last_beat = 0.0
        self.bye_at = 0.0
        self.started = time.time()
        self.stop_event = threading.Event()
        self.sync_lock = threading.Lock()

    def now(self):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())

    # ---- 앱에 붙이는 데스크톱 전용 API ----
    def register_routes(self):
        from flask import jsonify, request

        desk = self

        def _ok_header():
            return request.headers.get("X-Desktop") == "1" or request.args.get("desktop") == "1"

        def _status_payload():
            kv = desk.store.kv_get
            migrated = {}
            try:
                migrated = json.loads(kv("legacy_v2_report") or "{}")
            except ValueError:
                migrated = {}
            online_info = desk.app.anything.get("online_info")
            remote_ver = (online_info or {}).get("version") if isinstance(online_info, dict) else None
            local_ver = desk.app.anything.get("version") or ""
            available = bool(remote_ver and local_ver and str(remote_ver) != str(local_ver) and
                             str(remote_ver).split("-")[0] > str(local_ver).split("-")[0])
            return {
                "ok": True, "version": APP_VERSION, "url": "http://127.0.0.1:%d" % desk.port,
                "dataDir": os.path.join(desk.base_dir, "data"), "cloud": desk.cloud_url,
                "online": bool(desk.app.anything.get("online_info")), "lastCheck": desk.app.anything.get("online_checked_at"),
                "lastSync": kv("cloud_last_sync"), "syncEnabled": desk.sync_enabled,
                "remoteVersion": remote_ver, "updateAvailable": available,
                "counts": {"taught": len(desk.store.approved_taught()), "knowledge": len(desk.store.knowledge_all()),
                           "users": desk.store.count_users()},
                "migrated": migrated, "uptime": round(time.time() - desk.started, 1),
            }

        @self.app.get("/api/desktop/status")
        def api_desktop_status():
            return jsonify(_status_payload())

        @self.app.post("/api/desktop/heartbeat")
        def api_desktop_heartbeat():
            if request.headers.get("X-Desktop") == "1":
                desk.last_beat = time.time()
            return jsonify({"ok": True})

        @self.app.post("/api/desktop/bye")
        def api_desktop_bye():
            desk.bye_at = time.time()
            return jsonify({"ok": True})

        @self.app.post("/api/desktop/sync")
        def api_desktop_sync():
            if not desk.sync_lock.acquire(blocking=False):
                return jsonify({"ok": True, "taught": 0, "knowledge": 0, "busy": True})
            try:
                res = cloud_sync(desk.store, desk.cloud_url, desk.now)
                info = check_online(desk.cloud_url)
                desk.app.anything["online_info"] = info
                desk.app.anything["online_checked_at"] = desk.now()
            finally:
                desk.sync_lock.release()
            if not res.get("ok"):
                return jsonify(res), 503
            return jsonify(res)

        @self.app.post("/api/desktop/shutdown")
        def api_desktop_shutdown():
            # 테스트/자동화 전용: X-Desktop-Token 이 맞을 때만 종료
            if request.headers.get("X-Desktop-Token") != desk.app.anything.get("desktop_token", ""):
                return jsonify({"ok": False, "error": "forbidden"}), 403
            desk.request_stop("shutdown API")
            return jsonify({"ok": True})

    def request_stop(self, why):
        if not self.stop_event.is_set():
            log("종료 신호: " + why)
            self.stop_event.set()

    # ---- 백그라운드: 하트비트 감시 + 온라인 동기화 ----
    def watchdog(self):
        while not self.stop_event.wait(0.5):
            now = time.time()
            if self.last_beat:
                deadline = self.last_beat + HEARTBEAT_TIMEOUT
                if self.bye_at and self.bye_at > self.last_beat - 0.001:
                    deadline = min(deadline, self.bye_at + BYE_GRACE)
                if now > deadline:
                    self.request_stop("창이 닫혀 하트비트가 끊김")
                    return

    def sync_loop(self):
        if not self.sync_enabled:
            return
        if self.stop_event.wait(2.5):
            return
        while not self.stop_event.is_set():
            try:
                if self.sync_lock.acquire(blocking=False):
                    try:
                        info = check_online(self.cloud_url)
                        self.app.anything["online_info"] = info
                        self.app.anything["online_checked_at"] = self.now()
                        if info:
                            res = cloud_sync(self.store, self.cloud_url, self.now)
                            if res.get("ok") and (res.get("taught") or res.get("knowledge")):
                                log("온라인 동기화: 가르침 %d쌍 · 지식 %d개" % (res["taught"], res["knowledge"]))
                    finally:
                        self.sync_lock.release()
            except Exception as e:  # noqa: BLE001
                log("온라인 동기화 건너뜀(오프라인): %s" % e)
            if self.stop_event.wait(SYNC_INTERVAL):
                return


def open_window(desktop, url, profile_dir, mode="auto"):
    """앱 창을 엽니다. 반환값: ('pywebview', None) / ('edge'|'chrome', Popen) / ('default', None) / ('none', None)"""
    if mode in ("auto", "pywebview"):
        try:
            import webview  # type: ignore  # noqa: F401
            try:
                webview.create_window("아무거나", url, width=1120, height=800, min_size=(720, 560), background_color="#f4f3fb")
                webview.start()
                return "pywebview", None
            except Exception as e:  # noqa: BLE001
                log("pywebview 창 실패 → Edge/Chrome 앱 창으로 전환: %s" % e)
        except ImportError:
            pass
    if mode in ("auto", "edge", "chrome"):
        found = find_app_browser()
        if mode in ("edge", "chrome"):
            if found and found[0] != mode:
                log("요청한 브라우저(%s)가 없어 %s 를 대신 씁니다" % (mode, found[0] if found else "없음"))
        if found:
            kind, exe = found
            os.makedirs(profile_dir, exist_ok=True)
            args = [exe, "--app=" + url, "--user-data-dir=" + profile_dir, "--window-size=1120,800",
                    "--no-first-run", "--no-default-browser-check", "--disable-features=Translate,msEdgeTranslate",
                    "--disable-sync", "--disable-background-mode"]
            if sys.platform.startswith("linux"):
                args.append("--class=Anything")
            try:
                proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return kind, proc
            except Exception as e:  # noqa: BLE001
                log("앱 창 실행 실패(%s): %s → 기본 브라우저로 전환" % (kind, e))
    if mode != "none":
        import webbrowser
        try:
            webbrowser.open(url)
            return "default", None
        except Exception as e:  # noqa: BLE001
            log("기본 브라우저 열기 실패: %s" % e)
    return "none", None


# ------------------------------------------------------------------ 자가 점검

def selfcheck(base_dir, weights_path):
    """임시 DB 로 두뇌 로딩·가입·대화·가르치기·설정을 점검하고 결과를 출력합니다."""
    tmp = tempfile.mkdtemp(prefix="anything-selfcheck-")
    try:
        secret = os.urandom(32).hex()
        flask_app, store = build_app(base_dir, os.path.join(tmp, "selfcheck.db"), weights_path, secret, "")
        flask_app.anything["desktop_token"] = ""
        c = flask_app.test_client()
        h = c.get("/healthz").get_json()
        assert h and h["status"] == "ok" and h["engine"] == "numpy" and h["desktop"] is True, "healthz 실패: %r" % (h,)
        assert h["model"] and h["model"]["params"] > 1000000, "두뇌 가중치 로딩 실패"
        r = c.post("/api/auth/signup", json={"name": "자가점검", "password": "check-1234", "password2": "check-1234"})
        assert r.status_code == 201 and r.get_json()["ok"], "회원가입 실패: %s" % r.get_data(as_text=True)[:200]
        r = c.post("/api/chat", json={"text": "안녕"})
        j = r.get_json()
        assert r.status_code == 200 and j.get("ok") and j["ai_message"]["text"], "대화 실패: %s" % r.get_data(as_text=True)[:200]
        r = c.post("/api/teach", json={"q": "자가점검 질문", "a": "자가점검 답"})
        j = r.get_json()
        assert r.status_code == 201 and j["submission"]["status"] == "approved", "가르치기 즉시 반영 실패: %s" % r.get_data(as_text=True)[:200]
        r = c.post("/api/chat", json={"text": "자가점검 질문"})
        j = r.get_json()
        assert j["ai_message"]["text"].strip() == "자가점검 답", "가르친 답 사용 실패: %r" % (j["ai_message"]["text"],)
        cfg = c.get("/api/config").get_json()
        assert cfg.get("desktop") is True and cfg["features"]["가르치기"] == "즉시 반영(로컬)", "config 데스크톱 표시 실패"
        print(json.dumps({"selfcheck": "ok", "version": APP_VERSION, "model": h["model"], "reply": j["ai_message"]["text"]}, ensure_ascii=False))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ 메인

def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def main(argv=None):
    global _LOG_PATH
    ap = argparse.ArgumentParser(description="아무거나 v3 데스크톱")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-window", action="store_true", help="창을 열지 않고 서버만 띄웁니다(테스트용)")
    ap.add_argument("--selfcheck", action="store_true", help="임시 DB 로 자가 점검 후 종료")
    ap.add_argument("--browser", default="auto", choices=["auto", "pywebview", "edge", "chrome", "default", "none"])
    ap.add_argument("--cloud-url", default=os.environ.get("ANYTHING_CLOUD_URL", DEFAULT_CLOUD_URL))
    ap.add_argument("--no-sync", action="store_true", help="온라인 동기화를 끄고 로컬 전용으로 실행")
    ap.add_argument("--base-dir", default=APP_DIR)
    ap.add_argument("--version", action="store_true")
    args = ap.parse_args(argv)

    if args.version:
        print(APP_VERSION)
        return 0
    if args.selfcheck:
        return selfcheck(args.base_dir, os.path.join(args.base_dir, "core", "anything_weights.npz"))

    base_dir = os.path.abspath(args.base_dir)
    paths = data_paths(base_dir)
    _LOG_PATH = paths["log"]
    os.chdir(base_dir)

    if not os.path.exists(paths["weights"]):
        log("두뇌 가중치 파일이 없어요: " + paths["weights"])
        return 2

    secret = load_secret(paths["secret"])
    flask_app, store = build_app(base_dir, paths["db"], paths["weights"], secret, args.cloud_url)

    port = args.port or free_port()
    url = "http://127.0.0.1:%d/" % port

    from werkzeug.serving import make_server
    server = make_server("127.0.0.1", port, flask_app, threaded=True)
    desktop = Desktop(flask_app, store, port, base_dir, (args.cloud_url or "").rstrip("/"),
                      not (args.no_sync or args.no_window or os.environ.get("ANYTHING_NO_SYNC") == "1"), _LOG_PATH)
    token = os.urandom(16).hex()
    flask_app.anything["desktop_token"] = token
    desktop.register_routes()

    # v2 자료 이전 (처음 한 번, 원본은 그대로)
    try:
        migrate_legacy_v2(store, base_dir, desktop.now)
    except Exception as e:  # noqa: BLE001
        log("v2 자료 이전 건너뜀: %s\n%s" % (e, traceback.format_exc(limit=3)))

    srv_thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True, name="anything-http")
    srv_thread.start()
    threading.Thread(target=desktop.watchdog, daemon=True, name="anything-watchdog").start()
    threading.Thread(target=desktop.sync_loop, daemon=True, name="anything-sync").start()

    log("아무거나 v%s 로컬 서버 준비 완료 · %s" % (APP_VERSION, url))
    print("ANYTHING_DESKTOP_URL=" + url, flush=True)
    print("ANYTHING_DESKTOP_TOKEN=" + token, flush=True)
    print("ANYTHING_DESKTOP_PID=%d" % os.getpid(), flush=True)

    try:
        if args.no_window or args.browser == "none":
            while not desktop.stop_event.wait(0.5):
                pass
        else:
            kind, proc = open_window(desktop, url, paths["profile"], args.browser)
            log("앱 창: %s" % kind)
            if proc is not None:
                # Edge/Chrome 앱 창 프로세스가 끝나면(=창을 닫으면) 서버도 곧바로 정리
                proc.wait()
                desktop.request_stop("앱 창(%s) 종료" % kind)
            elif kind in ("default", "none"):
                # 하트비트가 끊길 때까지 유지 (watchdog 이 종료 판단)
                while not desktop.stop_event.wait(0.5):
                    pass
    except KeyboardInterrupt:
        desktop.request_stop("Ctrl+C")
    finally:
        try:
            server.shutdown()
            server.server_close()
        except Exception:  # noqa: BLE001
            pass
        log("로컬 서버를 정리했어요. 안녕히 가세요!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
