import os
import uuid
import shutil
import subprocess
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
STATIC_DIR = BASE_DIR / "static"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Audio Web Converter")

# 정적 페이지 제공
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def home():
    # /static/index.html 을 기본 페이지로 제공
    return FileResponse(str(STATIC_DIR / "index.html"))


def ensure_ffmpeg():
    # ffmpeg 존재 확인 (없으면 명확히 에러)
    try:
        subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True, text=True)
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="FFmpeg를 찾을 수 없습니다. 서버에 ffmpeg 설치가 필요합니다.",
        )


@app.post("/api/convert/aac-to-wav")
async def convert_aac_to_wav(
    file: UploadFile = File(...),
    target_sr: int = Form(16000),        # 16000 권장
    mono: bool = Form(True),             # True면 1채널
):
    """
    AAC(또는 브라우저/환경에 따라 m4a 등 컨테이너 포함) 업로드 → WAV 변환
    """
    ensure_ffmpeg()

    if not file.filename:
        raise HTTPException(status_code=400, detail="파일명이 비어있습니다.")

    # 업로드 파일 저장
    job_id = uuid.uuid4().hex
    safe_name = Path(file.filename).name
    in_path = UPLOAD_DIR / f"{job_id}__{safe_name}"

    with in_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    # 출력 파일
    out_path = OUTPUT_DIR / f"{job_id}.wav"

    # ffmpeg 변환 커맨드
    # -vn: video 무시, -ar: 샘플레이트, -ac: 채널수, -y: overwrite
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel", "error",
        "-y",
        "-i", str(in_path),
        "-vn",
        "-ar", str(target_sr),
    ]

    if mono:
        cmd += ["-ac", "1"]

    cmd += [str(out_path)]

    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        # 변환 실패 시 에러 메시지 노출 (너무 길면 앞부분만)
        msg = (e.stderr or e.stdout or "ffmpeg 변환 실패").strip()
        raise HTTPException(status_code=500, detail=f"FFmpeg 오류: {msg[:800]}")
    finally:
        # 원본파일 삭제 원하면 여기서 삭제 가능 (지금은 보관)
        pass

    return JSONResponse(
        {
            "job_id": job_id,
            "download_url": f"/api/download/{job_id}",
            "saved_as": out_path.name,
            "target_sr": target_sr,
            "mono": mono,
        }
    )


@app.get("/api/download/{job_id}")
def download(job_id: str):
    out_path = OUTPUT_DIR / f"{job_id}.wav"
    if not out_path.exists():
        raise HTTPException(status_code=404, detail="변환 결과를 찾을 수 없습니다.")
    return FileResponse(
        str(out_path),
        media_type="audio/wav",
        filename=f"{job_id}.wav",
    )