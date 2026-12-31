"""생각하는 구조 — 아무거나 v2

바로 답만 내뱉지 않고 네 단계로 생각합니다.
  ① 질문 분석      : 인사·기억·지식·계산·감정·대화 중 무엇인지, 주제어가 무엇인지 살펴요.
  ② 기억·문맥·지식 검색 : 장기 기억, 앞 대화 맥락, 저장된 위키 지식, 가르친 질문을 찾아요.
  ③ 추론·정리      : 찾은 것과 계산·비교 결과를 모아 답의 근거를 만들어요.
  ④ 답변 생성      : 가르친 답 → 저장된 지식 → 직접 학습한 신경망 후보 중 가장 나은 것을 골라요.

외부 AI API는 한 번도 부르지 않습니다. 위키백과 검색은 '자동 위키 검색'이 켜져 있을 때만,
질문의 주제어만 한국어 위키백과로 보냅니다.
"""
import ast
import datetime
import operator
import re

import knowledge
from common import clean, similarity, bigrams, josa

FILLERS = {"오늘", "진짜", "너무", "그냥", "좀", "아주", "매우", "완전", "정말", "약간", "지금", "나는", "난"}


def variants(c):
    """질문에서 군더더기 낱말을 뺀 변형도 함께 후보로 씁니다."""
    out = [c]
    words = [w for w in c.split() if w not in FILLERS]
    v = " ".join(words).strip()
    if v and v != c:
        out.append(v)
    return out

STEP_TITLES = ["질문 분석", "기억·문맥·지식 검색", "추론·정리", "답변 생성"]
STEP_ICONS = ["①", "②", "③", "④"]

QUESTION_WORDS = ("뭐", "뭐야", "뭐지", "무엇", "누구", "어디", "언제", "왜", "어떻게", "몇", "알려줘", "인가요", "일까")
EMOTION_WORDS = ("슬퍼", "슬프", "우울", "힘들", "힘들어", "지쳤", "지쳐", "피곤", "외로", "불안", "무서워", "화나",
                 "짜증", "속상", "눈물", "서운", "답답", "스트레스", "기분이 안", "기분 안", "우울해", "괴로워",
                 "걱정", "초조", "창피", "부끄러", "자괴감")
CRISIS_WORDS = ("자살", "죽고 싶", "죽고싶", "살기 싫", "살기싫", "자해", "죽어버리고 싶", "사라지고 싶")
GREETING_WORDS = {"안녕", "안녕하세요", "안뇽", "하이", "반가워", "반가워요", "반갑습니다", "좋은 아침", "좋은아침",
                  "굿모닝", "ㅎㅇ", "하잉", "안녕!", "헬로", "hello", "hi"}

# 영크크 모드 OFF 일 때: 초성·감탄·카톡 표현을 차분한 표준어로 바꿔 주는 표
CALM_SLANG = {
    "ㅋㅋ": "재미있으셨군요. 무슨 일이 있었는지 들려주세요.",
    "ㅎㅎ": "기분이 좋아 보이시네요. 무슨 좋은 일이 있었어요?",
    "ㅠㅠ": "많이 속상하셨겠어요. 무슨 일이 있었는지 들려주세요.",
    "ㅇㅇ": "네, 알겠습니다.",
    "ㅎㅇ": "안녕하세요. 반갑습니다.",
    "ㅂㅇ": "안녕히 가세요. 다음에 또 뵙겠습니다.",
    "ㅂ2": "안녕히 가세요. 다음에 또 뵙겠습니다.",
    "ㄴㄴ": "아니요, 괜찮습니다.",
    "ㅇㅋ": "좋습니다. 그렇게 하겠습니다.",
    "ㄱㅅ": "천만에요.",
    "ㅅㄱ": "수고 많으셨습니다.",
    "ㄱㄱ": "좋습니다. 시작해 보겠습니다.",
    "굿": "좋습니다.",
    "굿굿": "좋습니다.",
    "대박": "정말 대단하군요.",
    "헐": "깜짝 놀랐습니다. 무슨 일이 있었나요?",
    "오": "흥미롭군요. 더 이야기해 주세요.",
    "와": "정말 대단하군요.",
    "우와": "정말 놀랍군요.",
    "레알": "정말 그렇군요.",
    "짱": "정말 좋습니다.",
    "짱짱": "정말 좋습니다.",
    "오키": "좋습니다. 그렇게 하겠습니다.",
    "콜": "좋습니다. 그렇게 하겠습니다.",
    "반갑": "반갑습니다.",
    "방가": "반갑습니다.",
    "방가워": "반갑습니다.",
    "하이루": "안녕하세요. 반갑습니다.",
    "안뇽": "안녕하세요. 반갑습니다.",
    "안뇽하세요": "안녕하세요. 반갑습니다.",
    "하이용": "안녕하세요. 반갑습니다.",
    "굿밤": "안녕히 주무세요. 좋은 꿈 꾸세요.",
    "굿나잇": "안녕히 주무세요. 좋은 꿈 꾸세요.",
    "굿모닝": "좋은 아침입니다.",
    "잘가용": "안녕히 가세요. 다음에 또 뵙겠습니다.",
    "잘자ㅋㅋ": "안녕히 주무세요. 내일 또 뵙겠습니다.",
    "졸리당": "조금 쉬시는 것이 좋겠어요.",
    "배고파아": "맛있는 것을 드세요. 무엇이 드시고 싶으세요?",
    "심심해ㅋ": "궁금한 것이 있으면 말씀해 주세요. 함께 찾아보겠습니다.",
    "심심해ㅠ": "제가 함께 이야기해 드리겠습니다. 궁금한 것이 있으신가요?",
}
SLANG_RE = re.compile(r"(?:ㅋ{2,}|ㅎ{2,}|ㅠ{2,}|ㅜ{2,})")


def slang_key(c):
    t = (c or "").replace(" ", "")
    if not t:
        return None
    if re.fullmatch(r"ㅋ+", t):
        return "ㅋㅋ"
    if re.fullmatch(r"ㅎ+", t):
        return "ㅎㅎ"
    if re.fullmatch(r"[ㅠㅜ]+", t):
        return "ㅠㅠ"
    return t if t in CALM_SLANG else None


def calm_answer(text):
    """영크크 모드 OFF: ㅋㅋ·ㅎㅎ·ㅠㅠ 같은 초성 리액션을 덜어내 차분한 문장으로 만듭니다."""
    if not text:
        return text
    lines = []
    for line in text.split("\n"):
        t = SLANG_RE.sub("", line)
        t = re.sub(r"\s{2,}", " ", t).strip()
        if t:
            lines.append(t)
    return "\n".join(lines) if lines else text
CONTINUE_RE = re.compile(r"^(?:더|더\s*알려\s*줘|더\s*알려|자세히|자세히\s*알려\s*줘|계속|이어서|더\s*설명해\s*줘|더\s*가르쳐\s*줘|뭐\s*더\s*있어\??|그래서\??|그다음은?\??)\??$")
REFER_RE = re.compile(r"(?:그거|그건|그게|그것|그\s*사람|그\s*문제|아까\s*그거|방금\s*그거)\s*(?:는|은|가)?\s*(?:뭐야|뭐지|뭐예요|누구야|무슨\s*뜻이야|무슨\s*말이야|설명해\s*줘|알려\s*줘|더\s*알려\s*줘|자세히)")
WHY_RE = re.compile(r"^(?:왜|왜\??|왜요\??|어째서\??)$")

MEMORY_QUESTIONS = [
    (re.compile(r"(?:내|제|저의|나의)\s*(?:이름|성함)"), ["이름"], "이름"),
    (re.compile(r"(?:내가|난|나는|저는|제가)\s*누구(?:야|지|예요|인가요)|누구라고\s*(?:불러|했더라|기억)"), ["이름", "별명"], "이름"),
    (re.compile(r"(?:내|제)\s*(?:별명|닉네임)"), ["별명"], "별명"),
    (re.compile(r"생일|태어난\s*날|태어났"), ["생일"], "생일"),
    (re.compile(r"(?:내|제)\s*나이|나\s*몇\s*살|내가\s*몇\s*살"), ["나이"], "나이"),
    (re.compile(r"취미"), ["취미"], "취미"),
    (re.compile(r"(?:내|제)\s*꿈|꿈이\s*(?:뭐|어떻게\s*돼)"), ["꿈"], "꿈"),
    (re.compile(r"어디\s*(?:살아|사니|사세요|사는)|사는\s*(?:곳|동네)"), ["사는 곳"], "사는 곳"),
    (re.compile(r"직업|무슨\s*일\s*(?:해|하세요|해요)"), ["직업"], "직업"),
    (re.compile(r"좋아하는\s*(?:거|것|게|음식|색|취미|영화|음악)?\s*(?:이\s*)?(?:뭐|뭐야|뭐지|뭔데|뭐예요|있어)|(?:내가|나|제가)\s*(?:뭐|무슨|어떤\s*걸?)\s*좋아해|뭘\s*좋아해"), ["좋아하는"], "좋아하는 것"),
    (re.compile(r"싫어하는\s*(?:거|것|게|음식)?\s*(?:은\s*)?(?:뭐|뭐야|뭔데|뭐지)|(?:내가|나|제가)\s*(?:뭐|무슨)\s*싫어해"), ["싫어하는"], "싫어하는 것"),
    (re.compile(r"기억(?:하는|한)\s*(?:거|것|게)?\s*(?:있어|뭐야|뭐지|알려)|뭐\s*기억해|기억나\??$|나에\s*대해\s*알아"), ["__all__"], "기억"),
    (re.compile(r"(?:아까|방금|전에|조금\s*전에)\s*(?:내가\s*)?뭐라고|무슨\s*말\s*했"), ["__prev__"], "방금 한 말"),
]

TIME_RE = re.compile(
    r"(?:오늘|지금|현재)\s*(?:은|이|도)?\s*(?:며칠|몇\s*일|무슨\s*요일|날짜|몇\s*시|시간|시각)|"
    r"^(?:며칠이야|며칠이지|며칠이에요|몇\s*일이야|무슨\s*요일이야|무슨\s*요일이지|무슨\s*요일이에요|"
    r"몇\s*시야|몇\s*시지|몇\s*시예요|몇\s*시인가요)\??$")

NUM = r"-?\d+(?:\.\d+)?"
OPMAP = [("더하기", "+"), ("플러스", "+"), ("빼기", "-"), ("마이너스", "-"), ("곱하기", "*"), ("곱해", "*"),
         ("times", "*"), ("나누기", "/"), ("나눠", "/"), ("÷", "/"), ("×", "*"), ("x", "*"), ("X", "*")]

ALLOWED_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
               ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
               ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}


def _safe_eval(expr):
    node = ast.parse(expr, mode="eval").body

    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in ALLOWED_OPS:
            return ALLOWED_OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and type(n.op) in ALLOWED_OPS:
            return ALLOWED_OPS[type(n.op)](ev(n.operand))
        raise ValueError("계산할 수 없는 식")

    return ev(node)


def solve_math(text):
    """'12 곱하기 8은?' 같은 계산 문제를 풉니다. (보기식, 계산결과) 또는 None."""
    t = (text or "").strip()
    t = re.sub(r"[\?\uff1f!\.]+", " ", t).strip()
    t = re.sub(r"(?:은|는|이|가|요|야|지|까|을|를)?\s*(?:뭐야|뭐지|뭐예요|얼마야|얼마예요|얼마인가요|계산해\s*줘|구해\s*줘|알려\s*줘|뭔가요)?\s*$", "", t).strip()
    # 'A에서 B를 빼면' 형태
    m = re.match(rf"^({NUM})\s*(?:에서|에)\s*({NUM})\s*(?:을|를)?\s*(?:빼면|빼면요|빼면\s*뭐야|빼면\s*얼마)", t)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        return f"{_fmt(a)} - {_fmt(b)}", _fmt(a - b)
    m = re.match(rf"^({NUM})\s*(?:과|와|랑|하고)\s*({NUM})\s*(?:을|를)?\s*(?:더하면|합하면|더하면요|합은|더한\s*값)", t)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        return f"{_fmt(a)} + {_fmt(b)}", _fmt(a + b)
    expr = t
    for word, sym in OPMAP:
        expr = expr.replace(word, f" {sym} ")
    expr = re.sub(r"[가-힣]+", " ", expr)
    expr = re.sub(r"\s+", "", expr)
    # 숫자와 연산자, 괄호만 남았는지 확인
    if not re.fullmatch(r"[0-9\.\+\-\*/%\(\)]+", expr) or not re.search(r"\d", expr):
        return None
    if not re.search(r"[\+\-\*/%]", expr):
        return None
    try:
        value = _safe_eval(expr)
    except ZeroDivisionError:
        return expr, "0으로는 나눌 수 없어요"
    except Exception:  # noqa: BLE001
        return None
    if isinstance(value, complex) or abs(value) > 1e15:
        return None
    return expr, _fmt(value)


def _fmt(v):
    if isinstance(v, str):
        return v
    if float(v).is_integer():
        return str(int(v))
    return f"{v:.4f}".rstrip("0").rstrip(".")


def time_answer(text):
    now = datetime.datetime.now()
    weekday = "월화수목금토일"[now.weekday()]
    t = clean(text)
    if "요일" in t:
        return f"오늘은 {now.month}월 {now.day}일 ({weekday}요일)이에요."
    if "몇 시" in t or "몇시" in t or "시간" in t or "시각" in t:
        ampm = "오전" if now.hour < 12 else "오후"
        h12 = now.hour % 12 or 12
        return f"지금은 {ampm} {h12}시 {now.minute}분이에요."
    return f"오늘은 {now.year}년 {now.month}월 {now.day}일 ({weekday}요일)이에요."


class ThinkResult:
    def __init__(self, answer, steps, source="", source_kind="", topic=None, extra=None, candidates=None, intent=""):
        self.answer = answer
        self.steps = steps
        self.source = source
        self.source_kind = source_kind
        self.topic = topic
        self.extra = extra or {}
        self.candidates = candidates or []
        self.intent = intent

    def to_message_fields(self):
        return {"thinking": self.steps, "source": self.source, "source_kind": self.source_kind,
                "topic": self.topic, "extra": self.extra, "intent": self.intent}


class PairIndex:
    """가르친 것·기본 자료·대화 말뭉치에서 질문과 닮은 답을 빨리 찾습니다."""

    def __init__(self, taught=None, starter=None, corpus=None):
        self.taught = list(taught or [])
        self.starter = list(starter or [])
        self.corpus = list(corpus or [])
        self._build()

    def _build(self):
        self.exact = {}
        self.small = []          # taught + starter: 정밀 비교
        self.taught_set = set()
        for q, a in self.taught:
            self.taught_set.add(clean(q))
        # 나중에 넣은 것이 이김: 대화 말뭉치 < 기본 자료 < 내가 가르친 것(공용)
        for kind, pairs in (("corpus", self.corpus), ("starter", self.starter), ("taught", self.taught)):
            for q, a in pairs:
                self.exact[clean(q)] = (a, kind, q)
        for kind, pairs in (("starter", self.starter), ("taught", self.taught)):
            for q, a in pairs:
                self.small.append((clean(q), a, kind))
        self._corpus_bg = [(bigrams(q), q, a) for q, a in self.corpus]
        self._bg_index = {}
        for i, (bg, q, a) in enumerate(self._corpus_bg):
            for g in bg:
                self._bg_index.setdefault(g, []).append(i)

    def exact_match(self, text):
        return self.exact.get(clean(text))

    def best_small(self, text, min_sim=0.0):
        c = clean(text)
        best = (0.0, None, None, None)
        for q, a, kind in self.small:
            if q == c:
                return (1.0, q, a, kind)
            # 빠른 거르기: 첫 글자/겹침이 전혀 없으면 건너뜀
            s = similarity(c, q)
            if s > best[0]:
                best = (s, q, a, kind)
        return best if best[0] >= min_sim else (best[0], None, None, None)

    def best_corpus(self, text, min_sim=0.45):
        c = clean(text)
        bg = bigrams(c)
        if len(bg) < 2:
            return (0.0, None, None, None)
        counts = {}
        for g in bg:
            for i in self._bg_index.get(g, ()):
                counts[i] = counts.get(i, 0) + 1
        if not counts:
            return (0.0, None, None, None)
        top = sorted(counts.items(), key=lambda kv: -kv[1])[:12]
        best = (0.0, None, None, None)
        for i, _ in top:
            _, q, a = self._corpus_bg[i]
            s = similarity(c, q)
            if s > best[0]:
                best = (s, q, a, "corpus")
        return best if best[0] >= min_sim else (best[0], None, None, None)


def _sentence_ok(ans):
    if not ans:
        return False
    ans = ans.strip()
    if len(ans) < 2 or len(ans) > 90:
        return False
    if re.search(r"(.)\1{4,}", ans):          # 같은 글자 5번 이상
        return False
    if not re.search(r"[가-힣a-zA-Z0-9]", ans):
        return False
    # 받침 없는 낱글자 잔여물 등 너무 이상한 꼬리 거르기
    if ans[-1] in "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ":
        return False
    return True


class Thinker:
    def __init__(self, brain_getter, memory, knowledge_path, pairs_getter, settings_getter):
        self.brain_getter = brain_getter
        self.memory = memory
        self.knowledge_path = knowledge_path
        self.pairs_getter = pairs_getter
        self.settings_getter = settings_getter

    # ------------------------------------------------
    def run(self, text, ctx=None, allow_online=None, progress=None):
        ctx = list(ctx or [])
        raw = (text or "").strip()
        c = clean(raw)
        settings = self.settings_getter() if callable(self.settings_getter) else (self.settings_getter or {})
        if allow_online is None:
            allow_online = bool(settings.get("auto_wiki", True))
        temperature = float(settings.get("temperature", 0.4))
        young_kk = bool(settings.get("young_kk", True))
        pairs = self.pairs_getter()

        step1 = {"n": 1, "title": STEP_TITLES[0], "icon": STEP_ICONS[0], "detail": ""}
        step2 = {"n": 2, "title": STEP_TITLES[1], "icon": STEP_ICONS[1], "detail": ""}
        step3 = {"n": 3, "title": STEP_TITLES[2], "icon": STEP_ICONS[2], "detail": ""}
        step4 = {"n": 4, "title": STEP_TITLES[3], "icon": STEP_ICONS[3], "detail": ""}
        steps = [step1, step2, step3, step4]

        def done(answer, source, kind, topic=None, extra=None, intent="", candidates=None):
            step4["detail"] = source_detail(kind, source)
            if not young_kk:
                answer = calm_answer(answer)
            return ThinkResult(answer, steps, source=source, source_kind=kind, topic=topic,
                               extra=extra, candidates=candidates, intent=intent)

        # ---------- 0. 위기 신호는 가장 먼저 ----------
        if any(w in raw.replace(" ", "") or w in raw for w in CRISIS_WORDS):
            step1["detail"] = "힘든 마음이 담긴 말로 읽었어요. 무엇보다 안전이 먼저예요."
            step2["detail"] = "기억과 지식보다 지금 마음을 먼저 살폈어요."
            step3["detail"] = "혼자 감당하지 않아도 된다는 말과 도움받을 곳을 준비했어요."
            answer = ("많이 힘들었겠어요. 혼자 감당하려 하지 않아도 돼요. "
                      "지금 위험한 마음이 든다면 자살예방 상담전화 109, 정신건강 상담전화 1577-0199에 바로 연락해 주세요. "
                      "곁에 있는 사람에게도 지금 기분을 꼭 말해 주세요.")
            return done(answer, "마음 안전 안내", "care", intent="care")

        # ---------- 0.5. 영크크 모드 OFF: 초성·감탄 표현은 차분한 표준어로 ----------
        if not young_kk:
            skey = slang_key(c)
            if skey and skey in CALM_SLANG:
                step1["detail"] = f"짧은 초성·감탄 표현('{raw.strip()}')이에요. 영크크 모드가 꺼져 있어 차분한 표준어로 답할게요."
                step2["detail"] = f"기억 {self.memory.count()}개 중 해당 없음 · 앞 대화 {len(ctx)}턴 확인"
                step3["detail"] = "초성 리액션 대신 자연스러운 존댓말 문장으로 바꿨어요."
                return done(CALM_SLANG[skey], "차분한 표준어", "calm", intent="slang")

        # ---------- 1. 질문 분석 ----------
        intent, info = self._analyze(raw, c, ctx)
        step1["detail"] = info["label"]

        # ---------- 2. 기억·문맥·지식 검색 ----------
        memory_note = []
        ctx_note = f"앞 대화 {len(ctx)}턴 확인"
        last_topic = None
        last_knowledge_text = ""
        for m in reversed(ctx):
            if m.get("role") == "ai":
                if last_topic is None and m.get("topic"):
                    last_topic = m["topic"]
                if last_topic and not last_knowledge_text and m.get("source_kind") in ("wiki_online", "wiki_saved"):
                    last_knowledge_text = (m.get("extra") or {}).get("shown") or (m.get("text") or "").split("\n\n출처:")[0]
                if last_topic and last_knowledge_text:
                    break
        prev_user = next((m.get("text", "") for m in reversed(ctx) if m.get("role") == "user"), "")
        mem_hits = self.memory.match_keywords(info.get("keywords", []))
        if mem_hits:
            memory_note.append("기억 " + str(self.memory.count()) + "개 중 '" + mem_hits[0]["key"] + "' 관련 " + str(len(mem_hits)) + "개 찾음")
        else:
            memory_note.append(f"기억 {self.memory.count()}개 중 해당 없음")
        if last_topic:
            ctx_note += f" · 앞 대화 주제 '{last_topic}' 이어받음"
        step2["detail"] = " · ".join(memory_note) + " · " + ctx_note

        # ---------- 2.5. 기억 저장 / 질문 처리 ----------
        if intent == "remember":
            facts = self.memory.remember_text(raw)
            if facts:
                step2["detail"] = f"기억 {self.memory.count()}개 중 새 사실 {len(facts)}개를 장기 기억에 저장했어요."
                step3["detail"] = " · ".join(f"{f['key']} = '{f['value']}'" for f in facts) + " 로 정리했어요."
                answer = self._remember_reply(facts)
                # 같은 말을 기본 자료의 답으로도 보여줄 수 있으면 한 줄 덧붙임
                ex = pairs.exact_match(c)
                if ex and ex[1] in ("starter", "taught") and similarity(ex[0], answer) < 0.5 and len(answer) < 60:
                    answer = answer + " " + ex[0]
                return done(answer, "장기 기억에 저장", "memory_save", intent="remember")

        if intent == "memory_query":
            keys = info["keys"]
            if "__prev__" in keys:
                step3["detail"] = "앞 대화에서 내가 마지막으로 한 말을 찾았어요."
                if prev_user:
                    return done(f"방금 전에 '{prev_user}'라고 말했어요.", "대화 맥락", "context", intent="memory_query")
                return done("아직 앞에서 한 말이 없어요.", "대화 맥락", "context", intent="memory_query")
            if "__all__" in keys:
                entries = self.memory.all()
                step3["detail"] = f"장기 기억 {len(entries)}개를 모두 읽었어요."
                if not entries:
                    return done("아직 기억하고 있는 게 없어요. '내 이름은 ○○야', '나는 ○○를 좋아해'처럼 말해 주면 기억할게요.",
                                "장기 기억", "memory", intent="memory_query")
                lines = [f"· {e['key']}: {e['value']}" for e in entries[-12:]]
                return done("지금 기억하고 있는 내용이에요.\n" + "\n".join(lines), "장기 기억", "memory", intent="memory_query")
            hits = []
            for k in keys:
                hits += self.memory.find(k)
            if not hits:
                # 부분 일치 (예: '좋아하는 것' ← '좋아하는 음식')
                for e in self.memory.all():
                    if any(k in e["key"] for k in keys):
                        hits.append(e)
            label = info.get("label_key", keys[0])
            if hits:
                step2["detail"] = f"기억 {self.memory.count()}개 중 '{hits[0]['key']}' 항목을 찾았어요."
                step3["detail"] = "저장된 기억을 그대로 정리했어요: " + " / ".join(f"{h['key']}={h['value']}" for h in hits[:4])
                answer = self._memory_answer(hits)
                return done(answer, "장기 기억", "memory", intent="memory_query")
            step3["detail"] = f"기억에 '{label}' 항목이 아직 없어요."
            ex = pairs.exact_match(c)
            if ex and ex[1] == "taught":
                return done(ex[0], "내가 가르친 답", "taught", intent="memory_query")
            return done(self._memory_missing(label), "장기 기억", "memory", intent="memory_query")

        if intent == "time":
            step3["detail"] = "이 컴퓨터의 시계로 오늘 날짜와 시각을 확인했어요."
            return done(time_answer(raw), "컴퓨터 시계", "clock", intent="time")

        if intent == "math":
            expr, value = info["math"]
            shown = re.sub(r"\s+", " ", expr.replace("*", " × ").replace("/", " ÷ ")).strip()
            step3["detail"] = f"식을 계산했어요: {shown} = {value}"
            if str(value).endswith("요"):
                text = f"{shown}: {value}"
            else:
                text = f"{shown} = {value}{josa(str(value), '이에요예요')}."
            return done(text, "직접 계산", "math", intent="math")

        # ---------- 3. 위키 지식 질문 ----------
        names = info.get("topic_names") or []
        if intent == "knowledge" and names:
            # 내가 직접 가르친 답이 있으면 그것이 우선
            ex = pairs.exact_match(c)
            if ex and ex[1] == "taught":
                step3["detail"] = "내가 가르친 답이 있어서 위키보다 그 답을 먼저 골랐어요."
                return done(ex[0], "내가 가르친 답", "taught", intent="knowledge")
            saved = knowledge.load(self.knowledge_path)
            hit = None
            for n in names:
                if n in saved:
                    hit = saved[n]
                    break
                for v in saved.values():
                    if v.get("title") == n:
                        hit = v
                        break
                if hit:
                    break
            from_saved = hit is not None
            if not hit and allow_online:
                try:
                    hit = knowledge.lookup(names, wide=True, path=self.knowledge_path)
                except knowledge.KnowledgeError:
                    step2["detail"] += " · 위키백과 연결 실패(오프라인으로 계속)"
                    info["wiki_miss"] = "offline"
                    hit = None
            elif not hit and not allow_online:
                step2["detail"] += " · 자동 위키 검색이 꺼져 있어 저장된 지식만 확인"
                info["wiki_miss"] = "off"
            if hit:
                step2["detail"] += f" · {'저장된 지식' if from_saved else '위키백과에서 새로 배움'}: '{hit['title']}'"
                step3["detail"] = "위키백과 요약에서 첫 문장들을 추려 다듬었어요. (지어낸 말이 아니라 원문 요약이에요)"
                body = hit.get("text") or hit.get("full") or ""
                extra = {"knowledge_title": hit["title"], "url": hit.get("url", ""),
                         "full": hit.get("full") or body, "shown": body}
                answer = body + (f"\n\n출처: 위키백과 · {hit['url']}" if hit.get("url") else "")
                return done(answer, "한국어 위키백과 요약", "wiki_saved" if from_saved else "wiki_online",
                            topic=hit["title"], extra=extra, intent="knowledge")
            if "wiki_miss" not in info:
                step2["detail"] += f" · 위키백과에서 '{names[0]}' 문서를 찾지 못함"
                info["wiki_miss"] = "notfound"

        # ---------- 4. 앞 대화 이어받기 ----------
        if intent == "followup":
            kind = info["follow"]
            if kind == "continue" and last_topic:
                saved = knowledge.load(self.knowledge_path)
                hit = None
                for v in saved.values():
                    if v.get("title") == last_topic:
                        hit = v
                        break
                step3["detail"] = f"앞 답변의 주제 '{last_topic}'을 이어받아 저장된 설명을 더 읽었어요."
                if hit:
                    full = hit.get("full") or hit.get("text") or ""
                    shown = last_knowledge_text or ""
                    rest = full
                    if shown and full.startswith(shown[:30]):
                        rest = full[len(shown):].strip() if len(full) > len(shown) else ""
                    if not rest:
                        return done(f"'{last_topic}'에 대해 저장된 설명은 여기까지예요. 다른 게 궁금하면 주제를 말해 주세요.",
                                    "대화 맥락", "context", topic=last_topic, intent="followup")
                    answer = rest + (f"\n\n출처: 위키백과 · {hit['url']}" if hit.get("url") else "")
                    return done(answer, "저장된 위키 지식 이어 읽기", "wiki_saved", topic=last_topic,
                                extra={"knowledge_title": last_topic, "url": hit.get("url", ""), "full": full},
                                intent="followup")
                return done(f"'{last_topic}'에 대해 더 저장된 설명이 없어요.", "대화 맥락", "context",
                            topic=last_topic, intent="followup")
            if kind == "reference" and last_topic:
                saved = knowledge.load(self.knowledge_path)
                hit = None
                for v in saved.values():
                    if v.get("title") == last_topic:
                        hit = v
                        break
                step3["detail"] = f"'그거'가 앞 대화의 '{last_topic}'을 가리킨다고 보고 다시 설명했어요."
                if hit:
                    answer = (hit.get("text") or "") + (f"\n\n출처: 위키백과 · {hit['url']}" if hit.get("url") else "")
                    return done(answer, "대화 맥락 + 저장된 지식", "wiki_saved", topic=last_topic,
                                extra={"knowledge_title": last_topic, "url": hit.get("url", ""), "full": hit.get("full", "")},
                                intent="followup")
            if kind == "why":
                step3["detail"] = "앞 답변의 이유를 되묻는 말이라, 어떤 부분이 궁금한지 되물었어요."
                return done("어떤 부분이 궁금한지 조금만 더 알려줄래요? 아까 말한 내용을 바탕으로 다시 설명해 드릴게요.",
                            "대화 맥락", "context", intent="followup")
            if last_topic is None:
                step2["detail"] += " · 이어받을 앞 주제 없음"

        # ---------- 5. 정확히 아는 질문(가르친 것·기본 자료) ----------
        ex = None
        used_c = c
        for v in variants(c):
            ex = pairs.exact_match(v)
            if ex and ex[1] in ("taught", "starter"):
                used_c = v
                break
            ex = None
        if ex:
            a, kind, q = ex
            step2["detail"] += f" · {'가르친' if kind == 'taught' else '기본'} 질문 '{q}'와 정확히 일치"
            step3["detail"] = "정확히 같은 질문을 배운 적이 있어서 그 답을 그대로 사용했어요."
            src = "내가 가르친 답" if kind == "taught" else "기본 대화 자료"
            return done(a, src, kind, topic=info.get("topic_single"), intent=intent)

        # ---------- 6. 닮은 질문 찾기 ----------
        min_sim = 0.62 if intent == "emotion" else 0.84
        sim, q, a, kind = 0.0, None, None, None
        for v in variants(c):
            s, qq, aa, kk = pairs.best_small(v, min_sim=min_sim)
            if qq is not None and s > sim:
                sim, q, a, kind = s, qq, aa, kk
        if q is not None:
            pct = 100 if sim >= 0.995 else int(sim * 100)
            step2["detail"] += f" · {'가르친' if kind == 'taught' else '기본'} 질문 '{q}'와 {pct}% 닮음"
            if sim >= 0.995:
                step3["detail"] = "정확히 같은 질문을 기본 자료에서 찾았어요."
            else:
                step3["detail"] = f"닮은 질문이 충분히 가까워서({pct}%) 그 답을 골랐어요."
            src = "닮은 질문(가르침)" if kind == "taught" else "닮은 질문(기본 자료)"
            return done(a, src, kind, intent=intent)

        # ---------- 6.5. 지식 질문인데 아무것도 못 찾았으면 솔직하게 ----------
        if intent == "knowledge" and names:
            topic = names[0]
            miss = info.get("wiki_miss")
            if miss == "offline":
                msg = (f"'{topic}'에 대해 찾아보려 했는데 지금 인터넷에 연결하지 못했어요. "
                       f"저장된 지식도 없어서 제가 답을 지어내지는 않을게요. 연결된 뒤 다시 물어보거나 가르치기 창에서 알려주세요.")
            elif miss == "off":
                msg = (f"'{topic}'에 대해 자동 위키 검색이 꺼져 있고 저장된 지식도 없어요. "
                       f"설정에서 자동 검색을 켜거나 지식 창고에서 직접 찾아보세요.")
            else:
                msg = (f"'{topic}'에 대해 위키백과에서 문서를 찾지 못했어요. "
                       f"다른 말로 물어보거나 가르치기 창에서 알려주시면 바로 배울게요.")
            step3["detail"] = f"'{topic}'에 대한 기억·저장 지식·위키백과 결과가 모두 비어 있어, 지어내지 않고 모른다고 말했어요."
            return done(msg, "찾지 못함(솔직하게)", "fallback", topic=names[-1] if len(names[-1]) >= 2 else topic, intent=intent)

        # ---------- 6.6. 정체성 질문인데 배운 쌍이 없으면 솔직하게 ----------
        if intent == "identity":
            step3["detail"] = "제 이름·정체성을 묻는 질문이라, 배운 소개 답이 없어 정해진 소개로 답했어요."
            msg = ("저는 외부 AI API나 남이 학습한 모델 없이, 이 컴퓨터에서 처음부터 직접 학습한 작은 AI '아무거나'예요. "
                   "외부 회사가 만든 게 아니라 당신이 가르쳐서 함께 자라요.")
            return done(msg, "자체 소개", "identity", intent="identity")

        # ---------- 7. 직접 학습한 신경망 ----------
        brain = self.brain_getter() if callable(self.brain_getter) else self.brain_getter
        if brain is not None:
            prompt = c if len(c) <= 60 else c[:60]
            cands = brain.candidates(prompt, n=3, temperature=max(0.25, temperature))
            if temperature <= 0.01:
                cands = [brain.reply(prompt, temperature=0)]
            best, best_note = self._pick_candidate(brain, prompt, cands, pairs, c)
            if best:
                step3["detail"] = best_note
                step4["detail"] = "직접 학습한 신경망이 글자를 하나씩 만들어낸 문장 중 가장 나은 것을 골랐어요."
                return done(best, "직접 학습한 신경망", "neural", intent=intent, candidates=cands)
            step3["detail"] = "신경망이 만든 후보가 모두 어색해서 버렸어요."

        # ---------- 8. 말뭉치에서 닮은 질문 ----------
        sim, q, a, kind = 0.0, None, None, None
        for v in variants(c):
            s, qq, aa, kk = pairs.best_corpus(v, min_sim=0.62)
            if qq is not None and s > sim:
                sim, q, a, kind = s, qq, aa, kk
        if q is not None:
            step2["detail"] += f" · 대화 말뭉치의 '{q}'와 {int(sim * 100)}% 닮음"
            step3["detail"] = f"말뭉치에서 {int(sim * 100)}% 닮은 질문을 찾아 그 답을 골랐어요."
            return done(a, "닮은 질문(대화 말뭉치)", "corpus", intent=intent)

        # ---------- 9. 모르면 솔직하게 ----------
        step3["detail"] = "기억·지식·가르친 것·신경망 어디에서도 확실한 답을 찾지 못했어요."
        hint = "궁금한 게 있다면 가르치기 창에서 질문과 답을 알려주시면 바로 배울게요. '/고쳐 바른답'으로 방금 답을 고쳐도 돼요."
        if names:
            hint = f"'{names[0]}'에 대해 위키백과에서 찾지 못했어요. 다른 말로 물어보거나 가르치기 창에서 알려주세요."
        return done(hint, "배운 것 없음", "fallback", intent=intent)

    # ------------------------------------------------
    def _analyze(self, raw, c, ctx):
        """① 질문 분석: 무엇을 묻는 말인지, 주제어는 무엇인지."""
        info = {"keywords": [w for w in c.split() if len(w) > 1], "label": "", "topic_names": []}
        # 기억 저장 문장?
        from memory import detect_facts
        if detect_facts(raw):
            info["label"] = "기억해 둘 사실을 알려주는 말이에요. 장기 기억에 저장할게요."
            return "remember", info
        # 시간
        if TIME_RE.search(c):
            info["label"] = "날짜·시간을 묻는 질문이에요."
            return "time", info
        # 계산
        m = solve_math(raw)
        if m:
            info["math"] = m
            info["label"] = "계산 문제로 읽었어요. 직접 계산해 볼게요."
            return "math", info
        # 기억 질문
        for rx, keys, label in MEMORY_QUESTIONS:
            if rx.search(c):
                info["keys"] = keys
                info["label_key"] = label
                info["label"] = f"내 기억에서 '{label}' 정보를 묻는 질문이에요."
                if keys == ["이름"]:
                    info["keywords"] = ["이름"]
                return "memory_query", info
        # 이어받기
        if CONTINUE_RE.match(c):
            info["follow"] = "continue"
            info["label"] = "앞 대화를 이어서 더 알려달라는 말이에요."
            return "followup", info
        if REFER_RE.search(c):
            info["follow"] = "reference"
            info["label"] = "'그거'가 앞 대화의 무엇을 가리키는지 살펴볼게요."
            return "followup", info
        if WHY_RE.match(c):
            info["follow"] = "why"
            info["label"] = "이유를 묻는 짧은 되물음이에요."
            return "followup", info
        # 지식 질문 (○○이 뭐야? / 누구야?)
        names = knowledge.topic_from(raw)
        if names:
            info["topic_names"] = names
            info["topic_single"] = names[-1] if len(names[-1]) >= 2 else names[0]
            info["label"] = f"지식 질문이에요. 주제어: '{names[0]}' — 기억과 저장된 지식부터 찾아볼게요."
            return "knowledge", info
        # 감정
        if any(w in raw.replace(" ", "") for w in EMOTION_WORDS):
            info["label"] = "감정을 털어놓는 말이에요. 먼저 마음에 공감하고, 배운 말로 답할게요."
            return "emotion", info
        # 인사
        if c in GREETING_WORDS or c.replace(" ", "") in GREETING_WORDS:
            info["label"] = "인사말이에요."
            return "greeting", info
        if re.search(r"(이름|누구|정체|자기소개|뭐야 너|너 뭐야)", c):
            info["label"] = "제 이름·정체성을 묻는 질문이에요."
            return "identity", info
        if "?" in raw or "？" in raw or any(w in c for w in QUESTION_WORDS):
            info["label"] = "질문이에요. 기억·지식·가르친 답·신경망 순서로 찾아볼게요."
            return "question", info
        info["label"] = "일상 대화로 읽었어요. 배운 말투로 답할게요."
        return "chat", info

    def _pick_candidate(self, brain, prompt, cands, pairs, c):
        best, best_score, best_lp = None, -1e9, None
        for cand in cands:
            if not _sentence_ok(cand):
                continue
            if clean(cand) == c:
                continue
            try:
                lp = brain.logprob(prompt, cand)
            except Exception:  # noqa: BLE001
                lp = -5.0
            score = lp
            if cand[-1] in ".!?~":
                score += 0.08
            if re.search(r"(요|다|까|죠|네|야|지)[.!?~]?$", cand):
                score += 0.05
            if 5 <= len(cand) <= 45:
                score += 0.03
            # 질문에 나온 낱말을 그대로 되풀이하는 답은 살짝 감점
            if len(c) > 2 and c in clean(cand):
                score -= 0.15
            if score > best_score:
                best, best_score, best_lp = cand, score, lp
        if best is None:
            return None, ""
        valid = sum(1 for x in cands if _sentence_ok(x))
        note = (f"직접 학습한 신경망으로 후보 {len(cands)}개 중 쓸 만한 {valid}개의 자연스러움(글자당 확률)을 비교했어요. "
                f"가장 그럴듯한 문장을 골랐어요.")
        return best, note

    def _remember_reply(self, facts):
        f = facts[0]
        if f["key"] == "이름":
            return f"'{f['value']}'님, 반가워요! 이름을 기억해 뒀어요. 이제 그렇게 불러도 될까요?"
        if f["key"] == "좋아하는 것":
            return f"'{f['value']}'를 좋아하는군요! 기억해 둘게요."
        if f["key"] == "싫어하는 것":
            return f"'{f['value']}'는 싫어하는군요. 기억해 둘게요."
        if f["key"] == "기억할 것":
            return f"'{f['value']}' — 잊지 않고 기억해 둘게요."
        return f"'{f['value']}' — {f['key']} 정보로 기억해 둘게요."

    def _memory_answer(self, hits):
        name_entry = next((h for h in hits if h["key"] == "이름"), None)
        h = hits[0]
        if name_entry:
            return f"네, {h['value']}님이라고 기억하고 있어요."
        if len(hits) == 1:
            return f"{h['key']}{josa(h['key'], '은는')} '{h['value']}'라고 기억하고 있어요."
        vals = ", ".join(f"'{x['value']}'" for x in hits[:5])
        return f"{h['key']}{josa(h['key'], '은는')} {vals}로 기억하고 있어요."

    def _memory_missing(self, label):
        if label == "이름":
            return "아직 이름은 안 알려줬어요. '내 이름은 ○○야'라고 말해 주면 기억할게요."
        if label == "방금 한 말":
            return "아직 앞에서 한 말이 없어요."
        return f"아직 '{label}' 정보는 기억하고 있지 않아요. '내 {label}은 ○○야'처럼 말해 주면 기억할게요."


def source_detail(kind, source):
    return {
        "taught": "내가 직접 가르친 답을 그대로 사용했어요.",
        "starter": "기본 대화 자료에서 정확히 맞는 답을 찾았어요.",
        "memory": "장기 기억에 저장된 사실로 답했어요.",
        "memory_save": "새 사실을 장기 기억에 저장하고 확인 문장을 만들었어요.",
        "context": "앞 대화의 맥락을 이어서 답했어요.",
        "math": "식을 직접 계산한 결과를 문장으로 정리했어요.",
        "clock": "이 컴퓨터의 날짜·시간을 그대로 읽었어요.",
        "wiki_saved": "예전에 위키백과에서 배워 저장해 둔 요약으로 답했어요. 인터넷 없이도 답해요.",
        "wiki_online": "한국어 위키백과에서 새로 배워 요약으로 답했어요.",
        "neural": "직접 학습한 신경망이 만든 문장을 골라 답했어요.",
        "corpus": "대화 말뭉치에서 닮은 질문의 답을 찾았어요.",
        "fallback": "확실한 답을 찾지 못해 솔직하게 모른다고 말했어요.",
        "care": "지금 마음의 안전을 먼저 챙기는 답을 만들었어요.",
        "calm": "영크크 모드가 꺼져 있어 차분한 표준어로 답했어요.",
        "identity": "정해진 자기소개로 답했어요. (외부 AI API 0%, 직접 학습)",
        "command": "명령을 실행했어요.",
    }.get(kind, source)
