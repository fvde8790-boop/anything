"""사용자 장기 메모리 — 아무거나 v2.

대화에서 "내 이름은 패이드야", "나는 딸기를 좋아해" 같은 사실을 주워 담고,
직접 추가·수정·삭제할 수 있습니다. 계정마다 memory.json 을 따로 씁니다.
"""
import json
import os
import re
import time
import uuid

from common import clean

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory.json")

# (정규식, 항목 이름, 값 다듬기)
# 여러 개를 쌓을 수 있는 항목
MULTI_KEYS = {"좋아하는 것", "싫어하는 것", "취미", "기억할 것"}
_TRAIL = r"(?:이야|야|이에요|예요|이지|임|입니다|라고\s*해|이라고\s*해|라고|이라고)?"

FACT_RULES = [
    (re.compile(r"^(?:내|제|저의|나의)\s*(?:이름|성함)(?:은|는)\s*([^\s,\.!\?]{1,20}?)\s*" + _TRAIL + r"$"), "이름", None),
    (re.compile(r"^(?:날|나를|저를|내가|나는|난)\s*([^\s,\.!\?]{1,15}?)\s*(?:이라고|라고)\s*불러"), "이름", None),
    (re.compile(r"^(?:내|제)\s*(?:별명|닉네임)(?:은|는)\s*(.+?)\s*" + _TRAIL + r"$"), "별명", None),
    (re.compile(r"^(?:내|제)\s*생일(?:은|는)\s*(.+?)\s*" + _TRAIL + r"$"), "생일", None),
    (re.compile(r"^(?:내|제)\s*나이(?:은|는)?\s*([0-9]{1,3})\s*(?:살|세)?\s*" + _TRAIL + r"$"), "나이", None),
    (re.compile(r"^(?:나는|난|저는)\s*([0-9]{1,3})\s*(?:살|세)\s*" + _TRAIL + r"$"), "나이", None),
    (re.compile(r"^(?:내|제)\s*취미(?:는|은)\s*(.+?)\s*" + _TRAIL + r"$"), "취미", None),
    (re.compile(r"^(?:내|제)\s*꿈(?:은|는)\s*(.+?)\s*" + _TRAIL + r"$"), "꿈", None),
    (re.compile(r"^(?:내|제)\s*(?:사는\s*곳|사는\s*동네|동네|집)(?:은|는)\s*(.+?)\s*" + _TRAIL + r"$"), "사는 곳", None),
    (re.compile(r"^(?:내|제)\s*직업(?:은|는)\s*(.+?)\s*" + _TRAIL + r"$"), "직업", None),
    (re.compile(r"^(?:내|제)\s*(?:좋아하는|최애)\s*([^\s]{1,12}?)\s*(?:은|는)\s*(.+?)\s*" + _TRAIL + r"$"), None, "좋아하는"),
    (re.compile(r"^(?:내|제)\s*(?:싫어하는|최악)\s*([^\s]{1,12}?)\s*(?:은|는)\s*(.+?)\s*" + _TRAIL + r"$"), None, "싫어하는"),
    (re.compile(r"^(?:나는|난|내가|저는)\s*(.+?)\s*(?:을|를)\s*좋아해"), "좋아하는 것", None),
    (re.compile(r"^(?:나는|난|내가|저는)\s*(.+?)\s*(?:을|를)\s*싫어해"), "싫어하는 것", None),
    (re.compile(r"^(?:기억해|기억해\s*줘|잊지\s*마|메모해\s*줘)[:,]?\s*(.+)$"), "기억할 것", None),
]


def detect_facts(text):
    """문장에서 오래 기억할 사실을 뽑습니다. [(항목, 값)]"""
    t = clean(text)
    if not t or len(t) > 80:
        return []
    t = t.strip()
    out = []
    for rx, key, mode in FACT_RULES:
        m = rx.search(t)
        if not m:
            continue
        if mode == "좋아하는":
            field, val = m.group(1).strip(), m.group(2).strip()
            key, val = f"좋아하는 {field}", val
        elif mode == "싫어하는":
            field, val = m.group(1).strip(), m.group(2).strip()
            key, val = f"싫어하는 {field}", val
        else:
            key, val = key, m.group(1).strip()
        val = re.sub(r"(을|를|은|는|이|가)$", "", val).strip() if key in ("좋아하는 것", "싫어하는 것") else val
        val = val.strip(" \"'")
        if not val or len(val) > 40:
            continue
        out.append((key, val))
        break   # 한 문장에서는 가장 먼저 맞는 규칙 하나만
    return out


class MemoryStore:
    def __init__(self, path=None):
        self.path = path or DEFAULT_PATH
        self.entries = self._load()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            items = data.get("entries", []) if isinstance(data, dict) else []
            return [e for e in items if isinstance(e, dict) and e.get("key") and e.get("value")]
        except (FileNotFoundError, ValueError, OSError):
            return []

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"version": 2, "entries": self.entries}, f, ensure_ascii=False, indent=2)
        os.replace(self.path + ".tmp", self.path)

    # ---- 읽기 ----
    def all(self):
        return list(self.entries)

    def get(self, entry_id):
        for e in self.entries:
            if e["id"] == entry_id:
                return e
        return None

    def find(self, key):
        return [e for e in self.entries if e["key"] == key]

    def count(self):
        return len(self.entries)

    def search(self, query):
        q = clean(query)
        if not q:
            return self.all()
        out = []
        for e in self.entries:
            hay = f"{e['key']} {e['value']}"
            if q in hay or any(w and w in hay for w in q.split()):
                out.append(e)
        return out

    def match_keywords(self, keywords):
        """질문의 낱말과 항목·값이 겹치는 기억을 찾습니다."""
        hits = []
        for e in self.entries:
            hay = f"{e['key']} {e['value']}"
            score = 0
            for w in keywords:
                if len(w) < 1:
                    continue
                if w in e["key"]:
                    score += 3
                elif w in e["value"]:
                    score += 2
                elif w in hay:
                    score += 1
            if score:
                hits.append((score, e.get("updated") or "", e))
        hits.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [h[2] for h in hits]

    # ---- 쓰기 ----
    def add(self, key, value, source="manual", save=True):
        key, value = str(key).strip(), str(value).strip()
        if not key or not value:
            return None
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        for e in self.entries:
            if e["key"] == key and e["value"] == value:
                e["updated"] = now
                e["count"] = int(e.get("count", 1)) + 1
                if save:
                    self.save()
                return e
            # 같은 항목에 다른 값: 하나만 두는 항목은 새 값으로 바꿉니다.
            if e["key"] == key and key not in MULTI_KEYS:
                old = e["value"]
                e["value"] = value
                e["updated"] = now
                e["source"] = source
                e["previous"] = old
                if save:
                    self.save()
                return e
        entry = {"id": "m-" + uuid.uuid4().hex[:8], "key": key, "value": value,
                 "source": source, "created": now, "updated": now, "count": 1}
        self.entries.append(entry)
        if save:
            self.save()
        return entry

    def update(self, entry_id, key=None, value=None, save=True):
        e = self.get(entry_id)
        if not e:
            return None
        if key is not None and str(key).strip():
            e["key"] = str(key).strip()
        if value is not None and str(value).strip():
            e["value"] = str(value).strip()
        e["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        e["source"] = "manual"
        if save:
            self.save()
        return e

    def delete(self, entry_id, save=True):
        n = len(self.entries)
        self.entries = [e for e in self.entries if e["id"] != entry_id]
        if len(self.entries) == n:
            return False
        if save:
            self.save()
        return True

    def delete_matching(self, query):
        q = clean(query)
        if not q:
            return 0
        before = len(self.entries)
        self.entries = [e for e in self.entries if q not in f"{e['key']} {e['value']}"]
        removed = before - len(self.entries)
        if removed:
            self.save()
        return removed

    def clear(self):
        self.entries = []
        self.save()

    def remember_text(self, text):
        """문장에서 사실을 뽑아 저장. 저장된 항목 리스트를 돌려줍니다."""
        added = []
        for key, value in detect_facts(text):
            entry = self.add(key, value, source="auto", save=False)
            if entry:
                added.append(entry)
        if added:
            self.save()
        return added

    def summary(self, max_items=8):
        """생각 과정에 보여줄 짧은 요약."""
        items = self.entries[-max_items:]
        return " · ".join(f"{e['key']}={e['value']}" for e in items)
