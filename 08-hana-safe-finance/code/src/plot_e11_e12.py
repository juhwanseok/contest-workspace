"""E11(회선별 기준값)·E12(처음 보는 공격) 결과 그림. 실행: python plot_e11_e12.py → results/fig_e11_e12.png"""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from common import RESULTS  # noqa: E402

plt.rcParams["font.family"] = "Malgun Gothic"
INK, MUTED, GRID = "#222222", "#6b6a66", "#e6e5e0"
FIXED, RESET = "#D85A30", "#1F8A70"   # validate_palette.js: 두 색 모두 PASS(CVD ΔE 8.6)

e11 = json.loads((RESULTS / "e11_threshold_channel.json").read_text(encoding="utf-8"))["conds"]
e12 = json.loads((RESULTS / "e12_unseen_attacks.json").read_text(encoding="utf-8"))["detectors"]["xlsr_phone_vc"]["mobile"]

ch = [("landline", "유선 G.711"), ("volte", "VoLTE"), ("voip_app", "인터넷전화 앱"), ("weak", "약전계"),
      ("weak_loss", "약전계+손실 3%"), ("noisy20", "잡음 SNR 20dB"), ("noisy", "잡음 SNR 10dB"), ("noisy5", "잡음 SNR 5dB")]
at = [("A28", "YourTTS (제로샷 TTS)"), ("A29", "XTTS (제로샷 TTS)"), ("A17", "ZMM-TTS"), ("A24", "제로샷 VC A24"),
      ("A22", "ToucanTTS A22"), ("A26", "제로샷 VC A26"), ("A21", "ToucanTTS A21"), ("A25", "DiffVC"), ("A19", "MaryTTS")]

fig, (a1, a2) = plt.subplots(1, 2, figsize=(16, 4.6), dpi=150, gridspec_kw={"width_ratios": [1.15, 1]})
fig.patch.set_facecolor("white")

# (가) 회선별: kNN-VC 일반 요청 통과율, 고정 기준값 vs 회선별 기준값 + 진짜 손님 초록(고정)
y = range(len(ch))
h = 0.36
for i, (k, name) in enumerate(ch):
    r = e11[k]
    a1.barh(i - h / 2 - 0.01, r["knnvc_general_pass"] * 100, h, color=FIXED)
    a1.barh(i + h / 2 + 0.01, r["knnvc_general_pass_if_reset"] * 100, h, color=RESET)
    a1.text(101, i, f"진짜 손님 초록 {r['genuine']['low']*100:.0f}%", va="center", fontsize=8.5, color=MUTED)
a1.set_yticks(list(y), [n for _, n in ch], fontsize=9.5, color=INK)
a1.invert_yaxis()
a1.set_xlim(0, 100)
a1.set_xlabel("kNN-VC 사칭의 일반 요청 통과율(%)", fontsize=9.5, color=MUTED)
a1.set_title("(가) 손님 회선별 결과 — 휴대폰 기준값 그대로 vs 회선별로 다시 잡은 기준값", fontsize=10.5, loc="left", color=INK)
a1.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=FIXED), plt.Rectangle((0, 0), 1, 1, color=RESET)],
          labels=["휴대폰 기준값 그대로", "회선별 기준값"], loc="lower right", fontsize=8.5, frameon=False)

# (나) 처음 보는 공격: ASVspoof 5, 진짜 음성으로 기준값 재설정 후 통과율(휴대폰 직통 경로)
vals = [e12[k]["pass_bona5_thr"] * 100 for k, _ in at]
a2.barh(range(len(at)), vals, 0.6, color=FIXED)
for i, v in enumerate(vals):
    a2.text(v + 1.5, i, f"{v:.0f}%", va="center", fontsize=8.5, color=INK)
a2.set_yticks(range(len(at)), [n for _, n in at], fontsize=9.5, color=INK)
a2.invert_yaxis()
a2.set_xlim(0, 100)
a2.set_xlabel("일반 요청 통과율(%)", fontsize=9.5, color=MUTED)
a2.set_title("(나) 학습에 없던 공격(ASVspoof 5) — 재학습 탐지기, 기준값 재설정", fontsize=10.5, loc="left", color=INK)

for ax in (a1, a2):
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(axis="both", length=0, colors=MUTED)

fig.text(0.01, 0.01, "E11: ASVspoof 2019 진짜 4,000·kNN-VC 1,200, 잡음은 백색잡음 시뮬레이션. "
         "E12: 휴대폰 직통 경로, 공격별 213~262개. 기존 기준값이면 ASVspoof 5 진짜 음성 초록 23%라 진짜 음성으로 재설정.",
         fontsize=8, color=MUTED)
fig.tight_layout(rect=(0, 0.04, 1, 1))
fig.savefig(RESULTS / "fig_e11_e12.png", dpi=150)
print("saved")
