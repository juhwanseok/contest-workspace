import sys, pandas as pd
D = sys.argv[1]
out = open(D + "/analysis2.txt", "w", encoding="utf-8")
p = lambda *a: print(*a, file=out)
SE_SEO = {"부산", "울산", "창원", "통영", "사천"}

# ---------- 1. 사고 원자료 추가 분석 ----------
d = pd.read_csv(D + "/해양경찰청_연안사고이력_20251229.csv", encoding="utf-8-sig")
d["연도"] = pd.to_datetime(d["발생일자"]).dt.year
d["월"] = pd.to_datetime(d["발생일자"]).dt.month
d["시"] = pd.to_numeric(d["발생시각"].str[:2], errors="coerce")
REG = {"부산광역시": "부산", "부산시": "부산", "부산": "부산", "울산광역시": "울산", "울산시": "울산",
       "울산": "울산", "경상남도": "경남", "경남": "경남", "창원시": "경남"}
d["m"] = d["발생지역"].map(REG).notna()
d["사망실종"] = d["사망인원"] + d["실종인원"]
F = d[(d["사고원인1차"] == "낚시") | d["장소유형"].isin(["갯바위", "테트라포드", "방파제"])]
R = F[F["연도"] >= 2021]

def share(col, sub, title):
    t = pd.crosstab(sub[col], sub["m"].map({True: "m", False: "n"}))
    t["n%"] = (t["n"] / t["n"].sum() * 100).round(1)
    t["m%"] = (t["m"] / t["m"].sum() * 100).round(1)
    t["m%-n%"] = (t["m%"] - t["n%"]).round(1)
    p(f"\n### {title}"); p(t.sort_values("m", ascending=False).to_string())

for sub, lab in [(R, "2021-2025"), (F, "2017-2025")]:
    p(f"\n================ 낚시사고(D) {lab} ================")
    share("사고원인1차", sub, "원인 분포")
    share("사고유형_세분류", sub, "사고유형 분포")
    sub = sub.copy()
    sub["시간대"] = pd.cut(sub["시"], [-1, 5, 11, 17, 23], labels=["00-05 새벽", "06-11 오전", "12-17 오후", "18-23 야간"])
    share("시간대", sub, "시간대 분포")
    sub["계절"] = sub["월"].map({12: "겨울", 1: "겨울", 2: "겨울", 3: "봄", 4: "봄", 5: "봄", 6: "여름", 7: "여름", 8: "여름", 9: "가을", 10: "가을", 11: "가을"})
    share("계절", sub, "계절 분포")
    share("발생요일", sub, "요일 분포")
    # 사망실종이 난 사고의 원인
    dead = sub[sub["사망실종"] > 0]
    share("사고원인1차", dead, "사망·실종 발생 사고의 원인")
    share("시간대", dead, "사망·실종 발생 사고의 시간대")

# ---------- 2. 연안위험구역 (2023) ----------
z = pd.read_csv(D + "/ds_15110661_1.attrs.csv", encoding="utf-8-sig")
z["서"] = z["소속서"].str.replace("해양경찰서", "")
z["m"] = z["서"].isin(SE_SEO)
z["장소"] = z["장소형"].replace({"방파제": "방파제(TTP)", "갯바위": "갯바위(간출암 등)", "해안가": "해안가(해변)", "항포구": "항포구(선착장)", "선착장": "항포구(선착장)"})
p("\n================ 연안위험구역현황 2023 (해경 지정 820곳) ================")
t = pd.crosstab(z["구역분"], z["m"].map({True: "m", False: "n"}), margins=True); t["m%"] = (t["m"] / t["All"] * 100).round(1); p(t.to_string())
t = pd.crosstab(z["장소"], z["m"].map({True: "m", False: "n"}), margins=True); t["m%"] = (t["m"] / t["All"] * 100).round(1); p(t.to_string())
zz = z[z["장소"].isin(["방파제(TTP)", "갯바위(간출암 등)"])]
t = pd.crosstab(zz["구역분"], zz["m"].map({True: "m", False: "n"}), margins=True); t["m%"] = (t["m"] / t["All"] * 100).round(1)
p("\n낚시장소(방파제TTP+갯바위) 위험구역의 구역분:"); p(t.to_string())
p("\n동남권 서별 위험구역 수:", z[z["m"]].groupby("서").size().to_dict())
p("동남권 사망사고 발생구역 목록:")
p(z[z["m"] & (z["구역분"] == "사망사고 발생구역")][["서", "장소명", "장소형", "주소"]].to_string())

# ---------- 3. 출입통제구역 (2023) ----------
c = pd.read_csv(D + "/ds_15110667_1.attrs.csv", encoding="utf-8-sig")
c["m"] = c["address"].str.contains("부산|울산|경남|경상남도|창원|통영|거제|사천|남해|고성|하동", regex=True)
p("\n================ 연안 출입통제구역 2023 (해경, 연안사고예방법) ================")
p("전체", len(c), "동남권", int(c["m"].sum()), f"({c['m'].mean()*100:.1f}%)")
p(c[c["m"]][["pname", "name", "plave_type", "address", "announceme"]].to_string())

# ---------- 4. 낚시어선업 신고 (해경서별) ----------
try: f = pd.read_csv(D + "/해양경찰청_관서별낚시어선업신고현황.csv", encoding="utf-8-sig").set_index("연도")
except UnicodeDecodeError: f = pd.read_csv(D + "/해양경찰청_관서별낚시어선업신고현황.csv", encoding="cp949").set_index("연도")
f.columns = [x.replace("서", "") if x != "서귀포서" else "서귀포" for x in f.columns]
mcols = [x for x in f.columns if x in SE_SEO]
p("\n================ 낚시어선업 신고 (해경서별) ================")
for y, row in f.iterrows():
    m = row[mcols].sum(); tot = row.sum()
    p(y, "전체", tot, "동남권", m, f"({m/tot*100:.1f}%)", "n", tot - m, dict(row[mcols]))
p("주: 사천서는 2022년 신설(이전엔 통영서에 포함).")

# ---------- 5. 출항지별 낚시어선 수 ----------
s = pd.read_csv(D + "/ds_15110664_1.attrs.csv", encoding="utf-8-sig")
s["SHIP_CNT"] = pd.to_numeric(s["SHIP_CNT"]); s["서"] = s["GRP2_NM"].str.replace("서", "")
s.loc[s["GRP2_NM"] == "서귀포서", "서"] = "서귀포"
s["m"] = s["서"].isin(SE_SEO)
p("\n================ 출항지별 낚시어선 (2022) ================")
p("전체", s["SHIP_CNT"].sum(), "동남권", s.loc[s["m"], "SHIP_CNT"].sum(), f"({s.loc[s['m'],'SHIP_CNT'].sum()/s['SHIP_CNT'].sum()*100:.1f}%)")
p("주요 출항지 상위 15:"); p(s.sort_values("SHIP_CNT", ascending=False).head(15)[["GRP1_NM", "GRP2_NM", "DEPART_NM", "SHIP_CNT"]].to_string())

# ---------- 6. 해경서 기준 낚시사고 (교차검증) ----------
F2 = F[F["연도"] >= 2021]
p("\n해경서 기준 동남권(부산·울산·창원·통영·사천서) 낚시사고 비중 2021-2025:",
  round(F2["해경서"].isin(SE_SEO).mean() * 100, 1), "% ; 사망실종 비중",
  round(F2.loc[F2["해경서"].isin(SE_SEO), "사망실종"].sum() / F2["사망실종"].sum() * 100, 1), "%")
