"""실험 11: 기준값의 채널 의존성 (r05 백로그 RT-10).

E9는 휴대폰(AMR-NB 5.9/7.4/12.2k → 콜센터 G.711)으로 건 진짜 손님 점수에서 기준값을 정했다
(하위 5% → 중간, 하위 1% → 높음, 상위 95% → 낮음 '초록').
여기서는 그 기준값을 고정한 채, 손님이 다른 회선으로 걸었을 때 진짜 손님의 '초록' 비율이 유지되는지,
같은 회선의 kNN-VC 사칭(일반 요청) 통과율이 어떻게 되는지 잰다.

조건 (모두 끝에 콜센터 G.711)
  ref        : 휴대폰 AMR-NB 5.9/7.4/12.2k (E9 기준값 계산과 같은 통화, 같은 난수)
  landline   : 유선 전화 G.711 직통
  volte      : VoLTE HD AMR-WB 12.65k
  weak       : 약전계 AMR-NB 4.75k
  weak_loss  : 약전계 AMR-NB 4.75k + 프레임 손실 3%
  noisy20·noisy·noisy5 : 휴대폰 AMR-NB 12.2k + 배경 잡음 SNR 20·10·5 dB
  voip_app   : 손님이 인터넷전화 앱으로 직접 걺 (Opus 16k + 패킷 손실 1%)
탐지기: xlsr_phone_vc (E9 본문 수치와 같은 탐지기)

사용법: python e11_threshold_channel.py
산출: results/e11_threshold_channel.json
"""
from __future__ import annotations

import json
import random
from multiprocessing import Pool

import numpy as np
import torch

from common import NB_SAMP, RAW, RESULTS, load, pad_repeat, save_json
import channel
from e7_ssl_detector import Head, score as head_score
from ssl_feats import extract, load_model

AMR = ["5.9k", "7.4k", "12.2k"]
CONDS = {
    "landline": ([("g711u", None)], None),
    "volte": ([("amrwb", "12.65k"), ("g711u", None)], None),
    "weak": ([("amrnb", "4.75k"), ("g711u", None)], None),
    "weak_loss": ([("amrnb", "4.75k"), ("plc", "0.03"), ("g711u", None)], None),
    "noisy20": ([("amrnb", "12.2k"), ("g711u", None)], 20.0),
    "noisy": ([("amrnb", "12.2k"), ("g711u", None)], 10.0),
    "noisy5": ([("amrnb", "12.2k"), ("g711u", None)], 5.0),
    "voip_app": ([("opus", "16k"), ("plc", "0.01"), ("g711u", None)], None),
}


def work(t):
    utt, chain, snr, seed = t
    y = channel.apply_chain(load(utt), chain, snr_db=snr, seed=seed)
    return (np.clip(pad_repeat(y, NB_SAMP), -1, 1) * 32767).astype(np.int16)


def main():
    z = np.load(RESULTS / "scores" / "e1_amrnb_12k.npz")
    gen = sorted({str(u) for u, k in zip(z["utt"], z["key"]) if k == "target"})
    kl = json.loads((RAW / "clones" / "knnvc_list.json").read_text(encoding="utf-8"))["items"]
    vc = [it["utt"] for it in kl if it["label"] == "spoof"]

    # 기준 통화: E9와 같은 난수 순서(진짜 손님이 맨 앞)로 재현
    rng = random.Random(2026)
    jobs, tasks = [], []
    for u in gen:
        jobs.append(("ref", "genuine"))
        tasks.append((u, [("amrnb", rng.choice(AMR)), ("g711u", None)], None, rng.randrange(1 << 30)))
    rng2 = random.Random(11)
    for c, (chain, snr) in CONDS.items():
        for g, us in (("genuine", gen), ("knnvc", vc)):
            for u in us:
                jobs.append((c, g))
                tasks.append((u, chain, snr, rng2.randrange(1 << 30)))
    print(f"{len(tasks)} 통화 생성 중", flush=True)
    with Pool(20) as pool:
        W = np.stack(pool.map(work, tasks, chunksize=16))

    h = Head().cuda()
    h.load_state_dict(torch.load(RAW / "models" / "head_xlsr_phone_vc.pt"))
    s = head_score(h, extract(load_model(), W))
    cond = np.array([c for c, _ in jobs])
    grp = np.array([g for _, g in jobs])
    ref = s[cond == "ref"]
    t5, t1 = np.quantile(ref, 0.05), np.quantile(ref, 0.01)

    def tiers(x):
        return {"low": float(np.mean(x >= t5)), "mid": float(np.mean((x < t5) & (x >= t1))), "high": float(np.mean(x < t1))}

    res = {"detector": "xlsr_phone_vc", "n": {"genuine": len(gen), "knnvc": len(vc)},
           "thresholds_from": "ref 진짜 손님 하위 5%·1%", "conds": {"ref": {"genuine": tiers(ref)}}}
    for c in CONDS:
        g = s[(cond == c) & (grp == "genuine")]
        v = s[(cond == c) & (grp == "knnvc")]
        g5 = np.quantile(g, 0.05)   # 이 회선의 진짜 손님으로 기준값을 다시 잡으면(회선별 기준값)
        res["conds"][c] = {"genuine": tiers(g), "knnvc_general_pass": float(np.mean(v >= t5)),
                           "knnvc_general_pass_if_reset": float(np.mean(v >= g5))}
    np.savez_compressed(RESULTS / "scores" / "e11_scores.npz", s=s, cond=cond, grp=grp)
    save_json(res, RESULTS / "e11_threshold_channel.json")
    for c, r in res["conds"].items():
        g = r["genuine"]
        extra = (f" | kNN-VC 일반요청 통과 {r['knnvc_general_pass']*100:5.1f}% (회선별 기준값 {r['knnvc_general_pass_if_reset']*100:5.1f}%)"
                 if "knnvc_general_pass" in r else "")
        print(f"{c:10s} 진짜 손님 초록 {g['low']*100:5.1f}% 원탭 {g['mid']*100:4.1f}% 승인 {g['high']*100:4.1f}%{extra}", flush=True)


if __name__ == "__main__":
    main()
