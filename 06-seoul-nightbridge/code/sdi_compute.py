"""서울 열린데이터광장 OA-12913(2026년 10월) 기반 SDI(Stranded Demand Index, 기초 스크리닝 지표) 실측 산출.

정의 (O/D 부재 한계를 명시한 기초 스크리닝 지표):
  SDI_k = (R_k / R_Seoul) * (1 + N_share_k)
  - R_k = (거점 k의 00~02시 버스 승차 인원) / (거점 k의 22~23시 버스 승차 인원)  [심야 잔존 비율]
  - R_Seoul = 서울 전체 00~02시 승차 / 서울 전체 22~23시 승차  [서울 평균 기저선]
  - N_share_k = 거점 k의 00~02시 승차 중 올빼미(N버스) 비중  [심야 대중교통 의존도]
"""
import json
from pathlib import Path
import pandas as pd

EXP = Path(__file__).resolve().parent
df = pd.read_csv(EXP / "data" / "bus_time_latest.csv", encoding="cp949", low_memory=False)
df["name"] = df["역명"].astype(str).str.replace(r"\(\d+\)$", "", regex=True).str.strip()
df["on_2223"] = df["22시승차총승객수"] + df["23시승차총승객수"]
df["on_0002"] = df["00시승차총승객수"] + df["1시승차총승객수"] + df["2시승차총승객수"]
df["is_N"] = df["노선번호"].astype(str).str.startswith("N")

r_seoul = float(df["on_0002"].sum() / df["on_2223"].sum())

hubs = {
    "종로2~3가": ["종로2가", "종로3가"], "홍대입구": ["홍대입구", "동교동삼거리", "서교동"],
    "강남역": ["강남역"], "잠실": ["잠실"], "서울역": ["서울역"], "신림": ["신림"], "신촌": ["신촌"],
    "동대문·DDP": ["동대문역사문화공원"], "건대입구": ["건대입구"], "영등포": ["영등포"],
    "합정": ["합정"], "사당": ["사당"], "이태원": ["이태원"], "구로디지털단지": ["구로디지털단지"],
    "명동": ["명동"], "광화문": ["광화문"], "성수": ["성수"], "선릉": ["선릉"], "왕십리": ["왕십리"],
}
bandit = {"강남역", "홍대입구", "동대문·DDP", "서울역", "명동", "광화문"}

rows = []
for h, kws in hubs.items():
    m = df["name"].apply(lambda s: any(k in s for k in kws))
    on_2223 = float(df.loc[m, "on_2223"].sum())
    on_0002 = float(df.loc[m, "on_0002"].sum())
    n_0002 = float(df.loc[m & df["is_N"], "on_0002"].sum())
    r_k = on_0002 / max(on_2223, 1.0)
    n_share = n_0002 / max(on_0002, 1.0)
    sdi = (r_k / r_seoul) * (1.0 + n_share)
    rows.append({
        "hub": h, "bandit01": h in bandit,
        "on_0002_day": round(on_0002 / 31.0, 1),
        "retention_ratio_pct": round(100.0 * r_k, 2),
        "n_share_pct": round(100.0 * n_share, 1),
        "sdi": round(sdi, 2),
    })

res_df = pd.DataFrame(rows).sort_values("sdi", ascending=False)
print(f"Seoul baseline R_Seoul (00-02 / 22-23): {r_seoul*100:.2f}%")
print(res_df.to_string(index=False))

out = {
    "source": "서울 열린데이터광장 OA-12913 (2026년 10월)",
    "formula": "SDI_k = (R_k / R_Seoul) * (1 + N_share_k), where R_k = on_0002 / on_2223",
    "r_seoul_pct": round(100.0 * r_seoul, 2),
    "hubs_sorted_by_sdi": res_df.to_dict(orient="records"),
}
(EXP / "sdi_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("SAVED sdi_result.json")
