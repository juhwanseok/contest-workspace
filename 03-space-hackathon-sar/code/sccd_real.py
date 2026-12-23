"""Sentinel-1 실데이터 SCCD 적용 (r03 개정) — 두 사례를 같은 설정으로 처리한다.

  gyeongbuk : 2025-03 경북 산불. 재난쌍 03-21→04-02, 무재난 쌍 02-25→03-09.
              기준: Sentinel-2 dNBR ≥ 0.27 연소 / < 0.1 비연소 (s2_dnbr.py 산출)
  turkiye   : 2023-02-06 튀르키예 지진(안타키아). 재난쌍 02-03→02-15, 무재난 쌍 01-22→02-03.
              기준: Copernicus EMS EMSR648 AOI11 건물 피해 판독(MONIT01, 2023-02-07·09 영상) — Damaged·Destroyed 피해 / No visible damage 무피해
공통 설정: 재난 전 6쌍(K=6), 40 m 코히어런스를 2×2 비중첩 평균한 80 m 격자, 사전분산 고리 창 7×7(가운데 3×3 제외), q=0.05
비교: 화소별 z-score(z>3, z>5) / 코히어런스 감소량(Δγ>0.2, 0.3)
재현: .venv/Scripts/python sccd_real.py
"""
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.warp import Resampling, reproject, transform as warp_transform, transform_geom
from scipy import ndimage, stats

import sccd_core
from sccd_core import bh_mask, pixel_zscore_z, remove_date_effect, sccd_z

plt.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]  # 한글 + 그리스 문자 대체
plt.rcParams["font.size"] = 16
plt.rcParams["axes.unicode_minus"] = False

HERE = Path(__file__).parent
OUT = HERE / "out_real"
OUT.mkdir(exist_ok=True)
K, BLOCK, WIN, INNER, Q = 6, 2, 7, 3, 0.05
MIN_PRE_COH = 0.3          # 재난 전 평균 코히어런스가 이보다 낮은 상시 비상관 지역(수면 등)은 분석에서 제외
EDGE_CELLS = 3             # 유효 영역 경계에서 이 격자 수(=240 m) 이내는 제외 (블록 평균·고리 창이 반쪽만 채워지는 가장자리)
EMS = HERE / "ref_emsr648" / "EMSR648_AOI11_GRA_MONIT01_r1_RTP01_v2_vector"
CASES = {
    "gyeongbuk": dict(data=HERE / "data", event=("20250321", "20250402"), null=("20250225", "20250309")),
    "turkiye": dict(data=HERE / "data_turkiye", event=("20230203", "20230215"), null=("20230122", "20230203")),
}
sccd_core.moderated_variance.__defaults__ = (INNER, None, None)       # 고리 창 안쪽 크기를 실데이터 설정으로


def load_pairs(folder):
    pairs = {}
    for tif in sorted(Path(folder).rglob("*corr*.tif")):
        m = re.search(r"(\d{8})_(\d{8})", tif.parent.name + tif.name)
        if m:
            pairs[(m.group(1), m.group(2))] = tif
    return pairs


def read_on_grid(path, ref):
    with rasterio.open(path) as src:
        out = np.full((ref.height, ref.width), np.nan, np.float32)
        reproject(rasterio.band(src, 1), out, src_transform=src.transform, src_crs=src.crs,
                  dst_transform=ref.transform, dst_crs=ref.crs, resampling=Resampling.bilinear,
                  src_nodata=src.nodata if src.nodata is not None else 0, dst_nodata=np.nan)
    out[(out <= 0) | (out > 1)] = np.nan
    return out


def block(a, b=BLOCK, minfrac=0.5, how="mean"):
    H, W = (a.shape[0] // b) * b, (a.shape[1] // b) * b
    x = a[:H, :W].reshape(H // b, b, W // b, b)
    if how == "max":
        return x.max(axis=(1, 3))
    cnt = np.isfinite(x).sum(axis=(1, 3))
    with np.errstate(invalid="ignore"):
        m = np.nanmean(x, axis=(1, 3))
    return np.where(cnt >= minfrac * b * b, m, np.nan)


def auc(score, y):
    o = np.argsort(-score); y = y[o]
    tpr = np.cumsum(y) / y.sum(); fpr = np.cumsum(~y) / (~y).sum()
    return float(np.trapezoid(tpr, fpr))


def reference(case, ref, valid0):
    """반환: 양성(피해) 마스크, 음성(무피해) 마스크, 표시용 배경 (80 m 격자)."""
    if case == "gyeongbuk":
        with rasterio.open(OUT / "s2_dnbr_20250314_20250408.tif") as s:
            dnbr = s.read(1)
        dn = block(np.where(valid0 & np.isfinite(dnbr), dnbr, np.nan))
        return dn >= 0.27, dn < 0.1, dn, None
    sev = {"No visible damage": 1, "Possibly damaged": 2, "Damaged": 3, "Destroyed": 4}
    gj = json.loads(next(EMS.glob("*builtUpA*.json")).read_text(encoding="utf-8"))
    shapes = sorted(((transform_geom("EPSG:4326", ref.crs, f["geometry"]), sev[f["properties"]["damage_gra"]])
                     for f in gj["features"]), key=lambda s: s[1])          # 심각한 등급이 마지막에 덮어씀
    lab = rasterize(shapes, out_shape=(ref.height, ref.width), transform=ref.transform, fill=0, all_touched=True, dtype="uint8")
    aj = json.loads(next(EMS.glob("*areaOfInterestA*.json")).read_text(encoding="utf-8"))
    aoi = rasterize([(transform_geom("EPSG:4326", ref.crs, f["geometry"]), 1) for f in aj["features"]],
                    out_shape=(ref.height, ref.width), transform=ref.transform, fill=0, dtype="uint8")
    lab_b = block(lab.astype(float), how="max")
    return lab_b >= 3, lab_b == 1, lab_b, block(aoi.astype(float), how="max") > 0


def run_pair(M, valid0, keys, co_key, pos, neg, aoi, method="mode", edge=EDGE_CELLS, win=WIN, fallback_d0=None):
    pre_keys = [k for k in keys if k[1] <= co_key[0]][-K:]
    pre_c = np.stack([M[k] for k in pre_keys])
    with np.errstate(invalid="ignore"):
        valid0 = valid0 & (np.nanmean(pre_c, 0) >= MIN_PRE_COH)      # 재난 전 자료만으로 정하는 분석 대상
    zp, zc, offsets = remove_date_effect(pre_c, M[co_key], valid0, method)
    zp = np.stack([block(np.where(valid0, z, np.nan)) for z in zp]); zc = block(np.where(valid0, zc, np.nan))
    v = np.all(np.isfinite(zp), 0) & np.isfinite(zc)
    v &= ndimage.distance_transform_edt(v) > edge
    zp[:, ~v] = np.nan; zc[~v] = np.nan
    r = sccd_z(zp, zc, win=win, fallback_d0=fallback_d0); p = r["p"]; p[~v] = np.nan
    t_naive = (np.nanmean(zp, 0) - zc) / (np.nanstd(zp, 0, ddof=1) * np.sqrt(1 + 1 / zp.shape[0]))   # 분산 결합 없는 화소별 t
    p_naive = stats.t.sf(t_naive, df=zp.shape[0] - 1); p_naive[~v] = np.nan
    zs = pixel_zscore_z(zp, zc)
    with np.errstate(invalid="ignore"):
        dg = np.nanmean(np.tanh(zp), 0) - np.tanh(zc)
    dets = {"SCCD q=0.05": bh_mask(p, Q)[0], "SCCD q=0.10": bh_mask(p, 0.10)[0], "화소별 t+BH q=0.05": bh_mask(p_naive, Q)[0],
            "z>3": v & (zs > 3), "z>5": v & (zs > 5), "Δγ>0.2": v & (dg > 0.2), "Δγ>0.3": v & (dg > 0.3)}
    inside = aoi if aoi is not None else np.ones_like(v)
    rows = {}
    for k, d in dets.items():
        rows[k] = {"n": int(d.sum()), "frac": float(d.sum() / v.sum()),
                   "pos_hit": int((d & pos).sum()), "pos_rate": float((d & pos).sum() / max(pos.sum(), 1)),
                   "neg_hit": int((d & neg).sum()), "neg_rate": float((d & neg).sum() / max(neg.sum(), 1)),
                   "outside_aoi": int((d & ~inside).sum())}
    sel = v & (pos | neg)
    z_sd = np.sqrt(np.nanmedian(np.nanvar(zp, axis=0, ddof=1)[v]))
    return {"pairs_pre": pre_keys, "pair_co": co_key, "date_offsets": [round(float(o), 3) for o in offsets],
            "d0": r["d0"], "n_cells": int(v.sum()), "median_pre_z_sd": float(z_sd),
            "auc_t_pos_vs_neg": auc(r["t"][sel], pos[sel]), "detections": rows}, dict(dets=dets, v=v, dg=dg)


def scatter_mask(a, mask, ext, **kw):
    yy, xx = np.nonzero(mask)
    a.scatter(ext[0] + (xx + 0.5) / mask.shape[1] * (ext[1] - ext[0]),
              ext[3] - (yy + 0.5) / mask.shape[0] * (ext[3] - ext[2]), **kw)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    res, figs = {}, {}
    for case, cfg in CASES.items():
        pairs = load_pairs(cfg["data"]); keys = sorted(pairs)
        with rasterio.open(pairs[cfg["event"]]) as ref:
            M = {k: read_on_grid(pairs[k], ref) for k in keys}
            valid0 = np.all([np.isfinite(a) for a in M.values()], 0)
            pos, neg, bg, aoi = reference(case, ref, valid0)
            lon, lat = warp_transform(ref.crs, "EPSG:4326", [ref.bounds.left, ref.bounds.right], [ref.bounds.bottom, ref.bounds.top])
        out = {"reference_pos_cells": int(pos.sum()), "reference_neg_cells": int(neg.sum())}
        out["event"], fe = run_pair(M, valid0, keys, cfg["event"], pos, neg, aoi)
        out["null"], fn = run_pair(M, valid0, keys, cfg["null"], pos, neg, aoi)
        # 민감도 분석: 날짜 효과를 최빈값 대신 장면 중앙값으로 추정
        out["sensitivity_median_offset"] = {
            k: {m: v["n"] for m, v in run_pair(M, valid0, keys, cfg[k], pos, neg, aoi, "median")[0]["detections"].items() if m.startswith("SCCD")}
            for k in ("null", "event")}
        # 절제 실험: 경계 제외 없음 / 고리 창 31×31 / d0 식별 불가 시 d0=∞ (이전 규칙)
        abl = {"no_edge_rule": dict(edge=0), "ring_31": dict(win=31), "fallback_inf": dict(fallback_d0=np.inf)}
        out["ablation"] = {name: {k: run_pair(M, valid0, keys, cfg[k], pos, neg, aoi, **kw)[0]["detections"]["SCCD q=0.05"]["n"]
                                  for k in ("null", "event")} for name, kw in abl.items()}
        out["ablation"]["ring_31_d0"] = {k: run_pair(M, valid0, keys, cfg[k], pos, neg, aoi, win=31)[0]["d0"] for k in ("null", "event")}
        out["edge_rule_removed_share"] = 1 - out["event"]["n_cells"] / run_pair(M, valid0, keys, cfg["event"], pos, neg, aoi, edge=0)[0]["n_cells"]
        res[case] = out
        figs[case] = dict(ext=(lon[0], lon[1], lat[0], lat[1]), bg=bg, aoi=aoi, event=fe, null=fn)
    (OUT / "results_real.json").write_text(json.dumps(res, ensure_ascii=False, indent=2, default=float), encoding="utf-8")

    # 그림: 위 행 경북(기준 dNBR / 무재난 / 재난), 아래 행 튀르키예(무재난 / 재난)
    fig, ax = plt.subplots(2, 3, figsize=(16, 6.6))
    g = figs["gyeongbuk"]; ext = g["ext"]
    im = ax[0, 0].imshow(np.clip(g["bg"], -0.2, 0.8), cmap="YlOrRd", vmin=-0.2, vmax=0.8, extent=ext)
    ax[0, 0].set_title("(a) 경북 연소 기준\n(Sentinel-2 dNBR)")
    fig.colorbar(im, ax=ax[0, 0], shrink=0.8).set_label("dNBR", fontsize=15)
    for a, key, title in ((ax[0, 1], "null", "(b) 경북 무재난 쌍"), (ax[0, 2], "event", "(c) 경북 산불 쌍")):
        a.imshow(np.where(g[key]["v"], 0.85, np.nan), cmap="gray", vmin=0, vmax=1, extent=ext)
        d3, ds = g[key]["dets"]["z>3"], g[key]["dets"]["SCCD q=0.05"]
        scatter_mask(a, d3, ext, s=1, c="tab:blue")
        scatter_mask(a, ds, ext, s=14, c="red", marker="x")
        a.set_title(f"{title}\nz>3 {int(d3.sum()):,} / SCCD {int(ds.sum()):,}")
    t = figs["turkiye"]; ext = t["ext"]
    im_d = ax[1, 0].imshow(np.where(t["event"]["v"], np.clip(t["event"]["dg"], -0.4, 0.4), np.nan), cmap="RdBu_r", vmin=-0.4, vmax=0.4, extent=ext)
    ax[1, 0].contour(np.flipud(t["aoi"].astype(float)), levels=[0.5], colors="k", linewidths=0.8,
                     extent=ext, origin="lower")
    ax[1, 0].set_title("(d) 튀르키예 지진쌍 Δγ\n(검은 선 = 판독 구역)")
    fig.colorbar(im_d, ax=ax[1, 0], shrink=0.8).set_label("Δγ (재난 전 평균 − 지진쌍)", fontsize=13)
    # 튀르키예 패널은 유효 영역(육지)만 보이도록 경도·위도 범위를 자른다
    vv = t["event"]["v"] | t["null"]["v"]
    cols, rows = np.nonzero(vv.any(0))[0], np.nonzero(vv.any(1))[0]
    lon_of = lambda c: ext[0] + c / vv.shape[1] * (ext[1] - ext[0])
    lat_of = lambda r: ext[3] - r / vv.shape[0] * (ext[3] - ext[2])
    for a in ax[1]:
        a.set_xlim(lon_of(cols.min()), lon_of(cols.max() + 1)); a.set_ylim(lat_of(rows.max() + 1), lat_of(rows.min()))
    for a, key, title in ((ax[1, 1], "null", "(e) 튀르키예 무재난 쌍"), (ax[1, 2], "event", "(f) 튀르키예 지진 쌍")):
        a.imshow(np.where(t[key]["v"], 0.85, np.nan), cmap="gray", vmin=0, vmax=1, extent=ext)
        d3, ds = t[key]["dets"]["z>3"], t[key]["dets"]["SCCD q=0.05"]
        scatter_mask(a, d3 & ~ds, ext, s=1, c="tab:blue")    # 겹친 격자는 보라로 따로 그려 서로 가리지 않게
        scatter_mask(a, ds & ~d3, ext, s=1, c="red")
        scatter_mask(a, ds & d3, ext, s=1, c="purple")
        a.set_title(f"{title}\nz>3 {int(d3.sum()):,} / SCCD {int(ds.sum()):,}")
    for a in ax.ravel():
        a.tick_params(labelsize=15)
    for a in ax[1]:
        a.set_xlabel("경도 (°E)", fontsize=15)
    for a in ax[:, 0]:
        a.set_ylabel("위도 (°N)", fontsize=15)
    fig.tight_layout(); fig.savefig(OUT / "fig_real.png", dpi=200); plt.close(fig)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
