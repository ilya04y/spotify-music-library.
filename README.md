# Spotify Music Library Helper

A small Flask app for searching Internet Archive for audio items whose metadata explicitly declares a Creative Commons or public-domain license. It does not download Spotify offline cache, bypass DRM, or provide a way to obtain copyrighted commercial recordings without permission.

## Deploy on Render
1. Upload the contents of this folder to your GitHub repository (repository root).
2. In Render, choose **New → Web Service** and connect `spotify-music-library`.
3. Render detects `render.yaml`; deploy.
4. Open the service URL. The app uses `tracks.txt` as the preserved original list and `static/tracks.json` as its searchable representation.

## Notes
- Internet Archive metadata may be incomplete or inaccurate. Review the license and source page before downloading.
- Search is one track at a time; not every track will have a legal free download.
- ZIP creation supports up to 100 selected files per request.
- The free hosting tier may sleep when idle and has resource/time limits.
