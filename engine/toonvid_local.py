#!/usr/bin/env python3
"""Local-only ToonVid runner: original 2D renderer plus offline Piper speech."""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from voices.piper_tts import generate_story_audio

ENGINE = ROOT / "toonvid.py"
VOICE_CONFIG = ROOT / "voices" / "voices.json"

def run(cmd):
    p = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError((p.stderr or p.stdout or "Command failed")[-5000:])

def mix_dialogue(base, tracks, output):
    if not tracks:
        shutil.copy2(base, output)
        return
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is required and must be on PATH.")
    cmd = [ffmpeg, "-y", "-i", str(base)]
    for track in tracks:
        cmd += ["-i", track["file"]]
    filters, labels = [], []
    for i, track in enumerate(tracks, 1):
        ms = max(0, round(float(track["start"]) * 1000))
        label = f"speech{i}"
        filters.append(f"[{i}:a]adelay={ms}|{ms},volume=1.0[{label}]")
        labels.append(f"[{label}]")
    filters.append("[0:a]" + "".join(labels) +
                   f"amix=inputs={len(tracks)+1}:duration=first:dropout_transition=0:normalize=0[aout]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(output)]
    run(cmd)

def render_2d(story_path, output, workers=1, crf=20, neural_voices=True):
    if not ENGINE.is_file():
        raise FileNotFoundError(f"Original toonvid.py not found at {ENGINE}")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg is required and must be on PATH.")
    story = json.loads(story_path.read_text(encoding="utf-8"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="toonvid-") as tmp:
        tmp = Path(tmp)
        silent = tmp / "base.mp4"
        run([sys.executable, str(ENGINE), "render", str(story_path), "-o", str(silent),
             "-w", str(workers), "--crf", str(crf), "--workdir", str(tmp / "frames"), "--no-voice"])
        if neural_voices and any(scene.get("say") for scene in story.get("scenes", [])):
            tracks = generate_story_audio(story, VOICE_CONFIG, tmp / "voices")
            mix_dialogue(silent, tracks, output)
        else:
            shutil.copy2(silent, output)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    r = sub.add_parser("render-2d")
    r.add_argument("story", type=Path)
    r.add_argument("-o", "--out", type=Path, default=Path("out/toonvid.mp4"))
    r.add_argument("-w", "--workers", type=int, default=1)
    r.add_argument("--crf", type=int, default=20)
    r.add_argument("--no-neural-voices", action="store_true")
    a = p.parse_args()
    if a.cmd == "doctor":
        print("Python:", sys.version.split()[0])
        print("2D engine:", ENGINE if ENGINE.is_file() else "MISSING")
        for tool in ("ffmpeg", "piper", "blender"):
            print(tool + ":", shutil.which(tool) or "not installed")
        print("Voice config:", VOICE_CONFIG if VOICE_CONFIG.is_file() else "not created")
        return
    render_2d(a.story.resolve(), a.out.resolve(), a.workers, a.crf, not a.no_neural_voices)
    print("Rendered:", a.out.resolve())

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("TOONVID ERROR:", exc, file=sys.stderr)
        raise SystemExit(2)
