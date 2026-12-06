# Offline Piper character voices

1. Install Piper locally: python -m pip install piper-tts
2. Download compatible Piper .onnx voice models and their .onnx.json sidecar files from the official Piper voice collection. The model files are not bundled.
3. Copy voices.example.json to voices.json and edit the local paths.
4. Use a different model for each character to give stable character voices. Select a Hindi model for Hindi dialogue and an English model for English dialogue.
5. Run python engine/toonvid_local.py render-2d stories/story.json -o out/story.mp4

Piper works locally after the models are downloaded. Speech quality and language coverage depend on the selected model. No voice recording is needed.
