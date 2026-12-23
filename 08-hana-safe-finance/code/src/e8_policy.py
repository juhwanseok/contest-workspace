"""실험 8: v4 설계(위험 판정 엔진 + 3단계 대응) 기준으로 손님 불편과 사칭 성공률을 다시 잰다.

단계 규칙 (합성음 탐지 임계값은 '진짜 본인 통화' 점수 분포로 정함)
  - 높음 : 탐지 점수가 진짜 본인의 하위 1% 미만            → 앱 승인(생체인증) + 지연 실행
  - 중간 : 탐지 점수가 하위 5% 미만, 또는 (목소리 등록 손님이면) 목소리 대조 실패 → 앱 원탭 확인
  - 낮음 : 그 외                                          → 추가 절차 없음
  - 고위험 요청(비밀번호 초기화·출금계좌 변경·대체출고·대량 매도)은 최소 '중간'
사칭 성공 = 앱 확인 없이 처리되는 경우. 사기범이 손님 휴대폰까지 가진 경우와, 손님을 속여 앱에서 누르게 하는
'실시간 코칭'은 이 계산 밖이며 설계(요청 내용 표시·지연 실행·통화 기록)로 따로 다룬다.

사용법: python e8_policy.py
산출: results/e8_policy.json
"""
from __future__ import annotations

import json

import numpy as np
import torch

from common import CACHE, RAW, RESULTS, save_json
from e7_ssl_detector import Head, score as head_score


def xlsr_trial_scores(tag: str, cond: str) -> dict:
    """E1 시행 발화의 XLS-R 점수 (utt → score)."""
    idx = json.loads((CACHE / "cm_e1_trials" / "index.json").read_text(encoding="utf-8"))["items"]
    m = Head().cuda()
    m.load_state_dict(torch.load(RAW / "models" / f"head_{tag}.pt"))
    s = head_score(m, np.load(CACHE / "cm_e1_trials" / f"xlsr_{cond}.npy", mmap_mode="r"))
    return {it["utt"]: v for it, v in zip(idx, s)}


def tiers(cm, asv, thr_asv, t5, t1, enrolled):
    sus = cm < t5
    if enrolled:
        sus = sus | (asv < thr_asv)
    t = np.where(cm < t1, 2, np.where(sus, 1, 0))        # 0 낮음, 1 중간, 2 높음
    return t


def dist(t):
    return {"low": float(np.mean(t == 0)), "mid": float(np.mean(t == 1)), "high": float(np.mean(t == 2))}


def main():
    e1 = json.loads((RESULTS / "e1_asv.json").read_text(encoding="utf-8"))
    kl = json.loads((RAW / "clones" / "knnvc_list.json").read_text(encoding="utf-8"))["items"]
    spo = [it for it in kl if it["label"] == "spoof"]
    detectors = [("AASIST", "pretrained"), ("AASIST", "vcft"), ("XLSR", "xlsr_phone"), ("XLSR", "xlsr_phone_vc")]
    out = {"rules": "높음: cm<진짜 하위1%, 중간: cm<하위5% 또는 (등록 시) 목소리 대조 실패, 고위험 요청은 최소 중간",
           "conds": {}}
    for cond in ("clean", "amrnb_12k"):
        z = np.load(RESULTS / "scores" / f"e1_{cond}.npz")
        asv, key, utt = z["score"], z["key"], z["utt"]
        thr_asv = e1["conds"][cond]["threshold"]
        asv_k = np.load(RESULTS / "scores" / f"e1b_asv_{cond}.npy")
        out["conds"][cond] = {}
        for model, tag in detectors:
            if model == "AASIST":
                cm = np.load(RESULTS / "scores" / f"e4_cm_{cond}_{tag}.npy")
            else:
                d = xlsr_trial_scores(tag, cond)
                cm = np.array([d[str(u)] for u in utt])
            ck = np.load(RESULTS / "scores" / f"e2_cm_knnvc_knnvc_{model}_{tag}_{cond}.npy")
            cm_by = {it["utt"]: s for it, s in zip(kl, ck)}
            cm_k = np.array([cm_by[it["utt"]] for it in spo])
            tar = key == "target"
            t5, t1 = np.quantile(cm[tar], 0.05), np.quantile(cm[tar], 0.01)
            r = {}
            for enrolled in (False, True):
                g = tiers(cm[tar], asv[tar], thr_asv, t5, t1, enrolled)
                s19 = tiers(cm[key == "spoof"], asv[key == "spoof"], thr_asv, t5, t1, enrolled)
                svc = tiers(cm_k, asv_k, thr_asv, t5, t1, enrolled)
                r["enrolled" if enrolled else "not_enrolled"] = {
                    "genuine_general": dist(g),
                    "genuine_highrisk": dist(np.maximum(g, 1)),
                    "attack2019_general_success": float(np.mean(s19 == 0)),
                    "knnvc_general_success": float(np.mean(svc == 0)),
                    "knnvc_tiers": dist(svc),
                    "attack_highrisk_success": 0.0,
                }
            out["conds"][cond][f"{model}:{tag}"] = r
            for ek, v in r.items():
                print(f"[{cond}|{model}:{tag}|{ek}] 진짜 손님 일반요청 그대로 {v['genuine_general']['low'] * 100:5.1f}% "
                      f"원탭 {v['genuine_general']['mid'] * 100:4.1f}% 승인 {v['genuine_general']['high'] * 100:4.1f}% | "
                      f"사칭 일반요청 성공: 2019식 {v['attack2019_general_success'] * 100:4.1f}% "
                      f"kNN-VC {v['knnvc_general_success'] * 100:4.1f}% | 고위험 0%", flush=True)
    save_json(out, RESULTS / "e8_policy.json")


if __name__ == "__main__":
    main()
