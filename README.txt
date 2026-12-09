MAQAMI AUDIO SERVICE  (for "Reciter studio" with YouTube links)
================================================================
Why it exists: a web page / Android WebView is not allowed to download from YouTube. This service does the
download for the app. It has no length limit (default: videos up to 4 hours).

1. Host it anywhere that runs Python or Docker (a small VPS, Render, Fly.io, Railway, a home PC...).
     docker build -t maqami-audio . && docker run -p 8787:8787 -e API_KEY=choose-a-secret maqami-audio
   or:  pip install -r requirements.txt && API_KEY=choose-a-secret python3 maqami_audio_server.py
   (ffmpeg must be installed when you do not use Docker.)
2. It must be reachable over HTTPS (the Android app runs on https://localhost and blocks plain http).
   Put it behind a TLS proxy or use Cloudflare Tunnel: cloudflared tunnel --url http://localhost:8787
3. Put the address in the app's www/config.js:
     window.MAQAMI_CONFIG = { audioServer: "https://your-service.example.com", audioKey: "choose-a-secret" };
   then: npx cap sync android. (You can also paste the address in Reciter studio → Audio service.)
4. Check:  https://your-service.example.com/health   ->  {"ok":true,"ffmpeg":true}

Keep API_KEY set so strangers cannot use your server. Use only recordings you have the right to use.
Audio is kept for CACHE_HOURS (12 by default) and then deleted.
