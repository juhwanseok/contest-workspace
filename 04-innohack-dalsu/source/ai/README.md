# 물고기 어종 분류 모델

ConvNeXt-Tiny(`convnext_tiny.fb_in22k_ft_in1k`)를 26개 어종으로 파인튜닝한 모델입니다.
사진·모델 파일은 용량이 커서 저장소에 올리지 않습니다 (`ai/.gitignore`).

## 다시 만드는 순서
```powershell
python -m venv ai/.venv
ai/.venv/Scripts/python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
ai/.venv/Scripts/python -m pip install timm open_clip_torch pandas scikit-learn pillow
python ai/scripts/download_inat.py              # iNaturalist 사진 내려받기 (분류별 최대 300장, 약 0.8GB)
ai/.venv/Scripts/python ai/scripts/split_dataset.py   # CLIP으로 물 밖/수면/물속 판별 후 학습·검증·시험 나누기
ai/.venv/Scripts/python ai/scripts/train.py           # 파인튜닝 → ai/runs/convnext_tiny/ (best.pt, classes.json, report.json)
```

## 데이터 규칙
- iNaturalist 연구등급, 사육 개체 제외, 라이선스 CC0·CC BY·CC BY-NC, 관찰 기록당 1장
- 사진이 부족한 어종은 같은 속의 근연종(생김새·안내 내용이 같은 종)으로 보충 — 학습·검증에만 사용
- 시험용은 우리 어종의 실제 물 밖 사진 위주 (부족하면 수면·물속 사진)
- 사진이 적은 어종은 더 자주 뽑고 매번 다르게 증강 (학습용에만)
- 사진 출처(촬영자·라이선스)는 `ai/dataset/manifest.csv`에 기록. **CC BY-NC 사진이 포함되어 있어 상업적 출시 전에는 CC0·CC BY 사진만으로 다시 학습해야 함**

## 결과 (2026-11-28)
- 시험 정확도(1순위): **89.3%** (시험 884장, 물 밖 사진만 89.2%)
- 확신 기준 0.5: 83%의 사진에 답하고, 답한 사진의 정확도 95.8%
- 위험 어종 시험 사진 180장 중 API 규칙(기준 0.5 + 위험 후보 경고)에서 경고 없이 통과한 사진 2장
- 시험 사진이 적은 어종(가자미류 4, 쏠배감펭 4, 노랑가오리 5, 미역치 11장)은 정확도 신뢰도가 낮음
