import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import sys
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEIPASS_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
UI_FILE = os.path.join(MEIPASS_DIR, "loom_ui.html") if os.path.exists(os.path.join(MEIPASS_DIR, "loom_ui.html")) else os.path.join(BASE_DIR, "loom_ui.html")
PORT = 5057

SAAVN_BASES = [
    "https://saavn.dev/api",
    "https://jiosaavn-api-privatecvc2.vercel.app",
]

PIPED_INSTANCES = [
    "https://pipedapi.kavin.rocks",
    "https://pipedapi.adminforge.de",
    "https://api.piped.private.coffee",
]

JUNK_WORDS = [
    "slowed", "reverb", "8d audio", "8d ", " 8d", "remix", "mashup",
    "cover", "karaoke", "instrumental", "ringtone", "whatsapp status",
    " status", "sped up", "speed up", "nightcore", "bass boosted",
    "dj mix", "dj remix", "unplugged", "live performance", "concert",
    "reaction", "teaser", "trailer", "shorts", "fan made", "chipmunk",
    "jukebox", "nonstop", "non-stop", "full album", "podcast", "lofi flip",
]


def http_get_json(url: str, timeout: float = 3.0):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) LoomDesktop/4.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def decode_html(s: str) -> str:
    return (
        (s or "")
        .replace("&quot;", '"')
        .replace("&amp;", "&")
        .replace("&#039;", "'")
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .strip()
    )


def canon_title(raw: str) -> str:
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", (raw or "").lower())
    s = re.sub(
        r"\b(official|video|audio|lyric|lyrics|song|full|hd|4k|mv|feat|ft|from|original)\b",
        " ",
        s,
        flags=re.I,
    )
    s = re.split(r"[|\-]", s)[0]
    return re.sub(r"[^a-z0-9]", "", s).strip()


def is_official(title: str, artist: str, query_hint: str = "") -> bool:
    low = f"{title} {artist}".lower()
    q_low = (query_hint or "").lower()
    for bad in JUNK_WORDS:
        if bad in low and bad.strip() not in q_low:
            return False
    return True


def parse_saavn_song(item: dict):
    sid = str(item.get("id") or "").strip()
    if not sid:
        return None
    title = decode_html(item.get("name") or item.get("title") or "Track")
    artist = decode_html(item.get("primaryArtists") or "")
    if not artist:
        artists_obj = item.get("artists") or {}
        primary = artists_obj.get("primary") or []
        names = [decode_html(a.get("name", "")) for a in primary[:2] if a.get("name")]
        artist = ", ".join(names)
    if not artist:
        artist = "Official Artist"

    imgs = item.get("image") or []
    cover = ""
    if imgs:
        last_img = imgs[-1] or {}
        cover = last_img.get("url") or last_img.get("link") or ""

    dls = item.get("downloadUrl") or []
    stream_url = ""
    if dls:
        best = dls[-1] or {}
        stream_url = best.get("url") or best.get("link") or ""
    if not stream_url:
        return None

    dur = int(item.get("duration") or 0)
    if dur > 0 and (dur < 60 or dur > 900):
        return None

    return {
        "id": f"saavn_{sid}",
        "rawId": sid,
        "title": title,
        "artist": artist,
        "cover": cover,
        "directUrl": stream_url,
        "official": True,
    }


def search_tracks(query: str, official_only: bool = True):
    q = (query or "").strip()
    if not q:
        return []
    enc = urllib.parse.quote(q)
    seen = set()
    out = []

    for base in SAAVN_BASES:
        try:
            data = http_get_json(f"{base}/search/songs?limit=24&query={enc}", 2.8)
            results = ((data or {}).get("data") or {}).get("results") or []
            for item in results:
                parsed = parse_saavn_song(item)
                if not parsed:
                    continue
                if official_only and not is_official(parsed["title"], parsed["artist"], q):
                    continue
                ct = canon_title(parsed["title"])
                if ct and ct in seen:
                    continue
                if ct:
                    seen.add(ct)
                out.append(parsed)
                if len(out) >= 14:
                    return out
            if out:
                return out
        except Exception:
            continue
    return out


def get_suggestions(seed_id: str, title: str, artist: str, official_only: bool = True):
    raw_id = ""
    if (seed_id or "").startswith("saavn_"):
        raw_id = seed_id.replace("saavn_", "", 1)
    if not raw_id and title:
        found = search_tracks(f"{title} {artist}".strip(), True)
        if found:
            raw_id = found[0].get("rawId", "")

    seen = set()
    sc = canon_title(title)
    if sc:
        seen.add(sc)
    out = []

    if raw_id:
        for base in SAAVN_BASES:
            try:
                data = http_get_json(f"{base}/songs/{raw_id}/suggestions?limit=18", 2.8)
                arr = (data or {}).get("data") or []
                for item in arr:
                    parsed = parse_saavn_song(item)
                    if not parsed:
                        continue
                    if official_only and not is_official(parsed["title"], parsed["artist"], ""):
                        continue
                    ct = canon_title(parsed["title"])
                    if ct and ct in seen:
                        continue
                    if ct:
                        seen.add(ct)
                    out.append(parsed)
                    if len(out) >= 12:
                        return out
                if out:
                    return out
            except Exception:
                continue

    primary_artist = (artist or "").split(",")[0].split("&")[0].strip()
    if primary_artist:
        for t in search_tracks(primary_artist, official_only):
            ct = canon_title(t["title"])
            if ct and ct not in seen:
                seen.add(ct)
                out.append(t)
                if len(out) >= 10:
                    break
    return out


class LoomDesktopHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, obj, code=200):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/api/search":
            q = (qs.get("q") or [""])[0]
            off = (qs.get("official") or ["1"])[0] != "0"
            self._send_json(search_tracks(q, off))
            return

        if parsed.path == "/api/suggest":
            sid = (qs.get("id") or [""])[0]
            title = (qs.get("title") or [""])[0]
            artist = (qs.get("artist") or [""])[0]
            off = (qs.get("official") or ["1"])[0] != "0"
            self._send_json(get_suggestions(sid, title, artist, off))
            return

        if parsed.path in ("/", "/index.html"):
            with open(UI_FILE, "rb") as f:
                html = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        self.send_response(404)
        self.end_headers()


def start_server():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), LoomDesktopHandler)
    srv.serve_forever()


def main():
    t = threading.Thread(target=start_server, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Loom Desktop running at {url}")

    try:
        import webview  # type: ignore
        webview.create_window("Loom Studio", url, width=1280, height=820, min_size=(900, 620), resizable=True)
        webview.start()
    except Exception:
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nLoom Desktop closed.")


if __name__ == "__main__":
    main()
