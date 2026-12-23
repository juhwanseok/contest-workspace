"""전화 채널 시뮬레이션.

16 kHz 원음을 실제 전화망 코덱으로 인코딩→디코딩한 뒤 다시 16 kHz로 돌려준다.
코덱은 imageio-ffmpeg에 들어 있는 ffmpeg 바이너리를 쓴다 (AMR-NB/WB, GSM, G.711, Opus 포함).

조건 이름 → (설명, ffmpeg 인코딩 인자)
"""
from __future__ import annotations

import os
import subprocess
import tempfile

import numpy as np
import soundfile as sf
import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
SR = 16000

# name: (한국어 설명, 컨테이너 확장자, 인코더 인자)
CONDITIONS: dict[str, tuple[str, str, list[str]] | None] = {
    "clean":      ("원음 16kHz", "", []),
    "nb8k":       ("협대역 8kHz (300-3400Hz)", "wav", ["-af", "highpass=f=300,lowpass=f=3400", "-ar", "8000", "-c:a", "pcm_s16le"]),
    "g711":       ("유선 G.711 μ-law 8kHz", "wav", ["-af", "highpass=f=300,lowpass=f=3400", "-ar", "8000", "-c:a", "pcm_mulaw"]),
    "gsm":        ("2G GSM-FR 13kbps", "gsm", ["-ar", "8000", "-ac", "1", "-c:a", "libgsm"]),
    "amrnb_12k":  ("휴대폰 AMR-NB 12.2kbps", "amr", ["-ar", "8000", "-ac", "1", "-c:a", "libopencore_amrnb", "-b:a", "12.2k"]),
    "amrnb_4k":   ("휴대폰 AMR-NB 4.75kbps (약전계)", "amr", ["-ar", "8000", "-ac", "1", "-c:a", "libopencore_amrnb", "-b:a", "4.75k"]),
    "amrwb":      ("VoLTE HD AMR-WB 12.65kbps", "amr", ["-ar", "16000", "-ac", "1", "-c:a", "libvo_amrwbenc", "-b:a", "12.65k", "-f", "amr"]),
    "opus_voip":  ("인터넷전화 Opus 12kbps", "ogg", ["-ar", "16000", "-ac", "1", "-c:a", "libopus", "-b:a", "12k", "-application", "voip"]),
}


def _run(args: list[str]) -> None:
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args],
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode(errors="replace")[:500])


def apply(x: np.ndarray, cond: str, snr_db: float | None = None, seed: int = 0) -> np.ndarray:
    """x: float32 mono 16 kHz. 반환: float32 mono 16 kHz."""
    if cond not in CONDITIONS:
        raise KeyError(cond)
    y = x.astype(np.float32)
    if snr_db is not None:  # 통화 배경 소음: 코덱 앞단에서 섞는다 (마이크에 들어오는 소음)
        rng = np.random.default_rng(seed)
        noise = rng.standard_normal(len(y)).astype(np.float32)
        # 1/f 성향의 생활 소음 대신 간단히 대역제한 백색잡음을 쓴다
        p_sig = float(np.mean(y ** 2)) + 1e-12
        p_noise = p_sig / (10 ** (snr_db / 10))
        y = y + noise * np.sqrt(p_noise)
        y = np.clip(y, -1, 1)
    if cond == "clean":
        return y
    _, ext, enc = CONDITIONS[cond]
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "in.wav")
        mid = os.path.join(td, f"mid.{ext}")
        out = os.path.join(td, "out.wav")
        sf.write(src, y, SR, subtype="PCM_16")
        _run(["-i", src, *enc, mid])
        _run(["-i", mid, "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", out])
        z, sr = sf.read(out, dtype="float32")
    assert sr == SR
    return z


def _codec_args(codec: str, br: str | None) -> tuple[str, list[str], int]:
    """코덱 이름 → (확장자, 인코딩 인자, 코덱 표본화율)."""
    if codec == "amrnb":
        return "amr", ["-ar", "8000", "-ac", "1", "-c:a", "libopencore_amrnb", "-b:a", br or "12.2k"], 8000
    if codec == "amrwb":
        return "amr", ["-ar", "16000", "-ac", "1", "-c:a", "libvo_amrwbenc", "-b:a", br or "12.65k", "-f", "amr"], 16000
    if codec == "g711u":
        return "wav", ["-ar", "8000", "-ac", "1", "-c:a", "pcm_mulaw"], 8000
    if codec == "g711a":
        return "wav", ["-ar", "8000", "-ac", "1", "-c:a", "pcm_alaw"], 8000
    if codec == "opus":
        return "ogg", ["-ar", "16000", "-ac", "1", "-c:a", "libopus", "-b:a", br or "16k", "-application", "voip"], 16000
    if codec == "gsm":
        return "gsm", ["-ar", "8000", "-ac", "1", "-c:a", "libgsm"], 8000
    raise KeyError(codec)


def packet_loss(w: np.ndarray, rate: float, seed: int = 0, frame_ms: int = 20) -> np.ndarray:
    """20ms 패킷 단위로 rate 확률만큼 잃고, 잃은 구간은 직전 패킷을 0.6배로 줄여 반복한다(연속 손실 시 계속 감쇠).
    인터넷전화 수신측의 가장 단순한 손실 은닉(PLC)을 흉내 낸 것으로, 실제 Opus PLC보다 흔적이 뚜렷할 수 있다."""
    if rate <= 0:
        return w
    rng = np.random.default_rng(seed)
    n = SR * frame_ms // 1000
    y = w.copy()
    prev = np.zeros(n, dtype=np.float32)
    for i in range(0, len(y) - n + 1, n):
        if rng.random() < rate:
            prev = prev * 0.6
            y[i:i + n] = prev
        else:
            prev = y[i:i + n].copy()
    return y


def apply_chain(x: np.ndarray, chain: list[tuple[str, str | None]], snr_db: float | None = None,
                seed: int = 0) -> np.ndarray:
    """여러 코덱을 차례로 거친 통화 경로를 흉내 낸다. 예: [("opus","12k"),("amrnb","7.4k"),("g711u",None)].
    각 단계는 인코딩→디코딩(트랜스코딩)이며 결과는 16 kHz float32."""
    y = apply(x, "clean", snr_db=snr_db, seed=seed) if snr_db is not None else x.astype(np.float32)
    with tempfile.TemporaryDirectory() as td:
        cur = os.path.join(td, "s0.wav")
        sf.write(cur, np.clip(y, -1, 1), SR, subtype="PCM_16")
        for k, (codec, br) in enumerate(chain):
            if codec == "plc":  # 인터넷 구간 패킷 손실 + 단순 손실 은닉(직전 20ms 반복, 감쇠)
                w, _ = sf.read(cur, dtype="float32")
                w = packet_loss(w, float(br), seed=seed + k)
                cur = os.path.join(td, f"s{k + 1}.wav")
                sf.write(cur, w, SR, subtype="PCM_16")
                continue
            ext, enc, _ = _codec_args(codec, br)
            mid = os.path.join(td, f"m{k}.{ext}")
            nxt = os.path.join(td, f"s{k + 1}.wav")
            _run(["-i", cur, *enc, mid])
            _run(["-i", mid, "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", nxt])
            cur = nxt
        z, sr = sf.read(cur, dtype="float32")
    assert sr == SR
    return z


if __name__ == "__main__":  # 자가 점검: 1초 사인파가 모든 조건을 통과하는지
    t = np.arange(SR) / SR
    x = 0.3 * np.sin(2 * np.pi * 440 * t).astype(np.float32)
    for c, (desc, _, _) in CONDITIONS.items():
        y = apply(x, c)
        print(f"{c:10s} {desc:28s} len={len(y)} rms={np.sqrt(np.mean(y**2)):.3f}")
    y = apply(x, "amrnb_12k", snr_db=10)
    print("amrnb_12k+snr10 ok", len(y))
