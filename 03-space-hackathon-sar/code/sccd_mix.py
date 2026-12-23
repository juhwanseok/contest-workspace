"""기존 지도 + SCCD (+ 광학) 혼합 사용 효과를 실제 자료로 센다 (본선 발표 보강, 2026-11-20 — 제출 논문 이후 분석).

기존 지도 = 고정 기준값 '신호 닮음 정도 감소량 > 0.2'(DPM형). SCCD = q 0.05(최빈값 날씨 보정), 보조로 중앙값 보정.
칸을 세 등급으로 나눈다.
  A: 기존 지도도 표시 + SCCD도 '평소와 다른 변화'로 판정 → 우선 조사
  B: 기존 지도만 표시 (SCCD는 평소 범위 안) → 광학·현장 확인 대상
  C: 기존 지도 표시 없음
그리고 정답 자료(경북 Sentinel-2 dNBR, 튀르키예 EMS 판독)로 각 등급의 실제 피해 비율을 잰다.

  python sccd_mix.py → out_real/results_mix.json
"""
import json
import sys

import numpy as np
import rasterio

import sccd_real as R

KM2 = 0.0064


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    out = {}
    for case, cfg in R.CASES.items():
        pairs = R.load_pairs(cfg["data"]); keys = sorted(pairs)
        with rasterio.open(pairs[cfg["event"]]) as ref:
            M = {k: R.read_on_grid(pairs[k], ref) for k in keys}
            valid0 = np.all([np.isfinite(a) for a in M.values()], 0)
            pos, neg, bg, aoi = R.reference(case, ref, valid0)
        out[case] = {}
        for which in ("null", "event"):
            res, f = R.run_pair(M, valid0, keys, cfg[which], pos, neg, aoi)
            res_m, f_m = R.run_pair(M, valid0, keys, cfg[which], pos, neg, aoi, "median")
            v = f["v"]; old = f["dets"]["Δγ>0.2"]; sc = f["dets"]["SCCD q=0.05"]; sc_med = f_m["dets"]["SCCD q=0.05"]
            A = old & sc; B = old & ~sc; A2 = A & sc_med
            row = {"valid_cells": int(v.sum()), "old_cells": int(old.sum()), "old_km2": round(old.sum() * KM2, 1),
                   "A_cells": int(A.sum()), "A_km2": round(A.sum() * KM2, 1), "B_cells": int(B.sum()), "B_km2": round(B.sum() * KM2, 1),
                   "A_both_corrections": int(A2.sum()), "sccd_only_cells": int((sc & ~old).sum())}
            lab = (pos | neg) & v
            for name, msk in (("old", old), ("A", A), ("B", B), ("not_old", v & ~old)):
                m = msk & lab
                row[f"{name}_labeled"] = int(m.sum())
                row[f"{name}_damage_rate"] = round(float((msk & pos).sum() / max(m.sum(), 1)), 4)
            row["base_damage_rate"] = round(float((pos & v).sum() / max(lab.sum(), 1)), 4)
            out[case][which] = row
            print(case, which, row, flush=True)
    (R.OUT / "results_mix.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
