"""실험 12: 학습에 없던 다른 계열 공격(제로샷 TTS 등)에 대한 일반 요청 사칭 통과율 (r05 백로그 FEA-01, PT 질문 5).

E9와 같은 통화 경로(→ 콜센터 G.711)와 같은 기준값(E9 진짜 손님 하위 5%·1%)으로,
ASVspoof 5 평가 세트의 공격 음성을 통과시켜 '낮음(초록)' 비율 = 일반 요청 사칭 통과율을 잰다.
탐지기는 재학습하지 않는다(ASVspoof 5는 학습에 한 번도 쓰지 않았다).

공격 (ASVspoof 5 eval, 코덱 미적용 '-' 조건만, Wang et al. 2025 표 기준)
  A28 YourTTS(사전학습, 제로샷 TTS)   A29 XTTS(사전학습, 제로샷 TTS)   ← 주 관심
  A17 ZMM-TTS  A19 MaryTTS  A21·A22 ToucanTTS  A24·A26 제로샷 VC  A25 DiffVC   ← 참고
진짜 음성: ASVspoof 5 bonafide (영어 오디오북 MLS, ASVspoof 2019와 녹음 환경이 다름)
  → 같은 기준값에서 '초록' 비율로 영역 차이를 보고, ASVspoof 5 진짜 음성으로 기준값을 다시 잡은 값도 함께 낸다.
데이터: Zenodo 14498691 flac_E_aa.tar (평가분 10개 중 1개) + 프로토콜. ODC-BY.

사용법: python e12_unseen_attacks.py
산출: results/e12_unseen_attacks.json
"""
from __future__ import annotations

import random
from multiprocessing import Pool

import numpy as np
import soundfile as sf
import torch

from common import NB_SAMP, RAW, RESULTS, load, pad_repeat, save_json
import channel
from e7_ssl_detector import Head, score as head_score
from ssl_feats import extract, load_model

A5 = RAW / "asvspoof5"
AMR = ["5.9k", "7.4k", "12.2k"]
OPUS = ["12k", "16k", "24k"]
LOSS = ["0.005", "0.01", "0.02", "0.03"]
ATTACKS = ["A28", "A29", "A17", "A19", "A21", "A22", "A24", "A25", "A26"]
PER_ATTACK = 500
N_BONA = 1500


def chain_for(kind, rng):
    if kind == "mobile":
        return [("amrnb", rng.choice(AMR)), ("g711u", None)]
    return [("opus", rng.choice(OPUS)), ("plc", rng.choice(LOSS)), ("amrnb", rng.choice(AMR)), ("g711u", None)]


def load5(uid):
    x, sr = sf.read(A5 / "flac_E_eval" / f"{uid}.flac", dtype="float32")
    assert sr == 16000
    return x if x.ndim == 1 else x.mean(1)


def work(t):
    src, uid, chain, seed = t
    x = load(uid) if src == "2019" else load5(uid)
    y = channel.apply_chain(x, chain, seed=seed)
    return (np.clip(pad_repeat(y, NB_SAMP), -1, 1) * 32767).astype(np.int16)


def main():
    have = {p.stem for p in (A5 / "flac_E_eval").glob("*.flac")}
    rows = [l.split() for l in (A5 / "proto" / "ASVspoof5.eval.track_1.tsv").read_text().splitlines()]
    rows = [r for r in rows if r[3] == "-" and r[1] in have]
    pick = random.Random(5)
    by = {}
    for r in rows:
        by.setdefault(r[7] if r[8] == "spoof" else "bonafide", []).append(r[1])
    sel = {a: sorted(pick.sample(sorted(by[a]), min(PER_ATTACK, len(by[a])))) for a in ATTACKS}
    sel["bonafide"] = sorted(pick.sample(sorted(by["bonafide"]), min(N_BONA, len(by["bonafide"]))))

    # E9 기준 진짜 손님 통화 재현 (같은 난수 순서)
    z = np.load(RESULTS / "scores" / "e1_amrnb_12k.npz")
    gen = sorted({str(u) for u, k in zip(z["utt"], z["key"]) if k == "target"})
    rng = random.Random(2026)
    jobs = [("ref", "-") for _ in gen]
    tasks = [("2019", u, [("amrnb", rng.choice(AMR)), ("g711u", None)], rng.randrange(1 << 30)) for u in gen]
    rng2 = random.Random(12)
    for g, us in sel.items():
        for path in ("mobile", "relay"):
            for u in us:
                jobs.append((g, path))
                tasks.append(("5", u, chain_for(path, rng2), rng2.randrange(1 << 30)))
    print(f"{len(tasks)} 통화 생성 중 ({ {k: len(v) for k, v in sel.items()} })", flush=True)
    with Pool(20) as pool:
        W = np.stack(pool.map(work, tasks, chunksize=16))

    feats = extract(load_model(), W)
    cm = {}
    for tag in ("xlsr_phone", "xlsr_phone_vc"):
        h = Head().cuda()
        h.load_state_dict(torch.load(RAW / "models" / f"head_{tag}.pt"))
        cm[tag] = head_score(h, feats)
    from common import aasist_scores, load_aasist
    cm["aasist_pretrained"] = aasist_scores(load_aasist("AASIST"), W.astype(np.float32) / 32767)

    grp = np.array([g for g, _ in jobs])
    pth = np.array([p for _, p in jobs])
    res = {"n": {k: len(v) for k, v in sel.items()} | {"ref_genuine_2019": len(gen)},
           "note": "ASVspoof 5 eval flac_E_aa.tar 안의 코덱 미적용 발화. 기준값은 E9 진짜 손님(2019, 휴대폰→G.711) 하위 5%·1%",
           "detectors": {}}
    for tag, s in cm.items():
        ref = s[grp == "ref"]
        t5, t1 = np.quantile(ref, 0.05), np.quantile(ref, 0.01)
        d = {}
        for path in ("mobile", "relay"):
            b = s[(grp == "bonafide") & (pth == path)]
            b5 = np.quantile(b, 0.05)   # ASVspoof 5 진짜 음성으로 다시 잡은 기준값
            row = {"bonafide5_low_at_e9_thr": float(np.mean(b >= t5)),
                   "bonafide5_high_at_e9_thr": float(np.mean(b < t1))}
            for a in ATTACKS:
                x = s[(grp == a) & (pth == path)]
                row[a] = {"pass_e9_thr": float(np.mean(x >= t5)), "pass_bona5_thr": float(np.mean(x >= b5)),
                          "high_e9_thr": float(np.mean(x < t1))}
            d[path] = row
        res["detectors"][tag] = d
    save_json(res, RESULTS / "e12_unseen_attacks.json")
    for tag, d in res["detectors"].items():
        for path, row in d.items():
            print(f"{tag:17s} {path:6s} 진짜(ASVspoof5) 초록 {row['bonafide5_low_at_e9_thr']*100:5.1f}% | 일반요청 통과(E9 기준/재설정): "
                  + " ".join(f"{a} {row[a]['pass_e9_thr']*100:.1f}/{row[a]['pass_bona5_thr']*100:.1f}" for a in ATTACKS), flush=True)


if __name__ == "__main__":
    main()
