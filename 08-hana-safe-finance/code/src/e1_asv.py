"""실험 1: 화자 인증(ECAPA-TDNN)만으로 복제 음성을 막을 수 있는가 + 전화 음질에서는?

ASVspoof 2019 LA eval의 공식 ASV 프로토콜을 쓴다.
- 등록: 화자별 등록 발화(…asv.eval.{male,female}.trn.txt) 임베딩 평균
- 시험: target(본인 진짜) / nontarget(타인 진짜) / spoof(본인을 노린 합성·변환 음성)
- target vs nontarget로 EER 임계값을 잡고(일반적인 운영 방식), 그 임계값에서 spoof 통과율(SPF-FAR)을 잰다.
조건: clean, amrnb_12k(휴대폰). 등록 음성도 같은 채널을 거친다고 가정(전화로 등록).

산출: results/e1_asv.json, results/scores/e1_*.npz (E4에서 재사용)
사용법: python e1_asv.py --conds clean,amrnb_12k --max-per-key 4000
"""
from __future__ import annotations

import argparse
import random
from collections import defaultdict
from multiprocessing import Pool

import numpy as np

from common import LA, RESULTS, eer, ecapa_embed, load, load_ecapa, save_json
import channel


def read_asv_protocols():
    d = LA / "ASVspoof2019_LA_asv_protocols"
    enroll = {}
    for g in ("male", "female"):
        for line in (d / f"ASVspoof2019.LA.asv.eval.{g}.trn.txt").read_text().splitlines():
            spk, utts = line.split()
            enroll[spk] = utts.split(",")
    trials = []
    for line in (d / "ASVspoof2019.LA.asv.eval.gi.trl.txt").read_text().splitlines():
        t = line.split()
        trials.append({"spk": t[0], "utt": t[1], "attack": t[-2], "key": t[-1]})
    return enroll, trials


def proc(task):
    utt, cond = task
    return utt, channel.apply(load(utt), cond)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conds", default="clean,amrnb_12k")
    ap.add_argument("--max-per-key", type=int, default=4000, help="target/nontarget/spoof 각각 최대 시행 수")
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()

    enroll, trials = read_asv_protocols()
    keys = sorted({t["key"] for t in trials})
    print("trial keys:", {k: sum(t["key"] == k for t in trials) for k in keys}, flush=True)
    rng = random.Random(a.seed)
    by = defaultdict(list)
    for t in trials:
        by[t["key"]].append(t)
    sel = []
    for k, v in by.items():
        sel += rng.sample(v, min(a.max_per_key, len(v)))
    spks = sorted({t["spk"] for t in sel})
    print(f"selected {len(sel)} trials, {len(spks)} enrolled speakers", flush=True)

    model = load_ecapa()
    out = {"n": {k: sum(t["key"] == k for t in sel) for k in by}, "conds": {}}
    for cond in a.conds.split(","):
        need = sorted({u for s in spks for u in enroll[s]} | {t["utt"] for t in sel})
        with Pool(a.workers) as p:
            wav = dict(p.imap_unordered(proc, [(u, cond) for u in need], chunksize=16))
        E = dict(zip(need, ecapa_embed(model, [wav[u] for u in need])))
        cent = {}
        for s in spks:
            c = np.mean([E[u] for u in enroll[s]], axis=0)
            cent[s] = c / np.linalg.norm(c)
        sc = np.array([float(E[t["utt"]] @ cent[t["spk"]]) for t in sel])
        key = np.array([t["key"] for t in sel])
        atk = np.array([t["attack"] for t in sel])
        tar, non, spf = sc[key == "target"], sc[key == "nontarget"], sc[key == "spoof"]
        e, thr = eer(tar, non)
        r = {
            "eer_target_vs_nontarget": e,
            "threshold": thr,
            "nontarget_accept": float(np.mean(non >= thr)),
            "target_reject": float(np.mean(tar < thr)),
            "spoof_accept": float(np.mean(spf >= thr)),
            "spoof_accept_per_attack": {k: float(np.mean(sc[(key == "spoof") & (atk == k)] >= thr))
                                        for k in sorted(set(atk[key == "spoof"]))},
            "eer_target_vs_spoof": eer(tar, spf)[0],
        }
        out["conds"][cond] = r
        (RESULTS / "scores").mkdir(parents=True, exist_ok=True)
        np.savez(RESULTS / "scores" / f"e1_{cond}.npz", score=sc, key=key, attack=atk,
                 utt=np.array([t["utt"] for t in sel]), spk=np.array([t["spk"] for t in sel]))
        print(f"[{cond}] EER(본인vs타인) {e * 100:.2f}%  임계값 {thr:.3f}  "
              f"복제음성 통과 {r['spoof_accept'] * 100:.1f}%  타인 통과 {r['nontarget_accept'] * 100:.2f}%", flush=True)
        print("   공격별 통과율:", {k: round(v * 100, 1) for k, v in r["spoof_accept_per_attack"].items()}, flush=True)
    save_json(out, RESULTS / "e1_asv.json")


if __name__ == "__main__":
    main()
