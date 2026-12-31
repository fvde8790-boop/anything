"""아무거나 v3 데스크톱 런처(desktop.py) 테스트 — v2 자료 이전 · 온라인 동기화(오프라인 안전).

실행: python3 tests/test_desktop.py
"""
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "core"))
os.environ.pop("DATABASE_URL", None)

import app as app_module  # noqa: E402
import db as db_module  # noqa: E402
import desktop  # noqa: E402


class _Cloud(http.server.BaseHTTPRequestHandler):
    """공용 서버 흉내: /healthz 와 /api/shared/sync 만 응답."""
    payload = {}

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/healthz"):
            body = {"status": "ok", "version": "3.0.0-web"}
        elif self.path.startswith("/api/shared/sync"):
            body = _Cloud.payload
        else:
            self.send_response(404)
            self.end_headers()
            return
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):  # 조용히
        pass


class TestDesktopLauncher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="anything-desktop-")
        self.base = os.path.join(self.tmp, "Anything")
        os.makedirs(os.path.join(self.base, "core"))
        weights = os.path.join(ROOT, "core", "anything_weights.npz")
        shutil.copyfile(weights, os.path.join(self.base, "core", "anything_weights.npz"))
        for fn in ("data.txt", "starter.txt", "corpus.csv", "common.py"):
            shutil.copyfile(os.path.join(ROOT, "core", fn), os.path.join(self.base, "core", fn))
        self.app, self.store = desktop.build_app(self.base, os.path.join(self.base, "data", "anything.db"),
                                                 os.path.join(self.base, "core", "anything_weights.npz"), "s" * 64, "")
        # 기본 시드(data.txt 36쌍)는 빼고 테스트가 넣은 것만 세도록 깨끗하게 시작
        self.store.execute("DELETE FROM taught")
        app_module._RATE.clear()

    def tearDown(self):
        app_module._RATE.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- v2 자료 이전 ----------
    def _write_v2_fixture(self):
        # knowledge.json
        with open(os.path.join(self.base, "knowledge.json"), "w", encoding="utf-8") as f:
            json.dump({"고양이": {"title": "고양이", "text": "고양이는 포유류이다.", "full": "고양이는 포유류이다. 길들여진 동물.",
                                  "url": "https://ko.wikipedia.org/wiki/고양이", "fetched": "2026-12-30 10:00"}}, f, ensure_ascii=False)
        # data.txt (직접 가르친 질문|답 두 줄)
        with open(os.path.join(self.base, "data.txt"), "w", encoding="utf-8") as f:
            f.write("# 주석\nv2질문|v2답\n내가 좋아하는 게임|내가 만든 게임\n")
        # accounts/
        acc = os.path.join(self.base, "accounts")
        home = os.path.join(acc, "u-v2abcd1234")
        os.makedirs(home)
        pw = db_module.hash_password("v2-pw-1234")
        with open(os.path.join(acc, "users.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 2, "users": [{"id": "u-v2abcd1234", "name": "패이드", "created": "2026-12-30T19:06:19",
                                                 "lastLogin": "2026-12-30T19:06:19", "pw": pw}]}, f, ensure_ascii=False)
        with open(os.path.join(home, "memory.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 2, "entries": [{"id": "m-abc123", "key": "이름", "value": "패이드", "source": "auto",
                                                   "created": "2026-12-30T19:06:20", "updated": "2026-12-30T19:06:20", "count": 1}]}, f, ensure_ascii=False)
        with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"auto_wiki": True, "show_thinking": True, "young_kk": False, "theme": "dark", "font_size": 14, "temperature": 0.8}, f)
        with open(os.path.join(home, "chats.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 2, "active": "c-v2c1", "conversations": [{
                "id": "c-v2c1", "title": "v2 대화", "created": "2026-12-30T19:06:19", "updated": "2026-12-30T19:06:19",
                "messages": [
                    {"id": "m-v2u1", "role": "user", "text": "안녕", "ts": "2026-12-30T19:06:19"},
                    {"id": "m-v2a1", "role": "ai", "text": "안녕하세요! 반가워요.", "ts": "2026-12-30T19:06:19", "source": "기본 대화 자료",
                     "source_kind": "starter", "topic": None, "extra": {}, "intent": "greeting",
                     "thinking": [{"n": 1, "title": "질문 분석", "icon": "①", "detail": "인사 질문이에요."}]},
                ]}]}, f, ensure_ascii=False)

    def test_legacy_v2_migration_keeps_working(self):
        self._write_v2_fixture()
        rep = desktop.migrate_legacy_v2(self.store, self.base, lambda: "2026-12-31T12:00:00")
        self.assertEqual(rep["users"], 1)
        self.assertEqual(rep["conversations"], 1)
        self.assertEqual(rep["messages"], 2)
        self.assertEqual(rep["memories"], 1)
        self.assertEqual(rep["knowledge"], 1)
        self.assertEqual(rep["taught"], 2)
        # 원본은 그대로 남아 있어요
        self.assertTrue(os.path.exists(os.path.join(self.base, "accounts", "users.json")))
        self.assertTrue(os.path.exists(os.path.join(self.base, "knowledge.json")))
        # v2 계정 비밀번호로 그대로 로그인
        c = self.app.test_client()
        r = c.post("/api/auth/login", json={"name": "패이드", "password": "v2-pw-1234"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200])
        self.assertTrue(r.get_json()["user"]["isAdmin"])
        convs = c.get("/api/conversations").get_json()["conversations"]
        self.assertEqual(convs[0]["title"], "v2 대화")
        msgs = c.get("/api/conversations/c-v2c1").get_json()["conversation"]["messages"]
        self.assertEqual([m["text"] for m in msgs], ["안녕", "안녕하세요! 반가워요."])
        self.assertEqual(len(msgs[1]["thinking"]), 1)
        self.assertEqual(c.get("/api/memory").get_json()["entries"][0]["value"], "패이드")
        self.assertEqual(c.get("/api/settings").get_json()["settings"]["theme"], "dark")
        self.assertEqual(c.get("/api/knowledge").get_json()["entries"][0]["title"], "고양이")
        # 이전해 온 가르침이 대화에 바로 쓰임
        j = c.post("/api/chat", json={"text": "v2질문"}).get_json()
        self.assertEqual(j["ai_message"]["text"].strip(), "v2답")
        # 두 번째 실행은 아무것도 다시 하지 않음(멱등)
        rep2 = desktop.migrate_legacy_v2(self.store, self.base, lambda: "2026-12-31T12:10:00")
        self.assertEqual(rep2["users"], 1)
        self.assertEqual(self.store.count_users(), 1)
        self.assertEqual(len(self.store.approved_taught()), 2)

    def test_legacy_migration_without_v2_files_is_clean(self):
        rep = desktop.migrate_legacy_v2(self.store, self.base, lambda: "2026-12-31T12:00:00")
        self.assertEqual(rep["users"], 0)
        self.assertEqual(rep["skipped"], [])

    # ---------- 온라인 동기화 ----------
    def _serve_cloud(self, payload):
        _Cloud.payload = payload
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Cloud)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, "http://127.0.0.1:%d" % srv.server_address[1]

    def test_cloud_sync_merges_taught_and_knowledge(self):
        srv, url = self._serve_cloud({
            "ok": True, "server_time": "2026-12-31T13:00:00Z", "version": "3.0.0-web",
            "taught": [{"id": "t-cloud-1", "q": "공용 질문", "a": "공용 답", "updated_at": "2026-12-31T12:30:00",
                        "author": "친구", "kind": "teach"}],
            "knowledge": [{"title": "블랙홀", "text": "블랙홀은 천체이다.", "full": "블랙홀은 천체이다. 사건의 지평선.",
                           "url": "https://ko.wikipedia.org/wiki/블랙홀", "fetched": "2026-12-31 10:00"}],
            "counts": {"taught": 1, "knowledge": 1, "users": 3},
        })
        try:
            info = desktop.check_online(url)
            self.assertEqual(info["status"], "ok")
            res = desktop.cloud_sync(self.store, url, lambda: "2026-12-31T13:00:01")
            self.assertTrue(res["ok"])
            self.assertEqual(res["taught"], 1)
            self.assertEqual(res["knowledge"], 1)
            self.assertEqual(self.store.kv_get("cloud_last_sync"), "2026-12-31T13:00:00Z")
            self.assertEqual(self.store.approved_taught()[0]["a"], "공용 답")
            self.assertIn("블랙홀", self.store.knowledge_all())
            # 같은 걸 다시 받아도 중복되지 않음
            res2 = desktop.cloud_sync(self.store, url, lambda: "2026-12-31T13:05:00")
            self.assertTrue(res2["ok"])
            self.assertEqual(len(self.store.approved_taught()), 1)
            # 데스크톱 로컬 계정으로 대화하면 동기화된 가르침을 씀
            c = self.app.test_client()
            c.post("/api/auth/signup", json={"name": "로컬", "password": "pw-1234", "password2": "pw-1234"})
            j = c.post("/api/chat", json={"text": "공용 질문"}).get_json()
            self.assertEqual(j["ai_message"]["text"].strip(), "공용 답")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_offline_is_silent_and_safe(self):
        self.assertIsNone(desktop.check_online("http://127.0.0.1:9", timeout=1))   # 연결 거부 → None
        res = desktop.cloud_sync(self.store, "http://127.0.0.1:9", lambda: "2026-12-31T13:00:00", timeout=1)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "offline")
        self.assertIn("연결하지 못했어요", res["message"])
        self.assertIsNone(self.store.kv_get("cloud_last_sync"))
        # 오프라인이어도 로컬 대화는 그대로
        c = self.app.test_client()
        c.post("/api/auth/signup", json={"name": "로컬", "password": "pw-1234", "password2": "pw-1234"})
        j = c.post("/api/chat", json={"text": "안녕"}).get_json()
        self.assertTrue(j["ok"] and j["ai_message"]["text"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
