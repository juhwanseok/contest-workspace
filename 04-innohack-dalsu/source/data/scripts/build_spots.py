"""공공데이터 '낚시터정보'(부산·울산·경남) CSV 3개를 data/spots.json 하나로 정리한다.

실행: python data/scripts/build_spots.py
입력: data/raw/낚시터정보_*.csv (cp949)
"""
import csv
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
FRESH_FISH = re.compile("붕어|잉어|향어|메기|송어|빙어")
INDOOR = re.compile("실내|카페|지하")


def clean(v):
    v = (v or "").strip()
    return None if v in ("", "-", "없음", "해당없음") else v


def to_float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def water_type(row):
    t = row["낚시터유형"]
    if t == "바다":
        return "sea"
    if t in ("저수지", "평지"):
        return "fresh"
    # '기타'는 주요어종으로 판단한다 (실내 붕어낚시 카페 ↔ 실내 바다낚시터)
    return "fresh" if FRESH_FISH.search(row["주요어종"] or "") else "sea"


def main():
    spots = []
    for f in sorted((DATA / "raw").glob("낚시터정보_*.csv")):
        with open(f, encoding="cp949", newline="") as fp:
            for row in csv.DictReader(fp):
                addr = clean(row["소재지도로명주소"]) or clean(row["소재지지번주소"])
                if addr and addr.startswith("경남 "):
                    addr = "경상남도 " + addr[3:]
                wt = water_type(row)
                indoor = bool(INDOOR.search(" ".join([row["낚시터명"], row["수상시설물유형"], addr or ""])))
                spots.append({
                    "id": f"spot-{row['관리번호'].strip()}",
                    "name": row["낚시터명"].strip(),
                    "water_type": wt,
                    "indoor": indoor,
                    "address": addr,
                    "lat": to_float(row["WGS84위도"]),
                    "lng": to_float(row["WGS84경도"]),
                    "main_fish": clean(row["주요어종"]),
                    "fee": clean(row["이용요금"]),
                    "facility": clean(row["수상시설물유형"]),
                    "safety_facilities": clean(row["안전시설현황"]),
                    "phone": clean(row["낚시터전화번호"]),
                    "manager": clean(row["관리기관명"]),
                    "manager_phone": clean(row["관리기관전화번호"]),
                    "guide_id": "guide-sea" if wt == "sea" else "guide-fresh",
                    "source_type": row["낚시터유형"].strip(),
                    "updated": clean(row["데이터기준일자"]),
                })
    out = DATA / "spots.json"
    out.write_text(json.dumps(spots, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(spots)}곳 -> {out}")


if __name__ == "__main__":
    main()
