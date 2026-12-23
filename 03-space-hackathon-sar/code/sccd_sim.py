"""통계적 코히어런스 변화 검정(SCCD) 시뮬레이션 실험 (r02 개정).

시나리오
  S1 동질   : 토지피복 안에서 시간 변동 σ가 모두 같음
  S2 이질   : 화소마다 σ가 다름 (σ = 토지피복 σ × 로그정규, sdlog 0.5) — 현실적 기본 장면
  S3 이질+공간상관 : S2에 공간적으로 상관된 시간 변동(가우시안 평활, 상관길이 약 2화소)을 더함
비교 방법
  B1 단일쌍 차분(DPM 방식) / B2 스택평균 차분 / B3 화소별 z-score(z>3) / 화소별 t(분산 결합 없음) / 제안 SCCD(BH)
재현: python sccd_sim.py   (시드 고정, 결과 out/)
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy import ndimage

from sccd_core import bh_mask, fisher_z, pixel_t_naive, pixel_zscore_z, remove_date_effect, sample_coherence, sccd_z

plt.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]  # 한글 + 그리스 문자 대체
plt.rcParams["font.size"] = 15
plt.rcParams["axes.unicode_minus"] = False

OUT = Path(__file__).parent / "out"
OUT.mkdir(exist_ok=True)
SEED = 20261105
RNG = np.random.default_rng(SEED)

L, K, N, Q = 25, 6, 256, 0.05
N_MC = 30                                   # 시나리오별 반복 횟수
CLASSES = {"도심": (0.80, 0.04), "농경지": (0.40, 0.12), "산림": (0.20, 0.08), "수체": (0.03, 0.01)}
COLS = {"수체": 0, "산림": 1, "농경지": 2, "도심": 3}   # 열 띠 위치: 왼쪽부터 수체·산림·농경지·도심
DAMAGE_BLOCKS = [(30, 200, 30, 25), (110, 215, 20, 30), (190, 196, 35, 20), (60, 140, 18, 18), (170, 150, 22, 16)]
SCENARIOS = {"S1": dict(hetero=0.0, corr=0.0), "S2": dict(hetero=0.5, corr=0.0), "S3": dict(hetero=0.5, corr=2.0)}


def make_scene(rng, hetero):
    cls = np.zeros((N, N), int)
    for name, k in COLS.items():
        cls[:, k * N // 4:(k + 1) * N // 4] = list(CLASSES).index(name)
    base = np.zeros((N, N)); sigma = np.zeros((N, N))
    for k, (name, (m, s)) in enumerate(CLASSES.items()):
        idx = cls == k
        base[idx] = np.clip(m + 0.05 * rng.standard_normal(idx.sum()), 0.01, 0.95)
        sigma[idx] = s * np.exp(hetero * rng.standard_normal(idx.sum()) - hetero**2 / 2)
    damage = np.zeros((N, N), bool)
    for r0, c0, h, w in DAMAGE_BLOCKS:
        damage[r0:r0 + h, c0:c0 + w] = True
    return cls, base, sigma, damage


def fluct(rng, corr):
    """시간 변동 잡음 (corr>0이면 공간상관, 분산 1로 정규화)."""
    e = rng.standard_normal((N, N))
    if corr > 0:
        e = ndimage.gaussian_filter(e, corr)
        e /= e.std()
    return e


def observe(base, sigma, damage, rng, corr, damage_factor=0.35):
    pre = [sample_coherence(np.clip(base + sigma * fluct(rng, corr), 0.01, 0.97), L, rng) for _ in range(K)]
    g = np.clip(base + sigma * fluct(rng, corr), 0.01, 0.97)
    co = sample_coherence(np.where(damage, g * damage_factor, g), L, rng)
    return np.stack(pre), co


def confusion(pred, truth):
    tp = int((pred & truth).sum()); fp = int((pred & ~truth).sum()); fn = int((~pred & truth).sum())
    return dict(tp=tp, fp=fp, recall=tp / max(tp + fn, 1), fdr=fp / max(tp + fp, 1))


def oracle_recall(score, truth, target_fdr):
    """정답을 보고 임계값을 골라 FDR ≤ target을 만족하는 최대 탐지율 (기준선에 가장 유리한 설정)."""
    order = np.argsort(-score.ravel()); y = truth.ravel()[order]
    tp = np.cumsum(y); fp = np.cumsum(~y)
    ok = fp / np.maximum(tp + fp, 1) <= target_fdr
    return float(tp[ok].max() / y.sum()) if ok.any() else 0.0


def roc_auc(score, truth):
    s = score.ravel(); y = truth.ravel()[np.argsort(-s)]
    tpr = np.cumsum(y) / y.sum(); fpr = np.cumsum(~y) / (~y).sum()
    return float(np.trapezoid(tpr, fpr))


def evaluate(pre, co, cls, damage):
    zp, zc, _ = remove_date_effect(pre, co, np.ones(co.shape, bool))   # 실데이터와 같은 전처리 (z 공간)
    r = sccd_z(zp, zc)
    pred, _ = bh_mask(r["p"], Q)
    c = confusion(pred, damage)
    zs = pixel_zscore_z(zp, zc)
    cp, cc = np.tanh(zp), np.tanh(zc)
    nv = pixel_t_naive(cp, cc)
    scores = {"B1": cp[-1] - cc, "B2": cp.mean(0) - cc, "B3": zs, "SCCD": r["t"]}
    urban_ok = (cls == 0) & ~damage
    return {
        "d0": r["d0"], "sccd": c,
        "sccd_fp_by_class": {n: int((pred & ~damage & (cls == k)).sum()) for k, n in enumerate(CLASSES)},
        "urban_null_rate_p001": float((r["p"][urban_ok] < 0.001).mean()),       # 명목 0.001과 비교 (보정 점검)
        "b3_z3": confusion(zs > 3, damage), "b3_z5": confusion(zs > 5, damage),
        "naive_t_bh": confusion(bh_mask(nv["p"], Q)[0], damage),
        "oracle_recall_at_sccd_fdr": {k: oracle_recall(v, damage, c["fdr"]) for k, v in scores.items() if k != "SCCD"},
        "oracle_recall_at_nominal_q": {k: oracle_recall(v, damage, Q) for k, v in scores.items()},
        "auc": {k: roc_auc(v, damage) for k, v in scores.items()},
    }, pred, scores


# ── 실험 1: 추정량 편향·산포 ───────────────────────────────────────────────
def exp_estimator():
    gammas = np.linspace(0, 0.95, 20); res = {}
    for looks in (9, 25, 49):
        est = sample_coherence(np.repeat(gammas[:, None], 4000, axis=1), looks, RNG)
        res[looks] = dict(mean=est.mean(1), std=est.std(1), zstd=fisher_z(est).std(1))
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.6))
    for looks, r in res.items():
        ax[0].plot(gammas, r["mean"], label=f"L={looks}")
        ax[1].plot(gammas, r["std"], label=f"|γ̂|, L={looks}")
        ax[1].plot(gammas, r["zstd"], "--", label=f"z, L={looks}")
    ax[0].plot(gammas, gammas, "k:", label="실제값")
    ax[0].set(xlabel="실제 코히어런스 γ", ylabel="표본 코히어런스 평균", title="(a) 추정량 편향")
    ax[1].set(xlabel="실제 코히어런스 γ", ylabel="표준편차", title="(b) 산포: |γ̂| 대 Fisher z")
    ax[0].legend(fontsize=9); ax[1].legend(fontsize=8, ncol=2)
    fig.tight_layout(); fig.savefig(OUT / "fig_estimator.png", dpi=220); plt.close(fig)
    return {f"L{l}": {"bias_at_gamma0": float(r["mean"][0]), "zstd_range": [float(r["zstd"].min()), float(r["zstd"].max())]}
            for l, r in res.items()}


# ── 실험 2: 시나리오별 반복 비교 ───────────────────────────────────────────
def exp_scenarios():
    summary, example = {}, None
    for name, cfg in SCENARIOS.items():
        runs = []
        for i in range(N_MC):
            cls, base, sigma, damage = make_scene(RNG, cfg["hetero"])
            pre, co = observe(base, sigma, damage, RNG, cfg["corr"])
            ev, pred, scores = evaluate(pre, co, cls, damage)
            runs.append(ev)
            if name == "S2" and i == 0:
                example = (cls, damage, pre, co, pred, scores, ev)
        agg = lambda f: [f(r) for r in runs]
        summary[name] = {
            "d0_median": float(np.median(agg(lambda r: r["d0"]))),
            "sccd_recall_mean": float(np.mean(agg(lambda r: r["sccd"]["recall"]))),
            "sccd_fdr_mean": float(np.mean(agg(lambda r: r["sccd"]["fdr"]))),
            "sccd_fdr_p95": float(np.quantile(agg(lambda r: r["sccd"]["fdr"]), 0.95)),
            "sccd_fdr_max": float(np.max(agg(lambda r: r["sccd"]["fdr"]))),
            "urban_null_rate_p001_mean": float(np.mean(agg(lambda r: r["urban_null_rate_p001"]))),
            "naive_t_recall_mean": float(np.mean(agg(lambda r: r["naive_t_bh"]["recall"]))),
            "b3_z3": {k: float(np.mean(agg(lambda r: r["b3_z3"][k]))) for k in ("recall", "fdr")},
            "b3_z5": {k: float(np.mean(agg(lambda r: r["b3_z5"][k]))) for k in ("recall", "fdr")},
            "oracle_recall_at_sccd_fdr_mean": {k: float(np.mean(agg(lambda r: r["oracle_recall_at_sccd_fdr"][k]))) for k in ("B1", "B2", "B3")},
            "oracle_recall_at_nominal_q_mean": {k: float(np.mean(agg(lambda r: r["oracle_recall_at_nominal_q"][k]))) for k in ("B1", "B2", "B3", "SCCD")},
            "auc_mean": {k: float(np.mean(agg(lambda r: r["auc"][k]))) for k in ("B1", "B2", "B3", "SCCD")},
        }
        print(name, json.dumps(summary[name], ensure_ascii=False))
    return summary, example


def fig_scene(example):
    cls, damage, pre, co, pred, scores, ev = example
    urban_ok = (cls == 0) & ~damage
    # 기준선 판정: B2는 '도심 비피해 화소 99백분위'로 사후 튜닝, B3는 문헌의 고정 임계값 z>3
    b2 = scores["B2"] > np.quantile(scores["B2"][urban_ok], 0.99)
    b3 = scores["B3"] > 3
    fig, ax = plt.subplots(1, 4, figsize=(13, 4.6))
    panels = [(damage, "(a) 실제 피해 영역"),
              (b2, f"(b) B2 스택평균 차분\n오경보 {int((b2 & ~damage).sum())}화소"),
              (b3, f"(c) B3 z-score (z>3)\n오경보 {int((b3 & ~damage).sum())}화소"),
              (pred, f"(d) 제안 SCCD (q=0.05)\n오경보 {ev['sccd']['fp']}화소")]
    for a, (img, title) in zip(ax, panels):
        a.imshow(img, cmap="gray", interpolation="nearest"); a.set_title(title, fontsize=16)
        a.set_xticks([]); a.set_yticks([])
        for x in (N // 4, N // 2, 3 * N // 4):
            a.axvline(x - 0.5, color="tab:orange", lw=0.7)
    for lab, x in zip(("수체", "산림", "농경지", "도심"), (N // 8, 3 * N // 8, 5 * N // 8, 7 * N // 8)):
        ax[0].text(x, N + 14, lab, ha="center", va="top", fontsize=15)
    fig.text(0.5, 0.01, "흰색 = 피해 판정 화소, 주황 선 = 토지피복 경계", ha="center", fontsize=15)
    fig.tight_layout(rect=(0, 0.06, 1, 1)); fig.savefig(OUT / "fig_scene.png", dpi=220); plt.close(fig)


def exp_fdr_and_sensitivity():
    qs = (0.01, 0.05, 0.10); real = {q: [] for q in qs}
    for _ in range(N_MC):
        cls, base, sigma, damage = make_scene(RNG, SCENARIOS["S2"]["hetero"])
        pre, co = observe(base, sigma, damage, RNG, 0.0)
        zp, zc, _ = remove_date_effect(pre, co, np.ones(co.shape, bool))
        p = sccd_z(zp, zc)["p"]
        for q in qs:
            real[q].append(confusion(bh_mask(p, q)[0], damage)["fdr"])
    factors = (0.2, 0.35, 0.5, 0.65, 0.8); sens = {}
    for f in factors:
        rec = []
        for _ in range(10):
            cls, base, sigma, damage = make_scene(RNG, SCENARIOS["S2"]["hetero"])
            pre, co = observe(base, sigma, damage, RNG, 0.0, damage_factor=f)
            urban_dmg = damage & (cls == 0)
            zp, zc, _ = remove_date_effect(pre, co, np.ones(co.shape, bool))
            pred = bh_mask(sccd_z(zp, zc)["p"], Q)[0]
            rec.append((pred & urban_dmg).sum() / urban_dmg.sum())
        sens[str(f)] = float(np.mean(rec))
    fig, ax = plt.subplots(1, 2, figsize=(9, 3.6))
    ax[0].boxplot([real[q] for q in qs], tick_labels=[str(q) for q in qs])
    ax[0].plot([1, 2, 3], qs, "r_", ms=30, mew=2, label="목표 q")
    ax[0].set(xlabel="목표 FDR q", ylabel="실현 FDR", title=f"(a) FDR 통제 ({N_MC}회 반복, S2)"); ax[0].legend()
    ax[1].plot([float(f) for f in factors], [sens[str(f)] for f in factors], "o-")
    ax[1].set(xlabel="피해 시 코히어런스 감소 배율 (작을수록 큰 피해)", ylabel="도심 피해 탐지율", title="(b) 피해 강도별 탐지율 (q=0.05)", ylim=(0, 1))
    fig.tight_layout(); fig.savefig(OUT / "fig_fdr.png", dpi=220); plt.close(fig)
    out = {str(q): dict(mean=float(np.mean(real[q])), p95=float(np.quantile(real[q], 0.95)), max=float(np.max(real[q]))) for q in qs}
    return out, sens


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    result = {"params": {"L": L, "K": K, "N": N, "Q": Q, "N_MC": N_MC, "classes": CLASSES, "scenarios": SCENARIOS,
                         "base_spatial_noise_sd": 0.05, "damage_factor": 0.35, "seed": SEED}}
    result["estimator"] = exp_estimator()
    result["scenarios"], example = exp_scenarios()
    fig_scene(example)
    result["example_S2"] = {k: v for k, v in example[6].items()}
    result["fdr_control_S2"], result["sensitivity_urban_recall_S2"] = exp_fdr_and_sensitivity()
    (OUT / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("fdr_control_S2", "sensitivity_urban_recall_S2")}, ensure_ascii=False))
