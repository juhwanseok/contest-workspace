"""실험 6: 통화 경로 지문 — 통화 음성만 보고 어떤 전화망을 거쳐 왔는지 맞힐 수 있는가.

발신번호가 손님 휴대폰 번호인데 음성에는 인터넷전화(Opus)를 거친 흔적이 있다면, 해외 인터넷전화를
국내 휴대폰 번호로 바꿔 주는 '번호 변작 중계기'를 의심할 수 있다. 모든 경로의 마지막에는 콜센터
수신 회선(G.711 μ-law)을 넣었다. 실제 콜센터는 어떤 전화든 이 회선으로 받기 때문이다.

경로(클래스)
  mobile_nb : 휴대폰 AMR-NB  → 콜센터 G.711
  mobile_wb : VoLTE AMR-WB   → 콜센터 G.711
  landline  : 유선 G.711     → 콜센터 G.711
  voip      : 인터넷전화 Opus → 콜센터 G.711
  relay     : 인터넷전화 Opus → 변작 중계기(휴대폰망 AMR-NB) → 콜센터 G.711

학습: LA train+dev 진짜 발화(30명). 평가: LA eval 진짜 발화(67명, 화자 겹침 없음).
평가 세트 3종: seen(학습과 같은 비트레이트), unseen(학습에 없던 비트레이트), noise(배경 잡음 SNR 15dB, 학습에 없음).
모델: (1) 장기 평균 스펙트럼 + 로지스틱 회귀(설명 가능한 기준선) (2) 작은 CNN(스펙트로그램).

사용법: python e6_callpath.py [--n-train-per 2 --n-test 1500]
"""
from __future__ import annotations

import argparse
import random
from multiprocessing import Pool

import numpy as np

from common import CACHE, RESULTS, eer, load, read_cm_protocol, save_json
import channel

CLASSES = ["mobile_nb", "mobile_wb", "landline", "voip", "relay"]
CLS_KO = {"mobile_nb": "휴대폰(AMR-NB)", "mobile_wb": "VoLTE(AMR-WB)", "landline": "유선(G.711)",
          "voip": "인터넷전화(Opus)", "relay": "변작 중계(Opus→휴대폰망)"}
LOSS = ["0.005", "0.01", "0.02", "0.03"]   # 인터넷 구간 패킷 손실률 (가정: 국제 인터넷전화 0.5~3%)
BR_SEEN = {"amrnb": ["5.9k", "7.4k", "12.2k"], "amrwb": ["8.85k", "12.65k"], "opus": ["12k", "16k", "24k"], "loss": LOSS}
BR_UNSEEN = {"amrnb": ["4.75k", "10.2k"], "amrwb": ["23.85k"], "opus": ["8k", "32k"], "loss": LOSS}
BR_NOLOSS = dict(BR_SEEN, loss=["0"])      # 최악의 경우: 인터넷 구간 손실이 전혀 없을 때
SR, NFFT, HOP, NBIN, NFR = 16000, 512, 160, 129, 301   # 0~4 kHz, 3초
TAG = "v2"  # main()에서 --tag로 바뀐다 (모델 저장 이름)


def make_chain(cls: str, br: dict, rng: random.Random):
    c = lambda k: rng.choice(br[k])  # noqa: E731
    trunk = ("g711u", None)
    return {
        "mobile_nb": [("amrnb", c("amrnb")), trunk],
        "mobile_wb": [("amrwb", c("amrwb")), trunk],
        "landline": [(rng.choice(["g711u", "g711a"]), None), trunk],
        "voip": [("opus", c("opus")), ("plc", c("loss")), trunk],
        "relay": [("opus", c("opus")), ("plc", c("loss")), ("amrnb", c("amrnb")), trunk],
    }[cls]


def feat(y: np.ndarray) -> np.ndarray:
    n = (NFR - 1) * HOP + NFFT
    if len(y) < n:
        y = np.tile(y, n // len(y) + 1)
    s = (len(y) - n) // 2
    y = y[s:s + n]
    win = np.hanning(NFFT).astype(np.float32)
    fr = np.lib.stride_tricks.sliding_window_view(y, NFFT)[::HOP][:NFR] * win
    p = np.abs(np.fft.rfft(fr, axis=1))[:, :NBIN] ** 2
    return np.log10(p + 1e-10).astype(np.float16)            # (NFR, NBIN)


def work(t):
    utt, cls, chain, snr, seed = t
    y = channel.apply_chain(load(utt), chain, snr_db=snr, seed=seed)
    return feat(y), CLASSES.index(cls)


def build(name, utts, n_per, br, snr, seed, workers):
    f = CACHE / f"e6_{name}.npz"
    if f.exists():
        z = np.load(f)
        return z["X"], z["y"]
    rng = random.Random(seed)
    tasks = []
    for u in utts:
        for cls in (rng.sample(CLASSES, n_per) if n_per < len(CLASSES) else CLASSES):
            sn = rng.choice(snr) if isinstance(snr, list) else snr   # 목록이면 발화마다 무작위 SNR(None=잡음 없음)
            tasks.append((u, cls, make_chain(cls, br, rng), sn, rng.randrange(1 << 30)))
    with Pool(workers) as p:
        out = p.map(work, tasks, chunksize=8)
    X = np.stack([o[0] for o in out])
    y = np.array([o[1] for o in out])
    np.savez(f, X=X, y=y)
    print(f"built {name}: {X.shape}", flush=True)
    return X, y


def make_net():
    import torch.nn as nn

    def blk(i, o):
        return nn.Sequential(nn.Conv2d(i, o, 3, padding=1), nn.BatchNorm2d(o), nn.ReLU(), nn.MaxPool2d(2))
    return nn.Sequential(blk(1, 16), blk(16, 32), blk(32, 64), blk(64, 128),
                         nn.AdaptiveAvgPool2d(1), nn.Flatten(), nn.Dropout(0.3), nn.Linear(128, len(CLASSES)))


def train_cnn(Xtr, ytr, epochs=15, seed=0):
    import torch
    import torch.nn as nn
    torch.manual_seed(seed)
    mu, sd = float(Xtr.astype(np.float32).mean()), float(Xtr.astype(np.float32).std())

    net = make_net().cuda()
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, epochs)
    rng = np.random.default_rng(seed)
    crop = 200  # 2초 무작위 구간으로 학습
    for ep in range(epochs):
        net.train()
        perm = rng.permutation(len(ytr))
        tot = 0.0
        for i in range(0, len(perm), 64):
            ids = perm[i:i + 64]
            st = rng.integers(0, NFR - crop, size=len(ids))
            xb = np.stack([Xtr[j, s:s + crop] for j, s in zip(ids, st)]).astype(np.float32)
            xb = torch.from_numpy((xb - mu) / sd).unsqueeze(1).cuda()
            loss = nn.functional.cross_entropy(net(xb), torch.from_numpy(ytr[ids]).cuda())
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot += loss.item() * len(ids)
        sched.step()
        print(f"  cnn epoch {ep + 1} loss {tot / len(ytr):.4f}", flush=True)
    net.eval()
    from common import RAW
    torch.save({"state": net.state_dict(), "mu": mu, "sd": sd}, RAW / "models" / f"callpath_cnn_{TAG}.pt")

    def predict(X):
        out = []
        with torch.no_grad():
            for i in range(0, len(X), 128):
                xb = torch.from_numpy((X[i:i + 128].astype(np.float32) - mu) / sd).unsqueeze(1).cuda()
                out.append(torch.softmax(net(xb), 1).cpu().numpy())
        return np.concatenate(out)
    return predict


def report(name, P, y):
    pred = P.argmax(1)
    cm = np.zeros((len(CLASSES), len(CLASSES)), dtype=int)
    for t, p in zip(y, pred):
        cm[t, p] += 1
    direct = np.isin(y, [0, 1])            # 휴대폰 직통 (AMR-NB, AMR-WB)
    relay = y == CLASSES.index("relay")
    s = P[:, 0] + P[:, 1]                   # '휴대폰 직통' 확률 — 높을수록 정상
    e, thr = eer(s[direct], s[relay])
    r = {"acc5": float((pred == y).mean()), "confusion": cm.tolist(),
         "direct_vs_relay_eer": e,
         "relay_flagged_at_eer": float(np.mean(s[relay] < thr)),
         "direct_flagged_at_eer": float(np.mean(s[direct] < thr))}
    print(f"[{name}] 5분류 정확도 {r['acc5'] * 100:.1f}%  휴대폰직통 vs 변작중계 EER {e * 100:.2f}%", flush=True)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-train-per", type=int, default=2, help="학습 발화당 경로 수")
    ap.add_argument("--n-test", type=int, default=1500)
    ap.add_argument("--workers", type=int, default=20)
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--train-noise", action="store_true", help="학습 데이터 절반 정도에 배경 잡음(SNR 10~30dB) 섞기")
    ap.add_argument("--tag", default="v2")
    a = ap.parse_args()
    global TAG
    TAG = a.tag

    rng = random.Random(2026)
    tr_utts = [r[1] for r in read_cm_protocol("train") + read_cm_protocol("dev") if r[3] == "bonafide"]
    ev_utts = [r[1] for r in read_cm_protocol("eval") if r[3] == "bonafide"]
    ev_sel = rng.sample(ev_utts, a.n_test)
    tr_snr = [None, None, 10.0, 15.0, 20.0, 30.0] if a.train_noise else None
    Xtr, ytr = build(f"{a.tag}_train", tr_utts, a.n_train_per, BR_SEEN, tr_snr, 1, a.workers)
    tests = {
        "seen": build("v2_test_seen", ev_sel, 5, BR_SEEN, None, 2, a.workers),
        "unseen_bitrate": build("v2_test_unseen", ev_sel, 5, BR_UNSEEN, None, 3, a.workers),
        "noise_snr15": build("v2_test_noise", ev_sel[:1000], 5, BR_SEEN, 15.0, 4, a.workers),
        "no_packet_loss": build("v2_test_noloss", ev_sel[:1000], 5, BR_NOLOSS, None, 5, a.workers),
    }

    res = {"classes": CLASSES, "classes_ko": CLS_KO, "n_train": int(len(ytr)), "models": {}}
    # (1) 기준선: 장기 평균 스펙트럼(LTAS) + 로지스틱 회귀
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    ltas = lambda X: X.astype(np.float32).mean(1)  # noqa: E731
    lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, C=1.0))
    lr.fit(ltas(Xtr), ytr)
    res["models"]["ltas_logreg"] = {k: report(f"LTAS+LR {k}", lr.predict_proba(ltas(X)), y) for k, (X, y) in tests.items()}
    # (2) CNN
    pred = train_cnn(Xtr, ytr, epochs=a.epochs)
    res["models"]["cnn"] = {k: report(f"CNN {k}", pred(X), y) for k, (X, y) in tests.items()}
    save_json(res, RESULTS / f"e6_callpath_{a.tag}.json")


if __name__ == "__main__":
    main()
