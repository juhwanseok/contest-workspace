"""공통 유틸: 경로, 프로토콜 읽기, 오디오 로드, EER 계산, 모델 로드."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

EXP = Path(__file__).resolve().parents[1]          # 실험/
RAW = EXP / "raw"
LA = RAW / "asvspoof2019" / "LA"
CACHE = RAW / "cache"
RESULTS = EXP / "results"
NB_SAMP = 64600                                    # AASIST 입력 길이 (16 kHz, 약 4.04초)

sys.stdout.reconfigure(encoding="utf-8")


def flac_path(utt: str) -> Path:
    if utt.endswith(".wav") or utt.endswith(".flac"):  # 생성한 음성 등 직접 경로
        p = Path(utt)
        return p if p.is_absolute() else EXP / p
    part = {"T": "train", "D": "dev", "E": "eval"}[utt.split("_")[1]]
    return LA / f"ASVspoof2019_LA_{part}" / "flac" / f"{utt}.flac"


def load(utt_or_path) -> np.ndarray:
    p = utt_or_path if isinstance(utt_or_path, Path) else flac_path(utt_or_path)
    x, sr = sf.read(str(p), dtype="float32")
    if x.ndim > 1:
        x = x.mean(axis=1)
    assert sr == 16000, (p, sr)
    return x


def read_cm_protocol(split: str) -> list[tuple[str, str, str, str]]:
    """(speaker, utt, attack('-' 또는 A01~A19), label('bonafide'|'spoof'))"""
    name = {"train": "train.trn", "dev": "dev.trl", "eval": "eval.trl"}[split]
    p = LA / "ASVspoof2019_LA_cm_protocols" / f"ASVspoof2019.LA.cm.{name}.txt"
    rows = []
    for line in p.read_text().splitlines():
        spk, utt, _, atk, lab = line.split()
        rows.append((spk, utt, atk, lab))
    return rows


def pad_repeat(x: np.ndarray, n: int = NB_SAMP) -> np.ndarray:
    """AASIST 공식 평가와 같은 방식: 앞에서 n개, 짧으면 반복해서 채움."""
    if len(x) >= n:
        return x[:n]
    reps = n // len(x) + 1
    return np.tile(x, reps)[:n]


def eer(bona: np.ndarray, spoof: np.ndarray) -> tuple[float, float]:
    """점수가 높을수록 진짜(bona/target)라고 가정. (EER, 임계값) 반환."""
    s = np.concatenate([bona, spoof])
    y = np.concatenate([np.ones_like(bona), np.zeros_like(spoof)])
    order = np.argsort(s, kind="mergesort")
    s, y = s[order], y[order]
    n_b, n_s = y.sum(), (1 - y).sum()
    # 임계값을 i번째 점수 '이상'을 진짜로 판정할 때
    frr = np.concatenate([[0], np.cumsum(y)]) / n_b          # 진짜를 가짜로
    far = 1 - np.concatenate([[0], np.cumsum(1 - y)]) / n_s  # 가짜를 진짜로
    i = int(np.argmin(np.abs(frr - far)))
    thr = s[i] if i < len(s) else s[-1] + 1e-6
    return float((frr[i] + far[i]) / 2), float(thr)


def rate_at(scores: np.ndarray, thr: float) -> float:
    """임계값 이상(=진짜로 통과)인 비율."""
    return float(np.mean(scores >= thr))


def save_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def load_aasist(name: str = "AASIST", device: str = "cuda", weights: Path | None = None):
    import torch
    sys.path.insert(0, str(RAW / "aasist"))
    from models.AASIST import Model  # noqa: E402
    conf = json.loads((RAW / "aasist" / "config" / f"{name}.conf").read_text())
    m = Model(conf["model_config"]).to(device)
    w = weights or (RAW / "aasist" / "models" / "weights" / f"{name}.pth")
    m.load_state_dict(torch.load(w, map_location=device))
    m.eval()
    return m


def aasist_scores(model, X: np.ndarray, bs: int = 16, device: str = "cuda") -> np.ndarray:
    # 배치를 키우면(예: 128) GPU 메모리가 넘쳐 공유 메모리로 밀려나 10배 이상 느려진다. 16이 안전.
    """X: (N, 64600) float32. 반환: 진짜 쪽 로짓(높을수록 진짜)."""
    import torch
    out = []
    with torch.no_grad():
        for i in range(0, len(X), bs):
            xb = torch.from_numpy(np.ascontiguousarray(X[i:i + bs], dtype=np.float32)).to(device)
            _, o = model(xb)
            out.append(o[:, 1].float().cpu().numpy())
    return np.concatenate(out)


def load_ecapa(device: str = "cuda"):
    from speechbrain.inference.speaker import EncoderClassifier
    from speechbrain.utils.fetching import LocalStrategy
    return EncoderClassifier.from_hparams(
        source="speechbrain/spkrec-ecapa-voxceleb",
        savedir=str(RAW / "models" / "spkrec-ecapa-voxceleb"),
        run_opts={"device": device}, local_strategy=LocalStrategy.COPY)


def ecapa_embed(model, waves: list[np.ndarray], device: str = "cuda") -> np.ndarray:
    """가변 길이 파형 리스트 → L2 정규화된 192차원 임베딩."""
    import torch
    embs = []
    with torch.no_grad():
        for w in waves:
            e = model.encode_batch(torch.from_numpy(w).unsqueeze(0).to(device)).squeeze()
            embs.append(torch.nn.functional.normalize(e, dim=0).cpu().numpy())
    return np.stack(embs)
