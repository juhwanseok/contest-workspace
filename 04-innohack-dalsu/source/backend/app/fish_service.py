"""물고기 사진 판별 기능: 어종 분류 모델, 누끼(배경 제거), 어종 정보(fish.json).

- 모델과 누끼 세션은 처음 쓸 때 한 번만 불러와 계속 재사용한다.
- 모델 파일이 없어도 서버는 켜진다. 판별 요청에만 ModelNotReady 오류를 낸다.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import threading
from pathlib import Path

from PIL import Image

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- 설정
REPO_ROOT = Path(__file__).resolve().parents[2]  # backend/app/ → 저장소 루트
DEFAULT_MODEL_DIR = Path(
    r"C:\Users\juhwan\Desktop\공모전\2026 동남권 이노베이션 해커톤\실험"
    r"\innohack2026-josimsanggwon\ai\runs\convnext_tiny"
)
MODEL_NAME = "convnext_tiny.fb_in22k_ft_in1k"
IMG_SIZE = 224
MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
CUTOUT_MAX_SIDE = 1024  # 누끼 결과가 너무 커지지 않도록 긴 변을 이 크기로 줄인다
DANGER_CANDIDATE_MIN = 0.15  # 2·3순위 위험 어종을 경고할 최소 확신도

# 분류 모델이 출력하는 어종 (classes.json이 없을 때 쓰는 기본값, 학습 코드와 같은 정렬 순서)
CLASS_IDS = sorted([
    "mackerel", "jack_mackerel", "goby", "rockfish", "greenling", "black_seabream", "red_seabream",
    "opaleye", "sea_bass", "wrasse", "mullet", "halfbeak", "flounder", "pufferfish", "scorpionfish",
    "waspfish", "lionfish", "catfish_eel", "rabbitfish", "stingray", "crucian_carp", "common_carp",
    "bluegill", "largemouth_bass", "catfish", "bullhead",
])

# 위험 어종. fish.json에 정보가 없어도 경고는 해야 하므로 이름·주의 문구를 코드에도 둔다.
DANGER_DEFAULTS: dict[str, dict[str, str]] = {
    "pufferfish": {"name_ko": "복어", "danger": "poison", "caution": "독이 있으니 절대 먹지 마세요."},
    "scorpionfish": {"name_ko": "쏨뱅이", "danger": "spine", "caution": "가시에 찔리지 않게 맨손으로 만지지 마세요."},
    "waspfish": {"name_ko": "미역치", "danger": "spine", "caution": "독가시에 찔리지 않게 맨손으로 만지지 마세요."},
    "lionfish": {"name_ko": "쏠배감펭", "danger": "spine", "caution": "독가시에 찔리지 않게 맨손으로 만지지 마세요."},
    "catfish_eel": {"name_ko": "쏠종개", "danger": "spine", "caution": "독가시에 찔리지 않게 맨손으로 만지지 마세요."},
    "rabbitfish": {"name_ko": "독가시치", "danger": "spine", "caution": "독가시에 찔리지 않게 맨손으로 만지지 마세요."},
    "stingray": {"name_ko": "노랑가오리", "danger": "spine", "caution": "꼬리 독가시에 찔리지 않게 맨손으로 만지지 마세요."},
}
DANGER_CLASSES = set(DANGER_DEFAULTS)

UNKNOWN_WARNING = "확인되지 않은 어종입니다. 함부로 만지거나 먹지 마세요."


def model_dir() -> Path:
    return Path(os.getenv("MODEL_DIR") or DEFAULT_MODEL_DIR)


def confidence_threshold() -> float:
    try:
        return float(os.getenv("CONFIDENCE_THRESHOLD", "0.5"))
    except ValueError:
        return 0.5


def fish_info_path() -> Path:
    return Path(os.getenv("FISH_INFO_PATH") or REPO_ROOT / "data" / "fish.json")


class ModelNotReady(Exception):
    """모델 파일이 아직 없거나 불러오지 못했을 때."""


# ---------------------------------------------------------------- 어종 정보 (fish.json)
_info_cache: tuple[float, dict[str, dict]] | None = None


def fish_info() -> dict[str, dict]:
    """fish.json을 {id: 정보} 형태로 돌려준다. 파일이 바뀌면 다시 읽는다."""
    global _info_cache
    path = fish_info_path()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        log.warning("어종 정보 파일이 없습니다: %s", path)
        return {}
    if _info_cache and _info_cache[0] == mtime:
        return _info_cache[1]
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
        info = {it["id"]: it for it in items if isinstance(it, dict) and "id" in it}
    except (OSError, ValueError) as e:
        log.warning("어종 정보 파일을 읽지 못했습니다 (%s): %s", path, e)
        return _info_cache[1] if _info_cache else {}
    _info_cache = (mtime, info)
    return info


def is_danger(class_id: str, info: dict[str, dict]) -> bool:
    entry = info.get(class_id)
    if entry and entry.get("danger") in ("spine", "poison"):
        return True
    return class_id in DANGER_CLASSES


def danger_of(class_id: str, info: dict[str, dict]) -> str | None:
    entry = info.get(class_id)
    if entry and entry.get("danger"):
        return entry["danger"]
    return DANGER_DEFAULTS.get(class_id, {}).get("danger")


def display_name(class_id: str, info: dict[str, dict]) -> str:
    """경고 문구용 이름. fish.json에 없으면 코드의 기본 이름, 그것도 없으면 class_id."""
    entry = info.get(class_id) or {}
    return entry.get("name_ko") or DANGER_DEFAULTS.get(class_id, {}).get("name_ko") or class_id


def caution_of(class_id: str, info: dict[str, dict]) -> str:
    entry = info.get(class_id) or {}
    cautions = entry.get("cautions") or []
    if cautions:
        return cautions[0]
    return DANGER_DEFAULTS.get(class_id, {}).get("caution", "맨손으로 만지거나 먹지 마세요.")


def class_list() -> list[str]:
    """모델 폴더의 classes.json, 없으면 기본 어종 목록."""
    try:
        return json.loads((model_dir() / "classes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return CLASS_IDS


# ---------------------------------------------------------------- 분류 모델
_model_lock = threading.Lock()
_model = None  # (model, classes, transform, device)


def _load_model():
    global _model
    if _model is not None:
        return _model
    with _model_lock:
        if _model is not None:
            return _model
        d = model_dir()
        weights = d / "best.pt"
        if not weights.is_file():
            raise ModelNotReady(f"모델 파일이 없습니다: {weights}")

        import timm
        import torch
        from torchvision import transforms as T

        classes_file = d / "classes.json"
        if classes_file.is_file():
            classes = json.loads(classes_file.read_text(encoding="utf-8"))
        else:
            # 학습 코드는 classes.json을 학습이 끝날 때 쓰므로, 학습 중에는 기본 목록(같은 정렬 순서)을 쓴다
            log.warning("classes.json이 없어 기본 어종 목록을 씁니다: %s", classes_file)
            classes = CLASS_IDS

        device = "cuda" if torch.cuda.is_available() else "cpu"
        try:
            state = torch.load(weights, map_location="cpu", weights_only=True)
            model = timm.create_model(MODEL_NAME, pretrained=False, num_classes=len(classes))
            model.load_state_dict(state)
        except Exception as e:  # 파일이 쓰이는 중이거나 어종 수가 맞지 않을 때
            raise ModelNotReady(f"모델을 불러오지 못했습니다: {e}") from e
        model.eval().to(device)
        tf = T.Compose([
            T.Resize(int(IMG_SIZE * 1.14)), T.CenterCrop(IMG_SIZE), T.ToTensor(), T.Normalize(MEAN, STD),
        ])
        log.info("어종 분류 모델을 불러왔습니다 (%s, 분류 %d개, %s)", d, len(classes), device)
        _model = (model, classes, tf, device)
        return _model


def classify(img: Image.Image) -> list[tuple[str, float]]:
    """RGB 이미지 → [(class_id, 확신도)] 확신도 높은 순."""
    import torch

    model, classes, tf, device = _load_model()
    x = tf(img).unsqueeze(0).to(device)
    with torch.inference_mode():
        probs = model(x).float().softmax(1)[0].cpu()
    order = probs.argsort(descending=True).tolist()
    return [(classes[i], float(probs[i])) for i in order]


# ---------------------------------------------------------------- 누끼 (배경 제거)
_rembg_lock = threading.Lock()
_rembg_session = None


def _get_rembg_session():
    global _rembg_session
    if _rembg_session is None:
        with _rembg_lock:
            if _rembg_session is None:
                from rembg import new_session

                _rembg_session = new_session("u2net")  # 처음 한 번 모델(~170MB)을 내려받는다
    return _rembg_session


def cutout_png_base64(img: Image.Image) -> str | None:
    """배경을 투명하게 지운 PNG를 base64 문자열로. 실패하면 None."""
    try:
        from rembg import remove

        small = img.copy()
        small.thumbnail((CUTOUT_MAX_SIDE, CUTOUT_MAX_SIDE))
        out = remove(small, session=_get_rembg_session())
        if not isinstance(out, Image.Image):
            out = Image.open(io.BytesIO(out))
        buf = io.BytesIO()
        out.convert("RGBA").save(buf, format="PNG", optimize=True)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        log.exception("누끼(배경 제거)에 실패했습니다")
        return None


# ---------------------------------------------------------------- 판별 결과 만들기
def build_result(ranked: list[tuple[str, float]], cutout: str | None) -> dict:
    info = fish_info()
    top3 = ranked[:3]
    candidates = [
        {
            "class_id": cid,
            "name_ko": (info.get(cid) or {}).get("name_ko"),
            "confidence": round(conf, 4),
            "danger": danger_of(cid, info),
        }
        for cid, conf in top3
    ]
    top_id, top_conf = ranked[0]
    identified = top_conf >= confidence_threshold()

    # 1순위가 위험 어종이 아닌데 2·3순위에 위험 어종이 꽤 높게 나오면 경고한다
    risky = [
        cid for cid, conf in top3[1:]
        if conf >= DANGER_CANDIDATE_MIN and is_danger(cid, info)
    ]
    risky_msg = " ".join(
        f"{display_name(cid, info)}일 가능성도 있습니다. {caution_of(cid, info)}" for cid in risky
    )

    result = {
        "status": "identified" if identified else "unknown",
        "class_id": None,
        "name_ko": None,
        "confidence": round(top_conf, 4),
        "danger": None,
        "features": None,
        "cautions": [],
        "source": None,
        "warning": None,
        "candidates": candidates,
        "cutout_png_base64": cutout,
    }

    if not identified:
        warning = UNKNOWN_WARNING
        if is_danger(top_id, info):
            risky.insert(0, top_id)
        if risky:
            warning += " " + " ".join(
                f"{display_name(cid, info)}일 가능성도 있습니다. {caution_of(cid, info)}" for cid in risky
            )
        result["warning"] = warning
        return result

    entry = info.get(top_id) or {}
    result.update(
        class_id=top_id,
        name_ko=entry.get("name_ko"),
        danger=danger_of(top_id, info),
        features=entry.get("features"),
        cautions=entry.get("cautions") or [],
        source=entry.get("source"),
    )
    if is_danger(top_id, info):
        # 위험 어종으로 판별되면 주의 문구를 경고로도 보여 준다
        result["warning"] = f"{display_name(top_id, info)}입니다. {caution_of(top_id, info)}"
    elif risky_msg:
        result["warning"] = risky_msg
    return result
