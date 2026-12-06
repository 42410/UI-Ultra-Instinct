# ToonVid — local-first cartoon production

ToonVid is a ChatGPT creative workflow plus local Python source code. **There is no hosted rendering service, cloud API, or separate desktop app.** ChatGPT prepares the story and production files; local Python, FFmpeg, Piper and Blender perform rendering on the user's computer.

## Included

- `toonvid.py` — original flat 2D vector cartoon engine.
- `engine/toonvid_local.py` — local 2D MP4 runner and dialogue mixer.
- `voices/piper_tts.py` — offline Piper speech generation with separate voice models per character/language.
- `3d/blender_scene.py` — procedural Blender starter for simple 3D characters, sets, vehicles, robots, props and camera moves.
- `skills/toonvid-studio/SKILL.md` — ChatGPT production workflow.

## Windows setup

1. Install Python 3.11+ and FFmpeg; install Blender if you want 3D.
2. Install packages: `python -m pip install -r requirements.txt`.
3. For generated character voices, install Piper: `python -m pip install piper-tts`.
4. Download compatible Piper voice models and copy `voices/voices.example.json` to `voices/voices.json`; update the model paths. The voice models are not bundled.
5. Check: `python engine/toonvid_local.py doctor`.
6. Create a starter story: `python toonvid.py example 04 -o stories/demo.json`.
7. Render with local neural dialogue: `python engine/toonvid_local.py render-2d stories/demo.json -o out/demo.mp4`.

Without Piper models, use the original optional eSpeak-NG voice path: `python toonvid.py render stories/demo.json -o out/demo.mp4`.

## Procedural 3D

Create a separate 3D story JSON using the schema in `3d/README.md`, then run:

```bash
python engine/toonvid_local.py render-3d stories/story3d.json -o out/story3d.mp4

For a silent 3D render without dialogue, run Blender directly: `blender -b --python 3d/blender_scene.py -- --story stories/story3d.json --out out/story3d.mp4`
```

## Honest limits

- ChatGPT web/mobile cannot execute Python on your personal computer. This plugin can prepare stories, JSON and commands; local Python/Blender creates the MP4.
- The original ToonVid engine is flat 2D, 16:9, with cat/dog/mouse base characters.
- Piper voices run offline after model download. Quality and available languages depend on the selected voice model.
- The Blender script creates procedural blockout geometry, not detailed film-quality rigged characters. It is a starter 3D scene pipeline.
- Rendering speed and maximum practical duration depend on your computer, memory and storage. No unlimited rendering promise.
