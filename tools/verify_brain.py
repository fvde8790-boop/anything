"""NumPy 두뇌(core/brain_np.py)가 v2 PyTorch 두뇌(model.py)와 같은 점수를 내는지 비교.

로컬 개발용 (torch 필요). 사용:
  python3 tools/verify_brain.py [anything.pt 경로] [anything_weights.npz 경로]
기본 경로는 이 저장소 기준 ../amugeona/app/anything.pt, core/anything_weights.npz
"""
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
V2_APP = os.environ.get("AMUGEONA_APP", os.path.join(ROOT, "..", "amugeona", "app"))
sys.path.insert(0, V2_APP)
sys.path.insert(0, os.path.join(ROOT, "core"))

import torch  # noqa: E402
import model as torch_model  # noqa: E402
from brain_np import Brain  # noqa: E402

PT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(V2_APP, "anything.pt")
NPZ = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "core", "anything_weights.npz")

tb = torch_model.Brain.load(PT)
tb.model.eval()
nb = Brain(NPZ)
print("torch params", tb.params, "numpy params", nb.params, "chars equal:", tb.chars == nb.chars)

prompts = ["안녕", "너는 누구야", "오늘 기분이 어때", "고양이", "사랑해", "자기소개 해줘"]
maxdiff = 0.0
for p in prompts:
    ids = [torch_model.BOS] + tb.encode(p[:60]) + [torch_model.SEP]
    with torch.no_grad():
        tl = tb.model(torch.tensor([ids]))[0].numpy()
    nl = nb.forward(ids)
    d = float(np.abs(tl - nl).max())
    maxdiff = max(maxdiff, d)
    print(f"logits {p!r}: max|diff|={d:.2e} argmax torch={tl[-1].argmax()} numpy={nl[-1].argmax()}")

for p in prompts:
    t0 = time.time(); ta = tb.reply(p, temperature=0); t1 = time.time()
    na = nb.reply(p, temperature=0); t2 = time.time()
    print(f"reply(temp=0) {p!r}: match={ta == na} numpy={na!r} t_torch={t1-t0:.2f}s t_numpy={t2-t1:.3f}s")

for p, a in [("안녕", "안녕하세요! 반가워요."), ("고양이", "고양이는 귀여워요."), ("사랑해", "저도 당신이 참 좋아요.")]:
    tl = tb.logprob(p, a); nl = nb.logprob(p, a)
    print(f"logprob {p!r}->{a!r}: torch={tl:.6f} numpy={nl:.6f} diff={abs(tl-nl):.2e}")

t0 = time.time(); c = nb.candidates("오늘 기분이 어때", n=3, temperature=0.4); t1 = time.time()
print(f"candidates(3) {t1-t0:.2f}s ->", c)
print("MAX LOGIT DIFF", maxdiff)
