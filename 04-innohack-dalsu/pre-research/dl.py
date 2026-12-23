"""data.go.kr 파일데이터를 포털의 공개 다운로드 절차 그대로 받는다. CAPTCHA가 요구되면 멈춘다."""
import re, sys, json, http.cookiejar, urllib.request, urllib.parse
D = sys.argv[1]
cj = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
op.addheaders = [("User-Agent", "Mozilla/5.0")]
def get(u, data=None):
    return op.open(u, urllib.parse.urlencode(data).encode() if data else None, timeout=60).read()
for pk in sys.argv[2:]:
    page = get(f"https://www.data.go.kr/data/{pk}/fileData.do").decode("utf-8", "ignore")
    calls = re.findall(r"fn_fileDataDown\('(\d+)',\s*'(uddi:[0-9a-f-]+)',\s*'[^']*',\s*'(\d+)'", page)
    seen = set()
    for (p, uddi, sn) in calls:
        if (uddi, sn) in seen: continue
        seen.add((uddi, sn))
        r = json.loads(get("https://www.data.go.kr/tcs/dss/selectFileDataDownload.do",
                           {"publicDataPk": p, "publicDataDetailPk": uddi, "fileDetailSn": sn, "publicDataTyCode": "PR0051"}))
        if not r.get("status"):
            print(pk, "status false", r.get("error")); continue
        a = r["atchFileId"]; fs = r["fileDetailSn"]
        chk = json.loads(get("https://www.data.go.kr/cmm/cmm/check-limit.json", {"atchFileId": a, "fileDetailSn": fs}))
        if chk.get("needCaptcha"):
            print(pk, "CAPTCHA required - stopped"); sys.exit(0)
        b = get(f"https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId={a}&fileDetailSn={fs}&dataNm=x")
        ext = "zip" if b[:2] == b"PK" else "csv"
        fn = f"{D}/ds_{pk}_{len(seen)}.{ext}"
        open(fn, "wb").write(b)
        print(pk, r["dataSetFileDetailInfo"].get("dataNm"), len(b), fn)
