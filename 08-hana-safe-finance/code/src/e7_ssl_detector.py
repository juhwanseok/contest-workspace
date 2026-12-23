"""실험 7: 대규모 음성 사전학습 모델(XLS-R 300M) 기반 합성음 탐지기.

XLS-R은 128개 언어 약 43.6만 시간 음성으로 사전학습된 모델이다. 모델은 고정하고(ssl_feats.py로 추출한
25개 층의 시간 평균·표준편차), 층 가중치 + 작은 MLP만 학습한다.
학습 데이터는 AASIST 미세조정(E3·E5)과 같게 맞춰 공정하게 비교한다.
  - xlsr_phone    : LA train × 전화 조건 4종(원음·G.711·GSM·AMR-NB)
  - xlsr_phone_vc : 위 + train 화자 kNN-VC 변조 400개 × 4조건 (8배 반복)
평가: e2와 같은 형식의 json/점수 파일로 저장 → e4·plots에서 재사용.

사용법: python e7_ssl_detector.py --tag xlsr_phone [--with-vc]
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import torch
import torch.nn as nn

from common import CACHE, RESULTS, eer, save_json

TRAIN_CONDS = ["clean", "g711", "gsm", "amrnb_12k"]


class Head(nn.Module):
    def __init__(self, n_layers=25, dim=2048, hid=256):
        super().__init__()
        self.w = nn.Parameter(torch.zeros(n_layers))
        self.net = nn.Sequential(nn.LayerNorm(dim), nn.Dropout(0.2), nn.Linear(dim, hid), nn.GELU(),
                                 nn.Dropout(0.2), nn.Linear(hid, 2))

    def forward(self, x):                      # x: (B, 25, 2048)
        a = torch.softmax(self.w, 0)
        return self.net((x * a[None, :, None]).sum(1))


def labels(cache):
    idx = json.loads((CACHE / cache / "index.json").read_text(encoding="utf-8"))["items"]
    return (np.array([it["label"] == "bonafide" for it in idx]).astype(np.int64),
            np.array([it["attack"] for it in idx]))


def feats(cache, cond):
    return np.load(CACHE / cache / f"xlsr_{cond}.npy", mmap_mode="r")


@torch.no_grad()
def score(model, X, bs=512):
    model.eval()
    out = []
    for i in range(0, len(X), bs):
        xb = torch.from_numpy(np.asarray(X[i:i + bs], dtype=np.float32)).cuda()
        out.append(torch.log_softmax(model(xb), 1)[:, 1].cpu().numpy())
    return np.concatenate(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="xlsr_phone")
    ap.add_argument("--with-vc", action="store_true")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)

    # 학습 데이터를 메모리에 올린다 (조건별 배열 목록)
    srcs = [("cm_train_aug", 1)] + ([("cm_train_knnvc_train", 8)] if a.with_vc else [])
    Xs, ys = [], []
    for cache, rep in srcs:
        y, _ = labels(cache)
        for c in TRAIN_CONDS:
            X = np.asarray(feats(cache, c))
            for _ in range(rep):
                Xs.append(X)
                ys.append(y)
    X = np.concatenate(Xs)
    y = np.concatenate(ys)
    print(f"train {X.shape} bona {y.sum()}", flush=True)
    ydv, _ = labels("cm_dev_aug")
    dv = {c: feats("cm_dev_aug", c) for c in TRAIN_CONDS}

    model = Head().cuda()
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-2)
    crit = nn.CrossEntropyLoss(weight=torch.tensor([0.1, 0.9], device="cuda"))
    best, best_state, hist = 9.0, None, []
    for ep in range(1, a.epochs + 1):
        model.train()
        perm = rng.permutation(len(y))
        for i in range(0, len(perm), 256):
            ids = np.sort(perm[i:i + 256])
            xb = torch.from_numpy(X[ids].astype(np.float32)).cuda()
            loss = crit(model(xb), torch.from_numpy(y[ids]).cuda())
            opt.zero_grad()
            loss.backward()
            opt.step()
        r = {c: eer(*(lambda s: (s[ydv == 1], s[ydv == 0]))(score(model, dv[c])))[0] for c in TRAIN_CONDS}
        m = float(np.mean(list(r.values())))
        hist.append({"epoch": ep, "dev": r, "mean": m})
        print(f"epoch {ep} dev EER {{{', '.join(f'{k}: {v * 100:.2f}' for k, v in r.items())}}} mean {m * 100:.2f}%",
              flush=True)
        if m < best:
            best, best_state = m, {k: v.detach().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    from common import RAW
    (RAW / "models").mkdir(parents=True, exist_ok=True)
    torch.save(best_state, RAW / "models" / f"head_{a.tag}.pt")
    lw =torch.softmax(model.w, 0).detach().cpu().numpy()
    print("층 가중치 상위:", [(int(i), round(float(lw[i]), 3)) for i in np.argsort(-lw)[:5]], flush=True)

    # 평가: e2와 같은 형식
    key = f"XLSR:{a.tag}"
    (RESULTS / "scores").mkdir(parents=True, exist_ok=True)
    for cache, conds, thr_from in (
            ("cm_eval_main", ["clean", "nb8k", "g711", "gsm", "amrnb_12k", "amrnb_4k", "amrwb", "opus_voip"], None),
            ("cm_knnvc_knnvc", ["clean", "g711", "amrnb_12k"], f"e2_cm_eval_main_{a.tag}.json")):
        lab, atk = labels(cache)
        lab = lab.astype(bool)
        res = {"cache": cache, "models": {key: {}}}
        thr_clean = None
        for c in conds:
            s = score(model, feats(cache, c))
            np.save(RESULTS / "scores" / f"e2_{cache}_XLSR_{a.tag}_{c}.npy", s)
            e, thr = eer(s[lab], s[~lab])
            if c == "clean":
                thr_clean = thr
                if thr_from:
                    prev = json.loads((RESULTS / thr_from).read_text(encoding="utf-8"))
                    thr_clean = prev["models"][key]["clean"]["thr"]
            res["models"][key][c] = {
                "eer": e, "thr": thr, "thr_used": thr_clean,
                "spoof_pass@clean_thr": float(np.mean(s[~lab] >= thr_clean)),
                "bona_reject@clean_thr": float(np.mean(s[lab] < thr_clean)),
                "per_attack_eer": {k: eer(s[lab], s[atk == k])[0] for k in sorted(set(atk[~lab]))},
            }
            print(f"{key:24s} {cache:16s} {c:10s} EER {e * 100:6.2f}%  진짜거절@원음임계 "
                  f"{res['models'][key][c]['bona_reject@clean_thr'] * 100:5.1f}%", flush=True)
        save_json(res, RESULTS / f"e2_{cache}_{a.tag}.json")
    save_json({"tag": a.tag, "with_vc": a.with_vc, "history": hist, "best_dev_mean_eer": best,
               "layer_weights": lw.tolist()}, RESULTS / f"e7_{a.tag}.json")


if __name__ == "__main__":
    main()
