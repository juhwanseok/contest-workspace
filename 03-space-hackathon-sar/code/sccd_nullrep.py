"""재난 없던 기간 반복 검정 (본선 발표 보강, 2026-11-20 추가 — 제출 논문 이후 실험).

논문은 지역마다 재난 직전 무재난 쌍 1개만 검정했다. 같은 스택에서 재난 이전의 다른 12일 쌍들도
'재난 없던 기간'으로 보고, 그 쌍보다 앞선 쌍(최대 6쌍, 최소 3쌍)을 평소 범위로 써서 똑같이 검정한다.
설정은 논문과 같다(80 m 칸, 최빈값 날씨 보정, 고리 창 7×7, q = 0.05, d₀ 추정 불가 시 d₀ = d).

  python sccd_nullrep.py   → out_real/results_nullrep.json
"""
import json
import sys

import numpy as np
import rasterio

import sccd_real as R

MIN_PRE = 3


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    out = {}
    for case, cfg in R.CASES.items():
        pairs = R.load_pairs(cfg["data"]); keys = sorted(pairs)
        with rasterio.open(pairs[cfg["event"]]) as ref:
            M = {k: R.read_on_grid(pairs[k], ref) for k in keys}
            valid0 = np.all([np.isfinite(a) for a in M.values()], 0)
            pos, neg, bg, aoi = R.reference(case, ref, valid0)
        rows = []
        for co in keys:
            if co[1] > cfg["event"][0]:          # 재난 쌍과 그 이후는 제외
                continue
            n_pre = len([k for k in keys if k[1] <= co[0]][-R.K:])
            if n_pre < MIN_PRE:
                continue
            res, _ = R.run_pair(M, valid0, keys, co, pos, neg, aoi)
            det = res["detections"]
            row = {"pair": f"{co[0]}–{co[1]}", "K": n_pre, "n_cells": res["n_cells"], "d0": res["d0"],
                   "date_offset": res["date_offsets"][-1], "in_paper": co == cfg["null"],
                   **{k: det[k]["n"] for k in ("SCCD q=0.05", "SCCD q=0.10", "화소별 t+BH q=0.05", "z>3", "z>5", "Δγ>0.2", "Δγ>0.3")}}
            rows.append(row)
            print(case, row, flush=True)
        out[case] = {"pairs_all": [f"{a}–{b}" for a, b in keys], "null_tests": rows}
    (R.OUT / "results_nullrep.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
