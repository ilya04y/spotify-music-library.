import io, json, re, zipfile, csv
from urllib.parse import quote
import requests
from flask import Flask, jsonify, request, send_file, render_template, Response

app = Flask(__name__)
IA_SEARCH = "https://archive.org/advancedsearch.php"
IA_META = "https://archive.org/metadata/"
HEADERS = {"User-Agent": "SpotifyLibraryHelper/2.0 (personal music catalog)"}
ALLOWED_LICENSE_MARKERS = (
    "creativecommons.org/licenses/",
    "creativecommons.org/publicdomain/",
    "creativecommons.org/zero/",
)
AUDIO_FORMATS = {"mp3", "vbr mp3", "flac", "ogg vorbis", "ogg"}

def permitted_license(value):
    v = (value or "").lower()
    return any(marker in v for marker in ALLOWED_LICENSE_MARKERS)

def safe_filename(s):
    s = re.sub(r'[\\/:*?"<>|]+', "_", s or "track")
    return s.strip(" .")[:140] or "track"

def search_archive(artist, title):
    # Search only catalog entries that explicitly declare a recognized open license.
    # This is not a general-purpose scraper and does not bypass access controls.
    def lucene_escape(s):
        return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r'\\\1', (s or "")[:120])
    t, a = lucene_escape(title), lucene_escape(artist)
    q = f'mediatype:audio AND title:"{t}"'
    if a:
        q += f' AND creator:"{a}"'
    params = {"q": q, "fl[]": ["identifier", "title", "creator", "year"],
              "rows": 8, "page": 1, "output": "json"}
    r = requests.get(IA_SEARCH, params=params, headers=HEADERS, timeout=25)
    r.raise_for_status()
    docs = r.json().get("response", {}).get("docs", [])
    out = []
    for doc in docs:
        ident = doc.get("identifier")
        if not ident:
            continue
        try:
            meta_r = requests.get(IA_META + quote(ident, safe=""), headers=HEADERS, timeout=20)
            meta_r.raise_for_status()
            data = meta_r.json()
            meta = data.get("metadata", {})
            license_url = meta.get("licenseurl", "")
            if isinstance(license_url, list):
                license_url = license_url[0] if license_url else ""
            if not permitted_license(str(license_url)):
                continue
            audio = []
            for f in data.get("files", []):
                name, fmt = f.get("name", ""), str(f.get("format", "")).lower()
                if fmt in AUDIO_FORMATS and not name.lower().endswith((".xml", ".torrent")):
                    audio.append({"name": name, "size": f.get("size", ""), "format": fmt})
            if not audio:
                continue
            out.append({
                "identifier": ident, "title": meta.get("title") or doc.get("title") or ident,
                "creator": meta.get("creator") or doc.get("creator") or "",
                "license": str(license_url),
                "page": "https://archive.org/details/" + quote(ident, safe=""),
                "files": audio[:5]
            })
        except (requests.RequestException, ValueError, TypeError):
            continue
    return out

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/tracks.json")
def tracks_json():
    return send_file("static/tracks.json", mimetype="application/json")

@app.get("/api/health")
def health():
    return jsonify({"ok": True})

@app.get("/api/search")
def search():
    artist = request.args.get("artist", "").strip()
    title = request.args.get("title", "").strip()
    if not title:
        return jsonify({"error": "Укажи название трека"}), 400
    try:
        return jsonify({"results": search_archive(artist, title)})
    except requests.RequestException:
        return jsonify({"error": "Internet Archive временно недоступен. Попробуй позже."}), 502

@app.post("/api/bulk-search-one")
def bulk_search_one():
    payload = request.get_json(silent=True) or {}
    artist, title = str(payload.get("artist", "")).strip(), str(payload.get("title", "")).strip()
    index = payload.get("index")
    if not title:
        return jsonify({"error": "Пустое название трека"}), 400
    try:
        return jsonify({"index": index, "artist": artist, "title": title,
                        "results": search_archive(artist, title)})
    except requests.RequestException:
        return jsonify({"index": index, "artist": artist, "title": title,
                        "results": [], "error": "Источник временно недоступен"})

@app.post("/api/download")
def download():
    payload = request.get_json(silent=True) or {}
    selections = payload.get("selections", [])
    if not selections or len(selections) > 100:
        return jsonify({"error": "Выбери от 1 до 100 файлов за один архив."}), 400
    mem = io.BytesIO()
    added, errors = 0, []
    with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in selections:
            ident, filename = str(item.get("identifier", "")), str(item.get("filename", ""))
            if not re.fullmatch(r"[A-Za-z0-9._-]{1,160}", ident) or not filename or "/" in filename or ".." in filename:
                errors.append("Пропущена некорректная запись"); continue
            try:
                meta_r = requests.get(IA_META + quote(ident, safe=""), headers=HEADERS, timeout=25)
                meta_r.raise_for_status()
                data = meta_r.json()
                lic = data.get("metadata", {}).get("licenseurl", "")
                if isinstance(lic, list): lic = lic[0] if lic else ""
                if not permitted_license(str(lic)):
                    errors.append(f"{ident}: лицензия не подтверждена"); continue
                info = next((f for f in data.get("files", []) if f.get("name") == filename), None)
                if not info or str(info.get("format", "")).lower() not in AUDIO_FORMATS:
                    errors.append(f"{ident}: аудиофайл не найден"); continue
                url = "https://archive.org/download/" + quote(ident, safe="") + "/" + quote(filename, safe="/")
                resp = requests.get(url, headers=HEADERS, timeout=90); resp.raise_for_status()
                track = item.get("track") or ident
                ext = filename.rsplit(".", 1)[-1]
                zf.writestr(safe_filename(track) + "." + ext, resp.content); added += 1
            except requests.RequestException:
                errors.append(f"{ident}: ошибка загрузки")
    if not added:
        return jsonify({"error": "Не удалось скачать выбранные файлы.", "details": errors[:10]}), 404
    mem.seek(0)
    return send_file(mem, mimetype="application/zip", as_attachment=True,
                     download_name="spotify-library-downloads.zip")

if __name__ == "__main__":
    import os
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
