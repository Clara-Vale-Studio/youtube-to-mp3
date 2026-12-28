# YouTube to MP3

Run locally on macOS with Python 3.11+, FFmpeg (libmp3lame), yt-dlp and Deno.

```sh
brew install python ffmpeg deno
python3 -m venv .venv
.venv/bin/python -m pip install -U 'yt-dlp[default]>=2026.12.12'
.venv/bin/python server.py
```

Open http://localhost:8765 and paste a public YouTube video link or upload a local media file. For multilingual links, select an audio language. English is preferred, followed by the original when identified. Choose 128, 192 or 320 kbps, convert, then preview and download the MP3. Use only videos you own or have permission to convert. Higher bitrates cannot restore missing source quality.

Single videos only, up to 500 MB per input. Temporary files are removed after the response. YouTube access depends on network and video restrictions. If extraction breaks, try updating yt-dlp with `.venv/bin/python -m pip install -U 'yt-dlp[default]'`. Stop the server with Ctrl+C.

The audio workflow in server.py adapts [AI-Video-Transcriber at 7f1c619](https://github.com/wendy7756/AI-Video-Transcriber/blob/7f1c619/backend/video_processor.py) under Apache 2.0 (see LICENSE). It uses the yt-dlp CLI and replaces transcription-oriented M4A normalization with MP3 encoding. Run the offline checks with `.venv/bin/python -m unittest`.
