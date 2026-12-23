"""내려받은 사진을 촬영 환경(물 밖 / 수면 / 물속)으로 판별하고 학습·검증·시험으로 나눈다.

실행: ai/.venv/Scripts/python ai/scripts/split_dataset.py
입력: ai/dataset/manifest.csv
결과: ai/dataset/splits.csv  (file, class_id, role, species, env, split)

나누는 규칙
- 촬영 환경: CLIP(학습 없이 문장으로 사진을 판별하는 모델)으로 판별, '죽음' 표시는 물 밖 쪽 보조 근거
- 시험(test): 우리 어종(target)의 실제 사진만. 물 밖 사진의 절반(분류당 최대 45장).
  물 밖 사진이 4장 미만이면 수면 사진, 그래도 없으면 물속 사진으로 채운다 (env로 구분해 기록)
- 나머지 중 15%를 검증(val), 나머지를 학습(train). 근연종은 학습·검증에만 들어간다
- 사진은 관찰 기록당 1장이라 같은 물고기가 양쪽에 들어가지 않는다
"""
import random
from pathlib import Path

import open_clip
import pandas as pd
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "dataset"
PROMPTS = {
    "out": ["a photo of a caught fish held in a person's hand",
            "a photo of a dead fish lying on the ground",
            "a photo of a fish on a fishing line or hook",
            "a photo of a fish on a boat deck, in a bucket or a cooler",
            "a photo of a fish on a cutting board or at a fish market"],
    "surface": ["a photo of a fish at the water surface seen from above",
                "a photo of a fish in shallow water near the shore"],
    "under": ["an underwater photo of a fish swimming in the sea",
              "a photo of a fish in an aquarium tank",
              "a scuba diving photo of a fish near coral or rocks"],
}
TEST_MAX = 45
MIN_OUT = 4
VAL_RATIO = 0.15


@torch.no_grad()
def classify_env(files):
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    model, _, prep = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k", device=dev)
    tok = open_clip.get_tokenizer("ViT-B-32")
    groups, texts = [], []
    for g, ps in PROMPTS.items():
        groups += [g] * len(ps)
        texts += ps
    t = model.encode_text(tok(texts).to(dev))
    t = t / t.norm(dim=-1, keepdim=True)
    out = []
    for i in range(0, len(files), 64):
        imgs = torch.stack([prep(Image.open(ROOT / f).convert("RGB")) for f in files[i:i + 64]]).to(dev)
        v = model.encode_image(imgs)
        v = v / v.norm(dim=-1, keepdim=True)
        p = (100 * v @ t.T).softmax(dim=-1).cpu()
        for row in p:
            score = {g: 0.0 for g in PROMPTS}
            for g, s in zip(groups, row.tolist()):
                score[g] += s
            out.append(score)
        print(f"  환경 판별 {min(i + 64, len(files))}/{len(files)}", end="\r", flush=True)
    print()
    return out


def main():
    m = pd.read_csv(ROOT / "manifest.csv")
    m = m[m["file"].map(lambda f: (ROOT / f).exists())].reset_index(drop=True)
    scores = classify_env(m["file"].tolist())
    m["p_out"] = [s["out"] for s in scores]
    m["p_under"] = [s["under"] for s in scores]
    m["env"] = [max(s, key=s.get) for s in scores]
    # '죽음' 표시가 있고 물속이 확실하지 않으면 물 밖으로 본다
    dead = m["dead"].astype(str) == "True"
    m.loc[dead & (m["env"] == "surface"), "env"] = "out"

    rng = random.Random(42)
    m["split"] = ""
    for cid, g in m.groupby("class_id"):
        tgt = g[g["role"] == "target"]
        test = []
        out_idx = tgt.index[tgt["env"] == "out"].tolist()
        rng.shuffle(out_idx)
        test += out_idx[: min(TEST_MAX, max(len(out_idx) // 2, min(len(out_idx), 2)))]
        for env in ("surface", "under"):
            if len(test) >= MIN_OUT:
                break
            more = tgt.index[(tgt["env"] == env)].difference(test).tolist()
            rng.shuffle(more)
            test += more[: MIN_OUT - len(test)]
        m.loc[test, "split"] = "test"
        rest = g.index.difference(test).tolist()
        rng.shuffle(rest)
        nval = max(1, round(len(rest) * VAL_RATIO))
        m.loc[rest[:nval], "split"] = "val"
        m.loc[rest[nval:], "split"] = "train"

    m.to_csv(ROOT / "splits.csv", index=False, encoding="utf-8")
    t = pd.crosstab(m["class_id"], m["split"])
    t["test_out"] = m[m["split"] == "test"].groupby("class_id")["env"].apply(lambda s: (s == "out").sum())
    t["all_out"] = m.groupby("class_id")["env"].apply(lambda s: (s == "out").sum())
    print(t.to_string())
    print("환경 분포:", m["env"].value_counts().to_dict())


if __name__ == "__main__":
    main()
