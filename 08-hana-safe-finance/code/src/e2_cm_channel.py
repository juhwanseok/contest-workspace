"""실험 2: 합성음 탐지기(AASIST, AASIST-L)가 전화 음질에서 얼마나 버티는가.

캐시(build_cm_cache.py)의 조건별 배열에 대해 EER과, 원음에서 정한 임계값을 그대로 썼을 때의
'가짜 통과율'(spoof가 진짜로 판정된 비율)과 '진짜 오탐율'(진짜가 가짜로 판정된 비율)을 잰다.
실제 서비스는 원음/전화 어느 쪽에서 임계값을 정하느냐에 따라 결과가 달라지므로 둘 다 보고한다.

사용법: python e2_cm_channel.py --cache cm_eval_main [--weights path --name tag]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from common import CACHE, RESULTS, aasist_scores, eer, load_aasist, save_json


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="cm_eval_main")
    ap.add_argument("--models", default="AASIST,AASIST-L")
    ap.add_argument("--weights", default=None, help="미세조정 가중치 경로(모델 1개일 때)")
    ap.add_argument("--tag", default="pretrained")
    ap.add_argument("--thr-from", default=None, help="운영 임계값을 가져올 e2 결과 json")
    a = ap.parse_args()

    d = CACHE / a.cache
    idx = json.loads((d / "index.json").read_text(encoding="utf-8"))["items"]
    lab = np.array([it["label"] == "bonafide" for it in idx])
    atk = np.array([it["attack"] for it in idx])
    conds = sorted(p.stem for p in d.glob("*.npy"))
    conds = ["clean"] + [c for c in conds if c != "clean"] if "clean" in conds else conds

    res = {"cache": a.cache, "n_bona": int(lab.sum()), "n_spoof": int((~lab).sum()), "models": {}}
    for name in a.models.split(","):
        m = load_aasist(name, weights=a.weights)
        key = f"{name}:{a.tag}"
        res["models"][key] = {}
        thr_clean = None
        for c in conds:
            sf_ = RESULTS / "scores" / f"e2_{a.cache}_{name}_{a.tag}_{c}.npy"
            if sf_.exists():  # 중단 후 재실행 시 이미 계산한 조건은 재사용
                s = np.load(sf_)
            else:
                X = np.load(d / f"{c}.npy").astype(np.float32) / 32767
                s = aasist_scores(m, X)
            e, thr = eer(s[lab], s[~lab])
            if c == "clean":
                thr_clean = thr
                if a.thr_from:  # 다른 평가셋(예: 본 평가)에서 정한 운영 임계값을 그대로 쓴다
                    prev = json.loads(Path(a.thr_from).read_text(encoding="utf-8"))
                    thr_clean = prev["models"][key]["clean"]["thr"]
            r = {
                "eer": e,
                "thr": thr,
                "thr_used": thr_clean,
                "spoof_pass@clean_thr": float(np.mean(s[~lab] >= thr_clean)),
                "bona_reject@clean_thr": float(np.mean(s[lab] < thr_clean)),
                "per_attack_eer": {k: eer(s[lab], s[atk == k])[0] for k in sorted(set(atk[~lab]))},
            }
            res["models"][key][c] = r
            (RESULTS / "scores").mkdir(parents=True, exist_ok=True)
            np.save(RESULTS / "scores" / f"e2_{a.cache}_{name}_{a.tag}_{c}.npy", s)
            print(f"{key:24s} {c:10s} EER {e * 100:6.2f}%  가짜통과@원음임계 {r['spoof_pass@clean_thr'] * 100:6.2f}%  "
                  f"진짜거절@원음임계 {r['bona_reject@clean_thr'] * 100:6.2f}%", flush=True)
    save_json(res, RESULTS / f"e2_{a.cache}_{a.tag}.json")


if __name__ == "__main__":
    main()
