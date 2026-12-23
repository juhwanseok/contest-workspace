"""CM(합성음 탐지) 실험용 캐시: 발화 부분집합을 전화 채널 조건별로 변환해 (N, 64600) int16 배열로 저장.

사용법:
  python build_cm_cache.py --split eval --n-bona 3000 --n-per-attack 300 --conds clean,nb8k,g711,gsm,amrnb_12k,amrnb_4k,amrwb,opus_voip
  python build_cm_cache.py --split train --all --conds clean,g711,amrnb_12k,gsm
출력: raw/cache/cm_<split>_<tag>/{index.json, <cond>.npy}
"""
from __future__ import annotations

import argparse
import json
import random
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from common import CACHE, NB_SAMP, load, pad_repeat, read_cm_protocol, save_json
import channel


def work(task):
    i, utt, cond, snr, seed = task
    x = load(utt)
    y = channel.apply(x, cond, snr_db=snr, seed=seed)
    y = pad_repeat(y, NB_SAMP)
    return i, (np.clip(y, -1, 1) * 32767).astype(np.int16)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="eval")
    ap.add_argument("--n-bona", type=int, default=3000)
    ap.add_argument("--n-per-attack", type=int, default=300)
    ap.add_argument("--all", action="store_true", help="부분집합 대신 전체")
    ap.add_argument("--conds", default="clean")
    ap.add_argument("--snr", type=float, default=None, help="지정하면 모든 조건에 이 SNR의 잡음 추가")
    ap.add_argument("--tag", default="main")
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--list", default=None, help="index.json 형식의 직접 목록 (split 대신)")
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()

    rng = random.Random(a.seed)
    if a.list:  # 직접 만든 목록 (예: E1b 변조 음성 + 같은 화자의 진짜 음성)
        items = json.loads(Path(a.list).read_text(encoding="utf-8"))["items"]
        rows = [(it["spk"], it["utt"], it["attack"], it["label"]) for it in items]
        a.all = True
    else:
        rows = read_cm_protocol(a.split)
    if a.all:
        sel = rows
    else:
        bona = [r for r in rows if r[3] == "bonafide"]
        sel = rng.sample(bona, min(a.n_bona, len(bona)))
        for atk in sorted({r[2] for r in rows if r[3] == "spoof"}):
            pool = [r for r in rows if r[2] == atk]
            sel += rng.sample(pool, min(a.n_per_attack, len(pool)))
    out = CACHE / f"cm_{a.split}_{a.tag}"
    out.mkdir(parents=True, exist_ok=True)
    save_json({"split": a.split, "snr": a.snr, "seed": a.seed,
               "items": [{"spk": s, "utt": u, "attack": k, "label": l} for s, u, k, l in sel]},
              out / "index.json")
    print(f"{len(sel)} utts → {out}", flush=True)

    for cond in a.conds.split(","):
        f = out / f"{cond}.npy"
        if f.exists():
            print(f"skip {cond} (exists)", flush=True)
            continue
        arr = np.zeros((len(sel), NB_SAMP), dtype=np.int16)
        tasks = [(i, r[1], cond, a.snr, a.seed + i) for i, r in enumerate(sel)]
        with Pool(a.workers) as p:
            for k, (i, y) in enumerate(p.imap_unordered(work, tasks, chunksize=16)):
                arr[i] = y
                if (k + 1) % 2000 == 0:
                    print(f"  {cond}: {k + 1}/{len(sel)}", flush=True)
        np.save(f, arr)
        print(f"saved {cond}", flush=True)


if __name__ == "__main__":
    main()
