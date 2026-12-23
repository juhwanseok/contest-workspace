"""d0=∞(공간 사전분산만 사용) 영역의 FDR 검증 (심사 FEA-01).
실데이터 4개 검정이 모두 d0=∞였으므로, 같은 조건을 시뮬레이션에서 재현해 실현 FDR을 잰다.
  - 강제: S1·S2·S3 장면에서 d0=∞로 고정
  - 자연: 시간 변동 σ가 공간적으로 완만히 변하는 장면(SMOOTH) — 실데이터처럼 d0=∞가 저절로 추정되는지 확인
출력: out/results_dinf.json
"""
import json

import numpy as np
from scipy import ndimage

import sccd_sim as S
from sccd_core import bh_mask, remove_date_effect, sccd_z

rng = np.random.default_rng(S.SEED + 1)


def smooth_scene(rng):
    """토지피복 띠 대신 σ가 수십 화소 규모로 완만히 변하는 장면 (σ 범위 약 0.02~0.15)."""
    cls, base, _, damage = S.make_scene(rng, 0.0)
    f = ndimage.gaussian_filter(rng.standard_normal((S.N, S.N)), 25)
    f = (f - f.mean()) / f.std()
    sigma = 0.06 * np.exp(0.5 * f)
    return cls, base, sigma, damage


def run(scene, corr, **mv):
    fdr, rec, d0s = [], [], []
    for _ in range(S.N_MC):
        cls, base, sigma, damage = scene(rng)
        pre, co = S.observe(base, sigma, damage, rng, corr)
        zp, zc, _ = remove_date_effect(pre, co, np.ones(co.shape, bool))
        r = sccd_z(zp, zc, **mv)
        c = S.confusion(bh_mask(r["p"], S.Q)[0], damage)
        fdr.append(c["fdr"]); rec.append(c["recall"]); d0s.append(r["d0"])
    return dict(fdr_mean=float(np.mean(fdr)), fdr_max=float(np.max(fdr)), recall=float(np.mean(rec)),
                d0_median=float(np.median(d0s)), d0_inf_share=float(np.mean(np.isinf(d0s))))


if __name__ == "__main__":
    out = {}
    for name, sc in S.SCENARIOS.items():
        for lab, d0 in (("inf", np.inf), ("d", 5.0)):
            out[f"{name}_forced_{lab}"] = run(lambda g, h=sc["hetero"]: S.make_scene(g, h), sc["corr"], d0_fixed=d0)
    out["SMOOTH_natural"] = run(smooth_scene, 0.0)
    out["SMOOTH_corr2_natural"] = run(smooth_scene, 2.0)
    (S.OUT / "results_dinf.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    for k, v in out.items():
        print(k, {a: round(b, 4) for a, b in v.items()})
