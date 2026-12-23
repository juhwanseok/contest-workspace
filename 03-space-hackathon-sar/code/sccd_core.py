"""SCCD(통계적 코히어런스 변화 검정) 핵심 함수 — 시뮬레이션(sccd_sim.py)과 실데이터(sccd_real.py)가 공유한다.

검정 절차 (논문 2장 2)):
  0) z = atanh(c) 후 날짜 효과 보정: 각 쌍에서 (z − 재난 전 화소별 중앙값) 분포의 최빈값을 뺀다
  1) 재난 전 K쌍의 화소별 평균 μ, 표본분산 s² (자유도 d = K-1)
  2) limma(Smyth, 2004) 방식의 경험적 베이즈 조정:
       e = log s² − ψ(d/2) + log(d/2)            (log σ²의 불편 추정)
       공간 사전 평균 m = 고리 창(win×win − inner×inner)의 e 평균
       Var(e − m) − ψ′(d/2) = ψ′(d0/2)          → 사전 자유도 d0 추정
       s0² = exp(m + ψ(d0/2) − log(d0/2)),  s_M² = (d0·s0² + d·s²)/(d0 + d)
  3) t = (μ − z_co) / (s_M·√(1+1/K)),  자유도 d0 + d, 단측 p값
  4) Benjamini-Hochberg(또는 Benjamini-Yekutieli)로 FDR 통제
"""
import numpy as np
from scipy import ndimage, optimize, special, stats


def sample_coherence(gamma, looks, rng):
    """실제 코히어런스 gamma(배열)에서 looks개 복소 원형 가우시안 표본으로 만든 표본 코히어런스."""
    shape = np.shape(gamma) + (looks,)
    g = np.asarray(gamma)[..., None]
    n1 = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) / np.sqrt(2)
    n2 = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) / np.sqrt(2)
    s1, s2 = n1, g * n1 + np.sqrt(1 - g**2) * n2
    num = np.abs(np.sum(s1 * np.conj(s2), axis=-1))
    den = np.sqrt(np.sum(np.abs(s1) ** 2, axis=-1) * np.sum(np.abs(s2) ** 2, axis=-1))
    return num / den


def fisher_z(c):
    return np.arctanh(np.clip(c, 1e-4, 1 - 1e-4))


def nan_uniform_mean(a, size):
    """NaN을 제외한 이동 평균."""
    valid = np.isfinite(a)
    num = ndimage.uniform_filter(np.where(valid, a, 0.0), size=size, mode="reflect")
    den = ndimage.uniform_filter(valid.astype(float), size=size, mode="reflect")
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 1e-3, num / np.maximum(den, 1e-3), np.nan)   # 유효 화소가 거의 없는 창은 NaN


def trigamma_inverse(y):
    return optimize.brentq(lambda h: special.polygamma(1, h) - y, 1e-4, 1e6)


def ring_mean(a, win, inner):
    """win×win 창에서 가운데 inner×inner를 뺀 고리 영역의 NaN 제외 평균.
    중심 화소와 공간상관된 가까운 이웃을 빼므로, 잔차 e − m이 중심 화소의 표본잡음을 일부 지우는 편향이 없다."""
    valid = np.isfinite(a)
    x = np.where(valid, a, 0.0)
    w = valid.astype(float)
    s_out = ndimage.uniform_filter(x, win, mode="reflect") * win**2
    n_out = ndimage.uniform_filter(w, win, mode="reflect") * win**2
    s_in = ndimage.uniform_filter(x, inner, mode="reflect") * inner**2
    n_in = ndimage.uniform_filter(w, inner, mode="reflect") * inner**2
    n = n_out - n_in
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0.5, (s_out - s_in) / np.maximum(n, 1e-9), np.nan)


def moderated_variance(s2, d, win, inner=5, d0_fixed=None, fallback_d0=None):
    """limma 방식 조정 분산. 반환: s_M², 자유도(d0+d), d0, s0².
    E[(e − m)²] = Var(e) + Var(m) (고리 창이라 공분산 ≈ 0) 이므로 excess를 약간 과대추정 → d0 과소(보수적).
    d0_fixed: 추정 대신 쓸 d0 (검증용). fallback_d0: Var(e−m) ≤ ψ′(d/2)라 d0를 식별할 수 없을 때 쓸 값.
    기본값 None → d0 = d (화소 자체 분산과 공간 사전분산을 같은 비중으로). d0=∞(사전분산만)는 화소 분산이
    이질적일 때 FDR을 넘으므로(sccd_dinf.py: S2 0.060) 쓰지 않는다."""
    e = np.log(s2) - special.digamma(d / 2) + np.log(d / 2)
    m = ring_mean(e, win, inner)
    resid = (e - m)[np.isfinite(e - m)]
    excess = resid.var(ddof=1) - special.polygamma(1, d / 2)
    d0 = d0_fixed if d0_fixed is not None else (2 * trigamma_inverse(excess) if excess > 0 else (float(d) if fallback_d0 is None else fallback_d0))
    if np.isinf(d0):
        s0_2 = np.exp(m)
        return s0_2, 1e6, np.inf, s0_2
    s0_2 = np.exp(m + special.digamma(d0 / 2) - np.log(d0 / 2))
    return (d0 * s0_2 + d * s2) / (d0 + d), d0 + d, d0, s0_2


def histogram_mode(x, bin_width=0.01, smooth_bins=3):
    x = x[np.isfinite(x)]
    lo, hi = np.percentile(x, [0.5, 99.5])
    h, edges = np.histogram(x, bins=max(int((hi - lo) / bin_width), 10), range=(lo, hi))
    h = ndimage.gaussian_filter1d(h.astype(float), smooth_bins)
    i = int(np.argmax(h))
    return float((edges[i] + edges[i + 1]) / 2)


def remove_date_effect(pre, co, valid, method="mode"):
    """촬영일 공통 모드 제거 (z 공간). 반환: 보정된 zp (K,H,W), zc (H,W), 쌍별 오프셋.
    각 쌍의 z와 '재난 전 쌍들의 화소별 중앙값'의 차이 분포에서 최빈값을 오프셋으로 빼 준다.
    날씨로 장면 전체가 함께 오르내리는 효과를 없애되, 피해(한쪽으로만 치우친 감소)가 장면의 상당 부분을
    차지해도 최빈값은 비피해 화소의 차이를 따르므로 중앙값보다 피해 신호를 덜 깎는다."""
    zp, zc = fisher_z(pre), fisher_z(co)
    ref = np.nanmedian(zp, axis=0)
    est = histogram_mode if method == "mode" else (lambda x: float(np.nanmedian(x)))   # 'median'은 민감도 분석용
    offsets = [est((z - ref)[valid]) for z in list(zp) + [zc]]
    zp = np.stack([z - o for z, o in zip(zp, offsets[:-1])])
    return zp, zc - offsets[-1], offsets


def sccd(pre, co, win=15):
    """pre: (K,H,W) 재난 전 코히어런스, co: (H,W) 재난 포함쌍. 반환 dict(p, t, d0)."""
    return sccd_z(fisher_z(pre), fisher_z(co), win)


def pixel_zscore_z(zp, zc):
    """비교용 z-score (z 공간 입력)."""
    return (zp.mean(0) - zc) / zp.std(0, ddof=1)


def sccd_z(zp, zc, win=15, **mv):
    """z 공간 입력 버전. zp: (K,H,W), zc: (H,W)."""
    K = zp.shape[0]
    d = K - 1
    mu, s2 = zp.mean(0), np.maximum(zp.var(0, ddof=1), 1e-8)
    s_mod2, df, d0, _ = moderated_variance(s2, d, win, **mv)
    t = (mu - zc) / np.sqrt(s_mod2 * (1 + 1 / K))
    return {"p": stats.t.sf(t, df=df), "t": t, "d0": float(d0)}


def pixel_t_naive(pre, co):
    """비교용: 화소별 분산만 쓰는 예측구간 t검정 (분산 결합 없음)."""
    K = pre.shape[0]
    zp, zc = fisher_z(pre), fisher_z(co)
    t = (zp.mean(0) - zc) / (zp.std(0, ddof=1) * np.sqrt(1 + 1 / K))
    return {"p": stats.t.sf(t, df=K - 1), "t": t}


def pixel_zscore(pre, co):
    """비교용: 화소별 재난 전 평균·표준편차로 만든 z-score (고정 임계값 z>3, z>5 방식)."""
    zp, zc = fisher_z(pre), fisher_z(co)
    return (zp.mean(0) - zc) / zp.std(0, ddof=1)


def bh_mask(p, q, dependent=False):
    """Benjamini-Hochberg (dependent=True면 Benjamini-Yekutieli). 반환: 판정 마스크, p 임계값."""
    v = p[np.isfinite(p)]
    ps = np.sort(v)
    m = ps.size
    c = np.sum(1 / np.arange(1, m + 1)) if dependent else 1.0
    ok = ps <= q * np.arange(1, m + 1) / (m * c)
    thr = ps[ok].max() if ok.any() else 0.0
    return np.isfinite(p) & (p <= thr), float(thr)
