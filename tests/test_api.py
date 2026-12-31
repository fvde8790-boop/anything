"""아무거나 웹·공용 서버 API 테스트 (unittest, 외부 의존 없음).

실행: python3 tests/test_api.py
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "core"))
os.environ.pop("DATABASE_URL", None)

import app as app_module  # noqa: E402
import db as db_module  # noqa: E402
import knowledge  # noqa: E402

ADMIN_TOKEN = "test-admin-token-9f3a"


def make_app(tmp, **extra):
    cfg = {"SQLITE_PATH": os.path.join(tmp, "test.db"), "SEED_TAUGHT": False, "ADMIN_TOKEN": ADMIN_TOKEN,
           "SECRET_KEY": "unit-test-secret"}
    cfg.update(extra)
    return app_module.create_app(cfg)


def signup(client, name, pw="pass1234"):
    r = client.post("/api/auth/signup", json={"name": name, "password": pw, "password2": pw})
    return r


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="anything-test-")
        self.app = make_app(self.tmp)
        self.store = self.app.anything_store
        self.c = self.app.test_client()

    def tearDown(self):
        app_module._RATE.clear()
        try:
            knowledge.fetch = self._orig_fetch if hasattr(self, "_orig_fetch") else knowledge.fetch
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def patch_fetch(self, fn):
        self._orig_fetch = knowledge.fetch
        knowledge.fetch = fn

    def admin_client(self, name="관리자"):
        c = self.app.test_client()
        app_module._RATE.clear()
        r = signup(c, name)
        self.assertEqual(r.status_code, 201)
        r = c.post("/api/admin/unlock", json={"token": ADMIN_TOKEN})
        self.assertEqual(r.status_code, 200)
        return c


class TestBasics(Base):
    def test_healthz_and_config(self):
        h = self.c.get("/healthz").get_json()
        self.assertEqual(h["status"], "ok")
        self.assertEqual(h["store"], "sqlite")
        self.assertEqual(h["engine"], "numpy")
        self.assertEqual(h["model"]["params"], 2050176)
        self.assertEqual(h["model"]["chars"], 1275)
        self.assertFalse(h["googleLogin"])
        self.assertFalse(h["discordLogin"])
        self.assertTrue(h["adminConfigured"])
        self.assertLess(h["rss_mb"], 512)
        c = self.c.get("/api/config").get_json()
        self.assertEqual(c["app"], "아무거나")
        self.assertFalse(c["googleLoginEnabled"])
        self.assertFalse(c["discordLoginEnabled"])
        self.assertFalse(c["features"]["외부AI_API"])
        self.assertFalse(c["features"]["이미지생성"])
        self.assertEqual(c["features"]["가르치기"], "관리자 승인제")
        self.assertEqual(c["store"], "sqlite")

    def test_index_and_static(self):
        r = self.c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("아무거나", r.get_data(as_text=True))
        self.assertEqual(self.c.get("/static/app.js").status_code, 200)
        self.assertEqual(self.c.get("/static/style.css").status_code, 200)
        self.assertEqual(self.c.get("/favicon.ico").status_code, 200)

    def test_no_external_ai_apis_in_code(self):
        bad = ["api.openai.com", "anthropic", "generativelanguage", "gemini", "api.cohere", "huggingface.co",
               "replicate.com", "chat.openai", "claude.ai", "openai.com"]
        for fn in ("app.py", "db.py", "core/brain_np.py", "core/think.py", "core/knowledge.py", "core/memory.py",
                   "core/common.py", "static/app.js"):
            src = open(os.path.join(ROOT, fn), encoding="utf-8").read().lower()
            for w in bad:
                self.assertNotIn(w, src, f"{fn} 에 외부 AI API 흔적: {w}")
        kb = open(os.path.join(ROOT, "core/knowledge.py"), encoding="utf-8").read()
        self.assertIn("ko.wikipedia.org", kb)
        self.assertIn("TextExtracts", kb.replace("extracts", "extracts"))  # prop=extracts (TextExtracts) only

    def test_store_fallback_sqlite(self):
        st = db_module.Store(database_url="", sqlite_path=os.path.join(self.tmp, "fallback.db"))
        self.assertEqual(st.kind, "sqlite")

    def test_store_postgres_config_detection(self):
        # psycopg2 가 없으면 명확한 오류, 있으면 postgres 종류로 시도 (실제 연결은 안 함)
        if db_module.psycopg2 is None:
            with self.assertRaises(db_module.StoreError):
                db_module.Store(database_url="postgres://user:pw@invalid/db")
        else:
            self.assertIn("ThreadedConnectionPool", dir(db_module.psycopg2.pool))


class TestAuthLocal(Base):
    def test_signup_login_logout_and_hash(self):
        r = signup(self.c, "패이드", "pw-1234")
        self.assertEqual(r.status_code, 201)
        j = r.get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(j["user"]["name"], "패이드")
        self.assertIn("token", j)
        self.assertGreaterEqual(len(j["token"]), 30)
        # 비밀번호는 평문으로 저장되지 않고 scrypt 해시로만
        row = self.store.find_user_by_name("패이드")
        self.assertNotIn("pw-1234", row["password_hash"])
        rec = json.loads(row["password_hash"])
        self.assertEqual(rec["algo"], "scrypt")
        self.assertNotIn("pw-1234", json.dumps(rec))
        self.assertTrue(db_module.verify_password("pw-1234", rec))
        self.assertFalse(db_module.verify_password("wrong", rec))
        # 세션 쿠키는 HttpOnly
        ck = [h for h in r.headers.getlist("Set-Cookie") if h.startswith("anything_sid=")]
        self.assertTrue(ck and "HttpOnly" in ck[0])

        me = self.c.get("/api/auth/me").get_json()
        self.assertEqual(me["user"]["name"], "패이드")
        # 로그아웃 → 쿠키 세션 끊김
        self.assertEqual(self.c.post("/api/auth/logout").status_code, 200)
        self.assertIsNone(self.c.get("/api/auth/me").get_json()["user"])
        # 다시 로그인 (틀린 비번은 401)
        self.assertEqual(self.c.post("/api/auth/login", json={"name": "패이드", "password": "nope"}).status_code, 401)
        r2 = self.c.post("/api/auth/login", json={"name": "패이드", "password": "pw-1234"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(self.c.get("/api/auth/me").get_json()["user"]["name"], "패이드")

    def test_signup_validation(self):
        self.assertEqual(signup(self.c, "지오", "1234").status_code, 201)
        self.assertEqual(signup(self.c, "지오", "1234").status_code, 400)      # 중복 이름
        self.assertEqual(signup(self.c, "짧은비번", "12").status_code, 400)      # 너무 짧음
        r = self.c.post("/api/auth/signup", json={"name": "다른이", "password": "1234", "password2": "5678"})
        self.assertEqual(r.status_code, 400)                                   # 확인 불일치
        self.assertEqual(signup(self.c, "가" * 20, "1234").status_code, 400)    # 이름 16자 초과

    def test_password_hash_salt_unique_and_pbkdf2(self):
        a = db_module.hash_password("same-pw")
        b = db_module.hash_password("same-pw")
        self.assertNotEqual(a["salt"], b["salt"])
        self.assertNotEqual(a["hash"], b["hash"])
        p = db_module.hash_password("same-pw", algo="pbkdf2_sha256")
        self.assertEqual(p["algo"], "pbkdf2_sha256")
        self.assertTrue(db_module.verify_password("same-pw", p))

    def test_bearer_token_for_desktop(self):
        tok = signup(self.c, "데스크톱", "pw-1234").get_json()["token"]
        dc = self.app.test_client()   # 새 클라이언트(쿠키 없음)
        self.assertEqual(dc.get("/api/auth/me").status_code, 200)
        self.assertIsNone(dc.get("/api/auth/me").get_json()["user"])
        h = {"Authorization": "Bearer " + tok}
        me = dc.get("/api/auth/me", headers=h).get_json()
        self.assertEqual(me["user"]["name"], "데스크톱")
        self.assertEqual(me["via"], "bearer")
        r = dc.post("/api/chat", json={"text": "안녕"}, headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["ok"])
        self.assertEqual(dc.post("/api/settings", json={"young_kk": False}, headers=h).status_code, 200)
        self.assertFalse(dc.get("/api/settings", headers=h).get_json()["settings"]["young_kk"])
        # X-API-Token 헤더도 지원
        self.assertEqual(dc.get("/api/memory", headers={"X-API-Token": tok}).status_code, 200)
        # 로그아웃 시 토큰도 폐기
        dc.post("/api/auth/logout", headers=h)
        self.assertIsNone(dc.get("/api/auth/me", headers=h).get_json()["user"])

    def test_auth_required(self):
        for method, path in [("get", "/api/conversations"), ("post", "/api/chat"), ("get", "/api/memory"),
                             ("get", "/api/settings"), ("get", "/api/taught"), ("post", "/api/teach"),
                             ("get", "/api/admin/queue")]:
            r = getattr(self.c, method)(path, json={} if method == "post" else None)
            self.assertEqual(r.status_code, 401, path)
            self.assertFalse(r.get_json()["ok"])


class TestIsolation(Base):
    def setUp(self):
        super().setUp()
        self.ca = self.app.test_client()
        self.cb = self.app.test_client()
        signup(self.ca, "사용자A", "pw-a-1234")
        signup(self.cb, "사용자B", "pw-b-1234")

    def test_personal_data_isolation(self):
        # A: 대화·기억·설정·가르침 대기
        r = self.ca.post("/api/chat", json={"text": "내 이름은 알파야"})
        self.assertEqual(r.status_code, 200)
        a_conv = r.get_json()["conv_id"]
        self.ca.post("/api/memory", json={"key": "좋아하는 색", "value": "보라"})
        self.ca.post("/api/settings", json={"young_kk": False, "theme": "dark", "font_size": 15, "temperature": 0.9})
        self.ca.post("/api/teach", json={"q": "A만의 비밀", "a": "A만 알아요"})
        # A 대화 목록 1개
        self.assertEqual(len(self.ca.get("/api/conversations").get_json()["conversations"]), 1)
        # B: 아무것도 없음
        self.assertEqual(self.cb.get("/api/conversations").get_json()["conversations"], [])
        self.assertEqual(self.cb.get("/api/memory").get_json()["entries"], [])
        sb = self.cb.get("/api/settings").get_json()["settings"]
        self.assertTrue(sb["young_kk"]); self.assertEqual(sb["theme"], "light"); self.assertEqual(sb["font_size"], 12)
        self.assertEqual(sb["temperature"], 0.4)
        # B는 A의 대화를 읽거나 지울 수 없음
        self.assertEqual(self.cb.get("/api/conversations/" + a_conv).status_code, 404)
        self.assertEqual(self.cb.patch("/api/conversations/" + a_conv, json={"title": "해킹"}).status_code, 404)
        self.assertEqual(self.cb.delete("/api/conversations/" + a_conv).status_code, 404)
        self.assertEqual(self.ca.get("/api/conversations/" + a_conv).get_json()["conversation"]["title"], "내 이름은 알파야")
        # B의 기억 질문엔 A 기억이 안 나옴
        r = self.cb.post("/api/chat", json={"text": "내 이름이 뭐야?"})
        self.assertIn("아직 이름은", r.get_json()["ai_message"]["text"])
        # A는 자기 기억을 봄
        r = self.ca.post("/api/chat", json={"text": "내 이름이 뭐야?"})
        self.assertIn("알파", r.get_json()["ai_message"]["text"])
        # B는 A의 기억 id를 지울 수 없음
        mem = self.ca.get("/api/memory").get_json()["entries"]
        mem_id = [m for m in mem if m["key"] == "좋아하는 색"][0]["id"]
        self.assertEqual(self.cb.delete("/api/memory/" + mem_id).status_code, 404)
        self.assertEqual(len(self.ca.get("/api/memory").get_json()["entries"]), 2)
        # B는 A가 올린 대기 가르침을 볼 수 없고(내 목록), 승인 전엔 답도 모름
        self.assertEqual(self.cb.get("/api/taught").get_json()["mine"], [])
        r = self.cb.post("/api/chat", json={"text": "A만의 비밀"})
        self.assertNotEqual(r.get_json()["ai_message"].get("source_kind"), "taught")
        # A 자신은 대기 중 답을 먼저 씀
        r = self.ca.post("/api/chat", json={"text": "A만의 비밀"})
        self.assertEqual(r.get_json()["ai_message"]["text"], "A만 알아요")
        # B는 A의 메시지에 좋아요/고치기 불가
        a_msg = self.ca.get("/api/conversations/" + a_conv).get_json()["conversation"]["messages"][-1]
        self.assertEqual(self.cb.post("/api/messages/" + a_msg["id"] + "/like", json={"conv_id": a_conv}).status_code, 404)
        self.assertEqual(self.cb.post("/api/messages/" + a_msg["id"] + "/fix", json={"conv_id": a_conv, "answer": "x"}).status_code, 404)

    def test_young_kk_on_off(self):
        # ON (기본): 초성 리액션은 기본 자료의 발랄한 답
        r = self.ca.post("/api/chat", json={"text": "ㅋㅋㅋ"})
        m = r.get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "starter")
        self.assertIn("재미있", m["text"])
        # OFF: 차분한 표준어
        self.ca.post("/api/settings", json={"young_kk": False})
        r = self.ca.post("/api/chat", json={"text": "ㅋㅋㅋ"})
        m = r.get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "calm")
        self.assertIn("재미있으셨군요", m["text"])
        self.assertNotIn("ㅋㅋ", m["text"])
        # B는 여전히 ON
        m = self.cb.post("/api/chat", json={"text": "ㅋㅋㅋ"}).get_json()["ai_message"]
        self.assertNotEqual(m["source_kind"], "calm")
        # 다시 ON
        self.ca.post("/api/settings", json={"young_kk": True})
        m = self.ca.post("/api/chat", json={"text": "ㅋㅋㅋ"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "starter")

    def test_settings_validation(self):
        r = self.ca.post("/api/settings", json={"theme": "neon", "font_size": 99, "temperature": 5, "hack": 1})
        s = r.get_json()["settings"]
        self.assertEqual(s["theme"], "light")
        self.assertEqual(s["font_size"], 20)
        self.assertEqual(s["temperature"], 1.2)
        self.assertNotIn("hack", s)


class TestThoughtAndEngine(Base):
    def setUp(self):
        super().setUp()
        signup(self.c, "생각", "pw-1234")

    def test_four_step_thinking_neural(self):
        r = self.c.post("/api/chat", json={"text": "오늘 기분이 어때"})
        m = r.get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "neural")
        self.assertEqual(len(m["thinking"]), 4)
        self.assertEqual([s["icon"] for s in m["thinking"]], ["①", "②", "③", "④"])
        self.assertEqual([s["title"] for s in m["thinking"]], ["질문 분석", "기억·문맥·지식 검색", "추론·정리", "답변 생성"])
        for s in m["thinking"]:
            self.assertTrue(s["detail"].strip(), s)
        self.assertTrue(m["text"].strip())
        self.assertFalse(m["thinking"][0]["detail"].startswith("{"))   # dict 가 아니라 문자열

    def test_math_time_memory_commands(self):
        m = self.c.post("/api/chat", json={"text": "12 곱하기 8은?"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "math")
        self.assertIn("96", m["text"])
        m = self.c.post("/api/chat", json={"text": "오늘 무슨 요일이야?"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "clock")
        self.assertIn("요일", m["text"])
        m = self.c.post("/api/chat", json={"text": "내 이름은 패이드야"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "memory_save")
        m = self.c.post("/api/chat", json={"text": "내 이름이 뭐야?"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "memory")
        self.assertIn("패이드", m["text"])
        m = self.c.post("/api/chat", json={"text": "/기억해 내 생일은 12월 8일"}).get_json()["ai_message"]
        self.assertIn("기억", m["text"])
        mem = self.c.get("/api/memory").get_json()["entries"]
        self.assertTrue(any(e["key"] == "기억할 것" and "12월 8일" in e["value"] for e in mem))
        m = self.c.post("/api/chat", json={"text": "/창의성 0.7"}).get_json()["ai_message"]
        self.assertIn("0.7", m["text"])
        self.assertEqual(self.c.get("/api/settings").get_json()["settings"]["temperature"], 0.7)
        m = self.c.post("/api/chat", json={"text": "/도움말"}).get_json()["ai_message"]
        self.assertIn("/고쳐", m["text"])
        m = self.c.post("/api/chat", json={"text": "/자동검색"}).get_json()["ai_message"]
        self.assertIn("껐어요", m["text"])
        self.assertFalse(self.c.get("/api/settings").get_json()["settings"]["auto_wiki"])
        # zero temperature → deterministic neural reply
        self.c.post("/api/settings", json={"temperature": 0})
        a = self.c.post("/api/chat", json={"text": "사랑해"}).get_json()["ai_message"]["text"]
        b = self.c.post("/api/chat", json={"text": "사랑해"}).get_json()["ai_message"]["text"]
        self.assertEqual(a, b)

    def test_conversation_crud_and_rename(self):
        r1 = self.c.post("/api/chat", json={"text": "안녕"})
        cid = r1.get_json()["conv_id"]
        title = self.c.get("/api/conversations").get_json()["conversations"][0]["title"]
        self.assertEqual(title, "안녕")
        self.assertEqual(self.c.patch("/api/conversations/" + cid, json={"title": "인사 대화"}).status_code, 200)
        self.assertEqual(self.c.get("/api/conversations").get_json()["conversations"][0]["title"], "인사 대화")
        conv = self.c.get("/api/conversations/" + cid).get_json()["conversation"]
        self.assertEqual(len(conv["messages"]), 2)
        self.assertEqual(conv["messages"][0]["role"], "user")
        self.assertEqual(conv["messages"][1]["role"], "ai")
        self.assertEqual(self.c.delete("/api/conversations/" + cid).status_code, 200)
        self.assertEqual(self.c.get("/api/conversations").get_json()["conversations"], [])
        self.assertEqual(self.c.post("/api/chat", json={"text": ""}).status_code, 400)
        self.assertEqual(self.c.post("/api/chat", json={"text": "가" * 501}).status_code, 400)


class TestWiki(Base):
    def setUp(self):
        super().setUp()
        signup(self.c, "위키", "pw-1234")

    def test_wiki_lookup_mocked_and_shared_cache(self):
        calls = []

        def fake_fetch(title):
            calls.append(title)
            if title != "고양이":
                return None
            return {"title": "고양이", "text": "고양이는 포유류예요.", "full": "고양이는 포유류예요. 귀여워요.",
                    "url": "https://ko.wikipedia.org/wiki/%EA%B3%A0%EC%96%91%EC%9D%B4", "fetched": "2026-12-31 10:00"}
        self.patch_fetch(fake_fetch)
        # 처음엔 온라인에서 새로 배움
        m = self.c.post("/api/chat", json={"text": "고양이가 뭐야?"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "wiki_online")
        self.assertEqual(m["topic"], "고양이")
        self.assertIn("고양이는 포유류예요", m["text"])
        self.assertIn("출처: 위키백과", m["text"])
        self.assertTrue(any(c == "고양이" for c in calls))
        # 공용 지식 목록·동기화에 저장됨
        kb = self.c.get("/api/knowledge").get_json()["entries"]
        self.assertEqual(kb[0]["title"], "고양이")
        sync = self.c.get("/api/shared/sync").get_json()
        self.assertEqual(sync["knowledge"][0]["title"], "고양이")
        # 다음엔 저장된 지식으로 오프라인 답변
        calls.clear()
        r = self.c.post("/api/chat", json={"text": "고양이가 뭐야?"})
        cid = r.get_json()["conv_id"]
        m = r.get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "wiki_saved")
        self.assertEqual(calls, [])
        # 다른 계정도 같은 공용 지식을 씀
        cb = self.app.test_client(); signup(cb, "위키2", "pw-1234")
        m = cb.post("/api/chat", json={"text": "고양이가 뭐야?"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "wiki_saved")
        # 이어서 더 알려줘 (followup continue) — 같은 대화에서
        m = self.c.post("/api/chat", json={"text": "더 알려줘", "conv_id": cid}).get_json()["ai_message"]
        self.assertIn("귀여워요", m["text"])
        self.assertEqual(m["source_kind"], "wiki_saved")
        # 검색 API
        r = self.c.post("/api/knowledge/search", json={"topic": "고양이"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["entry"]["title"], "고양이")
        r = self.c.post("/api/knowledge/search", json={"topic": "없는문서xyz"})
        self.assertEqual(r.status_code, 404)
        r = self.c.post("/api/knowledge/search", json={"topic": ""})
        self.assertEqual(r.status_code, 400)
        # 공용 지식 삭제는 관리자만
        self.assertEqual(self.c.delete("/api/knowledge/고양이").status_code, 403)
        adm = self.admin_client("삭제관리자")
        self.assertEqual(adm.delete("/api/knowledge/고양이").status_code, 200)
        self.assertEqual(adm.get("/api/knowledge").get_json()["entries"], [])

    def test_wiki_offline_graceful(self):
        def boom(title):
            raise knowledge.KnowledgeError("위키백과에 연결하지 못했어요: offline")
        self.patch_fetch(boom)
        r = self.c.post("/api/chat", json={"text": "블랙홀이 뭐야?"})
        self.assertEqual(r.status_code, 200)
        m = r.get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "fallback")
        self.assertIn("찾아보려 했는데", m["text"])
        self.assertIn("지어내지는 않을게요", m["text"])
        r = self.c.post("/api/knowledge/search", json={"topic": "블랙홀"})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.get_json()["error"], "wiki_offline")

    def test_wiki_real_network_optional(self):
        """실제 한국어 위키백과 TextExtracts (네트워크 없으면 건너뜀)."""
        try:
            info = knowledge.fetch("한글")
        except knowledge.KnowledgeError as e:
            self.skipTest("위키백과 네트워크 없음: " + str(e))
        self.assertEqual(info["title"], "한글")
        self.assertIn("훈민정음", info["text"])
        self.assertTrue(info["url"].startswith("https://ko.wikipedia.org/wiki/"))
        self.assertLessEqual(len(info["text"]), 600)


class TestTeachAdmin(Base):
    def setUp(self):
        super().setUp()
        self.ca = self.app.test_client()
        self.cb = self.app.test_client()
        signup(self.ca, "선생님A", "pw-1234")
        signup(self.cb, "학생B", "pw-1234")

    def test_teach_pending_approve_reject_delete_flow(self):
        # A가 가르치기 → pending
        r = self.ca.post("/api/teach", json={"q": "아무거나의 색은", "a": "보라색이에요"})
        self.assertEqual(r.status_code, 201)
        sub = r.get_json()["submission"]
        self.assertEqual(sub["status"], "pending")
        sub_id = sub["id"]
        # 내 목록: 승인 대기 중
        t = self.ca.get("/api/taught").get_json()
        self.assertTrue(any(x["id"] == sub_id and x["status"] == "pending" for x in t["mine"]))
        self.assertEqual(t["approved"], [])
        # 승인 전: B는 못 씀, 공용 목록에도 없음
        self.assertNotIn("보라색이에요", self.cb.post("/api/chat", json={"text": "아무거나의 색은"}).get_json()["ai_message"]["text"])
        self.assertEqual(self.cb.get("/api/shared/taught").get_json()["count"], 0)
        self.assertEqual(self.cb.get("/api/shared/sync").get_json()["taught"], [])
        # 비관리자는 관리자 API 403
        self.assertEqual(self.ca.get("/api/admin/queue").status_code, 403)
        self.assertEqual(self.ca.post("/api/admin/taught/%s/approve" % sub_id, json={}).status_code, 403)
        self.assertEqual(self.ca.post("/api/admin/taught/%s/reject" % sub_id, json={}).status_code, 403)
        self.assertEqual(self.ca.delete("/api/admin/taught/%s" % sub_id).status_code, 403)
        # 관리자(토큰 잠금 해제)가 대기열 확인 → 승인
        adm = self.admin_client("관리자")
        q = adm.get("/api/admin/queue?status=pending").get_json()
        self.assertEqual(q["counts"]["pending"], 1)
        self.assertEqual(q["items"][0]["q"], "아무거나의 색은")
        self.assertEqual(q["items"][0]["author"], "선생님A")
        r = adm.post("/api/admin/taught/%s/approve" % sub_id, json={})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["item"]["status"], "approved")
        # 승인 후: 공용 동기화·공용 목록에 나타나고 B가 씀
        taught = self.cb.get("/api/shared/taught").get_json()
        self.assertEqual(taught["count"], 1)
        self.assertEqual(taught["taught"][0]["q"], "아무거나의 색은")
        self.assertEqual(taught["taught"][0]["a"], "보라색이에요")
        sync = self.cb.get("/api/shared/sync").get_json()
        self.assertEqual(sync["taught"][0]["a"], "보라색이에요")
        self.assertEqual(sync["counts"]["taught"], 1)
        m = self.cb.post("/api/chat", json={"text": "아무거나의 색은"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "taught")
        self.assertEqual(m["text"], "보라색이에요")
        # since 필터: 미래 시각이면 빈 목록
        self.assertEqual(self.cb.get("/api/shared/taught?since=2999-01-01T00:00:00").get_json()["count"], 0)
        self.assertEqual(self.cb.get("/api/shared/sync?since=2999-01-01T00:00:00").get_json()["taught"], [])
        # A의 내 목록엔 승인됨
        mine = self.ca.get("/api/taught").get_json()["mine"]
        self.assertEqual(mine[0]["status"], "approved")
        # 이미 승인된 건 작성자도 못 내림
        self.assertEqual(self.ca.delete("/api/taught/" + sub_id).status_code, 403)
        # 관리자 삭제 → 공용에서 사라짐
        self.assertEqual(adm.delete("/api/admin/taught/" + sub_id).status_code, 200)
        self.assertEqual(self.cb.get("/api/shared/taught").get_json()["count"], 0)
        m = self.cb.post("/api/chat", json={"text": "아무거나의 색은"}).get_json()["ai_message"]
        self.assertNotEqual(m["text"], "보라색이에요")

    def test_reject_and_withdraw(self):
        sub = self.ca.post("/api/teach", json={"q": "반려될 질문", "a": "반려될 답"}).get_json()["submission"]
        adm = self.admin_client("반려관리자")
        r = adm.post("/api/admin/taught/%s/reject" % sub["id"], json={})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["item"]["status"], "rejected")
        mine = self.ca.get("/api/taught").get_json()["mine"][0]
        self.assertEqual(mine["status"], "rejected")
        # 반려된 건 B에게 안 감
        self.assertNotIn("반려될 답", self.cb.post("/api/chat", json={"text": "반려될 질문"}).get_json()["ai_message"]["text"])
        q = adm.get("/api/admin/queue?status=rejected").get_json()
        self.assertEqual([x["id"] for x in q["items"]], [sub["id"]])
        # 작성자는 반려된 것을 내릴 수 있음
        self.assertEqual(self.ca.delete("/api/taught/" + sub["id"]).status_code, 200)
        self.assertEqual(self.ca.get("/api/taught").get_json()["mine"], [])
        # 남의 것은 못 내림
        sub2 = self.ca.post("/api/teach", json={"q": "내 것", "a": "내 답"}).get_json()["submission"]
        self.assertEqual(self.cb.delete("/api/taught/" + sub2["id"]).status_code, 404)
        # 같은 질문을 다시 올리면 같은 대기 항목이 갱신됨
        sub3 = self.ca.post("/api/teach", json={"q": "내 것", "a": "고친 답"}).get_json()["submission"]
        self.assertEqual(sub3["id"], sub2["id"])
        self.assertEqual(sub3["a"], "고친 답")

    def test_teach_validation(self):
        self.assertEqual(self.ca.post("/api/teach", json={"q": "", "a": "x"}).status_code, 400)
        self.assertEqual(self.ca.post("/api/teach", json={"q": "q", "a": ""}).status_code, 400)
        self.assertEqual(self.ca.post("/api/teach", json={"q": "가" * 80, "a": "나" * 60}).status_code, 400)
        self.assertEqual(self.ca.post("/api/teach", json={"q": "ok", "a": "good"}).status_code, 201)

    def test_chat_command_teach_and_fix_like_flow(self):
        # /가르치기 q|a 명령 → 대기
        j = self.ca.post("/api/chat", json={"text": "/가르치기 하늘의 색은?|파란색이에요"}).get_json()
        self.assertTrue(j["command"])
        self.assertEqual(j["taught"]["status"], "pending")
        self.assertEqual(j["ai_message"]["taught_status"], "pending")
        cid = j["conv_id"]
        # /고쳐 명령: 방금 AI 답을 고치고 대기 (같은 대화에서)
        r = self.ca.post("/api/chat", json={"text": "사랑해", "conv_id": cid})
        self.assertTrue(r.get_json()["ok"])
        j = self.ca.post("/api/chat", json={"text": "/고쳐 저도 정말 좋아요!", "conv_id": cid}).get_json()
        self.assertTrue(j["meta"]["fixed"])
        self.assertEqual(j["taught"]["a"], "저도 정말 좋아요!")
        adm = self.admin_client("명령관리자")
        adm.post("/api/admin/taught/%s/approve" % j["taught"]["id"], json={})
        m = self.cb.post("/api/chat", json={"text": "사랑해"}).get_json()["ai_message"]
        self.assertEqual(m["text"], "저도 정말 좋아요!")
        # 좋아요 버튼(API): 방금 답을 승인 대기로 올림
        r = self.ca.post("/api/chat", json={"text": "너는 누구야", "conv_id": cid})
        mid = r.get_json()["ai_message"]["id"]
        j = self.ca.post("/api/messages/%s/like" % mid, json={"conv_id": cid}).get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(j["submission"]["status"], "pending")
        self.assertEqual(j["message"]["feedback"], "liked")
        # 고쳐주기 버튼(API)
        r = self.ca.post("/api/chat", json={"text": "고양이 좋아?", "conv_id": cid})
        mid = r.get_json()["ai_message"]["id"]
        j = self.ca.post("/api/messages/%s/fix" % mid, json={"conv_id": cid, "answer": "네, 고양이를 정말 좋아해요!"}).get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(j["message"]["text"], "네, 고양이를 정말 좋아해요!")
        self.assertEqual(j["submission"]["kind"], "fix")
        self.assertEqual(j["submission"]["status"], "pending")
        # 승인 후 B가 그 답을 받음
        adm.post("/api/admin/taught/%s/approve" % j["submission"]["id"], json={})
        m = self.cb.post("/api/chat", json={"text": "고양이 좋아?"}).get_json()["ai_message"]
        self.assertEqual(m["text"], "네, 고양이를 정말 좋아해요!")
        self.assertEqual(m["source_kind"], "taught")
        # 잘못된 요청
        self.assertEqual(self.ca.post("/api/messages/%s/fix" % mid, json={"conv_id": cid, "answer": ""}).status_code, 400)
        self.assertEqual(self.ca.post("/api/messages/m-nope/like", json={"conv_id": cid}).status_code, 404)

    def test_admin_unlock_and_admin_emails(self):
        # 틀린 토큰은 403
        self.assertEqual(self.ca.post("/api/admin/unlock", json={"token": "wrong"}).status_code, 403)
        self.assertEqual(self.ca.get("/api/admin/queue").status_code, 403)
        # 맞는 토큰 → 관리자
        self.assertEqual(self.ca.post("/api/admin/unlock", json={"token": ADMIN_TOKEN}).status_code, 200)
        self.assertEqual(self.ca.get("/api/admin/queue").status_code, 200)
        st = self.ca.get("/api/admin/stats").get_json()
        self.assertEqual(st["users"], 2)
        self.assertEqual(st["store"], "sqlite")
        # ADMIN_EMAILS 로 바로 관리자 되는 계정
        app2 = make_app(tempfile.mkdtemp(prefix="anything-adm-"), ADMIN_TOKEN="", ADMIN_EMAILS="보스@example.com,관리자이름")
        c2 = app2.test_client()
        r = signup(c2, "관리자이름", "pw-1234")
        self.assertTrue(r.get_json()["user"]["isAdmin"])
        self.assertEqual(c2.get("/api/admin/queue").status_code, 200)
        # ADMIN_TOKEN/ADMIN_EMAILS 둘 다 없으면 아무도 관리자 아님 + 잠금 안내
        app3 = make_app(tempfile.mkdtemp(prefix="anything-noadm-"), ADMIN_TOKEN="", ADMIN_EMAILS="")
        c3 = app3.test_client()
        signup(c3, "일반", "pw-1234")
        self.assertEqual(c3.get("/api/admin/queue").status_code, 403)
        self.assertFalse(c3.get("/api/config").get_json()["adminConfigured"])
        self.assertEqual(c3.post("/api/admin/unlock", json={"token": "x"}).status_code, 400)

    def test_admin_supersede_same_question(self):
        adm = self.admin_client("교체관리자")
        s1 = self.ca.post("/api/teach", json={"q": "같은 질문", "a": "첫 답"}).get_json()["submission"]
        adm.post("/api/admin/taught/%s/approve" % s1["id"], json={})
        s2 = self.cb.post("/api/teach", json={"q": "같은 질문", "a": "둘째 답"}).get_json()["submission"]
        self.assertNotEqual(s1["id"], s2["id"])
        adm.post("/api/admin/taught/%s/approve" % s2["id"], json={})
        rows = self.cb.get("/api/shared/taught").get_json()["taught"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["a"], "둘째 답")
        m = self.ca.post("/api/chat", json={"text": "같은 질문"}).get_json()["ai_message"]
        self.assertEqual(m["text"], "둘째 답")


class TestOAuth(Base):
    def test_oauth_unconfigured_graceful(self):
        for prov in ("google", "discord"):
            r = self.c.get(f"/api/auth/{prov}")
            self.assertEqual(r.status_code, 302)
            self.assertIn(f"/?auth_error={prov}_not_configured", r.headers["Location"])
            r = self.c.get(f"/api/auth/{prov}?format=json")
            self.assertEqual(r.status_code, 503)
            j = r.get_json()
            self.assertFalse(j["ok"])
            self.assertEqual(j["error"], f"{prov}_not_configured")
            self.assertIn("설정되지 않았", j["message"])
            r = self.c.get(f"/api/auth/{prov}/callback?code=abc&state=xyz")
            self.assertEqual(r.status_code, 302)
            self.assertIn(f"/?auth_error={prov}_not_configured", r.headers["Location"])
            r = self.c.get(f"/api/auth/{prov}/callback?code=abc&state=xyz&format=json")
            self.assertEqual(r.status_code, 503)
        self.assertFalse(self.c.get("/api/config").get_json()["googleLoginEnabled"])
        self.assertFalse(self.c.get("/api/config").get_json()["discordLoginEnabled"])

    def test_google_oauth_full_flow_mocked(self):
        tmp2 = tempfile.mkdtemp(prefix="anything-oauth-")
        app2 = make_app(tmp2, GOOGLE_CLIENT_ID="gid.apps.googleusercontent.com", GOOGLE_CLIENT_SECRET="gsecret",
                        DISCORD_CLIENT_ID="did123", DISCORD_CLIENT_SECRET="dsecret", PUBLIC_URL="https://anything.onrender.com")
        c = app2.test_client()
        cfg = c.get("/api/config").get_json()
        self.assertTrue(cfg["googleLoginEnabled"])
        self.assertTrue(cfg["discordLoginEnabled"])
        self.assertEqual(cfg["googleRedirectUri"], "https://anything.onrender.com/api/auth/google/callback")
        self.assertEqual(cfg["discordRedirectUri"], "https://anything.onrender.com/api/auth/discord/callback")
        # 1) 시작 → accounts.google.com 로 302, state 쿠키 설정
        r = c.get("/api/auth/google")
        self.assertEqual(r.status_code, 302)
        loc = urlparse(r.headers["Location"])
        self.assertEqual(loc.netloc, "accounts.google.com")
        qs = parse_qs(loc.query)
        self.assertEqual(qs["client_id"][0], "gid.apps.googleusercontent.com")
        self.assertEqual(qs["redirect_uri"][0], "https://anything.onrender.com/api/auth/google/callback")
        self.assertEqual(qs["response_type"][0], "code")
        self.assertIn("email", qs["scope"][0])
        state = qs["state"][0]
        self.assertTrue(any(h.startswith("anything_oauth_google=") for h in r.headers.getlist("Set-Cookie")))
        # 2) state 없이/틀린 state 로 callback → 실패, 제공자 API 호출 안 함
        called = []
        orig_post, orig_get = app_module.http_post_form, app_module.http_get_json
        app_module.http_post_form = lambda url, fields, timeout=10: called.append(("post", url, fields)) or {"access_token": "at"}
        app_module.http_get_json = lambda url, bearer=None, timeout=10: called.append(("get", url, bearer)) or {}
        r = c.get("/api/auth/google/callback?code=abc&state=not-the-state")
        self.assertEqual(r.status_code, 302)
        self.assertIn("auth_error=google_state_mismatch", r.headers["Location"])
        self.assertEqual(called, [])
        # state 쿠키 없이 보내도 거부
        c2 = app2.test_client()
        r = c2.get("/api/auth/google/callback?code=abc&state=" + state)
        self.assertIn("auth_error=google_state_mismatch", r.headers["Location"])
        self.assertEqual(called, [])
        # 3) 정상 흐름: 시작 → 콜백(모의 토큰·프로필)
        r = c.get("/api/auth/google")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        app_module.http_post_form = lambda url, fields, timeout=10: called.append(("post", url, fields)) or {"access_token": "at-123"}
        app_module.http_get_json = lambda url, bearer=None, timeout=10: called.append(("get", url, bearer)) or {
            "sub": "108888", "name": "구글패이드", "email": "paeideu@gmail.com", "picture": "https://lh3.googleusercontent.com/a/x"}
        r = c.get("/api/auth/google/callback?code=good-code&state=" + state)
        self.assertEqual(r.status_code, 302)
        self.assertIn("/?auth=google_ok", r.headers["Location"])
        self.assertTrue(any("anything_sid=" in h for h in r.headers.getlist("Set-Cookie")))
        post = [x for x in called if x[0] == "post"][0]
        self.assertEqual(post[1], "https://oauth2.googleapis.com/token")
        self.assertEqual(post[2]["code"], "good-code")
        self.assertEqual(post[2]["grant_type"], "authorization_code")
        self.assertEqual(post[2]["redirect_uri"], "https://anything.onrender.com/api/auth/google/callback")
        me = c.get("/api/auth/me").get_json()["user"]
        self.assertEqual(me["id"], "google:108888")
        self.assertEqual(me["provider"], "google")
        self.assertEqual(me["name"], "구글패이드")
        self.assertEqual(me["email"], "paeideu@gmail.com")
        # 같은 sub 로 다시 로그인하면 같은 계정
        r = c.get("/api/auth/google")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        r = c.get("/api/auth/google/callback?code=c2&state=" + state)
        self.assertIn("auth=google_ok", r.headers["Location"])
        self.assertEqual(c.get("/api/auth/me").get_json()["user"]["id"], "google:108888")
        # 4) error=access_denied → denied
        r = c.get("/api/auth/google")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        r = c.get("/api/auth/google/callback?error=access_denied&state=" + state)
        self.assertIn("auth_error=google_denied", r.headers["Location"])
        # 5) 토큰 교환 실패 → failed
        r = c.get("/api/auth/google")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        def boom(url, fields, timeout=10):
            raise OSError("network down")
        app_module.http_post_form = boom
        r = c.get("/api/auth/google/callback?code=x&state=" + state)
        self.assertIn("auth_error=google_failed", r.headers["Location"])
        app_module.http_post_form, app_module.http_get_json = orig_post, orig_get
        shutil.rmtree(tmp2, ignore_errors=True)

    def test_discord_oauth_full_flow_mocked(self):
        tmp2 = tempfile.mkdtemp(prefix="anything-oauth2-")
        app2 = make_app(tmp2, DISCORD_CLIENT_ID="did123", DISCORD_CLIENT_SECRET="dsecret")
        c = app2.test_client()
        r = c.get("/api/auth/discord")
        self.assertEqual(r.status_code, 302)
        loc = urlparse(r.headers["Location"])
        self.assertEqual(loc.netloc, "discord.com")
        qs = parse_qs(loc.query)
        self.assertEqual(qs["client_id"][0], "did123")
        self.assertEqual(qs["scope"][0], "identify email")
        self.assertTrue(qs["redirect_uri"][0].endswith("/api/auth/discord/callback"))
        state = qs["state"][0]
        self.assertTrue(any(h.startswith("anything_oauth_discord=") for h in r.headers.getlist("Set-Cookie")))
        # 잘못된 state
        r = c.get("/api/auth/discord/callback?code=abc&state=wrong")
        self.assertIn("auth_error=discord_state_mismatch", r.headers["Location"])
        # 정상
        r = c.get("/api/auth/discord")
        state = parse_qs(urlparse(r.headers["Location"]).query)["state"][0]
        orig_post, orig_get = app_module.http_post_form, app_module.http_get_json
        seen = {}
        app_module.http_post_form = lambda url, fields, timeout=10: seen.update({"post": (url, fields)}) or {"access_token": "dtok"}
        app_module.http_get_json = lambda url, bearer=None, timeout=10: seen.update({"get": (url, bearer)}) or {
            "id": "123456789012345678", "username": "paeideu", "global_name": "패이드디코", "email": "p@d.kr", "avatar": "abc123"}
        try:
            r = c.get("/api/auth/discord/callback?code=dcode&state=" + state)
        finally:
            app_module.http_post_form, app_module.http_get_json = orig_post, orig_get
        self.assertEqual(r.status_code, 302)
        self.assertIn("auth=discord_ok", r.headers["Location"])
        self.assertEqual(seen["post"][0], "https://discord.com/api/oauth2/token")
        self.assertEqual(seen["get"][0], "https://discord.com/api/users/@me")
        self.assertEqual(seen["get"][1], "dtok")
        me = c.get("/api/auth/me").get_json()["user"]
        self.assertEqual(me["id"], "discord:123456789012345678")
        self.assertEqual(me["name"], "패이드디코")
        self.assertEqual(me["picture"], "https://cdn.discordapp.com/avatars/123456789012345678/abc123.png?size=128")
        shutil.rmtree(tmp2, ignore_errors=True)


class TestSeedAndDesktopSync(Base):
    def test_seed_taught_from_v2_data_txt(self):
        app2 = make_app(tempfile.mkdtemp(prefix="anything-seed-"), SEED_TAUGHT=True)
        c = app2.test_client()
        t = c.get("/api/shared/taught").get_json()
        self.assertGreaterEqual(t["count"], 30)
        self.assertTrue(all(x["kind"] == "seed" for x in t["taught"]))
        signup(c, "시드", "pw-1234")
        m = c.post("/api/chat", json={"text": "안녕"}).get_json()["ai_message"]
        self.assertEqual(m["source_kind"], "taught")
        self.assertIn("반가워요", m["text"])
        sync = c.get("/api/shared/sync").get_json()
        self.assertGreaterEqual(len(sync["taught"]), 30)
        self.assertIn("server_time", sync)

    def test_desktop_sync_after_changes(self):
        adm = self.admin_client("동기화관리자")
        ca = self.app.test_client(); signup(ca, "데스크톱A", "pw-1234")
        t0 = ca.get("/api/shared/sync").get_json()["server_time"][:-1]
        time.sleep(1.1)
        sub = ca.post("/api/teach", json={"q": "동기화 질문", "a": "동기화 답"}).get_json()["submission"]
        adm.post("/api/admin/taught/%s/approve" % sub["id"], json={})
        sync = ca.get("/api/shared/sync?since=" + t0).get_json()
        self.assertEqual([x["q"] for x in sync["taught"]], ["동기화 질문"])
        self.assertEqual(sync["app"], "아무거나")
        self.assertEqual(sync["version"], app_module.APP_VERSION)

    def test_error_handlers(self):
        r = self.c.get("/api/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()["error"], "not_found")
        r = self.c.post("/api/shared/sync")
        self.assertEqual(r.status_code, 405)
        self.assertFalse(r.get_json()["ok"])
        r = self.c.post("/api/auth/login", data="not json", content_type="application/json")
        self.assertEqual(r.status_code, 401)   # 빈 값 → 인증 실패 (크래시 아님)


class TestDesktopMode(unittest.TestCase):
    """데스크톱 v3(로컬 서버) 모드: 승인 없이 바로 가르치기 · 로컬 계정이 관리자 · 데스크톱 표시."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="anything-desktop-test-")
        self.app = make_app(self.tmp, DESKTOP=True, ADMIN_TOKEN="", SEED_TAUGHT=False)
        self.c = self.app.test_client()
        app_module._RATE.clear()

    def tearDown(self):
        app_module._RATE.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_config_marks_desktop(self):
        c = self.c.get("/api/config").get_json()
        self.assertTrue(c["desktop"])
        self.assertEqual(c["features"]["가르치기"], "즉시 반영(로컬)")
        self.assertTrue(self.c.get("/healthz").get_json()["desktop"])

    def test_teach_is_immediate_and_used(self):
        r = signup(self.c, "로컬", "pw-1234")
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.get_json()["user"]["isAdmin"])
        r = self.c.post("/api/teach", json={"q": "데스크톱 질문", "a": "데스크톱 답"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.get_json()["submission"]["status"], "approved")
        r = self.c.post("/api/chat", json={"text": "데스크톱 질문"})
        j = r.get_json()
        self.assertEqual(j["ai_message"]["text"].strip(), "데스크톱 답")
        self.assertEqual(j["ai_message"]["source_kind"], "taught")
        r = self.c.post("/api/chat", json={"text": "안녕"})
        j = r.get_json()
        r = self.c.post("/api/messages/%s/fix" % j["ai_message"]["id"], json={"answer": "안녕! 반가워요", "conv_id": j["conv_id"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["submission"]["status"], "approved")
        self.assertEqual(r.get_json()["message"]["source_kind"], "taught")

    def test_desktop_api_lives_in_launcher(self):
        # /api/desktop/* 는 desktop.py 런처가 붙이므로 웹 앱 단독(create_app)에는 없음
        self.assertEqual(self.c.get("/api/desktop/status").status_code, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
