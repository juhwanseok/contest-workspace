# 재현 방법

```
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python sccd_sim.py     # 시뮬레이션 (표 2, 그림 2, out/results.json)
.venv/Scripts/python sccd_dinf.py    # d0=∞ 영역 FDR 검증 (out/results_dinf.json)
.venv/Scripts/python s2_dnbr.py      # 경북 Sentinel-2 dNBR 기준 자료 (GDAL CA 번들 환경변수 필요할 수 있음)
.venv/Scripts/python sccd_real.py    # 실데이터 (표 3, 그림 3, out_real/results_real.json)
.venv/Scripts/python sccd_d0sens.py sim   # d0 민감도(제출 후 추가, 발표 부록 A2-1) → out/results_d0sens_sim.json
.venv/Scripts/python sccd_d0sens.py real  # → out_real/results_d0sens_real.json (sim과 따로 실행)
.venv/Scripts/python sccd_nullrep.py      # 재난 없던 기간 7회 반복 검정(제출 후 추가, 발표 9장) → out_real/results_nullrep.json
.venv/Scripts/python sccd_mix.py          # 기존 지도+SCCD 결합 등급 집계(제출 후 추가, 발표 11장) → out_real/results_mix.json
.venv/Scripts/python fig_flow.py     # 그림 1
```

- 입력: `data/`(경북 7쌍), `data_turkiye/`(튀르키예 8쌍) — ASF HyP3 INSAR_ISCE_BURST 산출물 (looks 10×2, 40 m, DEM: Copernicus GLO-30)
- 기준: `ref_emsr648/` Copernicus EMS EMSR648 AOI11 판독 벡터
- `out_real/_old/`는 이전 설정의 결과로 논문 수치와 무관
