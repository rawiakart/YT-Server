#!/usr/bin/env python3
"""
maqami audio service
--------------------
A web page cannot download audio from YouTube by itself. This small service does it for the app:
it fetches the audio of a video ONCE (any length), keeps it for a few hours, and hands the app
(a) the whole stream, so you can listen and seek, and
(b) short slices, so the app can read the reciter's pitch without loading hours of audio at once.

Run (needs Python 3.9+ and ffmpeg):
    pip install -r requirements.txt
    python3 maqami_audio_server.py                 # http://0.0.0.0:8787

Settings (environment variables, all optional):
    API_KEY=secret          require ?key=secret on every request (put the same in www/config.js)
    ALLOW_ORIGIN=*          who may call it (default *)
    MAX_MINUTES=240         longest video accepted
    CACHE_HOURS=12          how long a downloaded video is kept
    CACHE_DIR=/tmp/maqami-cache
    PORT=8787

Your Android app is served from https://localhost, so the service must be reachable over HTTPS
(host it behind a TLS proxy, or use a tunnel such as Cloudflare Tunnel). See README.txt.
Use only recordings you have the right to use; YouTube's terms and the reciter's copyright still apply.
"""
import os, re, json, time, shutil, tempfile, threading, subprocess
from flask import Flask, request, jsonify, send_file, Response

KEY = os.environ.get("API_KEY", "")
ORIGIN = os.environ.get("ALLOW_ORIGIN", "*")
MAX_MIN = int(os.environ.get("MAX_MINUTES", "240"))
TTL = float(os.environ.get("CACHE_HOURS", "12")) * 3600
CACHE = os.environ.get("CACHE_DIR", os.path.join(tempfile.gettempdir(), "maqami-cache"))
DEV_AUDIO = os.environ.get("DEV_AUDIO", "")  # local test file; any URL ending in #dev uses it
os.makedirs(CACHE, exist_ok=True)

YT = re.compile(r"^https?://((www|m|music)\.)?(youtube\.com|youtu\.be)/", re.I)
ID = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})")
SAFE = re.compile(r"^[A-Za-z0-9_-]{3,40}$")
app = Flask(__name__)
locks, locks_guard = {}, threading.Lock()


def lock_for(i):
    with locks_guard:
        return locks.setdefault(i, threading.Lock())


@app.after_request
def cors(r):
    r.headers["Access-Control-Allow-Origin"] = ORIGIN
    r.headers["Access-Control-Allow-Headers"] = "X-Key, Range, Content-Type"
    r.headers["Access-Control-Expose-Headers"] = "Content-Range, Accept-Ranges, Content-Length"
    return r


@app.before_request
def guard():
    if request.method == "OPTIONS":
        return Response("", 204)
    if request.path == "/health" or not KEY:
        return None
    if request.args.get("key") != KEY and request.headers.get("X-Key") != KEY:
        return jsonify(error="Wrong or missing key."), 401


def err(msg, code=400):
    return jsonify(error=msg), code


def audio_path(i):
    return os.path.join(CACHE, i + ".mp3")


def meta_path(i):
    return os.path.join(CACHE, i + ".json")


def prepare(url):
    """Download (once) and return the metadata dict."""
    if DEV_AUDIO and url.endswith("#dev"):
        i = "devtest"
        with lock_for(i):
            if not os.path.exists(audio_path(i)):
                subprocess.run(["ffmpeg", "-y", "-i", DEV_AUDIO, "-ac", "1", "-ar", "22050", "-b:a", "64k", audio_path(i)],
                               check=True, capture_output=True)
                d = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", audio_path(i)]))
                json.dump(dict(id=i, title="Test recitation", channel="dev", duration=d, thumb=""), open(meta_path(i), "w"))
        return json.load(open(meta_path(i)))
    if not YT.match(url):
        raise ValueError("Only YouTube links are accepted.")
    m = ID.search(url)
    if not m:
        raise ValueError("That does not look like a single YouTube video link.")
    i = m.group(1)
    with lock_for(i):
        if os.path.exists(audio_path(i)) and os.path.exists(meta_path(i)):
            os.utime(audio_path(i), None)
            return json.load(open(meta_path(i)))
        import yt_dlp
        base = {"quiet": True, "no_warnings": True, "noplaylist": True}
        with yt_dlp.YoutubeDL(base) as y:
            info = y.extract_info(url, download=False)
        dur = float(info.get("duration") or 0)
        if dur <= 0:
            raise ValueError("Live streams cannot be used.")
        if dur > MAX_MIN * 60:
            raise ValueError("That video is longer than %d minutes." % MAX_MIN)
        opts = dict(base, format="bestaudio/best", outtmpl=os.path.join(CACHE, i + ".%(ext)s"),
                    postprocessors=[{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "64"}],
                    postprocessor_args={"ffmpeg": ["-ac", "1", "-ar", "22050"]})
        with yt_dlp.YoutubeDL(opts) as y:
            y.download([url])
        if not os.path.exists(audio_path(i)):
            raise RuntimeError("The audio could not be extracted.")
        meta = dict(id=i, title=info.get("title") or "", channel=info.get("channel") or info.get("uploader") or "",
                    duration=dur, thumb=info.get("thumbnail") or "")
        json.dump(meta, open(meta_path(i), "w"))
        return meta


@app.get("/health")
def health():
    return jsonify(ok=True, ffmpeg=bool(shutil.which("ffmpeg")))


@app.get("/prepare")
def prepare_ep():
    try:
        return jsonify(prepare(request.args.get("url", "")))
    except ValueError as e:
        return err(str(e))
    except Exception as e:  # yt-dlp / ffmpeg problems
        return err("Could not fetch that video: " + str(e)[:200], 502)


def known(i):
    if not SAFE.match(i or "") or not os.path.exists(audio_path(i)):
        return False
    return True


@app.get("/audio")
def audio():
    i = request.args.get("id", "")
    if not known(i):
        return err("Not prepared (it may have expired). Load the link again.", 404)
    return send_file(audio_path(i), mimetype="audio/mpeg", conditional=True, max_age=3600)


@app.get("/chunk")
def chunk():
    i = request.args.get("id", "")
    if not known(i):
        return err("Not prepared (it may have expired). Load the link again.", 404)
    try:
        s = max(0.0, float(request.args.get("start", 0)))
        n = min(600.0, max(1.0, float(request.args.get("len", 120))))
    except ValueError:
        return err("Bad start/length.")
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(s), "-t", str(n), "-i", audio_path(i),
                        "-ac", "1", "-ar", "16000", "-b:a", "48k", "-f", "mp3", "pipe:1"], capture_output=True)
    if p.returncode or not p.stdout:
        return err("Could not read that part.", 500)
    return Response(p.stdout, mimetype="audio/mpeg")


def sweeper():
    while True:
        time.sleep(1800)
        now = time.time()
        for f in os.listdir(CACHE):
            fp = os.path.join(CACHE, f)
            try:
                if now - os.path.getmtime(fp) > TTL:
                    os.unlink(fp)
            except OSError:
                pass


threading.Thread(target=sweeper, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8787)), threaded=True)
