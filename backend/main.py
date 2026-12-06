from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
ENGINE = Path(os.getenv("TOONVID_ENGINE_PATH", str(BASE_DIR.parent / "toonvid.py"))).resolve()
DATA_DIR = Path(os.getenv("TOONVID_DATA_DIR", str(BASE_DIR / "data"))).resolve()
JOBS_DIR = DATA_DIR / "jobs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)

API_KEY = os.getenv("TOONVID_API_KEY", "")
MAX_VIDEO_SECONDS = int(os.getenv("TOONVID_MAX_VIDEO_SECONDS", "180"))
MAX_SCENES = int(os.getenv("TOONVID_MAX_SCENES", "60"))
WORKERS = max(1, int(os.getenv("TOONVID_WORKERS", "1")))
_slots = threading.Semaphore(WORKERS)
_jobs: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()

app = FastAPI(title="ToonVid Render API", version="0.1.0")


class RenderRequest(BaseModel):
    story: dict[str, Any] = Field(..., description="A ToonVid story JSON object")


def require_key(x_api_key: str | None = Header(default=None)) -> None:
    if not API_KEY:
        raise HTTPException(status_code=503, detail="Server is not configured: set TOONVID_API_KEY.")
    if not x_api_key or not secrets.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Invalid API key.")


def validate_story(story: dict[str, Any]) -> None:
    scenes = story.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise HTTPException(status_code=422, detail="story.scenes must be a non-empty array.")
    if len(scenes) > MAX_SCENES:
        raise HTTPException(status_code=422, detail=f"Too many scenes; configured maximum is {MAX_SCENES}.")
    total = 0.0
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise HTTPException(status_code=422, detail=f"Scene {index + 1} must be an object.")
        try:
            duration = float(scene.get("duration", 0))
        except (TypeError, ValueError):
            duration = 0
        if duration <= 0 or duration > 3600:
            raise HTTPException(status_code=422, detail=f"Scene {index + 1} has an invalid duration.")
        total += duration
    if total > MAX_VIDEO_SECONDS:
        raise HTTPException(status_code=422, detail=f"Video is {total:.1f}s; configured limit is {MAX_VIDEO_SECONDS}s.")


def render_worker(job_id: str, story: dict[str, Any]) -> None:
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    story_file = job_dir / "story.json"
    output_file = job_dir / "video.mp4"
    log_file = job_dir / "render.log"
    try:
        with _slots:
            with _lock:
                _jobs[job_id]["status"] = "running"
                _jobs[job_id]["started_at"] = time.time()
            story_file.write_text(json.dumps(story, ensure_ascii=False), encoding="utf-8")
            command = [sys.executable, str(ENGINE), "render", str(story_file), "-o", str(output_file)]
            with log_file.open("w", encoding="utf-8") as log:
                result = subprocess.run(command, cwd=str(ENGINE.parent), stdout=log,
                                        stderr=subprocess.STDOUT, timeout=60 * 60, check=False)
            if result.returncode != 0 or not output_file.exists():
                detail = log_file.read_text(encoding="utf-8", errors="replace")[-4000:] if log_file.exists() else "Renderer failed."
                raise RuntimeError(detail or "Renderer failed.")
            with _lock:
                _jobs[job_id].update(status="completed", finished_at=time.time(),
                                     video_path=str(output_file), size_bytes=output_file.stat().st_size)
    except Exception as exc:
        with _lock:
            _jobs[job_id].update(status="failed", finished_at=time.time(), error=str(exc)[-4000:])


@app.get("/health")
def health():
    return {"ok": True, "service": "toonvid-render-api", "engine_exists": ENGINE.is_file(),
            "api_key_configured": bool(API_KEY), "max_video_seconds": MAX_VIDEO_SECONDS,
            "workers": WORKERS}


@app.post("/v1/renders", dependencies=[Depends(require_key)], status_code=202)
def create_render(payload: RenderRequest):
    validate_story(payload.story)
    job_id = uuid.uuid4().hex
    now = time.time()
    with _lock:
        _jobs[job_id] = {"job_id": job_id, "status": "queued", "created_at": now}
    thread = threading.Thread(target=render_worker, args=(job_id, payload.story), daemon=True)
    thread.start()
    return {"job_id": job_id, "status": "queued", "status_url": f"/v1/renders/{job_id}",
            "video_url": f"/v1/renders/{job_id}/video"}


@app.get("/v1/renders/{job_id}", dependencies=[Depends(require_key)])
def get_render(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Render job not found.")
        return {k: v for k, v in job.items() if k != "video_path"}


@app.get("/v1/renders/{job_id}/video", dependencies=[Depends(require_key)])
def download_render(job_id: str):
    with _lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Render job not found.")
        if job["status"] != "completed":
            raise HTTPException(status_code=409, detail=f"Render is {job['status']}.")
        path = Path(job["video_path"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Rendered file is no longer available.")
    return FileResponse(path, media_type="video/mp4", filename=f"toonvid-{job_id[:8]}.mp4")
