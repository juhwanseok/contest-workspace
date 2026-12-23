import sys, pandas as pd
D = sys.argv[1]
out = open(D + "/analysis.txt", "w", encoding="utf-8")
p = lambda *a: print(*a, file=out)
d = pd.read_csv(D + "/해양경찰청_연안사고이력_20251229.csv", encoding="utf-8-sig")
d["연도"] = pd.to_datetime(d["발생일자"]).dt.year
REG = {"부산광역시": "부산", "부산시": "부산", "부산": "부산",
       "울산광역시": "울산", "울산시": "울산", "울산": "울산",
       "경상남도": "경남", "경남": "경남", "창원시": "경남"}
d["시도3"] = d["발생지역"].map(REG)
d["권역"] = d["시도3"].notna().map({True: "m 동남권", False: "n 동남권외"})
d["사망실종"] = d["사망인원"] + d["실종인원"]
FISH_PLACE = ["갯바위", "테트라포드", "방파제"]

def table(sub, title):
    g = sub.groupby("권역").agg(사고=("총사고인원", "size"), 사고인원=("총사고인원", "sum"),
                              사망실종=("사망실종", "sum"), 부상=("부상인원", "sum"))
    g["사상자"] = g["사망실종"] + g["부상"]
    g["사고1건당_사망실종률%"] = (g["사망실종"] / g["사고"] * 100).round(1)
    tot = g[["사고", "사망실종", "부상", "사상자"]].sum()
    for c in ["사고", "사망실종", "부상", "사상자"]:
        g[c + "_비중%"] = (g[c] / tot[c] * 100).round(1)
    p(f"\n### {title}  (전체 사고 {len(sub)}건)")
    p(g.to_string())
    return g

for period, sub in [("2017-2025", d), ("2021-2025", d[d["연도"] >= 2021])]:
    p(f"\n================ 기간 {period} ================")
    table(sub, "A. 연안사고 전체 (기준선)")
    table(sub[sub["사고원인1차"] == "낚시"], "B. 사고원인=낚시")
    fp = sub[sub["장소유형"].isin(FISH_PLACE)]
    table(fp, "C. 낚시 장소(갯바위·테트라포드·방파제)")
    for pl in FISH_PLACE:
        table(sub[sub["장소유형"] == pl], f"C-{pl}")
    table(sub[(sub["사고원인1차"] == "낚시") | sub["장소유형"].isin(FISH_PLACE)], "D. 낚시원인 또는 낚시장소 (합집합)")
    # 시도별 상세 (동남권 3개)
    x = sub[(sub["사고원인1차"] == "낚시") | sub["장소유형"].isin(FISH_PLACE)]
    p("\n동남권 시도별 (D 기준):")
    p(x[x["시도3"].notna()].groupby("시도3").agg(사고=("총사고인원", "size"), 사망실종=("사망실종", "sum"), 부상=("부상인원", "sum")).to_string())
    # 해경서 순위 (D 기준)
    p("\n해경서별 순위 (D 기준, 사고 상위 10):")
    p(x.groupby("해경서").agg(사고=("총사고인원", "size"), 사망실종=("사망실종", "sum"), 부상=("부상인원", "sum")).sort_values("사고", ascending=False).head(10).to_string())
    p("\n해경서별 순위 (D 기준, 사망실종 상위 10):")
    p(x.groupby("해경서").agg(사고=("총사고인원", "size"), 사망실종=("사망실종", "sum")).sort_values("사망실종", ascending=False).head(10).to_string())

# 연도별 동남권 비중 추이 (D 기준)
x = d[(d["사고원인1차"] == "낚시") | d["장소유형"].isin(FISH_PLACE)]
t = x.groupby(["연도", "권역"]).size().unstack(fill_value=0)
t["m비중%"] = (t["m 동남권"] / t.sum(axis=1) * 100).round(1)
p("\n연도별 (D 기준)\n", t.to_string())
# 낚시 원인 사고의 장소 분포
p("\n사고원인=낚시 장소분포:", d[d["사고원인1차"] == "낚시"]["장소유형"].value_counts().to_dict())
p("동남권 사고원인=낚시 장소분포:", d[(d["사고원인1차"] == "낚시") & d["시도3"].notna()]["장소유형"].value_counts().to_dict())
