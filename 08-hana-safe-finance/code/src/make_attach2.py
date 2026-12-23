"""첨부2(실험 결과 모음) 이미지 생성. 실행: python make_attach2.py (실험/src 에서)"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.image as mpimg  # noqa: E402
from common import EXP, RESULTS  # noqa: E402

plt.rcParams["font.family"] = "Malgun Gothic"
figs = [("fig_e8_policy.png", "① 판정 구조별 음성 변환 사칭 통과율 (콜센터 G.711 회선까지 거친 통화, 일반 요청)"),
        ("fig_e2_channel.png", "② 합성음 탐지기 3종의 전화 음질별 오류율"),
        ("fig_e1b_clone.png", "③ 피해자 목소리 길이별 변조 음성의 목소리 인증 통과율"),
        ("fig_e6_callpath.png", "④ 통화 경로 지문: 거쳐 온 전화망 맞히기 (잡음 증강 모델, 진짜 음성 기준)"),
        ("fig_e11_e12.png", "⑤ 회선·잡음별 결과와 학습에 없던 공격 (2026-11-16 추가 실험 E11·E12)")]
fig = plt.figure(figsize=(16.5, 14.5), dpi=150)
fig.suptitle("하나 통화신분증 — 공개 데이터 실험 결과 (실서비스 성능이 아님)", x=0.03, ha="left", y=0.99,
             fontsize=18, color="#0F6E56", weight="bold")
fig.text(0.03, 0.962,
         "데이터: ASVspoof 2019 LA(ODC-BY) 진짜·합성 음성, kNN-VC로 만든 변조 음성 1,200개(피해자 20명). 학습·평가 화자 분리.\n"
         "전화망: ffmpeg 코덱(G.711·GSM·AMR-NB/WB·Opus) 인코딩·디코딩으로 흉내. 탐지기: AASIST(NAVER), XLS-R 300M(Meta) 고정 특징 + 작은 분류기.\n"
         "①의 재학습은 평가와 같은 수법(kNN-VC, 다른 화자) 기준. '지금' 막대는 정보 유출 시 문답 통과를 가정한 값(계산 아님).\n"
         "한계: 영어 음성, 코덱 시뮬레이션(실제 망의 지터·에코 제외). ①의 재학습 효과는 같은 수법에서만 확인 — 학습에 없던 제로샷 TTS·큰 잡음에서는 ⑤처럼 많이 통과한다.",
         fontsize=10.5, color="#444", va="top")
pos = [(0.02, 0.61, 0.47, 0.27), (0.51, 0.61, 0.47, 0.27), (0.02, 0.345, 0.47, 0.23), (0.51, 0.345, 0.47, 0.23), (0.01, 0.005, 0.98, 0.31)]
for (f, cap), p in zip(figs, pos):
    ax = fig.add_axes(p)
    ax.imshow(mpimg.imread(RESULTS / f))
    ax.axis("off")
    ax.set_title(cap, fontsize=12, loc="left", color="#222", weight="bold")
fig.savefig(EXP.parent / "02_제출물" / "첨부2_실험결과.png", dpi=150)
print("saved")
