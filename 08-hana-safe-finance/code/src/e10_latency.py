"""실험 10: 판정 엔진(XLS-R 300M 고정 특징 + 분류 헤드)의 통화당 추론 시간과 실시간 계수 (r05 백로그 FEA-07, PT 'GPU 몇 장').

판정 단위는 E7·E9와 같은 4.04초 창(64,600 표본, 16 kHz)이다.
  - GPU(RTX 4090, fp16): 창 1개 지연(배치 1)과 처리량(배치 32) → 동시 통화 수 환산
  - CPU(fp32): 창 1개 지연 (GPU 없이 돌릴 때)
실시간 계수(RTF) = 처리 시간 / 4.04초. 1보다 작으면 통화보다 빨리 판정한다.
동시 통화 수 = 초당 처리 창 수 × 판정 간격(초). 판정 간격은 '통화 중 4.04초마다 한 번'(가장 촘촘한 경우)으로 계산한다.

사용법: python e10_latency.py
산출: results/e10_latency.json
"""
from __future__ import annotations

import platform
import time

import numpy as np
import torch

from common import NB_SAMP, RAW, RESULTS, save_json
from e7_ssl_detector import Head
from ssl_feats import extract, load_model

WIN_S = NB_SAMP / 16000


def timeit(fn, n, warm=3, sync=True):
    for _ in range(warm):
        fn()
    ts = []
    for _ in range(n):
        if sync:
            torch.cuda.synchronize()
        t = time.perf_counter()
        fn()
        if sync:
            torch.cuda.synchronize()
        ts.append(time.perf_counter() - t)
    return np.array(ts)


def main():
    rng = np.random.default_rng(0)
    X1 = (rng.standard_normal((1, NB_SAMP)) * 3000).astype(np.int16)
    X32 = (rng.standard_normal((32, NB_SAMP)) * 3000).astype(np.int16)
    m = load_model()
    h = Head().cuda().eval()
    h.load_state_dict(torch.load(RAW / "models" / "head_xlsr_phone_vc.pt"))

    def gpu1():
        f = torch.from_numpy(extract(m, X1, bs=1).astype(np.float32)).cuda()
        with torch.no_grad():
            h(f)

    def gpu32():
        f = torch.from_numpy(extract(m, X32, bs=32).astype(np.float32)).cuda()
        with torch.no_grad():
            h(f)

    t1 = timeit(gpu1, 100)
    t32 = timeit(gpu32, 20)
    win_per_s = 32 / np.median(t32)
    res = {
        "gpu": torch.cuda.get_device_name(0), "window_s": WIN_S,
        "gpu_fp16_batch1_ms": {"median": float(np.median(t1) * 1e3), "p95": float(np.percentile(t1, 95) * 1e3)},
        "gpu_fp16_batch1_rtf": float(np.median(t1) / WIN_S),
        "gpu_fp16_batch32_ms": float(np.median(t32) * 1e3),
        "gpu_windows_per_s": float(win_per_s),
        "gpu_concurrent_calls_at_1_window_per_4s": float(win_per_s * WIN_S),
        "gpu_mem_peak_mb": float(torch.cuda.max_memory_allocated() / 2**20),
    }
    # CPU fp32 (GPU 없는 경우)
    from transformers import Wav2Vec2Model
    from common import RAW as _R
    mc = Wav2Vec2Model.from_pretrained("facebook/wav2vec2-xls-r-300m", cache_dir=str(_R / "models" / "hf")).eval()
    x = torch.from_numpy(X1.astype(np.float32) / 32767)
    x = (x - x.mean(1, keepdim=True)) / (x.std(1, keepdim=True) + 1e-5)

    def cpu1():
        with torch.no_grad():
            mc(x, output_hidden_states=True)

    tc = timeit(cpu1, 10, warm=2, sync=False)
    res.update({"cpu": platform.processor(), "cpu_threads": torch.get_num_threads(),
                "cpu_fp32_batch1_ms": float(np.median(tc) * 1e3), "cpu_fp32_batch1_rtf": float(np.median(tc) / WIN_S)})
    save_json(res, RESULTS / "e10_latency.json")
    for k, v in res.items():
        print(k, v, flush=True)


if __name__ == "__main__":
    main()
