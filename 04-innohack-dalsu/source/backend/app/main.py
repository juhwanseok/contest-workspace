"""조심상권 백엔드 서버 (FastAPI).

실행: backend 폴더에서 `uvicorn app.main:app --reload`
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

load_dotenv()

from .data_router import router as data_router  # noqa: E402
from .fish_router import router as fish_router  # noqa: E402  (.env를 먼저 읽은 뒤 불러온다)

app = FastAPI(title="조심상권 API", version="0.1.0")

# 프론트엔드가 다른 주소(포트)에서 이 서버를 호출할 수 있도록 허용한다.
# 해커톤 개발 중에는 전체 허용, 필요하면 .env의 ALLOWED_ORIGINS로 좁힌다.
origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 앱 화면(글꼴 10MB, 렌더링 엔진 7MB, 코드 3MB)과 사진 판별 결과(base64)를 압축해서 보낸다.
# 아이폰이 처음 열 때 받는 양이 절반 아래로 줄어든다.
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)

app.include_router(fish_router)
app.include_router(data_router)


@app.get("/health")
def health():
    """서버가 켜져 있는지 확인하는 주소."""
    return {"status": "ok"}


# Flutter 웹 빌드(frontend/build/web)가 있으면 같은 주소에서 앱 화면도 제공한다.
# 그러면 터널 주소 하나로 아이폰에서 앱과 API를 함께 쓸 수 있다. API 경로가 먼저 등록되어 우선한다.
WEB_DIR = Path(os.getenv("WEB_DIR") or Path(__file__).resolve().parents[2] / "frontend" / "build" / "web")
if (WEB_DIR / "index.html").exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
