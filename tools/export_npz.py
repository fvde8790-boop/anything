"""anything.pt (PyTorch state_dict) → anything_weights.npz (pure NumPy, torch 없이 추론용).

사용: python tools/export_npz.py work/amugeona/app/anything.pt core/anything_weights.npz
서버는 이 npz 파일만 쓰므로 torch(수백 MB)를 설치할 필요가 없습니다.
"""
import json
import sys

import numpy as np
import torch


def main(src, dst):
    ck = torch.load(src, map_location="cpu", weights_only=True)
    chars = list(ck["chars"])
    state = ck["model"]
    arrays = {"chars": np.array(chars, dtype="U2")}
    params = 0
    for k, v in state.items():
        arr = v.detach().cpu().float().numpy().astype(np.float32)
        arrays[k] = arr
        params += arr.size
    meta = {"version": ck.get("version", "amugeona-char-gpt-v2"), "chars": len(chars), "params": params,
            "keys": sorted(k for k in arrays if k != "chars")}
    arrays["meta_json"] = np.array(json.dumps(meta, ensure_ascii=False))
    np.savez(dst, **arrays)
    print("saved", dst, "params", params, "chars", len(chars), "keys", len(meta["keys"]))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/workspace/work/amugeona/app/anything.pt",
         sys.argv[2] if len(sys.argv) > 2 else "/workspace/work/anything-web/core/anything_weights.npz")
