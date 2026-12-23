"""데이터 조회 API: 가게 · 낚시터 · 채비 가이드 · 가격 · 오늘 예상 비용.

data/*.json 파일을 읽어 그대로 돌려준다. 파일이 바뀌면 서버를 다시 켜지 않아도 다음 요청부터 반영된다.
화면 흐름: 지도(GET /shops) → 가게(GET /shops/{id}) → 낚시터(GET /spots/{id})
          → 채비 가이드(GET /guides/{id}) → 오늘 예상 비용(GET /estimate)
"""
import json
import os
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(tags=["data"])

DATA_DIR = Path(os.getenv("DATA_DIR") or Path(__file__).resolve().parents[2] / "data")
PRICE_NOTE = "가격은 조사 시점 기준 참고값입니다. 실제 가격은 가게·낚시터에 확인해 주세요."
DEFAULT_ROD_RENTAL_WON = 5000  # 시연 가게 기준 참고값 (가게별 가격이 없을 때)

_cache: dict = {}


def _load(name: str):
    """data/<name>.json을 읽는다. 파일 수정 시각이 바뀌면 다시 읽는다."""
    path = DATA_DIR / f"{name}.json"
    if not path.exists():
        raise HTTPException(503, f"데이터 파일이 없습니다: data/{name}.json")
    mtime = path.stat().st_mtime
    hit = _cache.get(name)
    if not hit or hit[0] != mtime:
        hit = (mtime, json.loads(path.read_text(encoding="utf-8")))
        _cache[name] = hit
    return hit[1]


def _by_id(name: str) -> dict:
    return {x["id"]: x for x in _load(name)}


def _spot_fee(spot_id: str) -> Optional[dict]:
    return next((f for f in _load("prices")["spot_fees"] if f["spot_id"] == spot_id), None)


def _spot_summary(spot: dict, distance_km=None) -> dict:
    fee = _spot_fee(spot["id"]) or {}
    return {
        "id": spot["id"], "name": spot["name"], "water_type": spot["water_type"], "indoor": spot["indoor"],
        "address": spot["address"], "lat": spot["lat"], "lng": spot["lng"],
        "fee_text": spot["fee"], "person_fee_from_won": fee.get("person_fee_from_won"),
        "distance_km": distance_km, "guide_id": spot["guide_id"],
    }


def _shop_summary(shop: dict) -> dict:
    keys = ("id", "name", "address", "district", "lat", "lng", "water_types", "featured", "at_spot",
            "rental_confirmed", "review_count")
    return {k: shop.get(k) for k in keys}


# ── 가게 ──────────────────────────────────────────────
@router.get("/shops")
def list_shops(
    water_type: Optional[Literal["sea", "fresh"]] = Query(None, description="바다/민물 낚시터와 짝지어진 가게만"),
    featured: Optional[bool] = Query(None, description="true면 시연 가게만"),
    district: Optional[str] = Query(None, description="시군구 (예: 영도구)"),
):
    """지도에 찍을 가게 목록 (요약). 시연 가게가 맨 앞에 온다."""
    shops = _load("shops")
    out = [_shop_summary(s) for s in shops
           if (water_type is None or water_type in s["water_types"])
           and (featured is None or bool(s.get("featured")) == featured)
           and (district is None or s.get("district") == district)]
    return {"count": len(out), "shops": out}


@router.get("/shops/{shop_id}")
def get_shop(shop_id: str):
    """가게 상세: 가게 정보(시연 가게는 가격표·운영시간 포함) + 추천 낚시터."""
    shop = _by_id("shops").get(shop_id)
    if not shop:
        raise HTTPException(404, "가게를 찾을 수 없습니다.")
    spots = _by_id("spots")
    dist = shop.get("spot_distance_km") or {}
    rec = [_spot_summary(spots[i], dist.get(i)) for i in shop["spot_ids"] if i in spots]
    return {"shop": shop, "recommended_spots": rec, "price_note": PRICE_NOTE}


# ── 낚시터 ────────────────────────────────────────────
@router.get("/spots")
def list_spots(water_type: Optional[Literal["sea", "fresh"]] = None, indoor: Optional[bool] = None):
    """낚시터 목록 (요약)."""
    out = [_spot_summary(s) for s in _load("spots")
           if (water_type is None or s["water_type"] == water_type) and (indoor is None or s["indoor"] == indoor)]
    return {"count": len(out), "spots": out}


@router.get("/spots/{spot_id}")
def get_spot(spot_id: str):
    """낚시터 상세: 낚시터 정보 + 이용요금 + 채비 가이드 요약 + 이 낚시터를 추천하는 가게."""
    spot = _by_id("spots").get(spot_id)
    if not spot:
        raise HTTPException(404, "낚시터를 찾을 수 없습니다.")
    guide = _by_id("guides").get(spot["guide_id"])
    shops = [dict(_shop_summary(s), distance_km=(s.get("spot_distance_km") or {}).get(spot_id))
             for s in _load("shops") if spot_id in s["spot_ids"]]
    shops.sort(key=lambda s: (not s["featured"], s["distance_km"] if s["distance_km"] is not None else 999))
    return {
        "spot": spot,
        "fee": _spot_fee(spot_id),
        "guide": {"id": guide["id"], "title": guide["title"]} if guide else None,
        "nearby_shops": shops,
        "price_note": PRICE_NOTE,
    }


# ── 채비 가이드 ───────────────────────────────────────
def _equipment_price(item: str, water_type: str) -> Optional[dict]:
    """가이드의 장비 이름에 맞는 참고 가격을 붙인다."""
    p = _load("prices")
    if "낚싯대" in item or "낚시대" in item:
        return {"rental_won": DEFAULT_ROD_RENTAL_WON, "buy": p["buy"][1], "note": "대여 가격은 시연 가게 기준"}
    if item == "미끼":
        return {"bait": [b for b in p["bait"] if b["water_type"] == "sea"]}
    if "떡밥" in item:
        return {"bait": [b for b in p["bait"] if b["water_type"] == "fresh"]}
    if "구명조끼" in item:
        return {"note": "시연 가게는 무료로 빌려줌"}
    return None


@router.get("/guides")
def list_guides():
    """채비 가이드 목록 (바다 1개, 민물 1개)."""
    return {"guides": [{"id": g["id"], "water_type": g["water_type"], "title": g["title"]} for g in _load("guides")]}


@router.get("/guides/{guide_id}")
def get_guide(guide_id: str):
    """채비 가이드 상세: 단계별 안내 + 준비물(참고 가격 포함) + 안전 수칙."""
    guide = _by_id("guides").get(guide_id)
    if not guide:
        raise HTTPException(404, "채비 가이드를 찾을 수 없습니다.")
    equipment = [{"item": e, "price": _equipment_price(e, guide["water_type"])} for e in guide["equipment"]]
    return {"guide": dict(guide, equipment=equipment), "price_note": PRICE_NOTE}


# ── 가격 · 예상 비용 ──────────────────────────────────
@router.get("/prices")
def get_prices():
    """조사한 가격 자료 전체 (대여·미끼·장비 구매·낚시터 이용료)."""
    return _load("prices")


@router.get("/estimate")
def estimate(shop_id: str, spot_id: str, adults: int = Query(1, ge=1, le=20), rods: Optional[int] = Query(None, ge=0, le=20)):
    """오늘 예상 비용: 낚시터 이용료 + 낚싯대 대여 + 미끼, 그리고 '장비를 샀다면' 비교."""
    shop = _by_id("shops").get(shop_id)
    spot = _by_id("spots").get(spot_id)
    if not shop or not spot:
        raise HTTPException(404, "가게 또는 낚시터를 찾을 수 없습니다.")
    rods = adults if rods is None else rods
    p = _load("prices")
    fee = (_spot_fee(spot_id) or {}).get("person_fee_from_won")

    shop_prices = {x["item"]: x["price_won"] for x in shop.get("prices", [])}
    rod_price = next((v for k, v in shop_prices.items() if "낚싯대" in k), None)
    rod_is_reference = rod_price is None
    rod_price = rod_price if rod_price is not None else DEFAULT_ROD_RENTAL_WON
    if spot["water_type"] == "sea":
        bait = {"item": "미끼 (크릴 1팩)", "price_won": 4500}
    else:
        bait = {"item": "떡밥 1봉", "price_won": 6000}

    items = [
        {"item": f"낚시터 이용료 (성인 {adults}명)", "price_won": fee * adults if fee is not None else None,
         "note": None if fee is not None else f"요금 확인 필요: {spot['fee']}"},
        {"item": f"낚싯대 대여 ({rods}개)", "price_won": rod_price * rods,
         "note": "참고 가격 (가게에 확인 필요)" if rod_is_reference else None},
        dict(bait, note=None),
    ]
    if any("구명조끼" in x for x in shop.get("rental_items", [])):
        items.append({"item": "구명조끼", "price_won": 0, "note": "무료 대여"})
    known = [x["price_won"] for x in items if x["price_won"] is not None]
    buy = p["buy"][1]
    return {
        "shop": {"id": shop["id"], "name": shop["name"]},
        "spot": {"id": spot["id"], "name": spot["name"], "water_type": spot["water_type"]},
        "items": items,
        "total_won": sum(known),
        "total_is_partial": len(known) < len(items),
        "if_bought": {"item": f"입문자 풀세트 {rods}개를 샀다면 (장비값만)",
                      "price_won_min": buy["price_won_min"] * rods, "price_won_max": buy["price_won_max"] * rods},
        "price_note": PRICE_NOTE,
    }
