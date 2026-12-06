# ToonVid — ChatGPT Cartoon Video Plugin

ToonVid is a ChatGPT-focused workflow and rendering backend for creating original 2D cartoon videos from story prompts. This repository replaces the previous Electron desktop-app project; it contains no desktop UI.

## What is included

- `toonvid.py`: the original 2D vector cartoon engine.
- `backend/`: a small FastAPI job service that accepts a ToonVid story JSON, renders MP4 with the engine, and serves job status and finished videos.
- `skills/toonvid-studio/`: the ChatGPT workflow instructions for turning a user's idea into a structured cartoon story.
- `plugin.json`: plugin project metadata.

## Current engine capabilities

- 2D vector characters, poses, expressions, movement and reusable props.
- Procedural 2D backgrounds, camera zoom/pan/roll, visual effects and subtitles.
- Story JSON with multiple scenes, timing, sound effects and generated music.
- Optional eSpeak-NG speech synthesis and basic lip-sync/subtitles.
- FFmpeg MP4 rendering, previews, examples and story validation.

## Important limitations

This is a 2D renderer, not a 3D renderer. The included character engine has a limited set of base character types (cat, dog and mouse) with palette variations. eSpeak-NG voices are synthetic and may sound robotic; natural neural Hindi/English voices and stronger phoneme-level lip-sync are future integrations. 3D environments, advanced character/vehicle/robot asset generation and cinematic 3D camera work are not implemented in this code yet.

The backend source is ready to deploy, but it is not hosted by this repository automatically. You must deploy it to a Python host and configure an API key before a ChatGPT plugin can call it. Rendering consumes CPU, memory, storage and hosting quota; generation is not unlimited or guaranteed free.

## Local engine setup

Requirements: Python 3.10+, FFmpeg, and optionally eSpeak-NG.

```bash
pip install -r requirements.txt
python toonvid.py doctor
python toonvid.py examples
python toonvid.py example 04 -o sample.json
python toonvid.py render sample.json -o sample.mp4
```

## Backend setup

```bash
cd backend
pip install -r requirements.txt
export TOONVID_API_KEY="choose-a-long-random-secret"
export TOONVID_ENGINE_PATH="../toonvid.py"
uvicorn main:app --host 0.0.0.0 --port 8000
```

On Windows PowerShell, set environment variables with `$env:TOONVID_API_KEY="..."`.

Check `GET /health`. Submit a story to `POST /v1/renders` with JSON body `{"story": { ... ToonVid story JSON ... }}` and header `X-API-Key`. Poll `GET /v1/renders/{job_id}`; download the result from `GET /v1/renders/{job_id}/video`.

## ChatGPT plugin integration

The ChatGPT workflow skill is in `skills/toonvid-studio/SKILL.md`. The API base URL and authentication secret must be configured in the plugin's connected action/OpenAPI setup by the plugin owner. Never commit API secrets to GitHub.

## Roadmap

1. Deploy and connect the 2D render backend.
2. Improve Hindi/English voice selection and speech quality using a neural TTS provider.
3. Add better character consistency and richer 2D asset libraries.
4. Add a separate 3D pipeline for environments, characters, vehicles, robots and cinematic cameras.
