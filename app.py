import logging
import mimetypes
import shutil
import subprocess
import traceback
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
STATIC_DIR = BASE_DIR / "static"
TEMPLATE_DIR = BASE_DIR / "templates"
LOG_DIR = BASE_DIR / "logs"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# Logging
# ============================================================
logger = logging.getLogger("audio_converter")
logger.setLevel(logging.INFO)

if not logger.handlers:
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    file_handler = RotatingFileHandler(
        LOG_DIR / "audio_converter.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    error_handler = RotatingFileHandler(
        LOG_DIR / "audio_converter_error.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(error_handler)
    logger.addHandler(console_handler)

# ============================================================
# App
# ============================================================
app = FastAPI(title="Audio Converter SEO")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATE_DIR))

BASE_URL = "https://toolcloud.shop"

SUPPORTED_INPUTS = {
    "auto",
    "aac",
    "mp3",
    "wav",
    "m4a",
    "flac",
    "ogg",
    "webm",
    "opus",
}

SUPPORTED_OUTPUTS = {
    "wav",
    "mp3",
    "flac",
    "aac",
    "m4a",
    "ogg",
}

SEO_FORMATS = ["aac", "mp3", "wav", "m4a", "flac", "ogg", "webm"]

MIME_BY_EXT = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "aac": "audio/aac",
    "m4a": "audio/mp4",
    "ogg": "audio/ogg",
}

FORMAT_DESCRIPTIONS = {
    "aac": "AAC is a compressed audio format commonly used for streaming and mobile devices.",
    "mp3": "MP3 is a widely supported lossy audio format optimized for compact file sizes.",
    "wav": "WAV is commonly used for editing, archiving, and speech processing workflows.",
    "m4a": "M4A is a container format often used with AAC audio on Apple platforms.",
    "flac": "FLAC is a lossless audio format designed to preserve audio quality.",
    "ogg": "OGG usually contains compressed audio and is often used on the web.",
    "webm": "WEBM audio files are common in browsers and web-based recordings.",
}

PAGE_COPY = {
    ("aac", "wav"): {
        "title": "AAC to WAV Converter",
        "description": "Convert AAC to WAV online. Upload AAC audio and download WAV output.",
        "intro": "Convert AAC files into WAV format for editing, transcription, or processing pipelines.",
    },
    ("mp3", "wav"): {
        "title": "MP3 to WAV Converter",
        "description": "Convert MP3 to WAV online with sample rate and mono options.",
        "intro": "Convert MP3 audio into WAV format for editing tools, AI pipelines, or archival workflows.",
    },
    ("wav", "mp3"): {
        "title": "WAV to MP3 Converter",
        "description": "Convert WAV to MP3 online to reduce file size and improve sharing.",
        "intro": "Convert WAV files into MP3 format for easier sharing and smaller download sizes.",
    },
    ("m4a", "mp3"): {
        "title": "M4A to MP3 Converter",
        "description": "Convert M4A to MP3 online quickly and securely.",
        "intro": "Convert M4A audio into MP3 format for broader device and browser compatibility.",
    },
    ("flac", "mp3"): {
        "title": "FLAC to MP3 Converter",
        "description": "Convert FLAC to MP3 online for smaller files and easier playback.",
        "intro": "Convert FLAC audio into MP3 format when compact file size matters more than lossless quality.",
    },
    ("webm", "mp3"): {
        "title": "WEBM to MP3 Converter",
        "description": "Convert WEBM audio to MP3 online for playback and download.",
        "intro": "Convert WEBM recordings into MP3 format for easier playback across devices.",
    },
}


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    logger.info("REQ %s %s", request.method, request.url.path)
    try:
        response = await call_next(request)
        logger.info("RES %s %s -> %s", request.method, request.url.path, response.status_code)
        return response
    except Exception as exc:
        logger.error(
            "Unhandled exception on %s %s | %s\n%s",
            request.method,
            request.url.path,
            str(exc),
            traceback.format_exc(),
        )
        raise


def ensure_ffmpeg():
    try:
        subprocess.run(
            ["ffmpeg", "-version"],
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception as exc:
        logger.error("FFmpeg not found: %s", str(exc))
        raise HTTPException(
            status_code=500,
            detail="FFmpeg를 찾을 수 없습니다. Windows PATH에 ffmpeg가 등록되어 있는지 확인하세요.",
        ) from exc


def build_output_options(target_format: str, target_sr: int, mono: bool) -> list[str]:
    cmd = ["-vn", "-ar", str(target_sr)]

    if mono:
        cmd += ["-ac", "1"]

    if target_format == "wav":
        cmd += ["-c:a", "pcm_s16le"]
    elif target_format == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k"]
    elif target_format == "flac":
        cmd += ["-c:a", "flac"]
    elif target_format == "aac":
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    elif target_format == "m4a":
        cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    elif target_format == "ogg":
        cmd += ["-c:a", "libvorbis", "-q:a", "5"]
    else:
        raise HTTPException(status_code=400, detail="지원하지 않는 출력 포맷입니다.")

    return cmd


def build_seo_meta(src: str, dst: str) -> dict:
    default = {
        "title": f"{src.upper()} to {dst.upper()} Converter",
        "description": f"Convert {src.upper()} to {dst.upper()} online with sample rate and mono options.",
        "intro": f"Upload a {src.upper()} file and convert it to {dst.upper()} format online.",
    }
    meta = PAGE_COPY.get((src, dst), default)

    return {
        "title": meta["title"],
        "description": meta["description"],
        "intro": meta["intro"],
        "canonical": f"{BASE_URL}/{src}-to-{dst}",
        "src_desc": FORMAT_DESCRIPTIONS.get(src, ""),
        "dst_desc": FORMAT_DESCRIPTIONS.get(dst, ""),
    }


def build_related_links(src: str, dst: str) -> list[dict]:
    items: list[dict] = []

    for other_dst in SEO_FORMATS:
        if other_dst not in (src, dst):
            items.append({
                "href": f"/{src}-to-{other_dst}",
                "label": f"{src.upper()} to {other_dst.upper()}",
            })

    for other_src in SEO_FORMATS:
        if other_src not in (src, dst):
            items.append({
                "href": f"/{other_src}-to-{dst}",
                "label": f"{other_src.upper()} to {dst.upper()}",
            })

    return items[:8]


def build_faq(src: str, dst: str) -> list[dict]:
    return [
        {
            "q": f"How do I convert {src.upper()} to {dst.upper()}?",
            "a": f"Upload your {src.upper()} file, choose {dst.upper()} as the output format, then download the converted file.",
        },
        {
            "q": "Can I change sample rate and mono settings?",
            "a": "Yes. You can choose the target sample rate and optionally convert the output to mono.",
        },
        {
            "q": f"Why convert {src.upper()} to {dst.upper()}?",
            "a": f"{src.upper()} and {dst.upper()} serve different purposes depending on editing, sharing, playback, or AI processing.",
        },
    ]


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        "home.html",
        {
            "request": request,
            "title": "Audio Converter",
            "description": "Convert audio files online between WAV, MP3, AAC, M4A, FLAC, OGG, and more.",
        },
    )


@app.get("/api/formats")
def get_formats():
    return {
        "input_formats": sorted(SUPPORTED_INPUTS),
        "output_formats": sorted(SUPPORTED_OUTPUTS),
    }


@app.post("/api/convert")
async def convert_audio(
    file: UploadFile = File(...),
    source_format: str = Form("auto"),
    target_format: str = Form(...),
    target_sr: int = Form(16000),
    mono: bool = Form(True),
):
    ensure_ffmpeg()

    if not file.filename:
        raise HTTPException(status_code=400, detail="파일명이 비어있습니다.")

    source_format = source_format.lower().strip()
    target_format = target_format.lower().strip()

    if source_format not in SUPPORTED_INPUTS:
        raise HTTPException(status_code=400, detail="지원하지 않는 입력 포맷입니다.")

    if target_format not in SUPPORTED_OUTPUTS:
        raise HTTPException(status_code=400, detail="지원하지 않는 출력 포맷입니다.")

    if not (8000 <= target_sr <= 48000):
        raise HTTPException(status_code=400, detail="샘플레이트는 8000 ~ 48000 범위만 허용합니다.")

    job_id = uuid.uuid4().hex
    original_name = Path(file.filename).name
    original_ext = Path(original_name).suffix.lower().lstrip(".") or "bin"

    in_path = UPLOAD_DIR / f"{job_id}__{original_name}"
    out_name = f"{job_id}.{target_format}"
    out_path = OUTPUT_DIR / out_name

    logger.info(
        "Convert start | job_id=%s | file=%s | source=%s | target=%s | sr=%s | mono=%s",
        job_id,
        original_name,
        source_format,
        target_format,
        target_sr,
        mono,
    )

    with in_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
    ]

    if source_format != "auto":
        cmd += ["-f", source_format]

    cmd += ["-i", str(in_path)]
    cmd += build_output_options(target_format, target_sr, mono)
    cmd += [str(out_path)]

    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True)
        logger.info(
            "Convert success | job_id=%s | output=%s | ffmpeg_stdout=%s",
            job_id,
            out_name,
            (result.stdout or "").strip()[:300],
        )
    except subprocess.CalledProcessError as exc:
        msg = (exc.stderr or exc.stdout or "ffmpeg 변환 실패").strip()
        logger.error(
            "Convert fail | job_id=%s | file=%s | source=%s | target=%s | error=%s",
            job_id,
            original_name,
            source_format,
            target_format,
            msg[:1000],
        )
        raise HTTPException(status_code=500, detail=f"FFmpeg 오류: {msg[:1000]}") from exc

    return JSONResponse(
        {
            "job_id": job_id,
            "original_filename": original_name,
            "detected_input_ext": original_ext,
            "source_format": source_format,
            "target_format": target_format,
            "saved_as": out_name,
            "target_sr": target_sr,
            "mono": mono,
            "download_url": f"/api/download/{out_name}",
        }
    )


@app.get("/api/download/{filename}")
def download(filename: str):
    safe_name = Path(filename).name
    out_path = OUTPUT_DIR / safe_name

    if not out_path.exists():
        logger.warning("Download not found | filename=%s", safe_name)
        raise HTTPException(status_code=404, detail="변환 결과를 찾을 수 없습니다.")

    ext = out_path.suffix.lower().lstrip(".")
    media_type = MIME_BY_EXT.get(ext) or mimetypes.guess_type(str(out_path))[0] or "application/octet-stream"

    logger.info("Download | filename=%s", safe_name)

    return FileResponse(
        str(out_path),
        media_type=media_type,
        filename=out_path.name,
    )


@app.get("/robots.txt")
def robots():
    content = f"""User-agent: *
Allow: /
Sitemap: {BASE_URL}/sitemap.xml
"""
    return Response(content=content, media_type="text/plain")


@app.get("/sitemap.xml")
def sitemap():
    urls = [f"<url><loc>{BASE_URL}/</loc></url>"]

    for src in SEO_FORMATS:
        for dst in SEO_FORMATS:
            if src == dst:
                continue
            urls.append(f"<url><loc>{BASE_URL}/{src}-to-{dst}</loc></url>")

    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{''.join(urls)}
</urlset>
"""
    return Response(content=xml, media_type="application/xml")


@app.get("/{src}-to-{dst}", response_class=HTMLResponse)
def converter_page(request: Request, src: str, dst: str):
    src = src.lower().strip()
    dst = dst.lower().strip()

    if src not in SEO_FORMATS or dst not in SEO_FORMATS or src == dst:
        raise HTTPException(status_code=404, detail="Not found")

    meta = build_seo_meta(src, dst)

    logger.info("SEO page | src=%s | dst=%s", src, dst)

    return templates.TemplateResponse(
        "converter_page.html",
        {
            "request": request,
            "title": meta["title"],
            "description": meta["description"],
            "canonical": meta["canonical"],
            "intro": meta["intro"],
            "src": src,
            "dst": dst,
            "src_desc": meta["src_desc"],
            "dst_desc": meta["dst_desc"],
            "related_links": build_related_links(src, dst),
            "faq_items": build_faq(src, dst),
        },
    )