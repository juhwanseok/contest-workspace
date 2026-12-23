"""실험 5 준비: '새 수법 신고 → 재학습' 순환을 흉내 내기 위해, 학습용 화자(train)로 kNN-VC 변조 음성을 만든다.

평가용 변조 음성(E1b)과 피해자·공격자 발화가 겹치지 않게 한다.
- 피해자: LA train 화자 20명 (평가 피해자는 eval 화자라 겹치지 않음)
- 공격자 발화: dev의 진짜 발화 중 E1b에서 쓰지 않은 것
- 참조 길이: 10, 30초
산출: raw/clones/knnvc_train/*.wav, raw/clones/knnvc_train_list.json (index 형식, spoof만)
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict

import numpy as np
import soundfile as sf
import torch

from common import RAW, load, read_cm_protocol, save_json

SR = 16000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-src", type=int, default=10)
    ap.add_argument("--refs", default="10,30")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    refs = [int(r) for r in a.refs.split(",")]

    used = set()
    ev_list = json.loads((RAW / "clones" / "knnvc_list.json").read_text(encoding="utf-8"))["items"]
    for it in ev_list:
        if it["label"] == "spoof":
            used.add(it["utt"].rsplit("_", 3)[-3] + "_" + it["utt"].rsplit("_", 3)[-2] + "_"
                     + it["utt"].rsplit("_", 3)[-1].replace(".wav", ""))
    tr = read_cm_protocol("train")
    bona_by_spk = defaultdict(list)
    for spk, utt, _, lab in tr:
        if lab == "bonafide":
            bona_by_spk[spk].append(utt)
    src_pool = [r[1] for r in read_cm_protocol("dev") if r[3] == "bonafide" and r[1] not in used]

    torch.hub.set_dir(str(RAW / "models" / "hub"))
    vc = torch.hub.load("bshall/knn-vc", "knn_vc", prematched=True, trust_repo=True, pretrained=True, device="cuda")
    outdir = RAW / "clones" / "knnvc_train"
    outdir.mkdir(parents=True, exist_ok=True)
    items = []
    for v in sorted(bona_by_spk):
        pool = bona_by_spk[v][:]
        rng.shuffle(pool)
        ref_wav = []
        for u in pool:
            ref_wav.append(load(u))
            if sum(len(w) for w in ref_wav) >= max(refs) * SR:
                break
        ref_all = np.concatenate(ref_wav)
        srcs = rng.sample(src_pool, a.n_src)
        for R in refs:
            mset = vc.get_matching_set([torch.from_numpy(ref_all[: R * SR]).float()], vad_trigger_level=0)
            for su in srcs:
                q = vc.get_features(torch.from_numpy(load(su)).float(), vad_trigger_level=0)
                y = np.clip(vc.match(q, mset, topk=4).numpy().astype(np.float32), -1, 1)
                f = outdir / f"{v}_{R:02d}s_{su}.wav"
                sf.write(f, y, SR, subtype="PCM_16")
                rel = str(f.relative_to(RAW.parent)).replace("\\", "/")
                items.append({"spk": v, "utt": rel, "attack": f"kNNVC-{R:02d}s", "label": "spoof"})
        print(f"train victim {v} done", flush=True)
    save_json({"items": items}, RAW / "clones" / "knnvc_train_list.json")
    print(f"{len(items)} clones", flush=True)


if __name__ == "__main__":
    main()
