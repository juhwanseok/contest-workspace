"""실험 4: 안심통화 판정 구조 전체의 효과.

E1과 같은 화자 인증 시행(target=진짜 본인, nontarget=타인, spoof=본인을 노린 합성·변환 음성)에
합성음 탐지(AASIST) 점수를 더해, 아래 정책별로
  - 사칭 '무사통과율': 앱 확인 없이 그대로 상담·거래까지 가는 비율 (낮을수록 좋음)
  - 진짜 손님 '앱 확인 요청률': 본인인데 앱 확인을 한 번 더 받는 비율 (손님 불편, 낮을수록 좋음)
을 잰다. 앱 확인 단계는 '손님 휴대폰의 하나증권 앱에서 본인이 승인'으로, 사기범이 손님 휴대폰까지
가진 경우는 이 실험 범위 밖이다(기획서에 한계로 밝힘).

정책
  P0 현재: 개인정보 문답만 (유출 정보를 가진 사기범은 통과한다고 가정 → 무사통과 100%)
  P1 목소리 대조만: ASV ≥ 임계값이면 통과, 아니면 앱 확인
  P2 목소리 대조 + 합성음 탐지: 둘 다 통과해야 통과, 아니면 앱 확인
CM 임계값은 '진짜 본인 통화 중 합성음 의심으로 앱 확인을 받는 비율'이 --bona-flag(기본 5%)가 되도록 잡는다.

사용법: python e4_system.py --conds clean,amrnb_12k [--cm-weights raw/models/aasist_phone_ft/best.pth --tag ft]
"""
from __future__ import annotations

import argparse
import json
from multiprocessing import Pool

import numpy as np

from common import NB_SAMP, RAW, RESULTS, aasist_scores, load, load_aasist, pad_repeat, save_json
import channel


def proc(task):
    utt, cond = task
    return utt, pad_repeat(channel.apply(load(utt), cond), NB_SAMP)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conds", default="clean,amrnb_12k")
    ap.add_argument("--cm-weights", default=None)
    ap.add_argument("--tag", default="pretrained")
    ap.add_argument("--bona-flag", type=float, default=0.05)
    ap.add_argument("--workers", type=int, default=20)
    a = ap.parse_args()

    e1 = json.loads((RESULTS / "e1_asv.json").read_text(encoding="utf-8"))
    cm = load_aasist("AASIST", weights=a.cm_weights)
    out = {"tag": a.tag, "bona_flag_target": a.bona_flag, "conds": {}}
    for cond in a.conds.split(","):
        z = np.load(RESULTS / "scores" / f"e1_{cond}.npz")
        asv, key, utt = z["score"], z["key"], z["utt"]
        thr_asv = e1["conds"][cond]["threshold"]
        uniq = sorted(set(utt))
        with Pool(a.workers) as p:
            wav = dict(p.imap_unordered(proc, [(u, cond) for u in uniq], chunksize=16))
        s_u = dict(zip(uniq, aasist_scores(cm, np.stack([wav[u] for u in uniq]))))
        cms = np.array([s_u[u] for u in utt])
        tar = key == "target"
        thr_cm = float(np.quantile(cms[tar], a.bona_flag))  # 진짜 본인의 a.bona_flag 만큼이 의심 판정
        asv_ok, cm_ok = asv >= thr_asv, cms >= thr_cm
        r = {"thr_asv": thr_asv, "thr_cm": thr_cm, "policies": {}}
        for name, passed in {"P1_voice_only": asv_ok, "P2_voice_plus_cm": asv_ok & cm_ok}.items():
            r["policies"][name] = {
                "spoof_straight_through": float(np.mean(passed[key == "spoof"])),
                "nontarget_straight_through": float(np.mean(passed[key == "nontarget"])),
                "target_app_check": float(np.mean(~passed[tar])),
            }
        r["policies"]["P0_current"] = {"spoof_straight_through": 1.0, "nontarget_straight_through": 1.0,
                                       "target_app_check": 0.0}
        # 최신 음성 변조(E1b kNN-VC)에 대한 같은 정책의 무사통과율
        kl = json.loads((RAW / "clones" / "knnvc_list.json").read_text(encoding="utf-8"))["items"]
        spo = [it for it in kl if it["label"] == "spoof"]
        asv_k = np.load(RESULTS / "scores" / f"e1b_asv_{cond}.npy")
        cmf = RESULTS / "scores" / f"e2_cm_knnvc_knnvc_AASIST_{a.tag}_{cond}.npy"
        if cmf.exists() and len(asv_k) == len(spo):
            cm_all = np.load(cmf)
            cm_by = {it["utt"]: s for it, s in zip(kl, cm_all)}
            cm_k = np.array([cm_by[it["utt"]] for it in spo])
            refs = np.array([it["attack"] for it in spo])
            a_ok, c_ok = asv_k >= thr_asv, cm_k >= thr_cm
            r["knnvc"] = {}
            for R in sorted(set(refs)):
                m = refs == R
                r["knnvc"][R] = {"P1_voice_only": float(np.mean(a_ok[m])),
                                 "P2_voice_plus_cm": float(np.mean((a_ok & c_ok)[m]))}
            r["knnvc"]["all"] = {"P1_voice_only": float(np.mean(a_ok)),
                                 "P2_voice_plus_cm": float(np.mean(a_ok & c_ok))}
            print(f"[{cond}|{a.tag}] 최신 변조(kNN-VC) 무사통과: 목소리만 {r['knnvc']['all']['P1_voice_only'] * 100:.1f}% "
                  f"→ 목소리+탐지 {r['knnvc']['all']['P2_voice_plus_cm'] * 100:.1f}%", flush=True)
        out["conds"][cond] = r
        np.save(RESULTS / "scores" / f"e4_cm_{cond}_{a.tag}.npy", cms)
        for n, v in r["policies"].items():
            print(f"[{cond}|{a.tag}] {n:18s} 사칭 무사통과 {v['spoof_straight_through'] * 100:5.1f}%  "
                  f"타인 무사통과 {v['nontarget_straight_through'] * 100:5.2f}%  "
                  f"진짜손님 앱확인 {v['target_app_check'] * 100:5.1f}%", flush=True)
    save_json(out, RESULTS / f"e4_system_{a.tag}.json")


if __name__ == "__main__":
    main()
