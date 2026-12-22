# ClipForge AI — Local Video Clipper & Creator Studio

ClipForge turns long YouTube videos into vertical Shorts, Instagram Reels and TikTok clips. The project now includes a responsive browser-based frontend, a local FastAPI backend, the existing FFmpeg rendering engine, and a more reliable Whisper caption pipeline.

## What is included

- **Creator Studio UI:** paste one or multiple YouTube URLs, automatically download a 10-second source preview around a detected highlight, cycle through up to three preview moments, choose automatic highlights or exact timestamps, select clip lengths, creator themes, layouts and export formats.
- **Highlight discovery:** ranks timestamped top comments, then falls back to YouTube replay heatmap data, and finally uses evenly spaced moments when neither signal is available.
- **Multilingual captions:** Whisper transcription with automatic language detection, Hindi-to-Roman Hinglish output, word timestamps, grouped karaoke-style word highlighting, segment-timed fallback when a model does not return word data, and editable `.srt` sidecars.
- **Audio handling:** isolated 16 kHz mono WAV extraction for speech recognition, adjustable voice/lip-sync correction (the current default advances the reported 2-second-late voice by 2 seconds), matching ASS/SRT timestamp correction, optional loudness normalisation, optional background-music mixing, and handling for videos with no audio stream.
- **Visual tools:** automatic 10-second YouTube source preview for crop selection; a mouse-based dual-region editor for independent top and bottom source crops; blurred-background, fit-full, crop-fill, stretch and streamer-split layouts; percentage-based top/bottom/left/right cropping; crop-fill focus positioning; creator themes, animated progress bar, colour grading, zoom, watermark and subscribe outro.
- **Exports and assets:** YouTube Shorts, Instagram Reels, TikTok, optional 16:9 video, thumbnails, GIF previews, editable SRT subtitle files and upload metadata text files.
- **Media library:** browse, preview and download locally generated assets, plus view the clip history.
- **Portable setup:** FFmpeg, FFprobe and yt-dlp are discovered from the project virtual environment, common local folders or PATH. The Windows launcher also detects WinGet-installed FFmpeg executables, sets their environment paths and adds the FFmpeg `bin` folder to PATH for the app and yt-dlp child process. No fixed `D:\AI-VIDEO` path is required.
- **Render diagnostics:** failed FFmpeg renders preserve stderr/stdout, the full command and the signed Windows exit code in an `*_ffmpeg_error.log` file under `output/`. Temporary overlay/subtitle assets are left behind after a failed render for diagnosis.

## Quick start — Windows

1. Extract the project ZIP to a folder such as `D:\AI-VIDEO`.
2. Install **FFmpeg** (including FFprobe). For WinGet, use `winget install --id Gyan.FFmpeg -e --source winget`. Open a new terminal and confirm `ffmpeg -version` and `ffprobe -version` work. The included `start.bat` also attempts to locate WinGet-installed executables automatically.
3. Double-click `setup.bat`. It creates `venv` and installs the Python requirements.
4. Double-click `start.bat`.
5. Open **http://127.0.0.1:8765** in your browser.
6. Paste a YouTube URL, choose your settings and select **Generate clips**.

The first Whisper run downloads the selected model. For the smoothest Windows dependency setup, use Python 3.11 or 3.12. Keep an internet connection available until that download is complete. Model files are cached by faster-whisper for later runs.

### Run from PowerShell

```powershell
cd D:\AI-VIDEO
.\setup.bat
.\start.bat
```

Or start the app directly after setup:

```powershell
.\venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`.

## First-time setup on macOS / Linux

Python 3.10 or newer and FFmpeg/FFprobe must be installed. From the project directory:

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Then open `http://127.0.0.1:8765`.

## Caption quality recommendations

| Setting | Recommendation | Notes |
|---|---|---|
| Language | Auto detect | Select a specific language when the source is known and mixed speech confuses detection. |
| Hinglish | Hindi recognition + Roman transliteration | Requires `indic-transliteration`; setup installs it. |
| Model | Small | Good everyday balance between speed and recognition detail. |
| Model | Medium / Large v3 | Higher compute and memory use; useful for noisy or fast speech. |
| Word synchronisation | On | Uses Whisper word timestamps and timed ASS karaoke tags. Falls back to segment timing if word data is unavailable. |
| Device | CPU | Most compatible default. CUDA can be selected when a compatible NVIDIA/CTranslate2 setup is installed. |

Whisper cannot reconstruct speech that is not audible in the source. Clear dialogue, low background noise and a suitable model have a large effect on caption quality. Always review captions before publishing names, numbers or specialist terms.

## Audio sync and video framing

- **Audio offset:** the Create Clips screen starts at `-2000 ms` for the reported source where the voice trails the visible mouth movement by about two seconds. Negative values advance audio; positive values delay it. Use `0 ms` for a source that is already in sync. The same correction is applied to Whisper-derived ASS and SRT caption times so text does not lag behind the corrected voice.
- **Layout — Blurred background:** keeps the complete source image visible in the foreground and fills the portrait canvas with a blurred copy behind it.
- **Layout — Fit full frame:** shows the complete cropped source without cutting off the edges, using black padding where the aspect ratios do not match.
- **Layout — Fill screen / crop to 9:16:** fills the portrait canvas and cuts off the overflow. Use the focus sliders to choose the left/right and top/bottom anchor.
- **Layout — Stretch:** fills 1080 × 1920 exactly; it can distort source proportions.
- **Manual crop:** crop top, bottom, left and right independently in percentages of the original frame. The renderer clamps values to retain a usable image area.
- **Streamer split:** keeps the creator-theme split layout. The manual edge-crop sliders are bypassed for this preset because it uses its own camera/gameplay crop regions.
- **Two custom video regions:** after you paste a YouTube URL, ClipForge automatically analyses highlights and downloads a lightweight 10-second browser preview around a detected moment. The preview appears directly under the pasted link and is also loaded into the crop editor. Watch it there, then click **Open mouse crop editor** to pause, seek, draw, move or resize separate mouse-selected source rectangles for the top and bottom panels. Use **Next sample** to cycle through other detected moments. Adjust the top panel height and inspect the 9:16 output preview before generating. The low-resolution silent preview is used only for crop selection; final rendering still downloads the full-resolution source section. A local preview file can be loaded as an optional override.

The crop controls are saved with the project configuration. Reset Crop returns the manual edge sliders and fill focus to their defaults; Reset Both Boxes restores the two custom regions.

## Project structure

```text
AI-VIDEO/
├── app.py                  # FastAPI web server, config API, job queue and output library
├── web/
│   ├── index.html          # Creator Studio frontend
│   ├── styles.css          # Responsive dashboard styling
│   └── app.js              # Frontend controls, job polling and library rendering
├── clipper.py              # Highlight detection, download, rendering and export pipeline
├── caption_engine.py       # Audio extraction, Whisper transcription and timed ASS captions
├── config.json             # Your current project configuration
├── history.json            # Generated clip history
├── requirements.txt        # Python dependencies
├── setup.bat               # Windows first-time setup
├── start.bat               # Windows launcher with FFmpeg/FFprobe auto-detection
├── run.bat                 # Alias for start.bat
├── FLOW.md                 # Full workflow and architecture
├── output/                 # Generated videos, thumbnails, GIFs and metadata
├── music/                  # Optional background music files
└── tests/                  # Automated tests
```

The ZIP intentionally does not include a Python virtual environment or generated video files. Those are platform-specific or reproducible; setup recreates the environment on your machine. Your `config.json` and project history are retained. The ZIP includes the latest FFmpeg download-path fix and render-error diagnostics; it is a complete project package, not a patch-only archive.

## Useful API endpoints

The frontend uses these local endpoints:

- `GET /api/health` — app health.
- `GET /api/system` — FFmpeg, FFprobe, yt-dlp, Whisper and transliteration checks.
- `GET /api/config` / `PUT /api/config` — read and save defaults.
- `POST /api/source-preview` — analyse a YouTube URL and prepare a 10-second crop-selection preview around a detected highlight.
- `GET /source-previews/{filename}` — stream a generated local source preview.
- `POST /api/jobs` — queue a new one-source or batch job.
- `GET /api/jobs` / `GET /api/jobs/{id}` — job status, logs and outputs.
- `GET /api/outputs` — local output library metadata.
- `GET /api/history` — generated clip history.
- `GET /outputs/{filename}` — preview or download a generated asset.

The server binds to `127.0.0.1` by default. Do not expose it to a public network without adding authentication and access controls.

## Render troubleshooting

If a render fails, open the matching `output\*_ffmpeg_error.log` file. It contains the actual FFmpeg stderr, stdout, command line and signed exit code. Send that log when reporting a render issue; the short Python exception alone is usually not enough to identify the failing filter.

## Run tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Important notes

- This tool downloads and edits videos you provide. Make sure you have the rights and permissions needed to download, edit and publish the content.
- YouTube extraction availability can change. Keep yt-dlp updated when a source stops downloading.
- Automatic highlight selection is a heuristic, not a guarantee that a moment will perform well.
- The app runs locally. Generated media is stored in `output/`; no cloud rendering service is used.


### Render error fix (FFmpeg 9.1)

The animated progress bar now starts at a safe 1-pixel width and grows to the frame width. This avoids FFmpeg 9.1 rejecting a zero-width `drawbox` at timestamp 0.

## Mouse-based two-region crop layout

For a vertical clip that uses two different parts of the same landscape source, choose **Two custom video regions · mouse editor** in Video Layout.

1. Load a local copy of the source video with **Load preview video**. The file is previewed in your browser only; it is not uploaded to the local server.
2. Choose **Select TOP video** and drag a rectangle over the part of the source to show in the top panel. Drag inside the rectangle to move it, or drag its corner/edge handles to resize it.
3. Choose **Select BOTTOM video** and repeat for the second source area. Use **Draw new box** to replace a selection by dragging a new rectangle.
4. Adjust **Top panel height** to change the top/bottom split. The 9:16 canvas at the right previews the stacked result.
5. Generate the clip. ClipForge applies the two normalized crop rectangles to the downloaded YouTube section and renders the two panels independently.

The selection coordinates are saved with the project configuration. A local preview file with the same framing/aspect ratio as the YouTube source gives the most reliable selection. The top and bottom regions can overlap intentionally; they are separate crops from the same source video.
