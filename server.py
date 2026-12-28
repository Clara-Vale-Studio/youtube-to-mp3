"""Adapted from AI-Video-Transcriber/backend/video_processor.py (Apache-2.0).
Changed to CLI-based single-video extraction, local uploads and MP3 encoding.
"""
import json
import re
import shutil
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

ENGINE = str(Path(__file__).resolve().parent / ".venv/bin/yt-dlp")
YTDLP = [ENGINE, "--ignore-config", "--no-playlist", "--quiet", "--no-warnings"]
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*")
PORT = 8765
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}
MAX_SIZE = 500 * 1024**2


def youtube_url(value):
    url = urlsplit(value.strip())
    host = url.hostname
    parts = url.path.strip("/").split("/")
    if url.scheme in ("http", "https"):
        if host == "youtu.be" and len(parts) == 1:
            key = parts[0]
        elif host in ("youtube.com", "www.youtube.com", "m.youtube.com",
                      "music.youtube.com", "www.youtube-nocookie.com"):
            if parts == ["watch"]:
                key = parse_qs(url.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in ("shorts", "embed", "live"):
                key = parts[1]
            else:
                key = ""
        else:
            key = ""
        if re.fullmatch(r"[a-zA-Z0-9_-]{11}", key):
            return "https://www.youtube.com/watch?v=" + key
    raise ValueError


def tracks(url):
    result = subprocess.run([*YTDLP, "--dump-single-json", "--skip-download", url],
                            capture_output=True, text=True, timeout=60, check=True)
    formats = json.loads(result.stdout)["formats"]
    languages = {}
    for f in formats:
        code = f.get("language") or ""
        if f.get("acodec") in (None, "none") or not LANGUAGE.fullmatch(code):
            continue
        original = "original" in (f.get("format_note") or "").lower()
        languages[code] = languages.get(code, False) or original
    return [{"code": code, "original": original} for code, original in languages.items()]


def download_and_convert(url, folder, rate, language):
    # Never silently substitute another language when a track disappears.
    selector = "bestaudio/best"
    if language:
        if not LANGUAGE.fullmatch(language):
            raise ValueError("Choose a valid audio language.")
        selector = f"bestaudio[language={language}]/best[language={language}]"
    result = subprocess.run([
        *YTDLP,
        "--max-filesize", "500M", "--match-filter", "!is_live",
        "-f", selector, "-o", "source.%(ext)s",
        "--print", "after_move:filepath", "--no-simulate", url
    ], cwd=folder, capture_output=True, text=True, timeout=600, check=True)
    if not result.stdout.strip():
        raise ValueError("Choose a non-live video under 500 MB.")
    source = Path(result.stdout.strip())
    if not source.is_absolute():
        source = folder / source
    if not source.is_file() or source.stat().st_size > MAX_SIZE:
        raise ValueError("Choose a non-live video under 500 MB.")
    return convert(source, folder, rate)


def convert(source, folder, rate):
    output = folder / "audio.mp3"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
        "-format_whitelist", "matroska,webm,mp3,wav,ogg,flac,aac,aiff,avi,asf,mpeg,mpegts,flv,mov,mp4,m4a,3gp,3g2,mj2",
        "-i", str(source), "-map", "0:a:0", "-vn", "-ac", "2", "-ar", "44100",
        "-c:a", "libmp3lame", "-b:a", rate + "k", str(output)
    ], capture_output=True, timeout=600, check=True)
    return output


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, message, mime="text/plain; charset=utf-8"):
        data = message.encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def serve(self, path, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(path.stat().st_size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with path.open("rb") as stream:
            shutil.copyfileobj(stream, self.wfile)

    def do_GET(self):
        if self.headers.get("Host") in HOSTS and self.path == "/":
            self.serve(Path(__file__).with_name("index.html"), "text/html; charset=utf-8")
        else:
            self.reply(404, "Not found")

    def do_POST(self):
        host = self.headers.get("Host")
        if host not in HOSTS or self.headers.get("Origin") != "http://" + host:
            return self.reply(403, "Local requests only.")
        match = re.fullmatch(r"/convert/(link|file)/(128|192|320)", self.path)
        if not match and self.path != "/tracks":
            return self.reply(400, "Invalid conversion settings.")
        mode, rate = match.groups() if match else ("link", None)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= (4096 if mode == "link" else MAX_SIZE):
                    return self.reply(413, "Choose a non-empty file under 500 MB or a shorter URL.")
                if mode == "link":
                    url = youtube_url(self.rfile.read(size).decode())
                    if rate is None:
                        return self.reply(200, json.dumps(tracks(url)), "application/json")
                    output = download_and_convert(url, folder, rate, self.headers.get("X-Audio-Language"))
                else:
                    source = folder / "upload"
                    with source.open("wb") as stream:
                        while size:
                            chunk = self.rfile.read(min(size, 1024**2))
                            if not chunk:
                                return
                            stream.write(chunk)
                            size -= len(chunk)
                    output = convert(source, folder, rate)
            except ValueError as exc:
                return self.reply(400, str(exc) if str(exc).startswith("Choose") else "Paste a valid YouTube video link.")
            except subprocess.TimeoutExpired:
                return self.reply(504, "Timed out. Try a shorter video.")
            except subprocess.CalledProcessError as exc:
                if exc.cmd[0] == ENGINE:
                    return self.reply(502, "YouTube download failed. Check your connection and video access, or upload a file.")
                return self.reply(422, "Could not read the audio track. Try another file.")
            self.serve(output, "audio/mpeg")


if __name__ == "__main__":
    for tool in ("ffmpeg", ENGINE, "deno"):
        if not shutil.which(tool):
            raise SystemExit(f"Missing {tool}")
    print(f"http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
