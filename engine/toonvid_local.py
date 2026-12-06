#!/usr/bin/env python3
"""Local-only ToonVid runner for 2D and procedural 3D MP4s with offline Piper speech."""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from voices.piper_tts import generate_story_audio
ENGINE = ROOT / "toonvid.py"
if not ENGINE.is_file():
    bundled_engine = ROOT.parents[1] / "assets" / "engine" / "toonvid.py"
    if bundled_engine.is_file(): ENGINE = bundled_engine
BLENDER_SCRIPT = ROOT / "3d" / "blender_scene.py"
VOICE_CONFIG = ROOT / "voices" / "voices.json"

def run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
    if proc.returncode:
        raise RuntimeError((proc.stderr or proc.stdout or "Command failed")[-5000:])

def mix_dialogue(base_video: Path, tracks: list[dict], output: Path, base_has_audio: bool = True) -> None:
    if not tracks:
        shutil.copy2(base_video, output); return
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg: raise RuntimeError("FFmpeg is required. Install it and add it to PATH.")
    cmd = [ffmpeg, "-y", "-i", str(base_video)]
    if not base_has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    for item in tracks: cmd += ["-i", item["file"]]
    base_index = 0 if base_has_audio else 1
    first_track_index = 1 if base_has_audio else 2
    filters, labels = [], []
    for i, item in enumerate(tracks):
        source_index = first_track_index + i
        delay = max(0, round(float(item["start"]) * 1000))
        label = f"speech{i}"
        filters.append(f"[{source_index}:a]adelay={delay}|{delay},volume=1.0[{label}]")
        labels.append(f"[{label}]")
    filters.append(f"[{base_index}:a]" + "".join(labels) +
                   f"amix=inputs={len(tracks)+1}:duration=first:dropout_transition=0:normalize=0[aout]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(output)]
    run(cmd)

def add_voice_track(story: dict, silent_video: Path, output: Path, tempdir: Path, base_has_audio: bool) -> None:
    if not any(scene.get("say") for scene in story.get("scenes", [])):
        shutil.copy2(silent_video, output); return
    tracks = generate_story_audio(story, VOICE_CONFIG, tempdir / "voices")
    mix_dialogue(silent_video, tracks, output, base_has_audio=base_has_audio)

def render_2d(story_path: Path, output: Path, workers: int = 1, crf: int = 20, neural_voices: bool = True) -> None:
    if not ENGINE.is_file(): raise FileNotFoundError(f"Original renderer missing: {ENGINE}")
    if not shutil.which("ffmpeg"): raise RuntimeError("FFmpeg is required. Install it and add it to PATH.")
    story = json.loads(story_path.read_text(encoding="utf-8")); output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="toonvid-") as temp:
        tempdir = Path(temp); silent_video = tempdir / "base.mp4"
        run([sys.executable, str(ENGINE), "render", str(story_path), "-o", str(silent_video),
             "-w", str(workers), "--crf", str(crf), "--workdir", str(tempdir / "frames"), "--no-voice"])
        if neural_voices: add_voice_track(story, silent_video, output, tempdir, base_has_audio=True)
        else: shutil.copy2(silent_video, output)

def render_3d(story_path: Path, output: Path, blender: str = "blender", neural_voices: bool = True) -> None:
    exe = shutil.which(blender)
    if not exe: raise RuntimeError("Blender is not installed or not on PATH.")
    if not BLENDER_SCRIPT.is_file(): raise FileNotFoundError(f"Blender scene script missing: {BLENDER_SCRIPT}")
    story = json.loads(story_path.read_text(encoding="utf-8")); output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="toonvid-3d-") as temp:
        tempdir = Path(temp); silent_video = tempdir / "base.mp4"
        run([exe, "-b", "--python", str(BLENDER_SCRIPT), "--", "--story", str(story_path), "--out", str(silent_video)])
        if neural_voices: add_voice_track(story, silent_video, output, tempdir, base_has_audio=False)
        else: shutil.copy2(silent_video, output)

def doctor() -> None:
    print("ToonVid local-only setup"); print("Python:", sys.version.split()[0])
    print("2D engine:", "OK" if ENGINE.is_file() else f"MISSING ({ENGINE})")
    print("3D script:", "OK" if BLENDER_SCRIPT.is_file() else f"MISSING ({BLENDER_SCRIPT})")
    for tool in ("ffmpeg", "piper", "blender"): print(f"{tool}:", shutil.which(tool) or "not installed")
    print("Voice config:", VOICE_CONFIG if VOICE_CONFIG.exists() else "not created yet")

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__); sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    r = sub.add_parser("render-2d"); r.add_argument("story", type=Path)
    r.add_argument("-o", "--out", type=Path, default=Path("out/toonvid.mp4"))
    r.add_argument("-w", "--workers", type=int, default=1); r.add_argument("--crf", type=int, default=20)
    r.add_argument("--no-neural-voices", action="store_true")
    b = sub.add_parser("render-3d"); b.add_argument("story", type=Path)
    b.add_argument("-o", "--out", type=Path, default=Path("out/toonvid-3d.mp4"))
    b.add_argument("--blender", default="blender"); b.add_argument("--no-neural-voices", action="store_true")
    args = ap.parse_args()
    if args.command == "doctor": doctor(); return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "render-2d":
        render_2d(args.story.resolve(), args.out.resolve(), args.workers, args.crf, not args.no_neural_voices)
    else: render_3d(args.story.resolve(), args.out.resolve(), args.blender, not args.no_neural_voices)
    print("Rendered:", args.out.resolve()); return 0

if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception as exc:
        print(f"TOONVID ERROR: {exc}", file=sys.stderr); raise SystemExit(2)
