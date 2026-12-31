"""아무거나(Anything) — 통합 웹 앱 + 공용 서버 (Flask).

- 100% 직접 학습한 두뇌(anything.pt → NumPy 추론)만 사용. 외부 AI API·사전학습 가중치 없음.
- 개인 데이터(대화·기억·설정)는 계정별로 DB에 따로 저장.
- 공용 데이터(/가르치기·/고쳐 → 관리자 승인 후, 위키백과 지식 캐시)는 모든 Web·Windows 클라이언트가 공유.
- 로그인: 로컬 아이디/비밀번호(즉시 사용) + Google OAuth2 + Discord OAuth2 (키 넣으면 켜짐)
- 저장소: DATABASE_URL(PostgreSQL) 있으면 Postgres, 없으면 SQLite 자동 폴백.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CORE_DIR = os.path.join(BASE_DIR, "core")
if CORE_DIR not in sys.path:
    sys.path.insert(0, CORE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

os.environ.setdefault("TZ", "Asia/Seoul")
try:
    time.tzset()
except AttributeError:
    pass

from flask import Flask, jsonify, redirect, request, send_from_directory  # noqa: E402

import brain_np  # noqa: E402
import common  # noqa: E402
import knowledge  # noqa: E402
import memory as memory_mod  # noqa: E402
import think as think_mod  # noqa: E402
from db import (DEFAULT_SETTINGS, Store, StoreError, clean_name, hash_password,  # noqa: E402
                now_iso, token_id, verify_password)

APP_NAME = "아무거나"
APP_VERSION = "3.0.0-web"
WEIGHTS = os.path.join(CORE_DIR, "anything_weights.npz")
STARTED_AT = time.time()
COOKIE_NAME = "anything_sid"
STATE_MAX_AGE = 600

HELP_TEXT = """사용할 수 있는 명령이에요.

/고쳐 바른답   방금 대답을 고치고 승인 대기열에 올려요
/좋아          마음에 든 대답을 승인 대기열에 올려 더 강하게 기억해요
/가르치기 질문|답   질문과 답을 새로 알려줘요 (승인 후 모두에게 공유)
/검색 주제     위키백과에서 새로 찾아 저장해요
/지식          저장한 지식 목록
/자동검색      자동 위키 검색 켜기/끄기
/창의성 0.8    창의성 조절 (0이면 항상 같은 답, 높을수록 다양)
/기억          기억 창고 목록
/기억해 내용   내용을 장기 기억에 저장
/잊어기억 검색어  기억에서 지우기
/도움말        이 도움말

가르치기·고쳐주기·좋아요로 올린 내용은 관리자가 승인하면 모든 사용자에게 공유돼요.
대화·기억·설정은 내 계정에만 저장돼요."""

_ACTIVE = {}   # 지식 어댑터가 참조하는 현재 앱 상태
_RATE = {}
_RATE_LOCK = threading.Lock()


# ------------------------------------------------------------------ 도구

def _env(name, default=""):
    return (os.environ.get(name) or default).strip()


def rss_mb():
    try:
        with open("/proc/self/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except OSError:
        pass
    return 0.0


def _rate_ok(key, limit, window=60.0):
    now = time.time()
    with _RATE_LOCK:
        arr = [t for t in _RATE.get(key, []) if now - t < window]
        if len(arr) >= limit:
            _RATE[key] = arr
            return False
        arr.append(now)
        _RATE[key] = arr
        if len(_RATE) > 5000:
            for k in list(_RATE)[:2000]:
                _RATE.pop(k, None)
        return True


# ------------------------------------------------------------------ 지식 저장소를 DB로 (knowledge.load/store 패치)

def _kb_load(path=None):
    st = _ACTIVE.get("store")
    return st.knowledge_all() if st else {}


def _kb_store(data, path=None):
    st = _ACTIVE.get("store")
    if st:
        st.knowledge_store_full(data, by=_ACTIVE.get("kb_by"))


knowledge.load = _kb_load
knowledge.store = _kb_store

# 테스트 전용: WIKI_FIXTURE_FILE 이 있으면 실제 위키백과 대신 그 JSON(제목→문서)으로 응답
_fixture_file = _env("WIKI_FIXTURE_FILE")
if _fixture_file and os.path.exists(_fixture_file):
    with open(_fixture_file, encoding="utf-8") as _f:
        _WIKI_FIXTURE = json.load(_f)

    def _fixture_fetch(title):
        return _WIKI_FIXTURE.get(title)

    knowledge.fetch = _fixture_fetch


# ------------------------------------------------------------------ 개인 기억: v2 MemoryStore 로직 그대로 + DB 저장

class DbMemory(memory_mod.MemoryStore):
    def __init__(self, store, uid):
        self.store = store
        self.uid = uid
        self.path = None
        self.entries = store.load_memories(uid)

    def save(self):  # noqa: D401
        self.store.save_memories(self.uid, self.entries)


# ------------------------------------------------------------------ OAuth HTTP (테스트에서 monkeypatch 가능)

def http_post_form(url, fields, timeout=10):
    data = urllib.parse.urlencode(fields).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded",
                                          "Accept": "application/json", "User-Agent": "AmugeonaWeb/3.0 (+https://amugeona.onrender.com)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(500_000).decode("utf-8"))


def http_get_json(url, bearer=None, timeout=10):
    headers = {"Accept": "application/json", "User-Agent": "AmugeonaWeb/3.0 (+https://amugeona.onrender.com)"}
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(500_000).decode("utf-8"))


# ------------------------------------------------------------------ 앱 만들기

def create_app(config=None):
    cfg = dict(config or {})
    db_url = cfg.get("DATABASE_URL", _env("DATABASE_URL"))
    sqlite_path = cfg.get("SQLITE_PATH", _env("SQLITE_PATH") or os.path.join(BASE_DIR, "data", "anything.db"))
    secret = cfg.get("SECRET_KEY", _env("SECRET_KEY")) or secrets.token_hex(32)
    admin_token = cfg.get("ADMIN_TOKEN", _env("ADMIN_TOKEN"))
    admin_emails = [x for x in cfg.get("ADMIN_EMAILS", _env("ADMIN_EMAILS")).split(",") if x.strip()]
    google_id = cfg.get("GOOGLE_CLIENT_ID", _env("GOOGLE_CLIENT_ID"))
    google_secret = cfg.get("GOOGLE_CLIENT_SECRET", _env("GOOGLE_CLIENT_SECRET"))
    google_redirect = cfg.get("GOOGLE_REDIRECT_URI", _env("GOOGLE_REDIRECT_URI"))
    discord_id = cfg.get("DISCORD_CLIENT_ID", _env("DISCORD_CLIENT_ID"))
    discord_secret = cfg.get("DISCORD_CLIENT_SECRET", _env("DISCORD_CLIENT_SECRET"))
    discord_redirect = cfg.get("DISCORD_REDIRECT_URI", _env("DISCORD_REDIRECT_URI"))
    public_url = cfg.get("PUBLIC_URL", _env("PUBLIC_URL")).rstrip("/")
    seed_taught = cfg.get("SEED_TAUGHT", True)
    # 데스크톱 v3(내 PC의 로컬 서버) 모드: 관리자 승인 없이 내가 가르친 답을 바로 배우고, 모든 로컬 계정이 관리자예요.
    desktop = bool(cfg.get("DESKTOP", _env("ANYTHING_DESKTOP") == "1"))

    store = Store(db_url, sqlite_path)
    ctx = {
        "store": store, "secret": secret.encode("utf-8"), "admin_token": admin_token, "admin_emails": admin_emails,
        "google": (google_id, google_secret, google_redirect), "discord": (discord_id, discord_secret, discord_redirect),
        "public_url": public_url, "pairs_cache": {}, "starter": None, "corpus": None, "brain": None,
        "weights": cfg.get("WEIGHTS", WEIGHTS), "desktop": desktop,
    }
    _ACTIVE.clear()
    _ACTIVE.update(ctx)

    # 기본 가르침(데스크톱 v2 공용 data.txt 36쌍)을 처음 한 번 승인분으로 시드
    if seed_taught and not store.kv_get("seeded_taught"):
        seed_file = os.path.join(CORE_DIR, "data.txt")
        try:
            pairs = common.load_user_pairs(seed_file)
        except Exception:  # noqa: BLE001
            pairs = []
        ts = now_iso()
        for q, a in pairs:
            if store.one("SELECT id FROM taught WHERE qclean=? AND status='approved'", (common.clean(q),)):
                continue
            store.execute("INSERT INTO taught(id,q,a,qclean,author_id,author_name,kind,status,created_at,updated_at,decided_at,decided_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          ("t-seed-" + secrets.token_hex(4), q, a, common.clean(q), None, "기본 공용 자료", "seed", "approved", ts, ts, ts, "seed"))
        store.kv_set("seeded_taught", ts)

    app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"), static_url_path="/static")
    app.config["JSON_AS_ASCII"] = False
    app.config["MAX_CONTENT_LENGTH"] = 1 * 1024 * 1024
    app.json.ensure_ascii = False

    # ---------------- 설정 도우미 ----------------

    def google_cfg():
        gid, gsec, gred = ctx["google"]
        return {"id": gid, "secret": gsec, "redirect": gred, "enabled": bool(gid and gsec)}

    def discord_cfg():
        did, dsec, dred = ctx["discord"]
        return {"id": did, "secret": dsec, "redirect": dred, "enabled": bool(did and dsec)}

    def base_url():
        if ctx["public_url"]:
            return ctx["public_url"]
        proto = request.headers.get("X-Forwarded-Proto", request.scheme)
        host = request.headers.get("X-Forwarded-Host", request.host)
        return f"{proto}://{host}".rstrip("/")

    def redirect_uri(provider):
        c = google_cfg() if provider == "google" else discord_cfg()
        return c["redirect"] or f"{base_url()}/api/auth/{provider}/callback"

    def is_https():
        return request.headers.get("X-Forwarded-Proto", request.scheme) == "https"

    # ---------------- 인증 도우미 ----------------

    def bearer_token():
        h = request.headers.get("Authorization", "")
        if h.lower().startswith("bearer "):
            return h[7:].strip()
        return request.headers.get("X-API-Token", "").strip()

    def current_auth():
        """(user, session, token) 또는 (None, None, None)."""
        tok = bearer_token()
        if tok:
            sess = store.get_session(tok)
            if sess:
                user = store.get_user(sess["user_id"])
                if user:
                    return user, sess, tok
        tok = request.cookies.get(COOKIE_NAME)
        if tok:
            sess = store.get_session(tok)
            if sess and sess["kind"] == "cookie":
                user = store.get_user(sess["user_id"])
                if user:
                    return user, sess, tok
        return None, None, None

    def is_admin(user, sess):
        if not user:
            return False
        if ctx.get("desktop"):      # 로컬 데스크톱: 내 PC의 계정 = 관리자
            return True
        if user.get("is_admin"):
            return True
        return bool(sess and sess.get("admin_authed"))

    def public_user(user, sess=None):
        return {"id": user["id"], "name": user["name"], "provider": user["provider"], "email": user.get("email"),
                "picture": user.get("picture"), "isAdmin": is_admin(user, sess),
                "hasPassword": bool(user.get("password_hash")),
                "created": user["created_at"]}

    def set_cookie(resp, token, days=30):
        resp.set_cookie(COOKIE_NAME, token, max_age=days * 86400, httponly=True, samesite="Lax",
                        secure=is_https(), path="/")
        return resp

    def login_response(user, extra=None, status=200):
        tok = store.create_session(user["id"], "cookie", 30)
        api_tok = store.create_session(user["id"], "token", 90)
        body = {"ok": True, "user": public_user(user), "token": api_tok, "expires_days": 90}
        if extra:
            body.update(extra)
        resp = jsonify(body)
        resp.status_code = status
        return set_cookie(resp, tok)

    def api_error(code, message, status=400, **extra):
        body = {"ok": False, "error": code, "message": message}
        body.update(extra)
        resp = jsonify(body)
        resp.status_code = status
        return resp

    def require_auth(fn):
        def wrapper(*a, **kw):
            user, sess, tok = current_auth()
            if not user:
                return api_error("unauthorized", "로그인이 필요해요. 로그인하거나 회원가입해 주세요.", 401)
            request.user, request.session_row, request.auth_token = user, sess, tok
            return fn(*a, **kw)
        wrapper.__name__ = fn.__name__
        return wrapper

    def require_admin(fn):
        def wrapper(*a, **kw):
            user, sess, tok = current_auth()
            if not user:
                return api_error("unauthorized", "로그인이 필요해요.", 401)
            if not is_admin(user, sess):
                return api_error("forbidden", "관리자만 쓸 수 있어요.", 403)
            request.user, request.session_row, request.auth_token = user, sess, tok
            return fn(*a, **kw)
        wrapper.__name__ = fn.__name__
        return wrapper

    def refresh_admin(user):
        """ADMIN_EMAILS 에 이름·이메일이 들어 있으면 관리자로 표시."""
        if user and ctx["admin_emails"] and not user.get("is_admin"):
            if Store._is_admin_identity(user["name"], user.get("email"), ctx["admin_emails"]):
                store.execute("UPDATE users SET is_admin=1 WHERE id=?", (user["id"],))
                user = store.get_user(user["id"])
        return user

    # ---------------- OAuth state 서명 ----------------

    def _sign(provider, payload):
        return hmac.new(ctx["secret"], f"{provider}:{payload}".encode(), hashlib.sha256).hexdigest()[:40]

    def make_state(provider):
        payload = f"{int(time.time())}.{secrets.token_urlsafe(12)}"
        return payload, payload + "." + _sign(provider, payload)

    def check_state(provider, state, cookie_val):
        if not state or not cookie_val:
            return False
        try:
            payload, sig = cookie_val.rsplit(".", 1)
        except ValueError:
            return False
        if not hmac.compare_digest(sig, _sign(provider, payload)):
            return False
        if not hmac.compare_digest(payload, state):
            return False
        try:
            ts = int(payload.split(".", 1)[0])
        except ValueError:
            return False
        return abs(time.time() - ts) <= STATE_MAX_AGE

    def _wants_json():
        if request.args.get("format") == "json":
            return True
        return request.headers.get("Accept", "").startswith("application/json")

    def _oauth_unconfigured(provider):
        if _wants_json() or request.args.get("format") == "json":
            return api_error(f"{provider}_not_configured",
                             f"{provider.upper()}_CLIENT_ID / {provider.upper()}_CLIENT_SECRET 환경변수가 설정되지 않았어요.", 503)
        resp = redirect(f"/?auth_error={provider}_not_configured")
        resp.delete_cookie(f"anything_oauth_{provider}", path=f"/api/auth/{provider}")
        return resp

    # ---------------- 두뇌·자료 색인 ----------------

    def brain():
        if ctx["brain"] is None:
            ctx["brain"] = brain_np.load_brain(ctx["weights"])
        return ctx["brain"]

    def get_pairs_index(uid):
        sig_a = store.taught_signature()
        pending = store.pending_taught_for(uid)
        sig = (sig_a, tuple((p["id"], p["q"], p["a"], p["updated_at"]) for p in pending))
        cached = ctx["pairs_cache"].get(uid)
        if cached and cached[0] == sig:
            return cached[1]
        if ctx["starter"] is None:
            ctx["starter"] = common.load_starter_pairs()
            ctx["corpus"] = common.load_corpus()
        merged = {}
        for r in store.approved_taught():
            merged[common.clean(r["q"])] = (r["q"], r["a"])
        for p in pending:                       # 내가 올린 승인 대기 답은 나에게만 먼저 써요
            merged[common.clean(p["q"])] = (p["q"], p["a"])
        index = think_mod.PairIndex(list(merged.values()), ctx["starter"], ctx["corpus"])
        ctx["pairs_cache"][uid] = (sig, index)
        if len(ctx["pairs_cache"]) > 300:
            ctx["pairs_cache"].pop(next(iter(ctx["pairs_cache"])))
        return index

    def run_thinker(user, text, ctx_msgs, settings):
        mem = DbMemory(store, user["id"])

        def brain_getter():
            try:
                return brain()
            except Exception:  # noqa: BLE001
                return None
        thinker = think_mod.Thinker(brain_getter, mem, None, lambda: get_pairs_index(user["id"]), lambda: settings)
        return thinker.run(text, ctx_msgs, allow_online=bool(settings.get("auto_wiki", True)))

    def title_from(text):
        t = " ".join((text or "").split())
        return (t[:22] + "…") if len(t) > 22 else (t or "새 대화")

    # ---------------- 대화: 가르치기·고치기·좋아요 ----------------

    def submit_q(user, q, a, kind):
        row = store.submit_taught(q, a, user["id"], user["name"], kind)
        if ctx.get("desktop") and row and row["status"] != "approved":
            store.approve_taught(row["id"], "데스크톱 즉시 반영")
            row = store.get_taught(row["id"]) or row
        return {"id": row["id"], "q": row["q"], "a": row["a"], "kind": row["kind"], "status": row["status"],
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def _auto():
        return bool(ctx.get("desktop"))

    def do_fix(user, conv_id, new_answer, msg_id=None):
        ai_msg, user_msg = store.last_ai_message(user["id"], conv_id)
        if msg_id:
            ai_msg = store.get_message(user["id"], msg_id)
            if ai_msg:
                msgs = store.list_messages(user["id"], conv_id)
                idx = next((i for i, m in enumerate(msgs) if m["id"] == msg_id), None)
                user_msg = None
                if idx is not None:
                    for j in range(idx - 1, -1, -1):
                        if msgs[j]["role"] == "user":
                            user_msg = msgs[j]
                            break
        if not ai_msg or not user_msg:
            return None, "먼저 말을 걸어 주세요."
        new_answer = (new_answer or "").strip()
        if not new_answer:
            return None, "고칠 답을 적어 주세요."
        q = user_msg["text"]
        if len(common.clean(q)) + len(new_answer) > 120:
            return None, "질문과 답을 합쳐 120자 이하로 적어 주세요."
        sub = submit_q(user, q, new_answer, "fix")
        auto = _auto()
        updated = store.update_message(user["id"], ai_msg["id"], text=new_answer, feedback="fixed",
                                       source="내가 고친 답" if auto else "내가 고친 답(승인 대기 중)",
                                       source_kind="taught" if auto else "pending",
                                       taught_id=sub["id"], taught_status=sub["status"])
        note = ("고친 답을 바로 배웠어요!" if auto else "고친 답을 승인 대기열에 올렸어요! 관리자가 승인하면 모든 사용자에게 배워요.")
        return {"submission": sub, "message": updated, "note": note}, None

    def do_like(user, conv_id, msg_id=None):
        ai_msg, user_msg = store.last_ai_message(user["id"], conv_id)
        if msg_id:
            ai_msg = store.get_message(user["id"], msg_id)
            if ai_msg:
                msgs = store.list_messages(user["id"], conv_id)
                idx = next((i for i, m in enumerate(msgs) if m["id"] == msg_id), None)
                user_msg = None
                if idx is not None:
                    for j in range(idx - 1, -1, -1):
                        if msgs[j]["role"] == "user":
                            user_msg = msgs[j]
                            break
        if not ai_msg or not user_msg:
            return None, "먼저 말을 걸어 주세요."
        text = ai_msg.get("text", "")
        if len(text) > 100:
            updated = store.update_message(user["id"], ai_msg["id"], feedback="liked")
            return {"submission": None, "message": updated, "note": "좋아요! 긴 지식은 이미 공용 저장소에 있어요."}, None
        sub = submit_q(user, user_msg["text"], text, "like")
        auto = _auto()
        updated = store.update_message(user["id"], ai_msg["id"], feedback="liked",
                                       source=("좋아요로 강화한 답" if auto else "좋아요로 강화한 답(승인 대기 중)"),
                                       source_kind=("taught" if auto else "pending"),
                                       taught_id=sub["id"], taught_status=sub["status"])
        note = ("좋아요! 이 답을 바로 배웠어요." if auto else "좋아요! 이 답을 승인 대기열에 올렸어요. 관리자가 승인하면 모두에게 공유돼요.")
        return {"submission": sub, "message": updated, "note": note}, None

    def handle_command(user, conv, text, settings):
        """'/' 명령 → {text, source, meta}."""
        cmd, _, arg = text.partition(" ")
        arg = arg.strip()
        if cmd == "/고쳐":
            if not arg:
                return {"text": "예) /고쳐 저는 잘 지내요!  — 고칠 답을 같이 적어주세요.", "source": "명령", "meta": {}}
            res, err = do_fix(user, conv["id"], arg)
            if err:
                return {"text": err, "source": "명령", "meta": {"fixed": False}}
            return {"text": res["note"], "source": "명령", "meta": {"fixed": True, "submission": res["submission"]}}
        if cmd == "/좋아":
            res, err = do_like(user, conv["id"])
            if err:
                return {"text": err, "source": "명령", "meta": {"liked": False}}
            return {"text": res["note"], "source": "명령", "meta": {"liked": True, "submission": res["submission"]}}
        if cmd == "/가르치기":
            if "|" in arg:
                q, _, a = arg.partition("|")
                try:
                    sub = submit_q(user, q, a, "teach")
                except StoreError as e:
                    return {"text": str(e), "source": "명령", "meta": {"taught": False}}
                return {"text": ("바로 배웠어요! 이제 이 PC의 아무거나가 이 답으로 대답해요." if _auto() else
                                  "가르칠 내용을 승인 대기열에 올렸어요! 관리자가 승인하면 모든 사용자에게 공유돼요."),
                        "source": "명령", "meta": {"taught": True, "submission": sub}}
            return {"text": "가르치기 창에서 질문과 답을 적어 주세요. 또는 '/가르치기 질문|답'처럼 한 줄로 보내도 돼요.", "source": "명령", "meta": {}}
        if cmd == "/검색":
            if not arg:
                return {"text": "예) /검색 블랙홀", "source": "명령", "meta": {}}
            _ACTIVE["kb_by"] = user["name"]
            try:
                info = knowledge.lookup([arg], wide=True, refresh=True, path=None)
            except knowledge.KnowledgeError as e:
                return {"text": f"인터넷 검색에 실패했어요: {e}", "source": "명령", "meta": {}}
            if not info:
                return {"text": "위키백과에서 찾지 못했어요. 다른 말로 검색해 보세요.", "source": "명령", "meta": {}}
            return {"text": f"{info['text']}\n\n출처: 위키백과 · {info['url']}\n\n공용 지식 창고에 저장했어요.", "source": "명령", "meta": {}}
        if cmd == "/지식":
            entries = knowledge.list_entries(None)
            return {"text": "저장된 지식: " + (", ".join(e["title"] for e in entries) if entries else "아직 없어요."), "source": "명령", "meta": {}}
        if cmd == "/잊어":
            if not is_admin(user, request.session_row):
                return {"text": "공용 지식은 관리자만 지울 수 있어요.", "source": "명령", "meta": {}}
            return {"text": "지웠어요." if knowledge.forget(arg, None) else "그런 지식은 없어요.", "source": "명령", "meta": {}}
        if cmd == "/자동검색":
            v = not bool(settings.get("auto_wiki", True))
            settings["auto_wiki"] = v
            store.save_settings(user["id"], settings)
            return {"text": "자동 위키 검색을 " + ("켰어요." if v else "껐어요."), "source": "명령", "meta": {"auto_wiki": v}}
        if cmd == "/창의성":
            try:
                t = min(1.2, max(0.0, float(arg)))
                settings["temperature"] = t
                store.save_settings(user["id"], settings)
                return {"text": f"창의성을 {t}로 맞췄어요. (0이면 늘 같은 답, 높을수록 다양하지만 어색해질 수 있어요)", "source": "명령", "meta": {}}
            except ValueError:
                return {"text": "예) /창의성 0.8", "source": "명령", "meta": {}}
        if cmd == "/기억":
            mem = DbMemory(store, user["id"])
            if arg:
                e = mem.add("메모", arg, source="manual")
                return {"text": f"기억해 둘게요: {e['key']} = '{e['value']}'", "source": "명령", "meta": {}}
            entries = mem.all()
            if not entries:
                return {"text": "아직 기억하고 있는 게 없어요.", "source": "명령", "meta": {}}
            return {"text": "기억 창고:\n" + "\n".join(f"· {e['key']}: {e['value']}" for e in entries), "source": "명령", "meta": {}}
        if cmd == "/기억해":
            if not arg:
                return {"text": "예) /기억해 내 생일은 12월 8일", "source": "명령", "meta": {}}
            mem = DbMemory(store, user["id"])
            e = mem.add("기억할 것", arg, source="manual")
            return {"text": f"기억해 둘게요: '{e['value']}'", "source": "명령", "meta": {}}
        if cmd == "/잊어기억":
            mem = DbMemory(store, user["id"])
            n = mem.delete_matching(arg)
            return {"text": f"기억에서 {n}개를 지웠어요." if n else "그런 기억은 없어요.", "source": "명령", "meta": {}}
        if cmd in ("/도움말", "/help", "/"):
            return {"text": HELP_TEXT, "source": "명령", "meta": {}}
        return {"text": f"'{cmd}'는 모르는 명령이에요.\n\n" + HELP_TEXT, "source": "명령", "meta": {}}

    # ================================================================ 라우트

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        if request.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.errorhandler(404)
    def _404(e):
        if request.path.startswith("/api/"):
            return api_error("not_found", "없는 API예요.", 404)
        return jsonify({"ok": False, "error": "not_found"}), 404

    @app.errorhandler(405)
    def _405(e):
        return api_error("method_not_allowed", "허용되지 않는 방식이에요.", 405)

    @app.errorhandler(413)
    def _413(e):
        return api_error("too_large", "보낸 내용이 너무 커요.", 413)

    @app.errorhandler(StoreError)
    def _store_err(e):
        return api_error("bad_request", str(e), 400)

    @app.errorhandler(Exception)
    def _500(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException):
            if request.path.startswith("/api/"):
                return api_error(e.name.lower().replace(" ", "_"), e.description or e.name, e.code or 400)
            return e
        if isinstance(e, urllib.error.URLError):
            return api_error("upstream_error", "외부 연결에 실패했어요.", 502)
        traceback.print_exc()
        if request.path.startswith("/api/"):
            return api_error("server_error", "서버에서 문제가 생겼어요. 잠시 뒤 다시 시도해 주세요.", 500)
        return "서버 오류", 500

    # ---------------- 페이지 · 상태 ----------------

    @app.get("/")
    def index():
        return send_from_directory(os.path.join(BASE_DIR, "static"), "index.html")

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(os.path.join(BASE_DIR, "static"), "icon.svg", mimetype="image/svg+xml")

    @app.get("/healthz")
    def healthz():
        try:
            b = brain()
            model = {"chars": len(b.chars), "params": b.params, "version": b_np_version(), "size_mb": b.size_mb}
        except Exception:  # noqa: BLE001
            model = None
        return jsonify({
            "status": "ok", "app": APP_NAME, "version": APP_VERSION, "store": store.kind,
            "persistent": store.kind == "postgres",
            "engine": "numpy", "model": model,
            "googleLogin": google_cfg()["enabled"], "discordLogin": discord_cfg()["enabled"],
            "adminConfigured": bool(ctx["admin_token"] or ctx["admin_emails"]), "desktop": bool(ctx.get("desktop")),
            "users": store.count_users(), "taughtApproved": len(store.approved_taught()),
            "taughtPending": len(store.list_taught("pending")),
            "knowledge": len(store.knowledge_all()),
            "rss_mb": rss_mb(), "uptime_s": round(time.time() - STARTED_AT, 1), "time": now_iso() + "Z",
        })

    def b_np_version():
        return brain_np.VERSION

    @app.get("/api/config")
    def api_config():
        g, d = google_cfg(), discord_cfg()
        try:
            b = brain()
            model = {"chars": len(b.chars), "params": b.params, "version": b_np_version(), "size_mb": b.size_mb}
        except Exception:  # noqa: BLE001
            model = None
        return jsonify({
            "app": APP_NAME, "version": APP_VERSION, "title": APP_NAME,
            "store": store.kind, "persistent": store.kind == "postgres", "engine": "numpy", "model": model,
            "googleLoginEnabled": g["enabled"], "discordLoginEnabled": d["enabled"],
            "googleClientId": g["id"] or None, "discordClientId": d["id"] or None,
            "googleRedirectUri": f"{base_url()}/api/auth/google/callback",
            "discordRedirectUri": f"{base_url()}/api/auth/discord/callback",
            "googleHint": ("Google OAuth2 사용 가능" if g["enabled"] else
                           "Google 로그인 키(GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET) 설정 대기 중 — 로컬 계정으로 로그인할 수 있어요."),
            "discordHint": ("Discord OAuth2 사용 가능" if d["enabled"] else
                            "Discord 로그인 키(DISCORD_CLIENT_ID / DISCORD_CLIENT_SECRET) 설정 대기 중 — 로컬 계정으로 로그인할 수 있어요."),
            "adminConfigured": bool(ctx["admin_token"] or ctx["admin_emails"]),
            "adminTokenEnabled": bool(ctx["admin_token"]),
            "desktop": bool(ctx.get("desktop")),
            "features": {"기억": True, "지식창고": True, "가르치기": ("즉시 반영(로컬)" if ctx.get("desktop") else "관리자 승인제"), "생각과정": "4단계",
                         "영크크모드": True, "자동위키검색": True, "외부AI_API": False, "이미지생성": False},
            "defaultSettings": DEFAULT_SETTINGS,
            "starterCount": len(ctx["starter"]) if ctx["starter"] is not None else len(common.load_starter_pairs()),
            "corpusCount": len(ctx["corpus"]) if ctx["corpus"] is not None else len(common.load_corpus()),
        })

    # ---------------- 인증: 로컬 ----------------

    @app.post("/api/auth/signup")
    def api_signup():
        if not _rate_ok("signup:" + (request.remote_addr or "?"), 20):
            return api_error("rate_limited", "잠시 뒤 다시 시도해 주세요.", 429)
        data = request.get_json(silent=True) or {}
        name, pw, pw2 = data.get("name", ""), data.get("password", ""), data.get("password2")
        user = store.create_local_user(name, pw, pw2, admin_emails=ctx["admin_emails"])
        return login_response(user, status=201)

    @app.post("/api/auth/login")
    def api_login():
        if not _rate_ok("login:" + (request.remote_addr or "?"), 30):
            return api_error("rate_limited", "시도가 너무 많아요. 1분 뒤 다시 시도해 주세요.", 429)
        data = request.get_json(silent=True) or {}
        user = store.verify_login(data.get("name", ""), data.get("password", ""))
        if not user:
            return api_error("bad_credentials", "이름이나 비밀번호가 맞지 않아요.", 401)
        user = refresh_admin(user)
        return login_response(user)

    @app.post("/api/auth/logout")
    def api_logout():
        tok = bearer_token()
        if tok:
            store.delete_session(tok)
        ck = request.cookies.get(COOKIE_NAME)
        if ck:
            store.delete_session(ck)
        resp = jsonify({"ok": True})
        resp.delete_cookie(COOKIE_NAME, path="/")
        return resp

    @app.get("/api/auth/me")
    def api_me():
        user, sess, tok = current_auth()
        if not user:
            return jsonify({"ok": True, "user": None, "adminConfigured": bool(ctx["admin_token"] or ctx["admin_emails"])})
        user = refresh_admin(user)
        return jsonify({"ok": True, "user": public_user(user, sess),
                        "adminTokenEnabled": bool(ctx["admin_token"]),
                        "via": "bearer" if bearer_token() else "cookie"})

    # ---------------- 인증: Google / Discord OAuth2 ----------------

    @app.get("/api/auth/google")
    def api_google_start():
        g = google_cfg()
        if not g["enabled"]:
            return _oauth_unconfigured("google")
        state, cookie_val = make_state("google")
        params = {"client_id": g["id"], "redirect_uri": redirect_uri("google"), "response_type": "code",
                  "scope": "openid email profile", "state": state, "prompt": "select_account", "access_type": "online"}
        resp = redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params))
        resp.set_cookie("anything_oauth_google", cookie_val, max_age=STATE_MAX_AGE, httponly=True, samesite="Lax",
                        secure=is_https(), path="/api/auth/google")
        return resp

    @app.get("/api/auth/google/callback")
    def api_google_callback():
        g = google_cfg()
        if not g["enabled"]:
            return _oauth_unconfigured("google")
        state = request.args.get("state", "")
        cookie_val = request.cookies.get("anything_oauth_google", "")
        ok_state = check_state("google", state, cookie_val)

        def fail(code):
            resp = redirect(f"/?auth_error={code}")
            resp.delete_cookie("anything_oauth_google", path="/api/auth/google")
            return resp

        if not ok_state:
            return fail("google_state_mismatch")
        if request.args.get("error"):
            return fail("google_denied" if request.args.get("error") == "access_denied" else "google_error")
        code = request.args.get("code", "")
        if not code:
            return fail("google_failed")
        try:
            tok = http_post_form("https://oauth2.googleapis.com/token", {
                "code": code, "client_id": g["id"], "client_secret": g["secret"],
                "redirect_uri": redirect_uri("google"), "grant_type": "authorization_code"})
            prof = http_get_json("https://www.googleapis.com/oauth2/v3/userinfo", bearer=tok.get("access_token"))
            sub = str(prof.get("sub") or "")
            if not sub:
                return fail("google_failed")
            user = store.create_oauth_user("google", sub, prof.get("name") or (prof.get("email") or "구글친구").split("@")[0],
                                           prof.get("email"), prof.get("picture"), admin_emails=ctx["admin_emails"])
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError):
            return fail("google_failed")
        sess_tok = store.create_session(user["id"], "cookie", 30)
        resp = redirect("/?auth=google_ok")
        resp.delete_cookie("anything_oauth_google", path="/api/auth/google")
        return set_cookie(resp, sess_tok)

    @app.get("/api/auth/discord")
    def api_discord_start():
        d = discord_cfg()
        if not d["enabled"]:
            return _oauth_unconfigured("discord")
        state, cookie_val = make_state("discord")
        params = {"client_id": d["id"], "redirect_uri": redirect_uri("discord"), "response_type": "code",
                  "scope": "identify email", "state": state, "prompt": "consent"}
        resp = redirect("https://discord.com/oauth2/authorize?" + urllib.parse.urlencode(params))
        resp.set_cookie("anything_oauth_discord", cookie_val, max_age=STATE_MAX_AGE, httponly=True, samesite="Lax",
                        secure=is_https(), path="/api/auth/discord")
        return resp

    @app.get("/api/auth/discord/callback")
    def api_discord_callback():
        d = discord_cfg()
        if not d["enabled"]:
            return _oauth_unconfigured("discord")
        state = request.args.get("state", "")
        cookie_val = request.cookies.get("anything_oauth_discord", "")
        ok_state = check_state("discord", state, cookie_val)

        def fail(code):
            resp = redirect(f"/?auth_error={code}")
            resp.delete_cookie("anything_oauth_discord", path="/api/auth/discord")
            return resp

        if not ok_state:
            return fail("discord_state_mismatch")
        if request.args.get("error"):
            return fail("discord_denied" if request.args.get("error") == "access_denied" else "discord_error")
        code = request.args.get("code", "")
        if not code:
            return fail("discord_failed")
        try:
            tok = http_post_form("https://discord.com/api/oauth2/token", {
                "code": code, "client_id": d["id"], "client_secret": d["secret"],
                "redirect_uri": redirect_uri("discord"), "grant_type": "authorization_code"})
            prof = http_get_json("https://discord.com/api/users/@me", bearer=tok.get("access_token"))
            did = str(prof.get("id") or "")
            if not did:
                return fail("discord_failed")
            av = prof.get("avatar")
            if av:
                picture = f"https://cdn.discordapp.com/avatars/{did}/{av}.{'gif' if av.startswith('a_') else 'png'}?size=128"
            else:
                picture = f"https://cdn.discordapp.com/embed/avatars/{(int(did) >> 22) % 6}.png"
            user = store.create_oauth_user("discord", did, prof.get("global_name") or prof.get("username") or "디코친구",
                                           prof.get("email"), picture, admin_emails=ctx["admin_emails"])
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError):
            return fail("discord_failed")
        sess_tok = store.create_session(user["id"], "cookie", 30)
        resp = redirect("/?auth=discord_ok")
        resp.delete_cookie("anything_oauth_discord", path="/api/auth/discord")
        return set_cookie(resp, sess_tok)

    # ---------------- 설정 ----------------

    def _validate_settings(cur, patch):
        data = dict(cur)
        if "young_kk" in patch:
            data["young_kk"] = bool(patch["young_kk"])
        if "auto_wiki" in patch:
            data["auto_wiki"] = bool(patch["auto_wiki"])
        if "show_thinking" in patch:
            data["show_thinking"] = bool(patch["show_thinking"])
        if "theme" in patch and patch["theme"] in ("light", "dark"):
            data["theme"] = patch["theme"]
        if "font_size" in patch:
            try:
                data["font_size"] = max(10, min(20, int(float(patch["font_size"]))))
            except (TypeError, ValueError):
                pass
        if "temperature" in patch:
            try:
                data["temperature"] = round(min(1.2, max(0.0, float(patch["temperature"]))), 2)
            except (TypeError, ValueError):
                pass
        return data

    @app.get("/api/settings")
    @require_auth
    def api_get_settings():
        return jsonify({"ok": True, "settings": store.get_settings(request.user["id"])})

    @app.post("/api/settings")
    @app.put("/api/settings")
    @require_auth
    def api_set_settings():
        patch = request.get_json(silent=True) or {}
        cur = store.get_settings(request.user["id"])
        data = _validate_settings(cur, patch)
        store.save_settings(request.user["id"], data)
        return jsonify({"ok": True, "settings": data})

    # ---------------- 대화 ----------------

    @app.get("/api/conversations")
    @require_auth
    def api_conversations():
        return jsonify({"ok": True, "conversations": store.list_conversations(request.user["id"])})

    @app.post("/api/conversations")
    @require_auth
    def api_new_conversation():
        data = request.get_json(silent=True) or {}
        title = (data.get("title") or "새 대화")[:40]
        conv = store.create_conversation(request.user["id"], title)
        return jsonify({"ok": True, "conversation": conv}), 201

    @app.get("/api/conversations/<cid>")
    @require_auth
    def api_get_conversation(cid):
        conv = store.get_conversation(request.user["id"], cid)
        if not conv:
            return api_error("not_found", "대화를 찾지 못했어요.", 404)
        return jsonify({"ok": True, "conversation": conv})

    @app.patch("/api/conversations/<cid>")
    @app.put("/api/conversations/<cid>")
    @require_auth
    def api_rename_conversation(cid):
        data = request.get_json(silent=True) or {}
        if not store.get_conversation(request.user["id"], cid, with_messages=False):
            return api_error("not_found", "대화를 찾지 못했어요.", 404)
        conv = store.rename_conversation(request.user["id"], cid, data.get("title"))
        return jsonify({"ok": True, "conversation": conv})

    @app.delete("/api/conversations/<cid>")
    @require_auth
    def api_delete_conversation(cid):
        ok = store.delete_conversation(request.user["id"], cid)
        if not ok:
            return api_error("not_found", "대화를 찾지 못했어요.", 404)
        return jsonify({"ok": True})

    @app.post("/api/chat")
    @require_auth
    def api_chat():
        user = request.user
        data = request.get_json(silent=True) or {}
        text = (data.get("text") or "").strip()
        if not text:
            return api_error("empty", "할 말을 적어 주세요.", 400)
        if len(text) > 500:
            return api_error("too_long", "한 번에 500자 이하로 보내 주세요.", 400)
        if not _rate_ok("chat:" + user["id"], 120):
            return api_error("rate_limited", "메시지가 너무 많아요. 잠시 쉬었다 보내 주세요.", 429)
        conv_id = data.get("conv_id")
        conv = store.get_conversation(user["id"], conv_id) if conv_id else None
        if conv is None:
            conv = store.create_conversation(user["id"], title_from(text))
        elif conv["title"] == "새 대화" and not conv["messages"]:
            conv = store.rename_conversation(user["id"], conv["id"], title_from(text)) or conv
        user_msg = store.add_message(user["id"], conv["id"], "user", text, {})
        settings = store.get_settings(user["id"])

        if text.startswith("/"):
            reply = handle_command(user, conv, text, settings)
            meta = reply.get("meta", {})
            extra = {"thinking": [], "source": reply.get("source", "명령"), "source_kind": "command",
                     "intent": "command", "topic": None, "extra": {}}
            if meta.get("submission"):
                extra["taught_id"] = meta["submission"]["id"]
                extra["taught_status"] = meta["submission"]["status"]
            ai_msg = store.add_message(user["id"], conv["id"], "ai", reply["text"], extra)
            body = {"ok": True, "conv_id": conv["id"], "user_message": user_msg, "ai_message": ai_msg,
                    "command": True, "meta": meta}
            if meta.get("submission"):
                body["taught"] = meta["submission"]
            return jsonify(body)

        prior = store.list_messages(user["id"], conv["id"])[:-1]   # 방금 넣은 내 말은 빼고 앞 대화만 맥락으로
        ctx_msgs = [{"role": m["role"], "text": m.get("text", ""), "topic": m.get("topic"),
                     "source_kind": m.get("source_kind"), "extra": m.get("extra")} for m in prior]
        _ACTIVE["kb_by"] = user["name"]
        result = run_thinker(user, text, ctx_msgs, settings)
        fields = result.to_message_fields()
        ai_msg = store.add_message(user["id"], conv["id"], "ai", result.answer, fields)
        return jsonify({"ok": True, "conv_id": conv["id"], "user_message": user_msg, "ai_message": ai_msg,
                        "command": False, "conversation": {"id": conv["id"], "title": (conv.get("title") or title_from(text))}})

    @app.post("/api/messages/<mid>/fix")
    @require_auth
    def api_fix_message(mid):
        data = request.get_json(silent=True) or {}
        conv_id = data.get("conv_id")
        msg = store.get_message(request.user["id"], mid)
        if not msg or (conv_id and msg.get("conv_id") != conv_id):
            return api_error("not_found", "그 답변을 찾지 못했어요.", 404)
        res, err = do_fix(request.user, msg["conv_id"], data.get("answer", ""), msg_id=mid)
        if err:
            return api_error("bad_request", err, 400)
        return jsonify({"ok": True, **res})

    @app.post("/api/messages/<mid>/like")
    @require_auth
    def api_like_message(mid):
        data = request.get_json(silent=True) or {}
        conv_id = data.get("conv_id")
        msg = store.get_message(request.user["id"], mid)
        if not msg or (conv_id and msg.get("conv_id") != conv_id):
            return api_error("not_found", "그 답변을 찾지 못했어요.", 404)
        res, err = do_like(request.user, msg["conv_id"], msg_id=mid)
        if err:
            return api_error("bad_request", err, 400)
        return jsonify({"ok": True, **res})

    # ---------------- 기억 창고 (개인) ----------------

    @app.get("/api/memory")
    @require_auth
    def api_memory_list():
        return jsonify({"ok": True, "entries": store.load_memories(request.user["id"])})

    @app.post("/api/memory")
    @require_auth
    def api_memory_add():
        data = request.get_json(silent=True) or {}
        mem = DbMemory(store, request.user["id"])
        e = mem.add((data.get("key") or "").strip(), (data.get("value") or "").strip(), source="manual")
        if not e:
            return api_error("bad_request", "항목과 내용을 모두 적어 주세요.", 400)
        return jsonify({"ok": True, "entry": e}), 201

    @app.put("/api/memory/<mid>")
    @app.patch("/api/memory/<mid>")
    @require_auth
    def api_memory_update(mid):
        data = request.get_json(silent=True) or {}
        mem = DbMemory(store, request.user["id"])
        e = mem.update(mid, data.get("key"), data.get("value"))
        if not e:
            return api_error("not_found", "그 기억을 찾지 못했어요.", 404)
        return jsonify({"ok": True, "entry": e})

    @app.delete("/api/memory/<mid>")
    @require_auth
    def api_memory_delete(mid):
        mem = DbMemory(store, request.user["id"])
        if not mem.delete(mid):
            return api_error("not_found", "그 기억을 찾지 못했어요.", 404)
        return jsonify({"ok": True})

    # ---------------- 지식 창고 (공용 위키 캐시) ----------------

    @app.get("/api/knowledge")
    def api_knowledge_list():
        return jsonify({"ok": True, "entries": knowledge.list_entries(None)})

    @app.post("/api/knowledge/search")
    @require_auth
    def api_knowledge_search():
        data = request.get_json(silent=True) or {}
        topic = (data.get("topic") or "").strip()
        if not topic:
            return api_error("bad_request", "찾을 주제를 적어 주세요.", 400)
        if not _rate_ok("wiki:" + request.user["id"], 20):
            return api_error("rate_limited", "검색이 너무 잦아요. 잠시 뒤 다시 시도해 주세요.", 429)
        _ACTIVE["kb_by"] = request.user["name"]
        try:
            info = knowledge.lookup([topic], wide=True, refresh=True, path=None)
        except knowledge.KnowledgeError as e:
            return api_error("wiki_offline", f"위키백과에 연결하지 못했어요: {e}", 502)
        if not info:
            return api_error("not_found", f"위키백과에서 '{topic}' 문서를 찾지 못했어요. 다른 말로 검색해 보세요.", 404)
        return jsonify({"ok": True, "entry": info})

    @app.delete("/api/knowledge/<path:title>")
    @require_admin
    def api_knowledge_delete(title):
        ok = knowledge.forget(title, None)
        if not ok:
            return api_error("not_found", "그 지식을 찾지 못했어요.", 404)
        return jsonify({"ok": True})

    # ---------------- 가르치기 (관리자 승인제) ----------------

    def _taught_public(r, include_author=True):
        out = {"id": r["id"], "q": r["q"], "a": r["a"], "kind": r["kind"], "status": r["status"],
               "created_at": r["created_at"], "updated_at": r["updated_at"],
               "decided_at": r.get("decided_at"), "decided_by": r.get("decided_by")}
        if include_author:
            out["author"] = r.get("author_name") or "익명"
        return out

    @app.get("/api/taught")
    @require_auth
    def api_taught_list():
        approved = [_taught_public(r) for r in store.approved_taught()]
        mine = [_taught_public(r, include_author=False) for r in store.list_taught(author_id=request.user["id"])]
        mine.sort(key=lambda x: x["updated_at"], reverse=True)
        return jsonify({"ok": True, "approved": approved, "mine": mine,
                        "counts": {"approved": len(approved),
                                   "minePending": sum(1 for m in mine if m["status"] == "pending")}})

    @app.post("/api/teach")
    @require_auth
    def api_teach():
        data = request.get_json(silent=True) or {}
        q, a = (data.get("q") or "").strip(), (data.get("a") or "").strip()
        if not q or not a:
            return api_error("bad_request", "질문과 답을 모두 적어 주세요.", 400)
        if len(common.clean(q)) + len(a) > 120:
            return api_error("too_long", "질문과 답을 합쳐 120자 이하로 적어 주세요.", 400)
        row = store.submit_taught(q, a, request.user["id"], request.user["name"], "teach")
        if _auto() and row and row["status"] != "approved":
            store.approve_taught(row["id"], "데스크톱 즉시 반영")
            row = store.get_taught(row["id"]) or row
        msg = ("가르친 내용을 바로 배웠어요! 이제 이 PC의 아무거나가 이 답으로 대답해요." if _auto() else
               "가르칠 내용을 승인 대기열에 올렸어요! 관리자가 승인하면 모든 사용자에게 공유돼요.")
        return jsonify({"ok": True, "submission": _taught_public(row, include_author=False), "message": msg}), 201

    @app.delete("/api/taught/<tid>")
    @require_auth
    def api_taught_withdraw(tid):
        row = store.get_taught(tid)
        if not row or row.get("author_id") != request.user["id"]:
            return api_error("not_found", "내가 올린 가르침만 내릴 수 있어요.", 404)
        if row["status"] == "approved":
            return api_error("forbidden", "이미 승인된 가르침은 관리자만 지울 수 있어요.", 403)
        store.delete_taught(tid)
        return jsonify({"ok": True})

    # ---------------- 공용 동기화 (Web·Windows 데스크톱 클라이언트) ----------------

    @app.get("/api/shared/taught")
    def api_shared_taught():
        since = request.args.get("since") or None
        rows = store.approved_taught(since=since)
        return jsonify({"ok": True, "count": len(rows), "server_time": now_iso() + "Z",
                        "taught": [{"id": r["id"], "q": r["q"], "a": r["a"], "updated_at": r["updated_at"],
                                    "author": r.get("author_name") or "익명", "kind": r["kind"]} for r in rows]})

    @app.get("/api/shared/knowledge")
    def api_shared_knowledge():
        since = request.args.get("since") or None
        rows = store.knowledge_since(since)
        return jsonify({"ok": True, "count": len(rows), "server_time": now_iso() + "Z",
                        "knowledge": [{"title": r["title"], "text": r["text"], "full": r["full"], "url": r["url"],
                                       "fetched": r["fetched"]} for r in rows]})

    @app.get("/api/shared/sync")
    def api_shared_sync():
        since = request.args.get("since") or None
        taught = store.approved_taught(since=since)
        kb = store.knowledge_since(since)
        return jsonify({
            "ok": True, "server_time": now_iso() + "Z", "app": APP_NAME, "version": APP_VERSION,
            "taught": [{"id": r["id"], "q": r["q"], "a": r["a"], "updated_at": r["updated_at"],
                        "author": r.get("author_name") or "익명", "kind": r["kind"]} for r in taught],
            "knowledge": [{"title": r["title"], "text": r["text"], "full": r["full"], "url": r["url"],
                           "fetched": r["fetched"]} for r in kb],
            "counts": {"taught": len(store.approved_taught()), "knowledge": len(store.knowledge_all()),
                       "users": store.count_users()},
        })

    # ---------------- 관리자 승인 패널 ----------------

    @app.post("/api/admin/unlock")
    @require_auth
    def api_admin_unlock():
        if not ctx["admin_token"]:
            return api_error("admin_token_not_configured", "ADMIN_TOKEN 환경변수가 설정되지 않았어요.", 400)
        data = request.get_json(silent=True) or {}
        tok = (data.get("token") or "").strip()
        if not tok or not hmac.compare_digest(tok, ctx["admin_token"]):
            if not _rate_ok("unlock:" + request.user["id"], 10):
                return api_error("rate_limited", "시도가 너무 많아요. 잠시 뒤 다시 시도해 주세요.", 429)
            return api_error("bad_admin_token", "관리자 토큰이 맞지 않아요.", 403)
        store.set_session_admin(request.session_row["id"])
        return jsonify({"ok": True, "admin": True})

    @app.get("/api/admin/queue")
    @require_admin
    def api_admin_queue():
        status = request.args.get("status", "pending")
        if status not in ("pending", "approved", "rejected", "all"):
            status = "pending"
        rows = store.list_taught(status=None if status == "all" else status)
        counts = {s: len(store.list_taught(s)) for s in ("pending", "approved", "rejected")}
        return jsonify({"ok": True, "status": status, "counts": counts,
                        "items": [_taught_public(r) for r in rows],
                        "admin": {"by": request.user["name"], "token": bool(ctx["admin_token"])}})

    @app.post("/api/admin/taught/<tid>/approve")
    @require_admin
    def api_admin_approve(tid):
        row = store.approve_taught(tid, request.user["name"])
        if not row:
            return api_error("not_found", "그 가르침을 찾지 못했어요.", 404)
        ctx["pairs_cache"].clear()
        return jsonify({"ok": True, "item": _taught_public(row), "message": "승인했어요! 이제 모든 사용자에게 공유돼요."})

    @app.post("/api/admin/taught/<tid>/reject")
    @require_admin
    def api_admin_reject(tid):
        row = store.reject_taught(tid, request.user["name"])
        if not row:
            return api_error("not_found", "그 가르침을 찾지 못했어요.", 404)
        ctx["pairs_cache"].clear()
        return jsonify({"ok": True, "item": _taught_public(row), "message": "반려했어요."})

    @app.delete("/api/admin/taught/<tid>")
    @require_admin
    def api_admin_delete(tid):
        if not store.delete_taught(tid):
            return api_error("not_found", "그 가르침을 찾지 못했어요.", 404)
        ctx["pairs_cache"].clear()
        return jsonify({"ok": True, "message": "삭제했어요."})

    @app.get("/api/admin/stats")
    @require_admin
    def api_admin_stats():
        msgs = store.one("SELECT COUNT(*) AS n FROM messages")
        convs = store.one("SELECT COUNT(*) AS n FROM conversations")
        return jsonify({"ok": True, "users": store.count_users(), "conversations": int(convs["n"]) if convs else 0,
                        "messages": int(msgs["n"]) if msgs else 0,
                        "taught": {s: len(store.list_taught(s)) for s in ("pending", "approved", "rejected")},
                        "knowledge": len(store.knowledge_all()), "store": store.kind,
                        "engine": "numpy", "rss_mb": rss_mb(),
                        "uptime_s": round(time.time() - STARTED_AT, 1)})

    # 테스트용 핸들
    app.anything = ctx
    app.anything_store = store
    return app


if __name__ == "__main__":
    application = create_app()
    port = int(_env("PORT", "8000"))
    application.run(host="0.0.0.0", port=port, threaded=True)
