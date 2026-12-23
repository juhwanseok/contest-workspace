"""d0 민감도 분석 (본선 발표 부록 A6, 2026-11-12 추가 — 제출 논문 이후 실험).

질문: "d0를 식별할 수 없을 때 d0 = d로 둔 규칙은 결과를 보고 고른 것 아닌가?"
→ d0를 d/2 ~ ∞로 바꿔 가며 (1) 시뮬레이션 실현 FDR·탐지율, (2) 실데이터 판정 수를 잰다.

  python sccd_d0sens.py sim    # 시뮬레이션 S1·S2·S3, d0 고정값별 30회 반복 → out/results_d0sens_sim.json
  python sccd_d0sens.py real   # 실데이터 4개 검정, d0 식별 불가 시 쓰는 값(fallback)별 → out_real/results_d0sens_real.json

두 모드를 따로 실행한다: sccd_real을 import하면 고리 창 안쪽 크기 기본값이 실데이터 설정(3)으로 바뀌어
시뮬레이션 설정(5)과 섞이기 때문이다.
"""
import json
import sys

import numpy as np

MULTS = [0.5, 1.0, 2.0, 4.0, 8.0, np.inf]       # d0 = 배수 × d (d = K − 1)


def lab(m):
    return "inf" if np.isinf(m) else f"{m:g}d"


def run_sim():
    import sccd_sim as S
    from sccd_core import bh_mask, remove_date_effect, sccd_z
    rng = np.random.default_rng(S.SEED + 7)
    d = S.K - 1
    out = {}
    for name, sc in S.SCENARIOS.items():
        # 같은 장면 30개를 모든 d0 설정에 공통으로 쓴다 (설정 간 차이가 장면 차이에서 오지 않게)
        scenes = []
        for _ in range(S.N_MC):
            cls, base, sigma, damage = S.make_scene(rng, sc["hetero"])
            pre, co = S.observe(base, sigma, damage, rng, sc["corr"])
            zp, zc, _ = remove_date_effect(pre, co, np.ones(co.shape, bool))
            scenes.append((zp, zc, damage))
        settings = {"estimated": {}} | {lab(m): {"d0_fixed": m * d} for m in MULTS}
        out[name] = {}
        for key, mv in settings.items():
            fdr, rec, d0s = [], [], []
            for zp, zc, damage in scenes:
                r = sccd_z(zp, zc, **mv)
                c = S.confusion(bh_mask(r["p"], S.Q)[0], damage)
                fdr.append(c["fdr"]); rec.append(c["recall"]); d0s.append(r["d0"])
            out[name][key] = dict(fdr_mean=float(np.mean(fdr)), fdr_max=float(np.max(fdr)),
                                  recall=float(np.mean(rec)), d0_median=float(np.median(d0s)))
            print(name, key, {a: round(b, 4) for a, b in out[name][key].items()}, flush=True)
    out["_meta"] = dict(K=S.K, d=d, q=S.Q, n_mc=S.N_MC, seed=S.SEED + 7, mults=[lab(m) for m in MULTS])
    (S.OUT / "results_d0sens_sim.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


def run_real():
    import rasterio
    import sccd_real as R
    out = {}
    for case, cfg in R.CASES.items():
        pairs = R.load_pairs(cfg["data"]); keys = sorted(pairs)
        with rasterio.open(pairs[cfg["event"]]) as ref:
            M = {k: R.read_on_grid(pairs[k], ref) for k in keys}
            valid0 = np.all([np.isfinite(a) for a in M.values()], 0)
            pos, neg, bg, aoi = R.reference(case, ref, valid0)
        out[case] = {}
        for which in ("null", "event"):
            co = cfg[which]
            k_used = len([k for k in keys if k[1] <= co[0]][-R.K:])
            d = k_used - 1
            out[case][which] = {"K": k_used}
            for m in MULTS:
                res, _ = R.run_pair(M, valid0, keys, co, pos, neg, aoi, fallback_d0=m * d)
                det = res["detections"]
                row = {"d0_used": res["d0"], "n_q05": det["SCCD q=0.05"]["n"], "n_q10": det["SCCD q=0.10"]["n"]}
                if case == "turkiye" and which == "event":
                    row |= {"pos_rate": det["SCCD q=0.05"]["pos_rate"], "neg_rate": det["SCCD q=0.05"]["neg_rate"]}
                out[case][which][lab(m)] = row
                print(case, which, lab(m), row, flush=True)
    (R.OUT / "results_d0sens_real.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    {"sim": run_sim, "real": run_real}[sys.argv[1]]()
