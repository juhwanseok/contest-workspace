"""결과 json → 기획서·첨부용 그래프(PNG). 있는 결과만 그린다.

사용법: python plots.py
출력: results/fig_*.png
"""
from __future__ import annotations

import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from common import RESULTS  # noqa: E402

plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False
INK, MUTED, ACC, ACC2, WARN = "#222222", "#888780", "#0F6E56", "#5DCAA5", "#D85A30"

COND_KO = {
    "clean": "원음", "nb8k": "협대역\n8kHz", "g711": "유선\nG.711", "gsm": "2G\nGSM",
    "amrnb_12k": "휴대폰\nAMR-NB", "amrnb_4k": "휴대폰\n약전계", "amrwb": "VoLTE\nAMR-WB", "opus_voip": "인터넷\n전화",
}


def _load(name):
    p = RESULTS / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(colors=INK)
    ax.yaxis.grid(True, color="#e5e5e5", lw=0.6)
    ax.set_axisbelow(True)


def fig_e2():
    pre = _load("e2_cm_eval_main_pretrained.json")
    if not pre:
        return
    series = [("공개 탐지기 AASIST (원음 학습)", MUTED, pre["models"]["AASIST:pretrained"])]
    ft = _load("e2_cm_eval_main_ft.json")
    if ft:
        series.append(("AASIST + 전화 음질 학습", ACC2, ft["models"]["AASIST:ft"]))
    xs_ = _load("e2_cm_eval_main_xlsr_phone.json")
    if xs_:
        series.append(("XLS-R + 전화 음질 학습", ACC, xs_["models"]["XLSR:xlsr_phone"]))
    conds = list(series[0][2].keys())
    fig, ax = plt.subplots(figsize=(8.4, 3.6), dpi=200)
    w = 0.8 / len(series)
    for j, (lab, col, d) in enumerate(series):
        ys = [d[c]["eer"] * 100 for c in conds]
        xs = [i + (j - (len(series) - 1) / 2) * w for i in range(len(conds))]
        ax.bar(xs, ys, w, color=col, label=lab)
        for x_, v in zip(xs, ys):
            ax.text(x_, v + 0.6, f"{v:.1f}", ha="center", fontsize=5.5, color=INK)
    ax.set_xticks(range(len(conds)), [COND_KO.get(c, c) for c in conds], fontsize=8)
    ax.set_ylabel("오류율 EER (%) — 낮을수록 좋음", fontsize=8)
    ax.set_title("합성 음성 탐지, 전화 음질에서 버티는가", fontsize=10, loc="left", color=INK)
    _style(ax)
    ax.legend(fontsize=7, frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(RESULTS / "fig_e2_channel.png")
    plt.close(fig)


def fig_e8():
    r = _load("e9_system_path.json")
    if not r:
        return
    pick = {row["detector"]: row for row in r["grid"] if row["q5"] == 0.05 and row["qp"] == 0.0}
    rows = [("지금(가정)\n정보 유출 시 문답 통과", 100.0, 100.0)]
    for lab, k in (("공개 탐지기\nAASIST", "aasist_pretrained"), ("XLS-R\n전화 음질 학습", "xlsr_phone"),
                   ("XLS-R\n+ 신고 수법 재학습", "xlsr_phone_vc")):
        rows.append((lab, pick[k]["knnvc_relay_general_success"] * 100, pick[k]["knnvc_mobile_general_success"] * 100))
    fig, ax = plt.subplots(figsize=(7.6, 3.8), dpi=200)
    w = 0.36
    xs = list(range(len(rows)))
    ax.bar([i - w / 2 for i in xs], [r_[1] for r_ in rows], w, color=WARN, label="변작 중계(해외 인터넷전화)로 건 전화")
    ax.bar([i + w / 2 for i in xs], [r_[2] for r_ in rows], w, color=MUTED, label="국내 휴대폰으로 건 전화")
    for i, r_ in enumerate(rows):
        ax.text(i - w / 2, r_[1] + 2, f"{r_[1]:.1f}", ha="center", fontsize=7, color=WARN)
        ax.text(i + w / 2, r_[2] + 2, f"{r_[2]:.1f}", ha="center", fontsize=7, color=INK)
    ax.set_xticks(xs, [r_[0] for r_ in rows], fontsize=7.5)
    ax.set_ylim(0, 118)
    ax.set_ylabel("앱 확인 없이 처리되는 사칭 (%)", fontsize=8)
    ax.set_title("음성 변환(kNN-VC) 사칭 전화, 일반 요청 기준 (진짜 손님 95% 무절차 기준값, 중요 요청은 항상 앱 확인)",
                 fontsize=8.5, loc="left", color=INK)
    _style(ax)
    ax.legend(fontsize=7, frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(RESULTS / "fig_e8_policy.png")
    plt.close(fig)


def fig_e1b():
    r = _load("e1b_knnvc.json")
    if not r:
        return
    fig, ax = plt.subplots(figsize=(5.5, 3.4), dpi=200)
    for cond, color, lab in (("clean", ACC, "원음"), ("amrnb_12k", WARN, "휴대폰 통화")):
        if cond not in r["conds"]:
            continue
        per = r["conds"][cond]["per_ref"]
        xs = [int(k[:-1]) for k in per]
        ys = [per[k]["accept"] * 100 for k in per]
        ax.plot(xs, ys, "o-", color=color, label=lab, lw=1.6)
        for a_, b_ in zip(xs, ys):
            dy = 3 if cond == "clean" else -7  # 원음은 점 위, 휴대폰은 점 아래에 표시해 겹침 방지
            ax.text(a_, b_ + dy, f"{b_:.0f}%", ha="center", fontsize=7, color=color)
    ax.set_xlabel("사기범이 확보한 피해자 목소리 길이 (초)", fontsize=8)
    ax.set_ylabel("목소리 대조 '본인' 통과율 (%)", fontsize=8)
    ax.set_ylim(0, 105)
    ax.set_title("변조 음성이 목소리 인증을 통과하는 비율", fontsize=10, loc="left", color=INK)
    _style(ax)
    ax.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(RESULTS / "fig_e1b_clone.png")
    plt.close(fig)


def fig_e6():
    r = _load("e6_callpath_v3.json")
    if not r:
        return
    ko = ["휴대폰\n(AMR-NB)", "VoLTE\n(AMR-WB)", "유선\n(G.711)", "인터넷전화\n(Opus)", "변작 중계\n(Opus→휴대폰망)"]
    fig, ax = plt.subplots(figsize=(7, 3.4), dpi=200)
    w = 0.38
    for j, (k, col, lab) in enumerate((("seen", ACC, "학습과 같은 비트레이트"), ("unseen_bitrate", ACC2, "처음 보는 비트레이트"))):
        cm = r["models"]["cnn"][k]["confusion"]
        acc = [row[i] / sum(row) * 100 for i, row in enumerate(cm)]
        xs = [i + (j - 0.5) * w for i in range(len(acc))]
        ax.bar(xs, acc, w, color=col, label=lab)
        for x_, v in zip(xs, acc):
            ax.text(x_, v + 1.5, f"{v:.0f}", ha="center", fontsize=7, color=INK)
    e = r["models"]["cnn"]["seen"]["direct_vs_relay_eer"] * 100
    ax.set_xticks(range(len(ko)), ko, fontsize=8)
    ax.set_ylim(0, 115)
    ax.set_ylabel("경로를 맞힌 비율 (%)", fontsize=8)
    ax.set_title(f"통화 음성만으로 거쳐 온 전화망 맞히기 (휴대폰 직통 vs 변작 중계 EER {e:.0f}%)",
                 fontsize=10, loc="left", color=INK)
    _style(ax)
    ax.legend(fontsize=7, frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(RESULTS / "fig_e6_callpath.png")
    plt.close(fig)


if __name__ == "__main__":
    fig_e8()
    fig_e6()
    fig_e2()
    fig_e1b()
    print(sorted(p.name for p in RESULTS.glob("fig_*.png")))
