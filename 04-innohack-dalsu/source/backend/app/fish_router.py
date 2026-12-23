"""물고기 사진 판별 API (/fish/...)."""
import io

from fastapi import APIRouter, File, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from . import fish_service as svc

router = APIRouter(prefix="/fish", tags=["fish"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB

PHOTO_GUIDE = [
    "물고기를 바닥(평평하고 무늬 없는 곳)에 내려놓고, 바로 위에서 내려다보며 찍어 주세요.",
    "머리부터 꼬리까지 물고기 전체가 화면 안에 들어오게 찍어 주세요.",
    "밝은 곳에서 찍고, 그림자나 빛 반사가 물고기를 가리지 않게 해 주세요.",
    "가시가 있을 수 있으니 손으로 들고 찍지 말고, 맨손으로 지느러미 근처를 잡지 마세요.",
    "찍기 전에 카메라 렌즈의 물기와 얼룩을 닦아 주세요.",
]


def _read_image(file: UploadFile) -> Image.Image:
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(400, "사진 파일이 비어 있습니다.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "사진 크기가 너무 큽니다. 10MB 이하로 올려 주세요.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
        img = ImageOps.exif_transpose(img)  # 휴대폰 사진의 회전 정보를 반영
        return img.convert("RGB")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, "사진 파일이 아닙니다. JPG나 PNG 사진을 올려 주세요.")


@router.post("/identify")
def identify(file: UploadFile = File(..., description="물고기 사진 (10MB 이하)")):
    """사진 속 물고기의 어종을 판별하고, 배경을 지운 사진(누끼)과 어종 정보를 돌려준다."""
    img = _read_image(file)
    try:
        ranked = svc.classify(img)
    except svc.ModelNotReady as e:
        svc.log.warning("%s", e)
        raise HTTPException(503, "어종 판별 모델이 아직 준비되지 않았습니다. 잠시 후 다시 시도해 주세요.")
    cutout = svc.cutout_png_base64(img)
    return svc.build_result(ranked, cutout)


@router.get("/warmup")
def warmup():
    """어종 판별 모델과 배경 제거 모델을 미리 불러온다.

    서버를 켠 뒤 첫 사진은 모델을 불러오느라 10초쯤 걸리므로, 시연 직전에 한 번 부른다.
    """
    blank = Image.new("RGB", (256, 256), (128, 128, 128))
    try:
        svc.classify(blank)
    except svc.ModelNotReady as e:
        svc.log.warning("%s", e)
        raise HTTPException(503, "어종 판별 모델이 아직 준비되지 않았습니다.")
    svc.cutout_png_base64(blank)
    return {"status": "ready"}


@router.get("/photo-guide")
def photo_guide():
    """판별이 잘 되도록 사진 찍는 요령."""
    return {"tips": PHOTO_GUIDE}


@router.get("/classes")
def classes():
    """판별할 수 있는 어종 목록 (fish.json에 정보가 없으면 name_ko는 null)."""
    info = svc.fish_info()
    return {
        "classes": [
            {
                "class_id": cid,
                "name_ko": (info.get(cid) or {}).get("name_ko"),
                "danger": svc.danger_of(cid, info),
            }
            for cid in svc.class_list()
        ]
    }
