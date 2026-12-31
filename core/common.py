"""자료 읽기/저장과 공용 도구 — 아무거나 v2

- 모든 자료는 내 컴퓨터 안에서만 읽고 씁니다. 외부 AI API를 부르지 않습니다.
- 파일 경로는 계정별 폴더(accounts/<id>/)를 받아서 쓸 수 있게 인자로 받습니다.
"""
import csv
import difflib
import os
import re
import shutil
import time

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data.txt")        # 내가 가르친 것 (기본 위치)
CORPUS = os.path.join(BASE, "corpus.csv")    # 기본 한국어 대화 자료 (MIT)
STARTER = os.path.join(BASE, "starter.txt")  # 아무거나 v2 기본 대화 자료
BASE_MODEL = os.path.join(BASE, "anything.pt")   # 기본 두뇌 (v1의 my_ai.pt → anything.pt)
MODEL_BACKUP = os.path.join(BASE, "anything_backup.pt")
ACCOUNTS = os.path.join(BASE, "accounts")    # 계정별 저장소
LEGACY_DIR_NAME = "MyAI"                       # v1 설치 폴더 이름 (데이터 이전용)
LEGACY_MODEL_NAME = "my_ai.pt"                 # v1 모델 파일 이름 (데이터 이전용)


def migrate_legacy(base_dir=None):
    """예전 v1(MyAI) 폴더의 자료를 Anything 폴더로 안전하게 '복사'합니다. 원본은 지우지 않아요.

    - data.txt, my_ai.pt(→ anything.pt), knowledge.json, chat_log.txt, memory/chats, accounts 를
      새 폴더에 아직 없을 때만 복사합니다.
    - 옮긴 파일 이름 목록을 돌려줍니다.
    """
    base = base_dir or BASE
    parent = os.path.dirname(os.path.abspath(base))
    legacy = os.path.join(parent, LEGACY_DIR_NAME)
    done = []
    try:
        if os.path.normcase(os.path.abspath(legacy)) == os.path.normcase(os.path.abspath(base)):
            return done
        if not os.path.isdir(legacy):
            return done
        os.makedirs(base, exist_ok=True)
        pairs = [("data.txt", "data.txt"), (LEGACY_MODEL_NAME, "anything.pt"), ("anything.pt", "anything.pt"),
                 ("knowledge.json", "knowledge.json"), ("chat_log.txt", "chat_log.txt"),
                 ("memory.json", "memory.json"), ("chats.json", "chats.json"),
                 ("anything_backup.pt", "anything_backup.pt"), ("my_ai_backup.pt", "anything_backup.pt")]
        for src_name, dst_name in pairs:
            src, dst = os.path.join(legacy, src_name), os.path.join(base, dst_name)
            if os.path.isfile(src) and not os.path.exists(dst):
                shutil.copyfile(src, dst)
                done.append(dst_name)
        old_acc = os.path.join(legacy, "accounts")
        new_acc = os.path.join(base, "accounts")
        if os.path.isdir(old_acc) and not os.path.exists(os.path.join(new_acc, "users.json")):
            shutil.copytree(old_acc, new_acc, dirs_exist_ok=True)
            done.append("accounts/")
    except OSError:
        pass
    return done

NAME = "아무거나"
MODEL_VERSION = "2.0"

# 이름·정체성에 관한 기본 쌍 (예전 data.txt 의 '아직 이름이 없어요'를 옮길 때도 사용)
NAME_PAIRS = [
    ("이름이 뭐야", "제 이름은 아무거나예요."),
    ("너 이름이 뭐야", "제 이름은 아무거나예요."),
    ("네 이름은", "제 이름은 아무거나예요."),
    ("이름 알려줘", "제 이름은 아무거나예요."),
    ("너는 누구야", "저는 아무거나예요."),
    ("넌 누구야", "저는 아무거나예요."),
    ("아무거나", "네, 저 부르셨어요?"),
]


def clean(q):
    """질문의 문장부호를 지워서 '고마워!'와 '고마워'를 같게 만듭니다."""
    return " ".join("".join(c for c in q if c.isalnum() or c.isspace()).split()) or q.strip()


def _split_pair(line):
    q, bar, a = line.partition("|")
    if not bar:
        return None
    q, a = clean(q), a.replace("|", " ").strip()
    if not q or not a:
        return None
    return q, a


def _load_pairs_file(path, warn=False, limit=120):
    pairs = []
    if not path or not os.path.exists(path):
        return pairs
    with open(path, encoding="utf-8-sig") as f:
        for no, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pair = _split_pair(line)
            if not pair or len(pair[0]) + len(pair[1]) > limit:
                if warn:
                    print(f"[건너뜀] {os.path.basename(path)} {no}번째 줄: '질문|답변' 형식, 120자 이하로 적어주세요.")
                continue
            pairs.append(pair)
    return pairs


def load_user_pairs(path=None):
    """내가 가르친 것 (계정 data.txt 또는 기본 data.txt)."""
    return _load_pairs_file(path or DATA, warn=True)


def load_starter_pairs():
    """v2에 새로 넣은 기본 대화·추론·학습 안내 자료."""
    return _load_pairs_file(STARTER, warn=False)


def load_corpus():
    if not os.path.exists(CORPUS):
        return []
    with open(CORPUS, encoding="utf-8-sig", newline="") as f:
        pairs = [(clean(r["Q"]), r["A"].strip()) for r in csv.DictReader(f) if r.get("Q") and r.get("A")]
    return [(q, a) for q, a in pairs if q and a and len(q) + len(a) <= 120]


def save_pair(q, a, path=None):
    """data.txt 에 저장. 같은 질문이 있으면 새 답으로 바꿉니다."""
    path = path or DATA
    q = clean(q.replace("|", " "))
    a = a.replace("|", " ").strip()
    lines = []
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            lines = f.read().splitlines()
    lines = [l for l in lines
             if l.startswith("#") or "|" not in l or clean(l.split("|")[0]) != clean(q)]
    lines.append(f"{q}|{a}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return q, a


def delete_pair(q, path=None):
    """data.txt 에서 질문 하나를 지웁니다."""
    path = path or DATA
    if not os.path.exists(path):
        return False
    target = clean(str(q).replace("|", " "))
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    keep = [l for l in lines
            if l.startswith("#") or "|" not in l or clean(l.split("|")[0]) != target]
    if len(keep) == len(lines):
        return False
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(keep) + ("\n" if keep else ""))
    return True


# ---------- 문장 비교 도구 (생각 과정에서 '닮은 질문'을 찾을 때 사용) ----------

def tokens(text):
    t = clean(text)
    return [w for w in re.split(r"\s+", t) if w]


def bigrams(text):
    t = clean(text).replace(" ", "")
    if len(t) < 2:
        return {t} if t else set()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def similarity(a, b):
    """0~1. 글자 두 글자 묶음(빅램) 겹침과 순서 유사도를 섞은 값."""
    ca, cb = clean(a), clean(b)
    if ca == cb:
        return 1.0
    if not ca or not cb:
        return 0.0
    ba, bb = bigrams(ca), bigrams(cb)
    inter = len(ba & bb)
    union = len(ba | bb) or 1
    jac = inter / union
    seq = difflib.SequenceMatcher(None, ca, cb).ratio()
    return round(0.45 * jac + 0.55 * seq, 4)


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def pretty_date(iso_text):
    """'2026-12-31T17:20:00' -> '12월 31일'"""
    try:
        t = time.strptime(iso_text[:16], "%Y-%m-%dT%H:%M")
        return f"{t.tm_mon}월 {t.tm_mday}일"
    except (ValueError, TypeError):
        return ""


def relative_time(iso_text):
    """'방금', '3분 전', '어제', '12월 30일' 처럼 짧게."""
    try:
        t = time.mktime(time.strptime(iso_text[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return ""
    diff = time.time() - t
    if diff < 60:
        return "방금"
    if diff < 3600:
        return f"{int(diff // 60)}분 전"
    if diff < 86400:
        return f"{int(diff // 3600)}시간 전"
    if diff < 172800:
        return "어제"
    return pretty_date(iso_text)


def human_chars(n):
    return f"{n:,}자"


def has_batchim(word):
    """마지막 글자에 받침이 있는지 (조사 '은/는', '을/를', '이에요/예요'를 고를 때)."""
    if not word:
        return False
    ch = str(word)[-1]
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    if ch.isdigit():
        return ch in "013678"
    if ch.isalpha() and ch.isascii():
        return ch.lower() not in "aeiouwy"
    return False


def josa(word, kind):
    """kind: '은는' | '이가' | '을를' | '과와' | '이에요예요' | '으로로'"""
    b = has_batchim(word)
    table = {"은는": ("은", "는"), "이가": ("이", "가"), "을를": ("을", "를"),
             "과와": ("과", "와"), "이에요예요": ("이에요", "예요"), "으로로": ("으로", "로")}
    a, c = table[kind]
    return a if b else c
