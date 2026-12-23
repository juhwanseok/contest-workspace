"""실험 9: 통화 경로 지문까지 넣은 판정 구조 재계산 (E8 보완, r01 검사 지적 FEA-02·03, 레드팀 치명상3).

E8은 합성음 점수만으로 단계를 나눴고, 통화 경로 지문은 다른 데이터에서 따로 평가했다.
여기서는 같은 통화를 실제 전화 경로 전체(발신 코덱 → (중계) → 콜센터 수신 회선 G.711)로 흉내 내고,
그 한 통화에서 합성음 점수(XLS-R)와 경로 점수(CNN)를 함께 계산해 단계를 정한다.

통화 시나리오
  진짜 손님        : 휴대폰 AMR-NB(5.9/7.4/12.2k) → 콜센터 G.711
  사칭 A(변작 중계) : 인터넷전화 Opus(+패킷 손실) → 휴대폰망 AMR-NB → 콜센터 G.711
  사칭 B(국내 휴대폰): 휴대폰 AMR-NB → 콜센터 G.711  (경로 지문이 도울 수 없는 최악의 경우)
공격 음성: 2019년식 합성(ASVspoof eval spoof 시행) + 최신 변조(kNN-VC 1,200개)
          + 사람 사칭자(E1 nontarget 시행 발화 = 타인의 진짜 목소리, r02 검사 할 일 2b)

단계 규칙 (진짜 손님 점수 분포로 임계값)
  높음: 합성음 점수 < 진짜 하위 q1
  중간: 합성음 점수 < 진짜 하위 q5, 또는 경로 '휴대폰 직통' 확률 < 진짜 하위 qp
  낮음: 그 외.  고위험 요청은 최소 중간.
민감도: (q5, q1) ∈ {(2%,0.5%), (5%,1%), (10%,2%)}, qp ∈ {0(경로 미사용), 2%, 5%, 10%}

사용법: python e9_system_path.py
산출: results/e9_system_path.json
"""
from __future__ import annotations

import json
import random
from multiprocessing import Pool

import numpy as np
import torch

from common import NB_SAMP, RAW, RESULTS, load, pad_repeat, save_json
import channel
import e6_callpath as e6
from e7_ssl_detector import Head, score as head_score
from ssl_feats import extract, load_model

AMR = ["5.9k", "7.4k", "12.2k"]
OPUS = ["12k", "16k", "24k"]
LOSS = ["0.005", "0.01", "0.02", "0.03"]


def chain_for(kind: str, rng: random.Random):
    if kind in ("genuine", "mobile"):
        return [("amrnb", rng.choice(AMR)), ("g711u", None)]
    if kind == "relay":
        return [("opus", rng.choice(OPUS)), ("plc", rng.choice(LOSS)), ("amrnb", rng.choice(AMR)), ("g711u", None)]
    raise KeyError(kind)


def work(t):
    utt, chain, seed = t
    y = channel.apply_chain(load(utt), chain, seed=seed)
    return (np.clip(pad_repeat(y, NB_SAMP), -1, 1) * 32767).astype(np.int16), e6.feat(y)


def main():
    rng = random.Random(2026)
    z = np.load(RESULTS / "scores" / "e1_amrnb_12k.npz")
    key, utt = z["key"], z["utt"]
    gen = sorted({str(u) for u, k in zip(utt, key) if k == "target"})
    s19 = sorted({str(u) for u, k in zip(utt, key) if k == "spoof"})
    kl = json.loads((RAW / "clones" / "knnvc_list.json").read_text(encoding="utf-8"))["items"]
    vc = [it["utt"] for it in kl if it["label"] == "spoof"]

    jobs = [("genuine", "genuine", u) for u in gen]
    for path in ("relay", "mobile"):
        jobs += [("a2019", path, u) for u in s19] + [("knnvc", path, u) for u in vc]
    tasks = [(u, chain_for(p, rng), rng.randrange(1 << 30)) for _, p, u in jobs]
    # 사람 사칭자(합성음 없는 타인의 진짜 목소리) = E1 nontarget 발화. 기존 통화와 난수를 따로 써서 기존 결과가 그대로 재현되게 한다
    hum = sorted({str(u) for u, k in zip(utt, key) if k == "nontarget"})
    rng_h = random.Random(7)
    for path in ("relay", "mobile"):
        for u in hum:
            jobs.append(("human", path, u))
            tasks.append((u, chain_for(path, rng_h), rng_h.randrange(1 << 30)))
    print(f"{len(tasks)} 통화 생성 중", flush=True)
    with Pool(20) as pool:
        out = pool.map(work, tasks, chunksize=16)
    W = np.stack([o[0] for o in out])
    F = np.stack([o[1] for o in out])

    # 합성음 점수: XLS-R 고정 특징 + 신고 수법 재학습 분류기(xlsr_phone_vc), 비교용으로 재학습 전(xlsr_phone)도
    feats = extract(load_model(), W)
    cm = {}
    for tag in ("xlsr_phone", "xlsr_phone_vc"):
        h = Head().cuda()
        h.load_state_dict(torch.load(RAW / "models" / f"head_{tag}.pt"))
        cm[tag] = head_score(h, feats)
    # 비교 기준: 공개 탐지기 AASIST(원음 학습) 그대로
    from common import aasist_scores, load_aasist
    cm["aasist_pretrained"] = aasist_scores(load_aasist("AASIST"), W.astype(np.float32) / 32767)
    # 경로 점수: '휴대폰 직통(AMR-NB/WB)' 확률
    ck = torch.load(RAW / "models" / "callpath_cnn_v3.pt")
    net = e6.make_net().cuda()
    net.load_state_dict(ck["state"])
    net.eval()
    P = []
    with torch.no_grad():
        for i in range(0, len(F), 128):
            xb = torch.from_numpy((F[i:i + 128].astype(np.float32) - ck["mu"]) / ck["sd"]).unsqueeze(1).cuda()
            P.append(torch.softmax(net(xb), 1).cpu().numpy())
    P = np.concatenate(P)
    path_direct = P[:, 0] + P[:, 1]

    grp = np.array([g for g, _, _ in jobs])
    pth = np.array([p for _, p, _ in jobs])
    G = grp == "genuine"
    res = {"n": {"genuine": int(G.sum()), "a2019": len(s19), "knnvc": len(vc)},
           "note": "진짜 손님 = E1 target 시행 발화, 사칭 = E1 spoof 시행 발화 + kNN-VC. 모든 통화 끝에 콜센터 G.711 회선",
           "path_detect": {}, "grid": []}
    # 경로 지문 단독 성능 (진짜 휴대폰 vs 변작 중계)
    from common import eer
    for g in ("a2019", "knnvc"):
        e, _ = eer(path_direct[G], path_direct[(grp == g) & (pth == "relay")])
        res["path_detect"][g] = {"eer_genuine_vs_relay": e}
    for tag in cm:
        c = cm[tag]
        for q5, q1 in ((0.02, 0.005), (0.05, 0.01), (0.10, 0.02)):
            t5, t1 = np.quantile(c[G], q5), np.quantile(c[G], q1)
            for qp in (0.0, 0.02, 0.05, 0.10):
                tp = np.quantile(path_direct[G], qp) if qp > 0 else -np.inf
                tier = np.where(c < t1, 2, np.where((c < t5) | (path_direct < tp), 1, 0))
                row = {"detector": tag, "q5": q5, "q1": q1, "qp": qp,
                       "genuine": {k: float(np.mean(tier[G] == v)) for k, v in (("low", 0), ("mid", 1), ("high", 2))}}
                for g in ("a2019", "knnvc", "human"):
                    for p in ("relay", "mobile"):
                        m = (grp == g) & (pth == p)
                        row[f"{g}_{p}_general_success"] = float(np.mean(tier[m] == 0))
                        row[f"{g}_{p}_tiers"] = {k: float(np.mean(tier[m] == v)) for k, v in (("low", 0), ("mid", 1), ("high", 2))}
                res["grid"].append(row)
    # 사람 사칭자: 화자별 '낮음 아님(의심)' 비율 (q5=5%, q1=1%, 경로 미사용, xlsr_phone_vc)
    from common import read_cm_protocol
    spk_of = {u: s_ for s_, u, _, _ in read_cm_protocol("eval")}
    c = cm["xlsr_phone_vc"]
    t5 = np.quantile(c[G], 0.05)
    res["human_by_speaker"] = {}
    for p in ("relay", "mobile"):
        m = (grp == "human") & (pth == p)
        us = [u for (g_, p_, u) in jobs if g_ == "human" and p_ == p]
        flag = c[m] < t5
        per = {}
        for u_, f_ in zip(us, flag):
            per.setdefault(spk_of[u_], []).append(bool(f_))
        rates = sorted(np.mean(v) for v in per.values() if len(v) >= 10)
        res["human_by_speaker"][p] = {"n_utts": int(m.sum()), "n_speakers": len(rates),
                                       "suspect_rate_min": float(rates[0]), "suspect_rate_median": float(np.median(rates)),
                                       "suspect_rate_max": float(rates[-1]), "low_overall": float(np.mean(~flag))}
    res["n"]["human"] = len(hum)
    save_json(res, RESULTS / "e9_system_path.json")
    print("사람 사칭자(타인의 진짜 목소리) 화자별:", res["human_by_speaker"], flush=True)
    for r in res["grid"]:
        if r["detector"] == "xlsr_phone_vc" or (r["q5"] == 0.05 and r["qp"] == 0.0):
            g = r["genuine"]
            print(f"{r['detector']:14s} q5={r['q5']:.2f} qp={r['qp']:.2f} | 진짜 무절차 {g['low']*100:5.1f}% 원탭 {g['mid']*100:4.1f}% "
                  f"승인 {g['high']*100:4.1f}% | 일반요청 사칭 통과: kNN-VC 중계 {r['knnvc_relay_general_success']*100:5.1f}% "
                  f"휴대폰 {r['knnvc_mobile_general_success']*100:5.1f}% / 2019 중계 {r['a2019_relay_general_success']*100:4.1f}% "
                  f"휴대폰 {r['a2019_mobile_general_success']*100:4.1f}% / 사람 중계 {r['human_relay_general_success']*100:4.1f}% "
                  f"휴대폰 {r['human_mobile_general_success']*100:4.1f}%", flush=True)
    print("경로 지문 단독 EER (진짜 휴대폰 vs 변작 중계):", {k: round(v['eer_genuine_vs_relay'] * 100, 1)
                                                for k, v in res["path_detect"].items()}, flush=True)


if __name__ == "__main__":
    main()
