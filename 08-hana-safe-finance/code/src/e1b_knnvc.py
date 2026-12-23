"""실험 1b: 공개 음성 변환(kNN-VC)으로 만든 '요즘 방식' 변조 음성이 화자 인증을 통과하는가.

시나리오: 사기범이 유튜브·음성메시지 등에서 피해자 목소리 N초를 구한 뒤,
자기 목소리로 말하면서 실시간으로 피해자 목소리로 바꿔 증권사에 전화한다.
- 피해자: ASVspoof 2019 LA eval 등록 화자 중 남녀 각 10명
- 참조 길이: 5, 10, 30, 60초 (피해자의 등록에 쓰지 않은 진짜 발화를 이어 붙임)
- 공격자 발화: train/dev 화자의 진짜 발화 (피해자와 다른 사람)
- 평가: E1과 같은 등록 임베딩·임계값으로 '본인 통과율'을 잰다. 합성음 탐지는 build_cm_cache.py --list 로 별도 평가.

사용법: python e1b_knnvc.py --n-victims 20 --n-src 15 --refs 5,10,30,60
산출: raw/clones/knnvc/*.wav, results/e1b_knnvc.json, raw/clones/knnvc_list.json
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict

import numpy as np
import soundfile as sf
import torch

from common import RAW, RESULTS, ecapa_embed, load, load_ecapa, read_cm_protocol, save_json
from e1_asv import read_asv_protocols
import channel

SR = 16000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-victims", type=int, default=20)
    ap.add_argument("--n-src", type=int, default=15)
    ap.add_argument("--refs", default="5,10,30,60")
    ap.add_argument("--conds", default="clean,amrnb_12k")
    ap.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    refs = [int(r) for r in a.refs.split(",")]

    enroll, _ = read_asv_protocols()
    ev = read_cm_protocol("eval")
    bona_by_spk = defaultdict(list)
    for spk, utt, _, lab in ev:
        if lab == "bonafide":
            bona_by_spk[spk].append(utt)
    # 성별: 등록 파일명으로 구분
    gender = {}
    d = RAW / "asvspoof2019" / "LA" / "ASVspoof2019_LA_asv_protocols"
    for g in ("male", "female"):
        for line in (d / f"ASVspoof2019.LA.asv.eval.{g}.trn.txt").read_text().splitlines():
            gender[line.split()[0]] = g
    victims = []
    for g in ("male", "female"):
        cands = sorted(s for s in enroll if gender[s] == g)
        victims += rng.sample(cands, a.n_victims // 2)

    src_rows = [r for r in read_cm_protocol("train") + read_cm_protocol("dev") if r[3] == "bonafide"]

    torch.hub.set_dir(str(RAW / "models" / "hub"))
    vc = torch.hub.load("bshall/knn-vc", "knn_vc", prematched=True, trust_repo=True, pretrained=True, device="cuda")

    outdir = RAW / "clones" / "knnvc"
    outdir.mkdir(parents=True, exist_ok=True)
    items, list_items = [], []
    for v in victims:
        pool = [u for u in bona_by_spk[v] if u not in set(enroll[v])]
        rng.shuffle(pool)
        # 참조 음성: 같은 순서로 이어 붙여 긴 참조가 짧은 참조를 포함하게 한다
        ref_wav, used = [], 0
        for u in pool:
            ref_wav.append(load(u))
            used += 1
            if sum(len(w) for w in ref_wav) >= max(refs) * SR:
                break
        ref_all = np.concatenate(ref_wav)
        test_bona = pool[used:used + 15]  # 같은 피해자의 진짜 발화(합성음 탐지 평가용 대조군)
        for u in test_bona:
            list_items.append({"spk": v, "utt": u, "attack": "-", "label": "bonafide"})
        srcs = rng.sample(src_rows, a.n_src)
        for R in refs:
            ref = torch.from_numpy(ref_all[: R * SR]).float()
            mset = vc.get_matching_set([ref], vad_trigger_level=0)
            for _, su, _, _ in srcs:
                q = vc.get_features(torch.from_numpy(load(su)).float(), vad_trigger_level=0)
                y = vc.match(q, mset, topk=4).numpy().astype(np.float32)
                y = np.clip(y, -1, 1)
                f = outdir / f"{v}_{R:02d}s_{su}.wav"
                sf.write(f, y, SR, subtype="PCM_16")
                rel = str(f.relative_to(RAW.parent)).replace("\\", "/")
                items.append({"victim": v, "ref_sec": R, "src": su, "path": rel})
                list_items.append({"spk": v, "utt": rel, "attack": f"kNNVC-{R:02d}s", "label": "spoof"})
        print(f"victim {v} ({gender[v]}) done, ref pool {len(ref_all) / SR:.0f}s", flush=True)
    save_json({"items": list_items}, RAW / "clones" / "knnvc_list.json")

    # 화자 인증 평가: E1과 같은 방식(등록 평균 임베딩, E1의 조건별 임계값)
    e1 = json.loads((RESULTS / "e1_asv.json").read_text(encoding="utf-8"))
    ecapa = load_ecapa()
    res = {"victims": victims, "refs": refs, "n_src": a.n_src, "conds": {}}
    for cond in a.conds.split(","):
        thr = e1["conds"][cond]["threshold"]
        cent = {}
        for v in victims:
            emb = ecapa_embed(ecapa, [channel.apply(load(u), cond) for u in enroll[v]])
            c = emb.mean(0)
            cent[v] = c / np.linalg.norm(c)
        waves = [channel.apply(load(it["path"]), cond) for it in items]
        emb = ecapa_embed(ecapa, waves)
        sc = np.array([float(e @ cent[it["victim"]]) for e, it in zip(emb, items)])
        per = {}
        for R in refs:
            m = np.array([it["ref_sec"] == R for it in items])
            per[f"{R}s"] = {"accept": float(np.mean(sc[m] >= thr)), "mean_score": float(sc[m].mean())}
        res["conds"][cond] = {"threshold": thr, "per_ref": per}
        print(f"[{cond}] 임계값 {thr:.3f} 변조음성 본인 통과율:",
              {k: f"{v['accept'] * 100:.1f}%" for k, v in per.items()}, flush=True)
        np.save(RESULTS / "scores" / f"e1b_asv_{cond}.npy", sc)
    save_json(res, RESULTS / "e1b_knnvc.json")


if __name__ == "__main__":
    main()
