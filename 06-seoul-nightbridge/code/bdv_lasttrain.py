"""[막차 피처 결합 비교판 — bdv_backtest.py 파생] 실측 따릉이 대여이력(OA-15182, 2026년 6월 2주간) 기반 BDV(Bike Depletion Velocity) 2주 재실험.

- 데이터: 서울 열린데이터광장 OA-15182 (2026-06-01 ~ 06-14, 14일, 250만 행 스캔)
- 분할: Week 1 (2026-06-01~06-07, 월~일 7일) 학습 → Week 2 (2026-06-08~06-14, 월~일 7일, 금·토·일 심야 포함) 검증
- 대상: 심야 시간대(22:00~03:00) 야간 이용 상위 100개 대여소, 5분 단위 시계열
- 프록시 라벨: 실시간 거치대 재고가 없는 이력 데이터 한계를 명시하고 '향후 15분 순유출(대여-반납) >= 2대' 급감 이벤트를 프록시로 정의
- 피처 (비공선 시계열·공간 스필오버·막차 위상 피처 10종):
  1) prior_sh: 대여소×시간대 경험베이즈 급감률 (학습 구간만)
  2) rent_15m / ret_15m: 직전 15분 누적 대여량·반납량
  3) ewma_rent_fast(α=0.40) / ewma_rent_slow(α=0.15) / rent_momentum(fast - slow)
  4) mins_from_midnight: 자정 기준 경과 분 (-120 ~ +175)
  5) delta_from_station_peak: 대여소별 심야 피크(막차 전후) 시각 대비 경과 분 (학습 구간 산출)
  6) city_night_ewma: 서울 상위 100개소 동시 심야 대여 총량 EWMA (기상·주말·공간 스필오버 대리 신호)
  7) is_weekend: 금·토·일 심야 여부
- 평가: Week 2 전체(월~일) 및 주말 심야(금·토·일) 별도 PR-AUC, ROC-AUC, P@R50, Best F1
"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score, precision_recall_curve
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
import lightgbm as lgb

EXP = Path(__file__).resolve().parent
CSV_PATH = EXP / "data" / "bike_history_202606_2w.csv"

def eval_binary(y_true, y_pred):
    tp = int(((y_true == 1) & (y_pred == 1)).sum())
    fp = int(((y_true == 0) & (y_pred == 1)).sum())
    fn = int(((y_true == 1) & (y_pred == 0)).sum())
    tn = int(((y_true == 0) & (y_pred == 0)).sum())
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)}

def prec_at_recall(y_true, scores, target_recall=0.50):
    p, r, _ = precision_recall_curve(y_true, scores)
    valid = np.where(r >= target_recall)[0]
    return round(float(p[valid[-1]]), 4) if len(valid) else 0.0

def eval_scores(y_te, s_te, th):
    m = eval_binary(y_te, (s_te >= th).astype(int))
    m["threshold_train"] = round(float(th), 4)
    m["pr_auc"] = round(float(average_precision_score(y_te, s_te)), 4)
    m["roc_auc"] = round(float(roc_auc_score(y_te, s_te)), 4)
    m["prec_at_r50"] = prec_at_recall(y_te, s_te, 0.50)
    return m

def tune_th(y_tr, s_tr):
    p, r, th = precision_recall_curve(y_tr, s_tr)
    f1s = 2 * p * r / np.maximum(p + r, 1e-12)
    return float(th[int(np.argmax(f1s[:-1]))])

def main():
    usecols = ["대여일시", "대여대여소ID", "반납일시", "반납대여소ID"]
    rent_parts, ret_parts = [], []
    total_rows = 0
    for chunk in pd.read_csv(CSV_PATH, encoding="cp949", usecols=usecols, chunksize=250_000, nrows=2_500_000, on_bad_lines="skip", low_memory=False):
        total_rows += len(chunk)
        rt = pd.to_datetime(chunk["대여일시"], errors="coerce")
        m_r = rt.dt.hour.isin([22, 23, 0, 1, 2])
        if m_r.any():
            rent_parts.append(pd.DataFrame({"ts": rt[m_r], "st": chunk.loc[m_r, "대여대여소ID"].astype(str)}))
        bt = pd.to_datetime(chunk["반납일시"], errors="coerce")
        m_b = bt.dt.hour.isin([22, 23, 0, 1, 2])
        if m_b.any():
            ret_parts.append(pd.DataFrame({"ts": bt[m_b], "st": chunk.loc[m_b, "반납대여소ID"].astype(str)}))

    rents = pd.concat(rent_parts, ignore_index=True)
    rets = pd.concat(ret_parts, ignore_index=True)

    # Strict 14-day window: 2026-06-01 ~ 2026-06-14 (Week 1 Mon~Sun train, Week 2 Mon~Sun test)
    max_date = rents["ts"].dt.date.max()
    rents = rents[rents["ts"].dt.date < max_date].copy()
    rets = rets[rets["ts"].dt.date < max_date].copy()
    all_dates = sorted(rents["ts"].dt.date.unique())
    dates = all_dates[:14] if len(all_dates) >= 14 else all_dates
    date_set = set(dates)
    rents = rents[rents["ts"].dt.date.isin(date_set)].copy()
    rets = rets[rets["ts"].dt.date.isin(date_set)].copy()

    # Select top 100 night stations on train week only (zero leakage)
    train_dates = set(dates[:7])
    test_dates = set(dates[7:])
    top100 = rents[rents["ts"].dt.date.isin(train_dates)]["st"].value_counts().head(100).index.tolist()
    rents = rents[rents["st"].isin(top100)].copy()
    rets = rets[rets["st"].isin(top100)].copy()

    rents["bin"] = rents["ts"].dt.floor("5min")
    rets["bin"] = rets["ts"].dt.floor("5min")
    r_cnt = rents.groupby(["st", "bin"]).size().rename("rent")
    b_cnt = rets.groupby(["st", "bin"]).size().rename("ret")

    all_bins = []
    for d in dates:
        base = pd.Timestamp(d)
        for h in [0, 1, 2, 22, 23]:
            for m in range(0, 60, 5):
                all_bins.append(base + pd.Timedelta(hours=h, minutes=m))
    idx = pd.MultiIndex.from_product([top100, sorted(all_bins)], names=["st", "bin"])
    grid = pd.DataFrame(index=idx).join(r_cnt).join(b_cnt).fillna(0.0).reset_index()
    grid["net_out"] = grid["rent"] - grid["ret"]
    grid["date"] = grid["bin"].dt.date
    grid["hour"] = grid["bin"].dt.hour
    grid["dow"] = grid["bin"].dt.dayofweek
    grid["is_weekend"] = grid["dow"].isin([4, 5, 6]).astype(int)
    grid["mins_from_midnight"] = np.where(grid["hour"] >= 22, (grid["hour"] - 24) * 60 + grid["bin"].dt.minute, grid["hour"] * 60 + grid["bin"].dt.minute)

    # City-wide synchronized night demand EWMA (spatial spillover / weather proxy)
    city_bin = grid.groupby("bin")["rent"].sum().sort_index().ewm(alpha=0.30, adjust=False).mean().rename("city_night_ewma")
    grid = grid.merge(city_bin, on="bin", how="left")

    grid = grid.sort_values(["st", "bin"]).reset_index(drop=True)
    same_fut = (grid["st"] == grid["st"].shift(-3)) & ((grid["bin"].shift(-3) - grid["bin"]) == pd.Timedelta(minutes=15))
    grid["fut15_out"] = grid["net_out"].shift(-1) + grid["net_out"].shift(-2) + grid["net_out"].shift(-3)

    g_st = grid.groupby("st")
    grid["rent_15m"] = g_st["rent"].transform(lambda s: s.rolling(3, min_periods=1).sum())
    grid["ret_15m"] = g_st["ret"].transform(lambda s: s.rolling(3, min_periods=1).sum())
    grid["ewma_rent_fast"] = g_st["rent"].transform(lambda s: s.ewm(alpha=0.40, adjust=False).mean())
    grid["ewma_rent_slow"] = g_st["rent"].transform(lambda s: s.ewm(alpha=0.15, adjust=False).mean())
    grid["rent_momentum"] = grid["ewma_rent_fast"] - grid["ewma_rent_slow"]
    grid["prev5_out"] = grid["net_out"]

    grid = grid[same_fut].copy()
    grid["y_deplete"] = (grid["fut15_out"] >= 2.0).astype(int)

    tr = grid[grid["date"].isin(train_dates)].copy()
    te = grid[grid["date"].isin(test_dates)].copy()

    # Train-only empirical Bayes prior & station night peak minute
    global_p = float(tr["y_deplete"].mean())
    agg_sh = tr.groupby(["st", "hour"])["y_deplete"].agg(["sum", "count"])
    agg_sh["prior_sh"] = (agg_sh["sum"] + 5.0 * global_p) / (agg_sh["count"] + 5.0)
    prior_map = agg_sh["prior_sh"].to_dict()

    st_peak = tr.groupby(["st", "mins_from_midnight"])["rent"].mean().reset_index()
    peak_map = st_peak.sort_values("rent", ascending=False).drop_duplicates("st").set_index("st")["mins_from_midnight"].to_dict()

    for part in (tr, te):
        part["prior_sh"] = [prior_map.get((s, h), global_p) for s, h in zip(part["st"], part["hour"])]
        part["delta_from_station_peak"] = part["mins_from_midnight"] - part["st"].map(peak_map).fillna(0.0)

    # ---- OA-15492 막차 경과분 피처 (대여소명 역명 매칭 46개소, 미매칭은 결측) ----
    LT = EXP / "lasttrain"
    match = json.loads((LT / "bike_station_match.json").read_text(encoding="utf-8"))
    lt_raw = json.loads((LT / "lasttrain_times.json").read_text(encoding="utf-8"))
    def hrm2min(s):
        return int(s[:2]) * 60 + int(s[2:4]) - 1440
    lt_map = {}
    for st, m in match.items():
        for dow in (1, 2, 3):
            L = [hrm2min(r["LSTTM_HRM"]) for k in m["keys"] for ud in (1, 2) for r in lt_raw.get(f"{k}|{dow}|{ud}", []) if r.get("LSTTM_HRM")]
            if L: lt_map[(st, dow)] = sorted(L)
    HOLI = {pd.Timestamp("2026-06-03").date(), pd.Timestamp("2026-06-06").date()}
    def svc_dow(b):
        sd = (b - pd.Timedelta(days=1)).date() if b.hour < 4 else b.date()
        if sd in HOLI or pd.Timestamp(sd).dayofweek == 6: return 3
        return 2 if pd.Timestamp(sd).dayofweek == 5 else 1
    for part in (tr, te):
        dows = part["bin"].map(svc_dow).to_numpy()
        t = part["mins_from_midnight"].to_numpy()
        a = np.full(len(part), np.nan); b_ = np.full(len(part), np.nan); c = np.full(len(part), np.nan)
        for i, (s, d) in enumerate(zip(part["st"].to_numpy(), dows)):
            L = lt_map.get((s, d))
            if L:
                a[i] = t[i] - L[0]; b_[i] = t[i] - L[-1]; c[i] = float(np.mean(t[i] >= np.array(L)))
        part["dt_last_first"] = a; part["dt_last_final"] = b_; part["frac_last_passed"] = c

    feats = ["prior_sh", "rent_15m", "ret_15m", "ewma_rent_fast", "ewma_rent_slow",
             "rent_momentum", "mins_from_midnight", "delta_from_station_peak", "city_night_ewma", "is_weekend"]
    LT_FEATS = ["dt_last_first", "dt_last_final", "frac_last_passed"]
    y_tr = tr["y_deplete"].to_numpy(); y_te = te["y_deplete"].to_numpy()
    masks = {
        "all": np.ones(len(te), bool),
        "weekend": (te["is_weekend"] == 1).to_numpy(),
        "matched_46": te["dt_last_first"].notna().to_numpy(),
        "post_last_0_20": te["dt_last_first"].between(0, 20).to_numpy(),
    }
    def run(fs, seed):
        clf = lgb.LGBMClassifier(n_estimators=140, learning_rate=0.04, num_leaves=15, min_child_samples=80,
                                 subsample=0.8, colsample_bytree=0.8, reg_alpha=1.0, reg_lambda=5.0, random_state=seed, verbose=-1)
        clf.fit(tr[fs], y_tr)
        th = tune_th(y_tr, clf.predict_proba(tr[fs])[:, 1])
        p = clf.predict_proba(te[fs])[:, 1]
        return {k: eval_scores(y_te[m], p[m], th) for k, m in masks.items()}, dict(zip(fs, map(int, clf.feature_importances_)))
    prior = {k: eval_scores(y_te[m], te["prior_sh"].to_numpy()[m], tune_th(y_tr, tr["prior_sh"].to_numpy())) for k, m in masks.items()}
    seeds = [42, 0, 1, 2, 3]
    res = {"base10": [], "plus_lasttrain13": []}; imp = None
    for sd in seeds:
        r0, _ = run(feats, sd); r1, im = run(feats + LT_FEATS, sd)
        res["base10"].append(r0); res["plus_lasttrain13"].append(r1)
        if sd == 42: imp = im
    def agg(lst, k, met):
        v = np.array([r[k][met] for r in lst]); return round(float(v.mean()), 4), round(float(v.std()), 4)
    table = {}
    for k in masks:
        table[k] = {"n": int(masks[k].sum()), "pos_rate": round(float(y_te[masks[k]].mean()), 4),
                    "prior": {m: prior[k][m] for m in ("pr_auc", "f1", "prec_at_r50")}}
        for name in res:
            table[k][name] = {m: agg(res[name], k, m) for m in ("pr_auc", "roc_auc", "f1", "prec_at_r50")}
        b = table[k]["base10"]["pr_auc"][0]; p1 = table[k]["plus_lasttrain13"]["pr_auc"][0]
        table[k]["pr_auc_rel_pct_vs_base"] = round(100 * (p1 - b) / b, 1)
        table[k]["pr_auc_rel_pct_vs_prior"] = round(100 * (p1 - table[k]["prior"]["pr_auc"]) / table[k]["prior"]["pr_auc"], 1)
        fb = table[k]["base10"]["f1"][0]; f1 = table[k]["plus_lasttrain13"]["f1"][0]
        table[k]["f1_rel_pct_vs_base"] = round(100 * (f1 - fb) / fb, 1)
    summary = {"source": "OA-15182 2026.06.01~14 + OA-15492 막차(LSTTM_HRM, 2026.12 조회 시간표, sample 키 역코드 조회)",
               "matched_stations": len(match), "lasttrain_station_dow": len(lt_map), "seeds": seeds,
               "lasttrain_feature_importance_seed42": imp, "table": table,
               "caveat": "막차 시간표는 2026.12 조회본을 2026.06 이력에 적용(시간표 변경 가능성), 미매칭 54개소는 결측(LightGBM 결측 분기)"}
    (EXP / "bdv_lasttrain_result.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
