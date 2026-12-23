"""ConvNeXt-Tiny(사전학습)를 우리 26개 어종으로 파인튜닝한다.

실행: ai/.venv/Scripts/python ai/scripts/train.py
입력: ai/dataset/splits.csv
결과: ai/runs/convnext_tiny/ (best.pt, classes.json, report.json, report.txt)

- 마지막 층을 우리 어종 수만큼의 출력으로 바꾼다 → 출력은 학습한 어종으로만 나온다
- 1단계: 마지막 층만 학습 / 2단계: 전체를 낮은 학습률로 학습
- 사진이 적은 어종은 더 자주 뽑고 매번 다르게 증강한다 (증강은 학습용에만)
- 시험 결과로 확신 기준별 '확인되지 않음' 비율과 정확도를 함께 계산한다
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import timm
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset, WeightedRandomSampler
from torchvision import transforms as T

AI = Path(__file__).resolve().parents[1]
DS = AI / "dataset"
OUT = AI / "runs" / "convnext_tiny"
MODEL = "convnext_tiny.fb_in22k_ft_in1k"
DANGER = {"pufferfish", "scorpionfish", "waspfish", "lionfish", "catfish_eel", "rabbitfish", "stingray"}
EPOCHS_HEAD, EPOCHS_FULL = 3, 15
BATCH, SIZE = 48, 224

MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
TRAIN_TF = T.Compose([
    T.RandomResizedCrop(SIZE, scale=(0.55, 1.0), ratio=(0.75, 1.33)),
    T.RandomHorizontalFlip(),                      # 좌우 뒤집기 (위아래는 하지 않음)
    T.RandomRotation(15),
    T.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.15, hue=0.02),  # 색은 약하게만
    T.RandomApply([T.GaussianBlur(5, sigma=(0.1, 1.5))], p=0.2),
    T.ToTensor(), T.Normalize(MEAN, STD),
])
EVAL_TF = T.Compose([T.Resize(int(SIZE * 1.14)), T.CenterCrop(SIZE), T.ToTensor(), T.Normalize(MEAN, STD)])


class Fish(Dataset):
    def __init__(self, df, tf):
        self.files, self.labels, self.tf = df["file"].tolist(), df["label"].tolist(), tf

    def __len__(self):
        return len(self.files)

    def __getitem__(self, i):
        return self.tf(Image.open(DS / self.files[i]).convert("RGB")), self.labels[i]


def run_epoch(model, loader, opt, scaler, crit, train, dev):
    model.train(train)
    tot, correct, loss_sum = 0, 0, 0.0
    with torch.set_grad_enabled(train):
        for x, y in loader:
            x, y = x.to(dev, non_blocking=True), y.to(dev, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                out = model(x)
                loss = crit(out, y)
            if train:
                opt.zero_grad(set_to_none=True)
                loss.backward()
                opt.step()
            tot += len(y)
            correct += (out.argmax(1) == y).sum().item()
            loss_sum += loss.item() * len(y)
    return loss_sum / tot, correct / tot


@torch.no_grad()
def predict(model, loader, dev):
    model.eval()
    probs, ys = [], []
    for x, y in loader:
        with torch.autocast("cuda", dtype=torch.bfloat16):
            probs.append(model(x.to(dev)).float().softmax(1).cpu())
        ys.append(y)
    return torch.cat(probs).numpy(), torch.cat(ys).numpy()


def main():
    torch.manual_seed(0)
    dev = "cuda"
    df = pd.read_csv(DS / "splits.csv")
    classes = sorted(df["class_id"].unique())
    idx = {c: i for i, c in enumerate(classes)}
    df["label"] = df["class_id"].map(idx)
    tr, va, te = (df[df["split"] == s].reset_index(drop=True) for s in ("train", "val", "test"))
    print(f"학습 {len(tr)} / 검증 {len(va)} / 시험 {len(te)}, 분류 {len(classes)}개")

    # 사진이 적은 어종을 더 자주 뽑는다 → 한 회차에 분류별로 비슷한 수가 학습됨
    counts = tr["label"].value_counts()
    weights = tr["label"].map(lambda l: 1.0 / counts[l]).values
    sampler = WeightedRandomSampler(torch.tensor(weights, dtype=torch.double), num_samples=len(tr), replacement=True)
    kw = dict(batch_size=BATCH, num_workers=6, pin_memory=True, persistent_workers=True)
    tl = DataLoader(Fish(tr, TRAIN_TF), sampler=sampler, **kw)
    vl = DataLoader(Fish(va, EVAL_TF), shuffle=False, **kw)
    el = DataLoader(Fish(te, EVAL_TF), shuffle=False, **kw)

    model = timm.create_model(MODEL, pretrained=True, num_classes=len(classes)).to(dev)
    crit = nn.CrossEntropyLoss(label_smoothing=0.1)
    OUT.mkdir(parents=True, exist_ok=True)
    best, log = -1.0, []

    for stage, epochs, lr in (("head", EPOCHS_HEAD, 1e-3), ("full", EPOCHS_FULL, 1e-4)):
        for n, p in model.named_parameters():
            p.requires_grad = stage == "full" or n.startswith("head")
        opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lr, weight_decay=0.05)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
        for ep in range(epochs):
            t0 = time.time()
            trl, tra = run_epoch(model, tl, opt, None, crit, True, dev)
            val, vaa = run_epoch(model, vl, None, None, crit, False, dev)
            sched.step()
            log.append(dict(stage=stage, epoch=ep + 1, train_acc=tra, val_acc=vaa, train_loss=trl, val_loss=val))
            print(f"[{stage} {ep + 1}/{epochs}] 학습 정확도 {tra:.3f} / 검증 정확도 {vaa:.3f} ({time.time() - t0:.0f}초)", flush=True)
            if vaa > best:
                best = vaa
                torch.save(model.state_dict(), OUT / "best.pt")

    model.load_state_dict(torch.load(OUT / "best.pt"))
    P, Y = predict(model, el, dev)
    pred, conf = P.argmax(1), P.max(1)
    rep = {"model": MODEL, "classes": classes, "best_val_acc": best, "log": log,
           "test_n": int(len(Y)), "test_top1": float((pred == Y).mean())}
    per = []
    for c in classes:
        k = Y == idx[c]
        per.append(dict(class_id=c, n=int(k.sum()), acc=float((pred[k] == Y[k]).mean()) if k.any() else None,
                        n_out=int(((te["env"] == "out").values & k).sum())))
    rep["per_class"] = per
    # 위험 어종을 위험하지 않은 어종으로 잘못 판정한 경우
    dz = [i for i, c in enumerate(classes) if c in DANGER]
    miss = [(classes[y], classes[p], float(cf)) for y, p, cf in zip(Y, pred, conf) if y in dz and p not in dz]
    rep["danger_missed"] = miss
    # 확신 기준별: 기준 미만은 '확인되지 않음' 처리
    rep["thresholds"] = [dict(th=th, answered=float((conf >= th).mean()),
                              acc_when_answered=float((pred[conf >= th] == Y[conf >= th]).mean()) if (conf >= th).any() else None,
                              danger_missed=sum(1 for y, p, cf in zip(Y, pred, conf) if cf >= th and y in dz and p not in dz))
                         for th in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)]
    out_mask = (te["env"] == "out").values
    rep["test_top1_out_only"] = float((pred[out_mask] == Y[out_mask]).mean()) if out_mask.any() else None
    (OUT / "classes.json").write_text(json.dumps(classes, ensure_ascii=False), encoding="utf-8")
    (OUT / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n시험 정확도(1순위) {rep['test_top1']:.3f} / 물 밖 사진만 {rep['test_top1_out_only']}")
    print("위험 어종 놓침:", len(miss), miss[:10])
    for r in rep["thresholds"]:
        print(r)
    for r in per:
        print(r)


if __name__ == "__main__":
    main()
