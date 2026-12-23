"""iNaturalist에서 어종 분류 학습용 사진을 내려받는다.

실행: python ai/scripts/download_inat.py [--limit N] [--only class_id,...]
결과: ai/dataset/images/<class_id>/<photo_id>.jpg, ai/dataset/manifest.csv
(ai/dataset/ 은 저장소에 올리지 않는다)

규칙
- 연구등급(전문가 검증) + 사육 개체 제외 + 라이선스 CC0 / CC BY / CC BY-NC 사진만
- 관찰 기록 1건당 사진 1장 (같은 물고기의 비슷한 사진이 몰리지 않게)
- 분류마다 최대 300장. 우리 어종(target)을 먼저 채우고, 모자라면 근연종(relative)으로 채운다
- 우선순위: '죽음(Dead)' 표시(잡힌 물고기, 물 밖 사진일 가능성 높음) → 동아시아 → 전 세계
"""
import argparse
import csv
import json
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "dataset"
API = "https://api.inaturalist.org/v1"
UA = {"User-Agent": "fish-classifier-hackathon/0.1"}
LICENSES = {"cc0", "cc-by", "cc-by-nc"}
MAX_PER_CLASS = 300
EAST_ASIA = {"swlat": 20, "swlng": 100, "nelat": 50, "nelng": 150}

# class_id: (한글 이름, 우리 어종 학명 목록, [(근연종 학명, 최대 장수)])
CLASSES = {
    # 바다 일반
    "mackerel": ("고등어", ["Scomber japonicus"], []),
    "jack_mackerel": ("전갱이", ["Trachurus japonicus"], [("Trachurus novaezelandiae", 300), ("Trachurus trachurus", 300)]),
    "goby": ("망둥어(문절망둑)", ["Acanthogobius flavimanus"], []),
    "rockfish": ("볼락류(볼락·우럭)", ["Sebastes inermis", "Sebastes schlegelii"], []),
    "greenling": ("노래미류", ["Hexagrammos agrammus", "Hexagrammos otakii"], [("Hexagrammos decagrammus", 80)]),
    "black_seabream": ("감성돔", ["Acanthopagrus schlegelii"], []),
    "red_seabream": ("참돔", ["Pagrus major"], []),
    "opaleye": ("벵에돔", ["Girella punctata"], []),
    "sea_bass": ("농어", ["Lateolabrax japonicus"], []),
    "wrasse": ("용치놀래기", ["Parajulis poecilepterus"], []),
    "mullet": ("숭어", ["Mugil cephalus"], []),
    "halfbeak": ("학공치", ["Hyporhamphus sajori"], [("Hyporhamphus melanochir", 300), ("Hyporhamphus ihi", 300)]),
    "flounder": ("가자미류(문치가자미)", ["Pseudopleuronectes yokohamae"], [("Pseudopleuronectes americanus", 300)]),
    # 바다 위험
    "pufferfish": ("복어류(복섬·졸복)", ["Takifugu alboplumbeus", "Takifugu pardalis"], []),
    "scorpionfish": ("쏨뱅이", ["Sebastiscus marmoratus"], []),
    "waspfish": ("미역치", ["Paracentropogon rubripinnis"], [("Paracentropogon longispinis", 300)]),
    "lionfish": ("쏠배감펭", ["Pterois lunulata"], [("Pterois volitans", 300), ("Pterois miles", 300)]),
    "catfish_eel": ("쏠종개", ["Plotosus japonicus"], []),
    "rabbitfish": ("독가시치", ["Siganus fuscescens"], []),
    "stingray": ("노랑가오리", ["Hemitrygon akajei"], [("Hemitrygon fluviorum", 300)]),
    # 민물
    "crucian_carp": ("붕어", ["Carassius auratus"], []),
    "common_carp": ("잉어·향어", ["Cyprinus carpio"], []),
    "bluegill": ("블루길", ["Lepomis macrochirus"], []),
    "largemouth_bass": ("큰입배스", ["Micropterus salmoides"], []),
    "catfish": ("메기", ["Silurus asotus"], []),
    "bullhead": ("동자개", ["Tachysurus sinensis"], []),
}

_last = [0.0]


def api(path, **params):
    wait = 1.05 - (time.time() - _last[0])  # iNaturalist 권장: 초당 1회 이하
    if wait > 0:
        time.sleep(wait)
    url = f"{API}/{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(4):
        try:
            _last[0] = time.time()
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except Exception:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"API 실패: {url}")


def taxon_id(name):
    for t in api("taxa", q=name, per_page=10)["results"]:
        if t["name"] == name:
            return t["id"]
    raise ValueError(f"학명을 찾지 못함: {name}")


def observations(tid, extra):
    """조건에 맞는 관찰 기록을 id 내림차순으로 계속 돌려준다."""
    params = dict(taxon_id=tid, quality_grade="research", photos="true", captive="false",
                  photo_license="cc0,cc-by,cc-by-nc", per_page=200, order_by="id", order="desc", **extra)
    below = None
    while True:
        p = dict(params, **({"id_below": below} if below else {}))
        res = api("observations", **p)["results"]
        if not res:
            return
        yield from res
        below = res[-1]["id"]


def pick(tid, sci, quota, seen, dead_ids):
    rows = []
    for tier, extra in (("dead", {"term_id": 17, "term_value_id": 19}), ("east_asia", EAST_ASIA), ("global", {})):
        if len(rows) >= quota:
            break
        for o in observations(tid, extra):
            if o["id"] in seen:
                continue
            ph = next((p for p in o["photos"] if (p.get("license_code") or "") in LICENSES), None)
            if not ph:
                continue
            seen.add(o["id"])
            if tier == "dead":
                dead_ids.add(o["id"])
            rows.append({
                "observation_id": o["id"], "photo_id": ph["id"], "species": sci,
                "url": ph["url"].replace("square", "medium"),
                "license": ph["license_code"], "attribution": ph.get("attribution", ""),
                "dead": o["id"] in dead_ids, "tier": tier,
                "lat": (o.get("geojson") or {}).get("coordinates", [None, None])[1],
                "lng": (o.get("geojson") or {}).get("coordinates", [None, None])[0],
            })
            if len(rows) >= quota:
                break
    return rows


def fetch(row, folder):
    out = folder / f"{row['photo_id']}.jpg"
    if out.exists() and out.stat().st_size > 0:
        return True
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(row["url"], headers=UA), timeout=60) as r:
                out.write_bytes(r.read())
            return True
        except Exception:
            time.sleep(3 * (attempt + 1))
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=MAX_PER_CLASS)
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    only = set(filter(None, args.only.split(",")))

    (ROOT / "images").mkdir(parents=True, exist_ok=True)
    manifest = ROOT / "manifest.csv"
    fields = ["class_id", "class_ko", "role", "species", "observation_id", "photo_id", "file",
              "license", "attribution", "dead", "tier", "lat", "lng", "url"]
    done = {}
    if manifest.exists():
        with open(manifest, encoding="utf-8", newline="") as fp:
            for r in csv.DictReader(fp):
                done.setdefault(r["class_id"], []).append(r)

    for cid, (ko, targets, relatives) in CLASSES.items():
        if only and cid not in only:
            continue
        if cid in done and not only:
            print(f"[건너뜀] {cid} 이미 {len(done[cid])}장")
            continue
        folder = ROOT / "images" / cid
        folder.mkdir(parents=True, exist_ok=True)
        seen, dead_ids, rows = set(), set(), []
        for sci in targets:
            for r in pick(taxon_id(sci), sci, args.limit - len(rows), seen, dead_ids):
                rows.append(dict(r, role="target"))
        for sci, cap in relatives:
            need = min(cap, args.limit - len(rows))
            if need <= 0:
                break
            for r in pick(taxon_id(sci), sci, need, seen, dead_ids):
                rows.append(dict(r, role="relative"))
        with ThreadPoolExecutor(6) as ex:
            ok = list(ex.map(lambda r: fetch(r, folder), rows))
        rows = [dict(r, class_id=cid, class_ko=ko, file=f"images/{cid}/{r['photo_id']}.jpg")
                for r, good in zip(rows, ok) if good]
        done[cid] = rows
        with open(manifest, "w", encoding="utf-8", newline="") as fp:
            w = csv.DictWriter(fp, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            for rs in done.values():
                w.writerows(rs)
        t = sum(r["role"] == "target" for r in rows)
        print(f"[완료] {cid} {ko}: {len(rows)}장 (우리 어종 {t}, 근연종 {len(rows) - t}, 죽음 표시 {sum(r['dead'] in (True, 'True') for r in rows)})", flush=True)


if __name__ == "__main__":
    main()
