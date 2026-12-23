"""XLS-R 300M(대규모 다국어 음성 사전학습 모델) 고정 특징 추출.

캐시(build_cm_cache.py)의 조건별 (N, 64600) int16 배열을 받아, 25개 층 각각의 시간 평균·표준편차를
(N, 25, 2048) float16 으로 저장한다. 모델은 학습하지 않는다(고정 특징 + 가벼운 분류기).

사용법: python ssl_feats.py --cache cm_eval_main --conds clean,amrnb_12k,...
출력: raw/cache/<cache>/xlsr_<cond>.npy
모델: facebook/wav2vec2-xls-r-300m (Apache-2.0)
"""
from __future__ import annotations

import argparse

import numpy as np
import torch
from transformers import Wav2Vec2Model

from common import CACHE, RAW


def load_model():
    m = Wav2Vec2Model.from_pretrained("facebook/wav2vec2-xls-r-300m", cache_dir=str(RAW / "models" / "hf"))
    return m.cuda().half().eval()


@torch.no_grad()
def extract(model, X: np.ndarray, bs: int = 32) -> np.ndarray:
    out = np.zeros((len(X), 25, 2048), dtype=np.float16)
    for i in range(0, len(X), bs):
        x = torch.from_numpy(np.asarray(X[i:i + bs], dtype=np.float32) / 32767).cuda()
        x = (x - x.mean(1, keepdim=True)) / (x.std(1, keepdim=True) + 1e-5)   # XLS-R 입력 정규화
        hs = model(x.half(), output_hidden_states=True).hidden_states       # 25 × (B, T, 1024)
        h = torch.stack(hs, 1).float()                                       # (B, 25, T, 1024)
        out[i:i + bs] = torch.cat([h.mean(2), h.std(2)], -1).half().cpu().numpy()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--conds", required=True)
    a = ap.parse_args()
    model = load_model()
    d = CACHE / a.cache
    for c in a.conds.split(","):
        f = d / f"xlsr_{c}.npy"
        if f.exists():
            print(f"skip {a.cache}/{c}", flush=True)
            continue
        X = np.load(d / f"{c}.npy", mmap_mode="r")
        np.save(f, extract(model, X))
        print(f"saved {a.cache}/{c} {len(X)}", flush=True)


if __name__ == "__main__":
    main()
