"""아무거나 v2 두뇌(anything_pt)를 PyTorch 없이 순수 NumPy로 실행하는 추론기.

- 모델 구조: 글자 단위 GPT, DIM 192 · 4겹 · 4머리 · MAX_LEN 128 · 2.05M 파라미터 (v2 model.py와 동일)
- 가중치는 anything.pt 를 tools/export_npz.py 로 옮긴 anything_weights.npz (float32) 그대로 사용
- KV 캐시로 글자 하나 만들 때 새 글자 1개만 계산 → Render 무료(512MB)에서도 가볍고 빠름
- 외부 AI API·사전학습 가중치 없음
"""
import json
import math
import os

import numpy as np

PAD, BOS, SEP, EOS, UNK = 0, 1, 2, 3, 4
SPECIALS = 5
MAX_LEN = 128
DIM, HEADS, LAYERS = 192, 4, 4
DH = DIM // HEADS
VERSION = "amugeona-char-gpt-v2"


class ModelError(RuntimeError):
    pass


def _erf(x):
    # Abramowitz & Stegun 7.1.26 (오차 ~1.5e-7) — torch.nn.GELU(exact)의 erf를 NumPy로 근사
    sign = np.sign(x)
    ax = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * ax)
    y = 1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t
               + 0.254829592) * t * np.exp(-ax * ax)
    return sign * y


def _gelu(x):
    x64 = x.astype(np.float64)
    return (0.5 * x64 * (1.0 + _erf(x64 / math.sqrt(2.0)))).astype(np.float32)


def _ln(x, w, b):
    mu = x.mean(-1, keepdims=True)
    var = x.var(-1, keepdims=True)
    return (x - mu) / np.sqrt(var + 1e-5) * w + b


class _Session:
    """KV 캐시를 들고 있는 한 번의 생성 과정."""

    def __init__(self, brain):
        self.b = brain
        self.ks = [None] * LAYERS
        self.vs = [None] * LAYERS
        self.pos = 0

    def feed(self, ids):
        ids = np.asarray(ids, dtype=np.int64)
        T = len(ids)
        if T == 0:
            return None
        if self.pos + T > MAX_LEN:
            raise ModelError("입력이 너무 길어요 (최대 128글자)")
        start = self.pos
        x = self.b.tok[ids] + self.b.pos[start:start + T]
        total = start + T
        mask = None
        if T > 1:
            mask = np.triu(np.ones((T, total), dtype=bool), 1 + start)  # 미래 글자 가림
        for i, blk in enumerate(self.b.blocks):
            h = _ln(x, blk["n1w"], blk["n1b"])
            qkv = h @ blk["qkvw"].T + blk["qkvb"]
            q, k, v = np.split(qkv, 3, axis=-1)
            q = q.reshape(T, HEADS, DH).transpose(1, 0, 2)
            k = k.reshape(T, HEADS, DH).transpose(1, 0, 2)
            v = v.reshape(T, HEADS, DH).transpose(1, 0, 2)
            if self.ks[i] is not None:
                k = np.concatenate([self.ks[i], k], axis=1)
                v = np.concatenate([self.vs[i], v], axis=1)
            self.ks[i], self.vs[i] = k, v
            scores = (q @ k.transpose(0, 2, 1)) / math.sqrt(DH)
            if mask is not None:
                scores = np.where(mask[None, :, :], -np.inf, scores)
            scores = scores - scores.max(-1, keepdims=True)
            p = np.exp(scores)
            p /= p.sum(-1, keepdims=True)
            a = (p @ v).transpose(1, 0, 2).reshape(T, DIM)
            x = x + a @ blk["ow"].T + blk["ob"]
            h2 = _ln(x, blk["n2w"], blk["n2b"])
            f = _gelu(h2 @ blk["f1w"].T + blk["f1b"])
            x = x + f @ blk["f2w"].T + blk["f2b"]
        self.pos = total
        xn = _ln(x, self.b.nw, self.b.nb)
        return xn @ self.b.tok.T          # (T, vocab) 다음 글자 점수


class Brain:
    """v2 model.Brain 과 같은 메서드(reply / candidates / logprob)를 NumPy로 제공."""

    def __init__(self, path):
        if not os.path.exists(path):
            raise ModelError(f"두뇌 파일이 없어요: {path}")
        try:
            z = np.load(path, allow_pickle=False)
            self.chars = [str(c) for c in z["chars"]]
            self.tok = z["tok.weight"].astype(np.float32)
            self.pos = z["pos.weight"].astype(np.float32)
            self.blocks = []
            for i in range(LAYERS):
                p = f"blocks.{i}."
                self.blocks.append({
                    "n1w": z[p + "norm1.weight"], "n1b": z[p + "norm1.bias"],
                    "qkvw": z[p + "qkv.weight"], "qkvb": z[p + "qkv.bias"],
                    "ow": z[p + "out.weight"], "ob": z[p + "out.bias"],
                    "n2w": z[p + "norm2.weight"], "n2b": z[p + "norm2.bias"],
                    "f1w": z[p + "ff.0.weight"], "f1b": z[p + "ff.0.bias"],
                    "f2w": z[p + "ff.2.weight"], "f2b": z[p + "ff.2.bias"],
                })
            self.nw = z["norm.weight"]
            self.nb = z["norm.bias"]
            self.meta = json.loads(str(z["meta_json"]))
        except (OSError, KeyError, ValueError) as e:
            raise ModelError(f"두뇌 파일을 읽지 못했어요: {e}") from e
        self.stoi = {c: i + SPECIALS for i, c in enumerate(self.chars)}
        self.path = path
        self.size_mb = round(os.path.getsize(path) / (1024 * 1024), 1)

    @property
    def vocab_size(self):
        return len(self.chars) + SPECIALS

    @property
    def params(self):
        return int(sum(a.size for a in [self.tok, self.pos, self.nw, self.nb] +
                         [v for blk in self.blocks for v in blk.values()]))

    def encode(self, text):
        return [self.stoi.get(c, UNK) for c in text]

    def forward(self, ids):
        """전체 시퀀스 1회 계산 → (T, vocab) logits. (검증용)"""
        return _Session(self).feed(ids)

    def reply(self, question, temperature=0.4, top_k=20, seed=None):
        """답변을 한 글자씩 직접 만들어냅니다. (v2 Brain.reply와 같은 규칙)"""
        rng = np.random.default_rng(seed)
        ids = [BOS] + self.encode(question[:60]) + [SEP]
        sess = _Session(self)
        logits = sess.feed(ids)[-1]
        out = []
        while len(ids) < MAX_LEN:
            row = logits.copy()
            row[[PAD, BOS, SEP, UNK]] = -np.inf
            if temperature <= 0:
                nxt = int(np.argmax(row))
            else:
                k = min(int(top_k), row.size)
                idx = np.argpartition(-row, k - 1)[:k]
                v = row[idx].astype(np.float64)
                v = v - v.max()
                probs = np.exp(v / temperature)
                probs /= probs.sum()
                nxt = int(idx[rng.choice(k, p=probs)])
            if nxt == EOS:
                break
            ids.append(nxt)
            out.append(self.chars[nxt - SPECIALS])
            if len(ids) >= MAX_LEN:
                break
            logits = sess.feed([nxt])[-1]
        return "".join(out)

    def candidates(self, question, n=3, temperature=0.55, top_k=24):
        if temperature <= 0:
            return [self.reply(question, 0)]
        found = []
        for attempt in range(n * 2):
            text = self.reply(question, temperature=temperature, top_k=top_k, seed=1000 + attempt)
            if text not in found:
                found.append(text)
            if len(found) >= n:
                break
        return found

    def logprob(self, question, answer):
        """질문→답 쌍이 이 두뇌에 얼마나 자연스러운지(글자당 로그확률).

        v2 model.Brain.logprob 과 똑같이 [BOS]질문[SEP]답[EOS] 전체 글자(질문 포함)의
        평균 로그확률을 계산합니다.
        """
        ids = [BOS] + self.encode(question[:60]) + [SEP] + self.encode(answer[:70]) + [EOS]
        if len(ids) > MAX_LEN:
            ids = ids[:MAX_LEN]
        if len(ids) < 2:
            return -5.0
        pred = self.forward(ids[:-1])
        target = np.asarray(ids[1:], dtype=np.int64)
        m = pred.max(-1, keepdims=True)
        lse = (m + np.log(np.exp(pred - m).sum(-1, keepdims=True)))[:, 0]
        lp = pred[np.arange(len(target)), target] - lse
        return float(lp.mean())


_CACHE = {}


def load_brain(path):
    """한 프로세스에서 두뇌 한 번만 읽기 (가중치 ~8MB)."""
    path = os.path.abspath(path)
    if path not in _CACHE:
        _CACHE[path] = Brain(path)
    return _CACHE[path]
