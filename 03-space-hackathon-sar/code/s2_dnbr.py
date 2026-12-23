"""Sentinel-2 L2A로 2025년 경북 산불의 연소 기준 자료(dNBR)를 SAR 코히어런스 격자(40 m)에 만든다.

자료: AWS Open Data 'sentinel-2-l2a' (Element84 Earth Search STAC, 인증 불필요)
  재난 전 2025-03-14, 재난 후 2025-04-08, 타일 52SDF·52SEF
NBR = (B08 − B12)/(B08 + B12), dNBR = NBR_전 − NBR_후
연소 판정: dNBR ≥ 0.27 (USGS 연소 심각도 기준의 '중간-낮음' 이상; Key and Benson, 2006)
구름·그림자·눈·물(SCL 3, 6, 8, 9, 10, 11)은 제외.
재현: .venv/Scripts/python s2_dnbr.py
"""
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject

HERE = Path(__file__).parent
OUT = HERE / "out_real"
OUT.mkdir(exist_ok=True)
STAC = "https://earth-search.aws.element84.com/v1/search"
BBOX = [128.38, 36.25, 129.42, 36.58]
DATES = {"pre": "2025-03-14", "post": "2025-04-08"}
BAD_SCL = [3, 6, 8, 9, 10, 11]
REF = next((HERE / "data").glob("*20250321_20250402*/*_corr.tif"))


def items_for(date):
    body = json.dumps({"collections": ["sentinel-2-l2a"], "bbox": BBOX,
                       "datetime": f"{date}T00:00:00Z/{date}T23:59:59Z", "limit": 20}).encode()
    req = urllib.request.Request(STAC, data=body, headers={"Content-Type": "application/json"})
    feats = json.load(urllib.request.urlopen(req, timeout=60))["features"]
    best = {}
    for f in feats:   # 같은 타일이 처리 버전별로 여러 개면 구름이 가장 적은 것
        tile = f["properties"]["grid:code"]
        if tile not in best or f["properties"]["eo:cloud_cover"] < best[tile]["properties"]["eo:cloud_cover"]:
            best[tile] = f
    return list(best.values())


def read_to_ref(href, ref, overview_level, resampling):
    out = np.full((ref.height, ref.width), np.nan, np.float32)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif"):
        with rasterio.open(href, overview_level=overview_level) as src:
            arr = src.read(1).astype(np.float32)
            nod = src.nodata
            if nod is not None:
                arr[arr == nod] = np.nan
            reproject(arr, out, src_transform=src.transform, src_crs=src.crs, dst_transform=ref.transform,
                      dst_crs=ref.crs, resampling=resampling, src_nodata=np.nan, dst_nodata=np.nan)
    return out


def nbr_mosaic(date, ref):
    nbr = np.full((ref.height, ref.width), np.nan, np.float32)
    used = []
    for it in items_for(date):
        a = it["assets"]
        # B08(10 m)는 overview 1(=40 m), B12·SCL(20 m)은 overview 0(=40 m)
        nir = read_to_ref(a["nir"]["href"], ref, 1, Resampling.average)
        swir = read_to_ref(a["swir22"]["href"], ref, 0, Resampling.average)
        scl = read_to_ref(a["scl"]["href"], ref, 0, Resampling.nearest)
        v = (nir + swir) > 0
        tile_nbr = np.where(v & ~np.isin(scl, BAD_SCL), (nir - swir) / (nir + swir), np.nan)
        fill = np.isnan(nbr) & np.isfinite(tile_nbr)
        nbr[fill] = tile_nbr[fill]
        used.append(it["id"])
    return nbr, used


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with rasterio.open(REF) as ref:
        pre, ids_pre = nbr_mosaic(DATES["pre"], ref)
        post, ids_post = nbr_mosaic(DATES["post"], ref)
        dnbr = pre - post
        prof = ref.profile.copy(); prof.update(dtype="float32", nodata=np.nan, compress="deflate")
        with rasterio.open(OUT / "s2_dnbr_20250314_20250408.tif", "w", **prof) as dst:
            dst.write(dnbr, 1)
    v = np.isfinite(dnbr)
    info = {"items_pre": ids_pre, "items_post": ids_post, "valid_frac": float(v.mean()),
            "burned_frac_dnbr_ge_0.27": float((dnbr[v] >= 0.27).mean()),
            "burned_km2": float((dnbr[v] >= 0.27).sum() * 0.04 * 0.04),
            "dnbr_percentiles": np.nanpercentile(dnbr, [5, 25, 50, 75, 95, 99]).round(3).tolist()}
    (OUT / "s2_dnbr_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
