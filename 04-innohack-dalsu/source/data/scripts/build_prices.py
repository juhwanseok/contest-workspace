"""낚시 비용 자료를 앱 화면 흐름에 맞게 data/prices.json으로 정리한다.

실행: python data/scripts/build_prices.py
- 조사 자료(대여·미끼·입문 장비 구매 가격)는 아래 상수에 출처와 함께 적는다 (조사일 2026-11-28)
- 낚시터 이용요금은 spots.json의 원문(fee)에서 1인 기준 최저 금액을 뽑는다
"""
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
DEMO_SPOT_ID = "spot-202032800001000001"

# ── 조사 자료 ──────────────────────────────────────────────
RENTAL = [
    {"item": "낚싯대 대여 (좌대 낚시터)", "price_won": 5000, "unit": "1개",
     "where": "동삼어촌체험휴양마을(부산 영도) — 시연 가게", "note": "구명조끼 무료",
     "source": "공공데이터 낚시터정보(2026-05) ; 바낚 ; 바다여행(해양수산부 어촌체험)"},
    {"item": "원투 낚싯대 세트 대여 (기본)", "price_won": 5000, "deposit_won": 10000, "unit": "1세트",
     "where": "부산 강서 명지 낚시점", "note": "2020년 블로그 기준이라 지금 가격과 다를 수 있음",
     "source": "네이버 블로그(피싱아이디 명지점 대여 안내, 2020-06)"},
    {"item": "원투 낚싯대 세트 대여 (고급)", "price_won": 10000, "deposit_won": 25000, "unit": "1세트",
     "where": "부산 강서 명지 낚시점", "note": "2020년 블로그 기준",
     "source": "네이버 블로그(피싱아이디 명지점 대여 안내, 2020-06)"},
    {"item": "낚시 용품 세트 렌탈 (초보자용)", "price_won": 7000, "unit": "1세트",
     "where": "레저용품 렌탈 업체(온라인)", "note": "택배 렌탈",
     "source": "친구야 레저용품 렌탈 chinguya.co.kr"},
]
BAIT = [
    {"item": "크릴 (진공 포장 1팩)", "water_type": "sea", "price_won": 4500, "note": "방파제 찌낚시 미끼",
     "source": "다나와 생미끼 가격비교 (대양 진공 특 백크릴)"},
    {"item": "갯지렁이 (낚시점 하루 쓸 양)", "water_type": "sea", "price_won_min": 3000, "price_won_max": 5000,
     "note": "원투·찌낚시 미끼", "source": "네이버 블로그 '바다낚시 미끼 종류, 가격 총정리'(2021-04)"},
    {"item": "염장 갯지렁이 (1팩)", "water_type": "sea", "price_won": 4000, "note": "살아 있지 않아 보관이 쉬움",
     "source": "쿠팡 판매가(2026-11)"},
    {"item": "붕어 떡밥·글루텐 (1봉)", "water_type": "fresh", "price_won_min": 5000, "price_won_max": 12000,
     "note": "국산 5~6천 원대, 수입 1만 원 안팎", "source": "제일레져 민물 떡밥 판매가(6,300원·5,400원) ; 검색 요약"},
]
BUY = [
    {"item": "초저가 입문 세트 (낚싯대+릴+줄)", "price_won_min": 13000, "price_won_max": 20000,
     "note": "10번 정도 쓰면 망가지기 쉬움", "source": "쿠팡·G마켓·별담마켓 판매가(2026) ; 네이버 블로그(2024-06)"},
    {"item": "입문자 풀세트", "price_won_min": 31900, "price_won_max": 104000,
     "note": "낚시용품 쇼핑몰 입문 세트 가격대", "source": "999피싱 입문자 풀세트(2026-11)"},
    {"item": "바다 원투 입문 낚싯대+릴", "price_won_min": 80000, "price_won_max": 100000,
     "note": "제대로 된 첫 장비 추천 가격대", "source": "네이버 블로그(2026-04) ; 유튜브 허기자TV"},
]


def person_fee(text):
    """이용요금 원문에서 1인 기준 최저 금액을 뽑는다. 단체·동·방 단위면 None."""
    if not text or "문의" in text:
        return None, "문의"
    if re.search(r"동당|평형|(?<!\d)[2-9]인\s*\d|성수기|비수기", text):
        return None, "단체·동 단위 요금"
    # 어린이·청소년 요금, 낚싯대 대여료, 입장료는 1인 이용료가 아니므로 지운다
    adult = re.sub(r"[(\s]*(어린이|청소년|미성년|커플)[)\s:]*[\d,]+\s*원", "", text)
    adult = re.sub(r"\*?\s*낚시대\s*(대여료|대어료)[^원]*원|입장료.*$", "", adult)
    nums = [int(n.replace(",", "")) for n in re.findall(r"(\d{1,3}(?:,\d{3})+|\d{4,6})", adult)]
    nums = [n for n in nums if 1000 < n < 100000]
    if not nums:
        return None, "단체·동 단위 요금"
    return min(nums), None


def main():
    spots = json.loads((DATA / "spots.json").read_text(encoding="utf-8"))
    fees = []
    for s in spots:
        p, why = person_fee(s["fee"])
        fees.append({"spot_id": s["id"], "name": s["name"], "water_type": s["water_type"],
                     "fee_text": s["fee"], "person_fee_from_won": p, "note": why})
    sea = [f["person_fee_from_won"] for f in fees if f["water_type"] == "sea" and f["person_fee_from_won"]]
    fresh = [f["person_fee_from_won"] for f in fees if f["water_type"] == "fresh" and f["person_fee_from_won"]]
    med = lambda v: sorted(v)[len(v) // 2]

    demo_fee = next(f for f in fees if f["spot_id"] == DEMO_SPOT_ID)["person_fee_from_won"]
    out = {
        "updated": "2026-11-28",
        "note": "가격은 조사 시점 기준 참고값입니다. 실제 가격은 가게·낚시터에 확인이 필요합니다.",
        # 화면 흐름: 가게 상세 → 낚시터 상세 → 채비 가이드(장비) → 오늘 예상 비용
        "flow_usage": {
            "shop_detail": "shops.json의 prices(시연 가게) 또는 rental 참고 가격을 보여 준다",
            "spot_detail": "spot_fees의 fee_text(원문)와 person_fee_from_won(1인 최저)을 보여 준다",
            "guide_equipment": "guides.json의 장비 목록 옆에 '대여 ○원 / 사면 ○원~'을 rental·buy로 보여 준다",
            "trip_estimate": "trip_estimates로 '오늘 예상 비용'과 '장비를 샀다면' 비교 카드를 보여 준다",
        },
        "rental": RENTAL,
        "bait": BAIT,
        "buy": BUY,
        "spot_fee_summary": {
            "sea": {"count": len(sea), "median_won": med(sea), "min_won": min(sea), "max_won": max(sea)},
            "fresh": {"count": len(fresh), "median_won": med(fresh), "min_won": min(fresh), "max_won": max(fresh)},
        },
        "trip_estimates": [
            {"id": "trip-sea-demo", "title": "바다 좌대낚시 하루 (시연: 영도 동삼어촌체험휴양마을)", "water_type": "sea",
             "spot_id": DEMO_SPOT_ID, "shop_id": "shop-demo-dongsam",
             "items": [{"item": "좌대 이용료(성인)", "price_won": demo_fee},
                       {"item": "낚싯대 대여", "price_won": 5000},
                       {"item": "구명조끼", "price_won": 0},
                       {"item": "미끼(크릴 1팩)", "price_won": 4500}],
             "total_won": demo_fee + 5000 + 4500,
             "if_bought": {"item": "입문자 풀세트를 샀다면 (장비값만)", "price_won_min": 31900, "price_won_max": 104000},
             "message": "장비를 사지 않아도 3만 원대로 바다낚시를 해 볼 수 있어요."},
            {"id": "trip-fresh", "title": "민물 붕어 낚시터 하루 (부산·경남 평균)", "water_type": "fresh",
             "items": [{"item": "낚시터 이용료(중간값)", "price_won": med(fresh)},
                       {"item": "떡밥 1봉", "price_won": 6000},
                       {"item": "낚싯대 대여(참고)", "price_won": 5000}],
             "total_won": med(fresh) + 6000 + 5000,
             "if_bought": {"item": "입문자 풀세트를 샀다면 (장비값만)", "price_won_min": 31900, "price_won_max": 104000},
             "message": "민물 낚시터는 이용료가 1~3만 원대라 가볍게 시작하기 좋아요."},
        ],
        "spot_fees": fees,
    }
    (DATA / "prices.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("요약", out["spot_fee_summary"])
    print("예상 비용", [(t["id"], t["total_won"]) for t in out["trip_estimates"]])
    print("1인 요금 못 뽑은 곳", [(f["name"], f["note"]) for f in fees if f["person_fee_from_won"] is None])


if __name__ == "__main__":
    main()
