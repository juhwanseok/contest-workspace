"""실험 3: 전화 채널 증강으로 AASIST를 미세조정해 전화 음질에서의 탐지 성능을 회복시킨다.

학습: ASVspoof2019 LA train 전체. 매 배치마다 발화별로 채널 조건을 무작위로 고른다(학습 조건만).
검증: LA dev 부분집합(학습 조건). 평가는 e2_cm_channel.py로 eval 캐시에서 학습에 쓰지 않은 코덱까지 본다.

사용법: python e3_finetune.py --train-cache cm_train_aug --dev-cache cm_dev_aug --conds clean,g711,gsm,amrnb_12k
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import torch
import torch.nn as nn

from common import CACHE, RAW, RESULTS, aasist_scores, eer, load_aasist, save_json


def load_cache(name: str, conds: list[str]):
    d = CACHE / name
    idx = json.loads((d / "index.json").read_text(encoding="utf-8"))["items"]
    y = np.array([1 if it["label"] == "bonafide" else 0 for it in idx], dtype=np.int64)
    arrs = [np.load(d / f"{c}.npy", mmap_mode="r") for c in conds]
    return arrs, y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="AASIST")
    ap.add_argument("--train-cache", default="cm_train_aug")
    ap.add_argument("--dev-cache", default="cm_dev_aug")
    ap.add_argument("--conds", default="clean,g711,gsm,amrnb_12k")
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--bs", type=int, default=32)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default="aasist_phone_ft")
    ap.add_argument("--init", default=None, help="시작 가중치(기본: 공개 사전학습)")
    ap.add_argument("--extra-cache", default=None, help="추가 학습 캐시(쉼표 구분), 예: 신고된 새 수법")
    ap.add_argument("--extra-repeat", type=int, default=1)
    a = ap.parse_args()

    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)
    conds = a.conds.split(",")
    caches = [load_cache(a.train_cache, conds)]
    for ex in (a.extra_cache.split(",") if a.extra_cache else []):
        for _ in range(a.extra_repeat):  # 적은 수의 새 수법 샘플을 여러 번 보게 한다
            caches.append(load_cache(ex, conds))
    gidx = np.array([(k, i) for k, (_, y) in enumerate(caches) for i in range(len(y))])
    ytr = np.concatenate([y for _, y in caches])
    dv, ydv = load_cache(a.dev_cache, conds)
    n = len(ytr)
    print(f"train {n} (bona {ytr.sum()}), dev {len(ydv)}, conds {conds}", flush=True)

    model = load_aasist(a.model, weights=a.init)
    opt = torch.optim.Adam(model.parameters(), lr=a.lr, weight_decay=1e-4)
    # 원 논문 설정과 같이 진짜:가짜 = 0.9:0.1 가중 (진짜가 적기 때문)
    crit = nn.CrossEntropyLoss(weight=torch.tensor([0.1, 0.9], device="cuda"))
    outdir = RAW / "models" / a.out
    outdir.mkdir(parents=True, exist_ok=True)

    def dev_eval():
        model.eval()
        r = {}
        for c, arr in zip(conds, dv):
            s = aasist_scores(model, np.asarray(arr, dtype=np.float32) / 32767)
            r[c] = eer(s[ydv == 1], s[ydv == 0])[0]
        return r

    hist = []
    r0 = dev_eval()
    print("epoch 0 dev EER", {k: round(v * 100, 2) for k, v in r0.items()}, flush=True)
    hist.append({"epoch": 0, "dev": r0})
    best = float(np.mean(list(r0.values())))
    torch.save(model.state_dict(), outdir / "best.pth")
    for ep in range(1, a.epochs + 1):
        model.train()
        perm = rng.permutation(n)
        t0, tot = time.time(), 0.0
        for bi in range(0, n, a.bs):
            ids = np.sort(perm[bi:bi + a.bs])
            ci = rng.integers(0, len(conds), size=len(ids))
            xb = np.stack([caches[gidx[j][0]][0][c][gidx[j][1]] for j, c in zip(ids, ci)]).astype(np.float32) / 32767
            # 시간 이동 증강 (반복 패딩된 4초 창을 무작위로 회전)
            shift = rng.integers(0, xb.shape[1], size=len(ids))
            xb = np.stack([np.roll(x, s) for x, s in zip(xb, shift)])
            xb = torch.from_numpy(xb).cuda()
            yb = torch.from_numpy(ytr[ids]).cuda()
            _, out = model(xb, Freq_aug=True)
            loss = crit(out, yb)
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot += loss.item() * len(ids)
        r = dev_eval()
        m = float(np.mean(list(r.values())))
        print(f"epoch {ep} loss {tot / n:.4f} dev EER "
              f"{ {k: round(v * 100, 2) for k, v in r.items()} } mean {m * 100:.2f}% ({time.time() - t0:.0f}s)",
              flush=True)
        hist.append({"epoch": ep, "loss": tot / n, "dev": r})
        torch.save(model.state_dict(), outdir / "last.pth")
        save_json({"args": vars(a), "history": hist, "best_dev_mean_eer": min(best, m)},
                  RESULTS / f"e3_{a.out}.json")
        if m < best:
            best = m
            torch.save(model.state_dict(), outdir / "best.pth")
    save_json({"args": vars(a), "history": hist, "best_dev_mean_eer": best}, RESULTS / f"e3_{a.out}.json")
    print("best dev mean EER", round(best * 100, 3), flush=True)


if __name__ == "__main__":
    main()
