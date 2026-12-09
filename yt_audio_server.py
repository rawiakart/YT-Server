#!/usr/bin/env python3
"""maqami audio service - lets the app's "Practise like a reciter" panel use YouTube links.
A web page cannot download from YouTube itself, so run this on a server you control:

    pip install flask flask-cors yt-dlp        (ffmpeg must be installed)
    python3 server/yt_audio_server.py          -> http://0.0.0.0:8787

Then paste the server address into the app: Practice > Practise like a reciter > Audio service setup.
Only use recordings you have the right to use; YouTube's terms and the reciter's copyright still apply.
"""
import os, re, subprocess, tempfile, glob
from flask import Flask, request, send_file, abort
from flask_cors import CORS

app = Flask(__name__)
CORS(app)  # in production, restrict origins to your app's address
OK = re.compile(r"^https?://((www|m|music)\.)?(youtube\.com|youtu\.be)/", re.I)
MAX_LEN = 90

@app.get("/audio")
def audio():
    url = request.args.get("url", "")
    if not OK.match(url):
        abort(400, "Only YouTube links are accepted.")
    try:
        start = max(0, int(float(request.args.get("start", 0))))
        ln = max(5, min(MAX_LEN, int(float(request.args.get("len", 30)))))
    except ValueError:
        abort(400, "Bad start/length.")
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "a.%(ext)s")
        cmd = ["yt-dlp", "--no-playlist", "-f", "bestaudio", "-x", "--audio-format", "mp3",
               "--download-sections", "*%d-%d" % (start, start + ln), "--force-keyframes-at-cuts",
               "-o", out, url]
        try:
            subprocess.run(cmd, check=True, timeout=120, capture_output=True)
        except Exception:
            abort(502, "Could not fetch that video.")
        f = glob.glob(os.path.join(d, "a.*"))
        if not f:
            abort(502, "No audio produced.")
        data = open(f[0], "rb").read()
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3"); tmp.write(data); tmp.close()
    resp = send_file(tmp.name, mimetype="audio/mpeg")
    resp.call_on_close(lambda: os.unlink(tmp.name))
    return resp

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8787)))
