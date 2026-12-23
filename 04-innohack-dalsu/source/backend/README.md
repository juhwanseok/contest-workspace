# 조심상권 백엔드 (FastAPI)

## 설치 (Windows, PowerShell, `backend` 폴더에서)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
# 1) NVIDIA GPU용 torch를 먼저 설치 (GPU가 없으면 이 줄은 건너뛴다 → 2)에서 CPU 버전이 설치됨)
.venv\Scripts\python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
# 2) 나머지
.venv\Scripts\python -m pip install -r requirements.txt
```

- 누끼(배경 제거)용 `rembg` 모델(u2net, 약 170MB)은 **첫 판별 요청 때 자동으로 내려받습니다** (`%USERPROFILE%\.u2net`). 그래서 첫 요청은 오래 걸립니다.

## 실행

```powershell
copy .env.example .env   # 필요하면 값 수정
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

API 문서(직접 눌러 보기): http://localhost:8000/docs

## 환경 변수 (`.env`)

| 이름 | 기본값 | 설명 |
|---|---|---|
| `ALLOWED_ORIGINS` | `*` | 호출을 허용할 프론트엔드 주소 (쉼표로 여러 개) |
| `MODEL_DIR` | `...\innohack2026-josimsanggwon\ai\runs\convnext_tiny` | 분류 모델 폴더. `best.pt`, `classes.json`이 있어야 함 |
| `CONFIDENCE_THRESHOLD` | `0.5` | 1순위 확신도가 이보다 낮으면 `"unknown"`으로 답함 |
| `FISH_INFO_PATH` | 저장소 `data/fish.json` | 어종 정보 파일 |

모델 파일이 없어도 서버는 켜집니다. 이때 `/fish/identify`만 503을 돌려줍니다. 모델은 첫 판별 요청 때 한 번 불러옵니다 (서버 재시작 없이 모델 파일이 생기면 바로 쓰기 시작).

## API

### `GET /health`
`{"status": "ok"}`

### `POST /fish/identify` — 물고기 사진 판별
`multipart/form-data`, 필드 이름 `file` (JPG·PNG 등 사진, 10MB 이하)

```powershell
curl.exe -F "file=@fish.jpg" http://localhost:8000/fish/identify
```

응답 예:
```json
{
  "status": "identified",
  "class_id": "scorpionfish",
  "name_ko": "쏨뱅이",
  "confidence": 0.9132,
  "danger": "spine",
  "features": "...",
  "cautions": ["지느러미 가시를 맨손으로 잡지 마세요."],
  "source": "...",
  "warning": "쏨뱅이입니다. 지느러미 가시를 맨손으로 잡지 마세요.",
  "candidates": [
    {"class_id": "scorpionfish", "name_ko": "쏨뱅이", "confidence": 0.9132, "danger": "spine"},
    {"class_id": "rockfish", "name_ko": "조피볼락", "confidence": 0.0411, "danger": "none"},
    {"class_id": "greenling", "name_ko": null, "confidence": 0.0102, "danger": null}
  ],
  "cutout_png_base64": "iVBORw0KGgoAAAANSUhEUgAA..."
}
```

- `status`: `"identified"`(판별됨) 또는 `"unknown"`(확신도가 기준보다 낮음). `unknown`이면 `class_id`·`name_ko`·`danger`·`features`·`source`는 `null`, `warning`은 `"확인되지 않은 어종입니다. 함부로 만지거나 먹지 마세요."` (위험 어종 후보가 있으면 그 경고가 덧붙음)
- `confidence`: 1순위 확신도 (0~1)
- `danger`: `"none"`, `"spine"`(가시 주의), `"poison"`(먹으면 위험)
- `warning`: 화면에 눈에 띄게 보여 줄 경고. 없으면 `null`
  - 위험 어종으로 판별되면 그 주의 문구
  - 1순위가 위험 어종이 아니어도 2·3순위에 위험 어종이 15% 이상이면 `"쏨뱅이일 가능성도 있습니다. ..."`
- `candidates`: 확신도 상위 3개
- `cutout_png_base64`: 배경을 지운 투명 PNG (base64). 프론트에서 `<img src="data:image/png;base64,{값}">`로 표시. 배경 제거에 실패하면 `null`
- `fish.json`에 아직 정보가 없는 어종이면 `class_id`는 나오고 `name_ko`·`features` 등은 `null`

오류: `400` 사진이 아니거나 10MB 초과 / `503` 모델이 아직 준비되지 않음. 본문은 `{"detail": "한국어 메시지"}`.

### `GET /fish/photo-guide` — 사진 찍는 요령
```json
{"tips": ["물고기를 바닥(평평하고 무늬 없는 곳)에 내려놓고, 바로 위에서 내려다보며 찍어 주세요.", "..."]}
```

### `GET /fish/classes` — 판별 가능한 어종 목록
```json
{"classes": [{"class_id": "black_seabream", "name_ko": null, "danger": null}, {"class_id": "scorpionfish", "name_ko": "쏨뱅이", "danger": "spine"}, "..."]}
```

## 시연용 공개 주소 (Cloudflare 임시 터널)
원격 PC라 폰과 같은 와이파이가 아니어도, 터널로 서버를 인터넷 주소(https)로 열 수 있습니다.

```powershell
powershell -ExecutionPolicy Bypass -File backend\start_demo.ps1
```
- `C:\src\cloudflared\cloudflared.exe`(Cloudflare 공식 배포본)가 필요합니다.
- 실행하면 `https://xxxx.trycloudflare.com` 주소가 출력됩니다. **주소는 켤 때마다 바뀝니다.**
- 켜 있는 동안은 누구나 그 주소로 접속할 수 있으니 **시연할 때만 켜고 Ctrl+C로 끄세요.**
- https 주소라 아이폰 Safari에서도 카메라/사진 업로드가 동작합니다.

## 데이터 조회 API
`data/*.json`을 읽어 돌려줍니다. 데이터 파일을 고치면 서버를 다시 켜지 않아도 다음 요청부터 반영됩니다. 모든 API는 `/docs`에서 직접 눌러 시험할 수 있습니다.

| 주소 | 돌려주는 것 | 앱 화면 |
|---|---|---|
| `GET /shops` | 가게 목록(요약). 시연 가게가 맨 앞. `?featured=true`, `?water_type=sea\|fresh`, `?district=영도구`로 거르기 | 지도 |
| `GET /shops/{id}` | 가게 전체 정보(시연 가게는 가격표·운영시간·대여 품목) + 추천 낚시터(이용요금 포함) | 가게 상세 |
| `GET /spots` | 낚시터 목록(요약). `?water_type=`, `?indoor=` | — |
| `GET /spots/{id}` | 낚시터 정보 + 이용요금 + 채비 가이드 요약 + 이 낚시터를 추천하는 가게 | 낚시터 상세 |
| `GET /guides`, `GET /guides/{id}` | 채비 가이드(단계, 준비물과 참고 가격, 안전 수칙) | 채비 가이드 |
| `GET /estimate?shop_id=&spot_id=&adults=1` | 오늘 예상 비용(이용료+낚싯대 대여+미끼) + "장비를 샀다면" 비교 | 비용 요약 카드 |
| `GET /prices` | 조사한 가격 자료 전체 | — |

시연 흐름 예시:
```
GET /shops?featured=true                         → shop-demo-dongsam
GET /shops/shop-demo-dongsam                     → 06:00-16:30, 낚싯대 5,000원, 추천 낚시터 spot-202032800001000001
GET /spots/spot-202032800001000001               → 성인 25,000원, 가이드 guide-sea
GET /guides/guide-sea                            → 단계별 채비, 준비물 가격
GET /estimate?shop_id=shop-demo-dongsam&spot_id=spot-202032800001000001
                                                 → 합계 34,500원 / 장비를 샀다면 31,900~104,000원
```
금액은 모두 조사 시점 참고값이라 응답에 `price_note`(“실제 가격은 가게·낚시터에 확인”)가 함께 옵니다.

## 아이폰 시연 순서
1. **앱 화면 만들기 (처음 한 번, 화면을 고쳤을 때마다):** `frontend` 폴더에서 `flutter build web`. 백엔드가 `frontend/build/web`을 같은 주소로 제공합니다.
2. **서버 켜기:** `powershell -ExecutionPolicy Bypass -File backend\start_demo.ps1` — 서버, 터널, 모델 미리 불러오기(`GET /fish/warmup`)가 한 번에 됩니다. 출력된 `https://….trycloudflare.com` 주소가 아이폰에서 열 주소입니다 (켤 때마다 바뀜).
3. **아이폰 Safari로 그 주소 열기.** 첫 로딩에 몇 초 걸리니 시연 전에 한 번 열어 두세요. 주소가 https라서 카메라와 위치를 쓸 수 있습니다.
4. **권한 허용:** 카메라(물고기 사진)와 위치(어항 기록). 위치를 막아도 기록은 위치 없이 저장됩니다.
5. **시연 순서:** 홈 → 장비 대여(지도에서 가게 선택 → 장비 가격) → 장소 추천(낚시터와 오늘 예상 비용) → 장비 세팅 → 카메라(물고기를 바닥에 놓고 위에서 찍기) → 결과(어종·주의사항) → 내 어항에 담기 → 사진 지도·홈 어항.
6. **끝나면 서버 창에서 Ctrl+C.** 켜 있는 동안은 주소를 아는 누구나 접속할 수 있습니다.

참고: 예약·승인·반납·후기·업소 운영 화면은 상단에 "시연 화면 · 실제 예약은 이루어지지 않아요"가 표시됩니다. 지도 타일은 인터넷이 필요합니다.
