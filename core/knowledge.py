"""인터넷(한국어 위키백과)에서 배우고 저장합니다 — 아무거나 v2.

AI API가 아니라 위키백과의 공개 문서 요약(TextExtracts)만 받아옵니다.
한 번 저장한 내용은 knowledge.json 에 남아 인터넷이 없어도 답해요.
계정마다 다른 knowledge.json 경로를 씁니다.
"""
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from common import BASE, clean

PATH = os.path.join(BASE, "knowledge.json")
API = "https://ko.wikipedia.org/w/api.php?"
UA = "AnythingKoreanAI/3.0 (self-trained Korean chat app; Korean Wikipedia summary learner; https://anything.onrender.com)"

ENDINGS = re.compile(
    r"^(.+?)\s*(?:에\s*대해서?\s*(?:알려\s*줘|설명해\s*줘|가르쳐\s*줘|말해\s*줘)?|에\s*관한?\s*(?:것|내용|정보)?(?:이?\s*(?:뭐야|뭐지|알려\s*줘))?|"
    r"(?:이|가)?\s*(?:뭐야|뭐지|뭐예요|뭐에요|뭔지\s*알아|무엇이야|무엇인가요|설명해\s*줘|알려\s*줘)|"
    r"(?:은|는)\s*(?:뭐야|뭐지|뭔데|무엇이야)|"
    r"누구야|누구지|누구예요|누구인가요|어디야|어디에\s*있어|어디서\s*나|언제야|언제\s*일어났어|"
    r"(?:이)?란\??|이란\s*(?:뭐야|뭐지|무엇이야))$")

# 나와 AI 사이의 이야기는 검색하지 않음
PERSONAL = {"너", "넌", "니", "네", "나", "난", "내", "저", "제", "우리", "이름", "오늘", "내일", "어제",
            "지금", "뭐", "이거", "그거", "저거", "이게", "그게", "취미", "별명", "아무거나", "기분",
            "생각", "너는", "나는", "뭐야", "이것", "그것", "저것", "누구", "어디", "언제", "몇시", "날짜"}

# 위키에서 찾기에는 너무 수식적인 말
NOT_TOPIC = {"뭐", "뭐야", "뭐지", "어때", "어떻게", "왜", "진짜", "그거", "이거", "저거", "그게", "이게",
             "그건", "이건", "저건", "좀", "더", "제발", "자세히", "설명", "알려줘", "뭐하는거야", "무슨일",
             "정체", "지식", "기억", "모델", "출처", "다시", "명언", "저장", "위치", "기능", "설정", "사용법"}


class KnowledgeError(OSError):
    """인터넷 검색 실패(연결 없음, 응답 이상, 시간 초과)."""


def load(path=None):
    path = path or PATH
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (ValueError, OSError):
        try:
            os.replace(path, path + ".broken")      # 깨진 파일은 따로 보관
        except OSError:
            pass
        return {}


def store(data, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)


def topic_from(text):
    """'고양이가 뭐야?' 같은 질문에서 찾을 주제 후보를 뽑습니다. 아니면 []."""
    m = ENDINGS.match(clean(text))
    if not m:
        return []
    topic = m.group(1).strip()
    words = topic.split()
    if not words or len(words) > 4 or len(topic) > 30 or topic in NOT_TOPIC:
        return []
    for w in words:
        if w in NOT_TOPIC:
            return []
        base = w
        while len(base) > 1 and base[-1] in "은는이가을를의에도":
            base = base[:-1]
        if w in PERSONAL or (len(base) > 1 and base in PERSONAL) or (base == "너"):
            return []
        if len(w) > 1 and w[-1] in "은는이가" and w[:-1] in PERSONAL:
            return []
    found = [topic]
    # '고양이가' → '고양이', '블랙홀은' → '블랙홀'
    if len(topic) > 1 and topic[-1] in "은는이가":
        found.append(topic[:-1])
    if len(topic) > 1 and topic[-1] in "을를":
        found.append(topic[:-1])
    return found


# 원래 이름 호환
def topics(text):
    return topic_from(text)


def _get(params):
    url = API + urllib.parse.urlencode({**params, "format": "json", "formatversion": "1", "action": "query"})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            raw = r.read(1_500_000)
        data = json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, socket.timeout, TimeoutError, ValueError, UnicodeDecodeError, OSError) as e:
        raise KnowledgeError(f"위키백과에 연결하지 못했어요: {e}") from e
    q = data.get("query") if isinstance(data, dict) else None
    if not isinstance(q, dict):
        raise KnowledgeError("위키백과 응답 형식이 달라요.")
    return q


def _shorten(text, limit=300):
    text = re.sub(r"\[\d+\]", "", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    out = ""
    for s in re.split(r"(?<=다\.)\s+|(?<=\.)\s+|(?<=요\.)\s+|\n+", text):
        s = s.strip()
        if not s:
            continue
        if out and len(out) + len(s) > limit:
            break
        out = (out + " " + s).strip()
    return out[:max(limit, 600)]


def _clean_page(page, requested=None):
    if not isinstance(page, dict):
        return None
    if "missing" in page or page.get("invalid"):
        return None
    if "disambiguation" in (page.get("pageprops") or {}):
        return None
    extract = page.get("extract") or ""
    if not extract.strip():
        return None
    name = page.get("title") or requested or ""
    if not name:
        return None
    return {
        "title": name,
        "text": _shorten(extract, 300),
        "full": _shorten(extract, 1100),
        "url": "https://ko.wikipedia.org/wiki/" + urllib.parse.quote(name.replace(" ", "_")),
        "fetched": time.strftime("%Y-%m-%d %H:%M"),
    }


def fetch(title):
    """정확한 제목의 문서 요약. 없거나 여러 뜻이면 None."""
    q = _get({"titles": title, "redirects": "1", "prop": "extracts|pageprops",
              "exintro": "1", "explaintext": "1"})
    pages = q.get("pages") or []
    if isinstance(pages, dict):          # formatversion=1 형태 방어
        pages = list(pages.values())
    candidates = [p for p in pages if isinstance(p, dict)]
    for p in candidates:
        if (p.get("title") or "") == title:
            info = _clean_page(p, title)
            if info:
                return info
    for p in candidates:
        info = _clean_page(p, title)
        if info:
            return info
    return None


def lookup(names, wide=False, refresh=False, path=None):
    """저장된 것을 먼저 보고, 없으면 인터넷에서 찾아 저장합니다.
    wide=True 면 제목이 정확하지 않아도 검색합니다. 인터넷 오류는 KnowledgeError."""
    data = load(path)
    if not refresh:
        for n in names:
            if n in data:
                return data[n]
        for info in data.values():
            if info.get("title") in names:
                return info
    info = None
    for n in names:
        try:
            info = fetch(n)
        except KnowledgeError:
            raise
        if info:
            break
    if not info and wide:
        q = _get({"list": "search", "srsearch": names[0], "srlimit": "3"})
        for h in q.get("search", []) or []:
            title = h.get("title") if isinstance(h, dict) else None
            if not title:
                continue
            info = fetch(title)
            if info:
                break
    if info:
        data[names[0]] = info
        data[info["title"]] = info
        store(data, path)
    return info


def list_entries(path=None):
    """저장된 지식 목록 (같은 문서는 한 번만). 최근에 배운 것이 위로."""
    data = load(path)
    seen, out = set(), []
    for info in data.values():
        title = info.get("title")
        if not title or title in seen:
            continue
        seen.add(title)
        out.append(info)
    out.sort(key=lambda x: x.get("fetched") or "", reverse=True)
    return out


def forget(name, path=None):
    data = load(path)
    name = (name or "").strip()
    if not name:
        return False
    info = data.get(name)
    if not info:
        for v in data.values():
            if v.get("title") == name:
                info = v
                break
    if not info:
        return False
    store({k: v for k, v in data.items() if v.get("title") != info["title"]}, path)
    return True
