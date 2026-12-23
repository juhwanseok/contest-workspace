"""HTTP Range를 지원하는 서버에서 큰 파일을 여러 연결로 나눠 받는다 (이어받기 지원).

사용법: python pdownload.py <url> <out_path> [--parts 16]
각 조각은 <out_path>.partNN 으로 받은 뒤 순서대로 합친다. 중단되면 다시 실행하면 이어서 받는다.
"""
import argparse
import os
import sys
import threading
import time
import urllib.request

CHUNK = 1 << 20


def resolve(url: str) -> tuple[str, int]:
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": "python-urllib"})
    with urllib.request.urlopen(req, timeout=60) as r:
        final = r.geturl()
        cr = r.headers.get("Content-Range")  # bytes 0-0/TOTAL
        if not cr:
            sys.exit("서버가 Range를 지원하지 않음")
        return final, int(cr.split("/")[-1])


def fetch(url: str, start: int, end: int, path: str, prog: list, idx: int) -> None:
    for attempt in range(30):
        have = os.path.getsize(path) if os.path.exists(path) else 0
        if start + have > end:
            prog[idx] = have
            return
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={start + have}-{end}",
                                                       "User-Agent": "python-urllib"})
            with urllib.request.urlopen(req, timeout=120) as r, open(path, "ab") as f:
                while True:
                    b = r.read(CHUNK)
                    if not b:
                        break
                    f.write(b)
                    have += len(b)
                    prog[idx] = have
            if start + have > end:
                return
        except Exception as e:  # 네트워크 오류는 재시도
            print(f"[part{idx:02d}] retry {attempt + 1}: {type(e).__name__}", flush=True)
            time.sleep(5)
    raise RuntimeError(f"part {idx} failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--parts", type=int, default=16)
    a = ap.parse_args()
    url, total = resolve(a.url)
    print(f"total {total / 1e9:.2f} GB, parts {a.parts}", flush=True)
    step = -(-total // a.parts)
    ranges = [(i * step, min(total, (i + 1) * step) - 1) for i in range(a.parts)]
    paths = [f"{a.out}.part{i:02d}" for i in range(a.parts)]
    prog = [0] * a.parts
    ths = [threading.Thread(target=fetch, args=(url, s, e, p, prog, i), daemon=True)
           for i, ((s, e), p) in enumerate(zip(ranges, paths))]
    for t in ths:
        t.start()
    t0, last = time.time(), 0
    while any(t.is_alive() for t in ths):
        time.sleep(30)
        done = sum(prog)
        print(f"{done / 1e9:.2f}/{total / 1e9:.2f} GB  {(done - last) / 30 / 1e6:.1f} MB/s", flush=True)
        last = done
    for (s, e), p in zip(ranges, paths):
        if os.path.getsize(p) != e - s + 1:
            sys.exit(f"크기 불일치: {p}")
    with open(a.out, "wb") as out:
        for p in paths:
            with open(p, "rb") as f:
                while b := f.read(64 * CHUNK):
                    out.write(b)
    for p in paths:
        os.remove(p)
    assert os.path.getsize(a.out) == total
    print(f"완료 {a.out} {total} bytes, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
