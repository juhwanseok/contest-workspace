"""처리 흐름도 그림 (논문 그림 1). 본문 폭(15.5cm) 1행 배치로 높이를 줄이고 글자 7pt 이상 유지."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

plt.rcParams["font.family"] = ["Malgun Gothic", "DejaVu Sans"]  # 한글 + 그리스 문자 대체
OUT = Path(__file__).parent / "out"

# (글자, 색) — 왼쪽에서 오른쪽으로 처리 순서
boxes = [
    ("재난 전·후\nK+1개\n간섭쌍의\n코히어런스 c", "#dbe9f6"),
    ("z = atanh(c)\n날짜 효과\n보정(최빈값)", "#dbe9f6"),
    ("수면·경계\n제외\n(실자료 2×2\n블록 평균)", "#e8f3e0"),
    ("화소별 μ, s²\n고리 창\n사전분산 s₀²\n(d₀ 추정)", "#e8f3e0"),
    ("조정 t-검정\n(식 3)\n→ p값", "#e8f3e0"),
    ("BH 절차(q)\n→ 변화\n판정 지도", "#fde8d7"),
]
W, H, STEP = 1.36, 1.0, 1.62
fig, ax = plt.subplots(figsize=(9.6, 1.75))
ax.set_xlim(-0.05, STEP * 5 + W + 0.05); ax.set_ylim(-0.08, 1.48); ax.axis("off")
for i, (txt, col) in enumerate(boxes):
    x = i * STEP
    ax.add_patch(FancyBboxPatch((x, 0), W, H, boxstyle="round,pad=0.04", fc=col, ec="0.3"))
    ax.text(x + W / 2, H / 2, txt, ha="center", va="center", fontsize=11, linespacing=1.15)
    if i:
        ax.annotate("", xy=(x - 0.04, H / 2), xytext=(x - STEP + W + 0.04, H / 2),
                    arrowprops=dict(arrowstyle="->", lw=1.3))
# 재난 포함쌍은 사전 스택을 거치지 않고 검정에 바로 들어간다
xt = 4 * STEP + W / 2
ax.text(xt, 1.32, "재난 포함쌍 $z_{co}$", ha="center", va="center", fontsize=11,
        bbox=dict(boxstyle="round,pad=0.15", fc="#fff3c4", ec="0.3"))
ax.annotate("", xy=(xt, H + 0.05), xytext=(xt, 1.2), arrowprops=dict(arrowstyle="->", lw=1.1, ls="--"))
fig.tight_layout(pad=0.2); fig.savefig(OUT / "fig_flow.png", dpi=250)
print("ok")
