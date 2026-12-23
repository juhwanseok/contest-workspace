# MetalScope

MetalScope는 철강 표면 사진을 정상과 결함으로 분류하는 Windows 데스크톱 프로젝트입니다. 단일 ResNet18 CNN으로 먼저 검사하고, 지정한 점수 구간에서 DeiT-Tiny ViT로 재검사합니다. 최종 결과는 **자동 정상**, **자동 결함**, **담당자 검토**로 표시합니다.

## 실행

저장소를 받은 폴더에서 PowerShell을 열고 아래 명령을 실행합니다. Windows와 Python 3.12 기준입니다.

```powershell
py -3.12 -m venv .venv-stress
.\.venv-stress\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-stress\Scripts\python.exe -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cpu
.\Start-MetalScope-Competition.cmd
```

NVIDIA GPU를 사용하는 경우 [PyTorch 설치 안내](https://pytorch.org/get-started/locally/)에서 환경에 맞는 CUDA 설치 명령을 사용합니다. 원래 실험 환경은 PyTorch 2.11.0과 torchvision 0.26.0의 CUDA 12.8 빌드를 사용했습니다.

- **공정 시연**에서 **사진 선택 후 검사**를 누르면, 사진이 컨베이어의 검사 지점으로 이동하고 실제 모델이 검사합니다.
- 기본 예제는 [Severstal 데이터](https://www.kaggle.com/c/severstal-steel-defect-detection/data)에서 `5a8644849.jpg`, `000a4bcdd.jpg`, `059000a4f.jpg`를 받아 `metal_stress/data/severstal/train_images/`에 놓으면 표시됩니다. 순서는 자동 정상, 자동 결함, 담당자 검토입니다. 파일을 구하기 전에도 보유한 사진을 선택해 검사할 수 있습니다.
- **기록 조회**에서는 파일명과 판정 상태로 검색합니다. **로컬 대화**에서 ‘최근 3개 검사 결과 보여줘’라고 입력하면 저장된 기록을 바로 조회합니다. 사진 이름을 클릭하면 저장 원본이 열립니다.
- **Gemma 대화와 쉬운 설명**은 선택 기능입니다. [Ollama for Windows](https://docs.ollama.com/windows)를 설치하고 `ollama pull gemma4:31b`를 실행합니다. 앱은 로컬 Ollama에 요청합니다. 모델 추론, 최근 검사 직접 조회와 사진 미리보기는 Ollama 없이 사용할 수 있습니다.

## 검사 기준

| 단계 | 처리 기준 |
| --- | --- |
| 1차 CNN | 결함 점수 **0.799620 이상**이면 1차 결함 예측 |
| 2차 ViT | CNN 점수 **0.500~0.999**에서 호출 |
| 점수 결합 | CNN 로짓 40%, ViT 로짓 60% |
| 최종 처리 | 결합 로짓 **−0.608775 이하**는 자동 정상, **2.668020 이상**은 자동 결함, 그 사이는 담당자 검토 |
| 입력 크기 | 검증 크기 **1600×256** 밖의 사진에는 별도 검토 조건 적용 |

판정 기준의 전체 정밀도와 체크포인트 정보는 [실행 설정](metal_stress/second_stage_fp_20261111_v1/selective_release.json)에 있습니다. 컨베이어와 검출기는 GUI 시뮬레이션이며, 모델은 사진을 실제로 검사합니다.

## 실험 결과

Severstal의 학습 원본 8,368장, 검증 600장, 별도 보정 600장, 시험 3,000장을 사용했습니다. **39,000입력은 시험 원본 3,000장에 13조건을 적용한 수**입니다. 아래 화살표는 단일 CNN과 경계 사례의 담당자 검토를 적용한 기준에서 CNN·ViT 방식으로 바뀔 때의 차이입니다.

| 시험 범위 | 담당자 검토 | 정상 오경보 | 자동 정상으로 처리된 결함 |
| --- | ---: | ---: | ---: |
| 원본 3,000장 | 72 → 70 | 36 → 28 | 63 → 61 |
| 13조건 39,000입력 | 1,698 → 1,454 | 415 → 317 | 1,330 → 1,166 |

외부 KSDD1의 중복 제거 비교에서는 결함 주석이 있는 영상 50건을 모두 놓쳤습니다. 적용할 생산라인의 사진으로 별도 보정 및 검증이 필요합니다. [상세 실험 기록](metal_stress/second_stage_fp_20261111_v1/방법론_후속검증.md)

## 폴더 구성

| 경로 | 내용 |
| --- | --- |
| `Start-MetalScope-Competition.cmd` | Windows 실행 파일 |
| `metal_stress/desktop/` | 검사, 공정 시연, 기록 조회, 로컬 대화 GUI |
| `metal_stress/experiment_*.py` | 실행 모델의 구조와 관련 학습 코드 |
| `metal_stress/second_stage_fp_20261111_v1/` | 고정 정책과 실험 결과 |
| `metal_stress/literature_expansion_20261008_v1/D4/` | ResNet18 체크포인트 |
| `metal_stress/vit_tuning_20261008_v1/R8/` | DeiT-Tiny 체크포인트 |

## 저장소에 포함하지 않은 것

이 저장소는 프로젝트 원본 데이터셋과 개인 기록을 제외했습니다. 실행 후 생성되는 `metal_stress/desktop_data/`의 사진·검사 이력·대화 기록과 `metal_stress/pipeline_runs/`의 결과는 Git에서 제외됩니다.
