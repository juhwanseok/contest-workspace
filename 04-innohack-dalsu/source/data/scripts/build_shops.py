"""당근 크롤링 낚시 가게 데이터를 정리하고 가까운 낚시터와 짝지어 data/shops.json을 만든다.

실행: python data/scripts/build_shops.py <daangn_raw_snapshot.csv 경로>
(원본에는 개인 프로필로 보이는 행이 섞여 있어 저장소에 넣지 않는다)

규칙
- 남기는 가게: 부산·울산·경남 + 좌표 있음 + 업체명에 낚시 관련 단어 있음
- 짝짓기(외부 API 없이 좌표 직선거리): 바다 낚시터 최대 2곳(10km 이내), 민물 낚시터 최대 1곳(20km 이내)
- 낚시터와 150m 이내에 있으면 그 낚시터를 1순위로 두고 at_spot에 표시
- 짝지을 낚시터가 하나도 없는 가게는 뺀다
- 실제 대여 여부는 확인되지 않았으므로 rental_confirmed = false
"""
import csv
import json
import math
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
REGIONS = {"부산광역시": "부산광역시", "부산": "부산광역시", "울산광역시": "울산광역시",
           "경상남도": "경상남도", "경남": "경상남도"}
FISH_NAME = re.compile(r"낚|피싱|fishing|조구|미끼|선상|해양|레저|루어|태클|피시카페|바낙스|바늘|붕어|세일피쉬", re.I)
# 상업용 어망·어구상, 낚싯배(○○호)는 초보 장비 대여와 거리가 멀어 뺀다
NOT_SHOP = re.compile(r"어망|어구|로프|통발|선구|호$")
SEA_KM, SEA_MAX = 10, 2
FRESH_KM, FRESH_MAX = 20, 1
SAME_PLACE_KM = 0.15

# 시연용 가게: 직접 조사한 실제 정보 (조사일 2026-11-28). 다시 만들어도 항상 맨 앞에 들어간다.
DEMO_SPOT_ID = "spot-202032800001000001"  # 동삼어촌계 유어장 낚시터
DEMO_SHOP = {
    "id": "shop-demo-dongsam",
    "name": "동삼어촌체험휴양마을 (동삼어촌계 유어장 낚시터)",
    "address": "부산광역시 영도구 하리해안길 17-5",
    "region": "부산광역시",
    "district": "영도구",
    "water_types": ["sea"],
    "phone": "051-404-0798",
    "phone_note": "매표소. 마을 대표 051-405-0207",
    "hours": "06:00-16:30",
    "hours_note": "연중무휴(설·추석 당일만 휴무). 승선(좌대 들어가는 배) 매시 정각 — 하절기 05~11시, 동절기 06~11시. 기상·물때에 따라 운영하지 않을 수 있어 당일 매표소 확인 필요",
    "prices": [
        {"item": "좌대 이용료(성인)", "price_won": 25000},
        {"item": "좌대 이용료(어린이)", "price_won": 15000},
        {"item": "낚싯대 대여(1개)", "price_won": 5000},
    ],
    "rental_items": ["낚싯대 (1개 5,000원)", "구명조끼 (무료)"],
    "bring_items": ["미끼·밑밥 (근처 낚시점에서 구입)", "물·간식", "선크림"],
    "nearby": ["태종대", "흰여울문화마을", "국립해양박물관"],
    "featured": True,
    "rental_confirmed": False,
    "rental_note": "공공데이터(2026-05)와 마을 안내에 낚싯대 대여가 있음. 현재 운영 여부는 시연을 위해 가정함",
    "intro": "태종대 입구 바다 위 좌대에서 하는 낚시 체험. 낚싯대를 빌릴 수 있고 구명조끼가 갖춰져 있어 장비 없이 온 초보도 바로 시작할 수 있습니다.",
    "rating": None,
    "review_count": 0,
    "daangn_url": None,
    "source": "공공데이터 낚시터정보(부산 영도구, 2026-05-14) ; 바낚 https://banakk.com (동삼어촌체험휴양마을) ; 바다여행 동삼어촌체험마을 유어장좌대낚시(2026-07) ; 동삼어촌체험휴양마을 공식 안내·페이스북 ; 영도구청 관광명소",
}


def km(a_lat, a_lng, b_lat, b_lng):
    r = math.radians
    h = math.sin(r(b_lat - a_lat) / 2) ** 2 + math.cos(r(a_lat)) * math.cos(r(b_lat)) * math.sin(r(b_lng - a_lng) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def num(v, cast=float):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return None


def main(src):
    spots = [s for s in json.loads((DATA / "spots.json").read_text(encoding="utf-8")) if s["lat"] is not None]
    with open(src, encoding="utf-8-sig", newline="") as fp:
        rows = list(csv.DictReader(fp))

    shops, dropped = [], {"지역 밖/지역 없음": 0, "좌표 없음": 0, "낚시 가게 아님(업체명)": 0, "근처 낚시터 없음": 0}
    for r in rows:
        region = REGIONS.get((r["시도"] or "").strip())
        lat, lng = num(r["위도"]), num(r["경도"])
        name = (r["업체명"] or "").strip()
        if not region:
            dropped["지역 밖/지역 없음"] += 1
            continue
        if lat is None or lng is None:
            dropped["좌표 없음"] += 1
            continue
        if not FISH_NAME.search(name) or NOT_SHOP.search(name):
            dropped["낚시 가게 아님(업체명)"] += 1
            continue

        dist = sorted(((km(lat, lng, s["lat"], s["lng"]), i) for i, s in enumerate(spots)))
        at_spot = spots[dist[0][1]]["id"] if dist[0][0] <= SAME_PLACE_KM else None
        sea = [spots[i]["id"] for d, i in dist if spots[i]["water_type"] == "sea" and d <= SEA_KM][:SEA_MAX]
        fresh = [spots[i]["id"] for d, i in dist if spots[i]["water_type"] == "fresh" and d <= FRESH_KM][:FRESH_MAX]
        spot_ids = ([at_spot] if at_spot else []) + [s for s in sea + fresh if s != at_spot]
        if not spot_ids:
            dropped["근처 낚시터 없음"] += 1
            continue
        by_id = {s["id"]: s for s in spots}
        water = sorted({by_id[s]["water_type"] for s in spot_ids}, key=["sea", "fresh"].index)
        shops.append({
            "id": f"shop-dg-{r['당근ID'].strip()}",
            "name": name,
            "address": (r["도로명주소"] or "").strip() or (r["지번주소"] or "").strip() or None,
            "region": region,
            "district": (r["시군구"] or "").strip() or None,
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "water_types": water,
            "phone": None,
            "hours": None,
            "spot_ids": spot_ids,
            "spot_distance_km": {s: round(km(lat, lng, by_id[s]["lat"], by_id[s]["lng"]), 1) for s in spot_ids},
            "at_spot": at_spot,
            "rental_confirmed": False,
            "intro": (r["소개"] or "").strip() or None,
            "rating": num(r["평점"]) if num(r["후기수"], int) else None,
            "review_count": num(r["후기수"], int) or 0,
            "daangn_url": (r["당근URL"] or "").strip() or None,
            "source": "당근 비즈프로필 크롤링(팀 수집, 2026-11-28)",
        })

    shops.sort(key=lambda s: (s["at_spot"] is None, -s["review_count"], s["name"]))
    demo_spot = next(s for s in spots if s["id"] == DEMO_SPOT_ID)
    for s in shops:
        s.setdefault("featured", False)
    shops.insert(0, dict(DEMO_SHOP, lat=demo_spot["lat"], lng=demo_spot["lng"], spot_ids=[DEMO_SPOT_ID],
                         spot_distance_km={DEMO_SPOT_ID: 0.0}, at_spot=DEMO_SPOT_ID))
    (DATA / "shops.json").write_text(json.dumps(shops, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"원본 {len(rows)}곳 → 남김 {len(shops)}곳, 뺀 이유: {dropped}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
