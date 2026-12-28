"""Offline regression checks. Only the encoding test requires FFmpeg."""
import json
import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import server


class ConverterTests(unittest.TestCase):
    def test_single_video_links(self):
        for path in ("youtu.be/YsxaXNWyiwQ?t=7", "www.youtube.com/shorts/YsxaXNWyiwQ",
                     "m.youtube.com/watch?v=YsxaXNWyiwQ&list=example"):
            self.assertEqual(server.youtube_url("https://" + path),
                             "https://www.youtube.com/watch?v=YsxaXNWyiwQ")
        for bad in ("https://example.org/watch?v=YsxaXNWyiwQ",
                    "https://youtube.com/playlist?list=example", "https://youtu.be/short"):
            with self.assertRaises(ValueError):
                server.youtube_url(bad)

    @patch("server.subprocess.run")
    def test_track_list(self, run):
        run.return_value.stdout = json.dumps({"formats": [
            {"language": "fr", "acodec": "aac", "format_note": "French original"},
            {"language": "fr", "acodec": "opus"},
            {"language": "en", "acodec": "opus"},
            {"language": "es", "acodec": "none"}]})
        self.assertEqual(server.tracks("test"), [
            {"code": "fr", "original": True}, {"code": "en", "original": False}])

    @patch("server.convert")
    @patch("server.subprocess.run")
    def test_track_selection_and_size_limit(self, run, encode):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            source = folder / "source.webm"
            source.write_bytes(b"sample")
            run.return_value.stdout = "source.webm\n"
            server.download_and_convert("test", folder, "192", "en")
            args = run.call_args.args[0]
            for fmt in args[args.index("-f") + 1].split("/"):
                self.assertIn("[language=en]", fmt)
            encode.assert_called_once_with(source, folder, "192")
            with patch.object(server, "MAX_SIZE", 1), self.assertRaises(ValueError):
                server.download_and_convert("test", folder, "192", "fr")
            with self.assertRaises(ValueError):
                server.download_and_convert("test", folder, "192", "en]/best")
            self.assertEqual(encode.call_count, 1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_mp3_bitrates(self):
        for rate in ("128", "192", "320"):
            with self.subTest(rate=rate), tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                source = folder / "upload"
                with wave.open(str(source), "wb") as out:
                    out.setparams((1, 2, 16000, 0, "NONE", ""))
                    out.writeframes(bytes(32000))
                mp3 = server.convert(source, folder, rate)
                data = subprocess.check_output([
                    "ffprobe", "-v", "error", "-show_entries", "stream=codec_name,bit_rate",
                    "-of", "json", str(mp3)])
                stream = json.loads(data)["streams"][0]
                self.assertEqual(stream["codec_name"], "mp3")
                self.assertEqual(int(stream["bit_rate"]), int(rate) * 1000)
