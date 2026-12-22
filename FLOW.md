# ClipForge AI — Architecture & End-to-End Flow

## 1. High-level architecture

```mermaid
flowchart TD
    A[Creator Studio Frontend] -->|REST API| B[FastAPI Local Server]
    B --> Q[Source Preview API]
    Q --> R[Highlight Candidate Analysis]
    R --> S[10-second yt-dlp Section Download]
    S --> T[Small H.264 Browser Preview]
    T --> U[Video Preview + Mouse Crop Editor]
    B --> C[Config + Job Queue]
    C --> D[YouTube Metadata via yt-dlp]
    D --> E[Highlight Discovery]
    E --> F[Full-resolution Section Download]
    F --> G[Media Inspection via FFprobe]
    G --> H[Audio Extraction via FFmpeg]
    H --> I[Whisper Transcription]
    I --> J[Word-Timed ASS / SRT Captions]
    F --> K[Manual Crop + Layout Composition]
    J --> K
    K --> L[Apply Matching Audio + Caption Offset]
    L --> M[Audio Mix + Loudness]
    M --> N[Platform Render Jobs]
    N --> O[Videos + Thumbnails + GIF + SRT + Metadata]
    O --> P[Output Library + History]
    P --> A
    U -->|Top/bottom crop coordinates| C
```

## 2. Frontend workflow

1. **Choose source:** paste a YouTube URL. The frontend automatically requests a 10-second browser preview; for batch mode, the preview is built from the first URL.
2. **Preview discovery:** yt-dlp reads metadata and comment/replay timestamps, ranks up to three candidate moments, downloads a 10-second section around the selected moment, and transcodes it to a small silent H.264 MP4 for fast browser playback. Use **Next sample** to cycle through other detected moments.
3. **Select highlight mode:** automatic highlight discovery or a manually specified start and end timestamp.
4. **Configure clips:** choose clip count, duration, creator theme, visual layout and optional header copy.
5. **Choose exports:** Shorts, Reels, TikTok and optional 16:9 widescreen.
6. **Configure captions/audio:** language, Whisper model, font size, word-synchronised captions and an adjustable voice/lip-sync offset.
7. **Frame the video:** choose blurred background, fit full frame, fill/crop, stretch, streamer split or the two-region mouse editor. The downloaded 10-second source preview is loaded automatically. Draw/move/resize the top and bottom source crops and set the panel height ratio. A local video file remains available as an optional override.
8. **Tune effects:** progress bar, thumbnail, colour grade, zoom, outro, music, speed ramp, GIF preview, normalisation and watermark.
9. **Generate:** the frontend creates a backend job and polls the job endpoint for status, log output and result files.
10. **Review:** use the Media Library to preview and download outputs or open Job History.

The frontend is served locally from `web/`; it does not require a separate Node.js build step.

## 3. Backend responsibilities

| Component | Responsibility |
|---|---|
| `app.py` | FastAPI routes, URL validation, automatic source-preview analysis/download, config persistence, serial job queue, progress logs, system checks and safe output serving. |
| `clipper.py` | Video metadata, highlight discovery, section download, 10-second browser-preview transcode, creator theme, overlays, FFmpeg filter graphs and platform-specific exports. |
| `caption_engine.py` | Audio extraction, model loading, language handling, word timing, Hinglish romanisation and ASS subtitle generation. |
| `web/app.js` | Form state, config loading, job polling, status UI, media library and history rendering. |

The job worker is intentionally serial. FFmpeg output filenames, the history JSON and some rendering resources are shared by the pipeline, so serial processing avoids collisions between simultaneous jobs.

## 4. Automatic highlight discovery

```mermaid
flowchart TD
    A[Fetch YouTube metadata] --> B[Read top comments]
    B --> C{Timestamp comments found?}
    C -->|Yes| D[Parse and rank by comment likes]
    C -->|No| E{Replay heatmap available?}
    E -->|Yes| F[Rank replay peaks]
    E -->|No| G[Choose spaced fallback moments]
    D --> H[Deduplicate nearby moments]
    F --> H
    G --> H
    H --> I[Select requested number of moments]
```

The primary signal is timestamps mentioned in top comments, ranked by comment likes. Nearby timestamps are filtered to prevent selecting almost identical moments. The same discovery routine powers the automatic crop-editor preview: the app downloads a 10-second sample centred on the selected moment. A **Next sample** action cycles through up to three detected candidates; these previews are only for crop selection and do not replace the full-resolution source used for the final render. If comment retrieval fails or yields no timestamp candidates, replay heatmap peaks are used. If the heatmap is missing too, evenly spaced moments are selected as a fallback. Automatic selection is heuristic and should be reviewed before publishing.

## 5. Manual timestamp mode

Manual mode bypasses automatic highlight discovery. The UI validates start/end values in `MM:SS` or `HH:MM:SS` format, requires the end to be later than the start, and passes the selected interval to the clip extractor. The requested title is used as the creator overlay title.

## 6. Caption and audio pipeline

```mermaid
flowchart TD
    A[Downloaded clip] --> B[FFprobe checks audio stream]
    B --> C[FFmpeg maps first audio stream]
    C --> D[Mono PCM WAV · 16 kHz]
    D --> E[Whisper language detection / transcription]
    E --> F{Word timestamps available?}
    F -->|Yes| G[Group words into readable caption lines]
    F -->|No| H[Use segment-timed captions]
    G --> I[ASS karaoke timing and word colour]
    H --> J[ASS segment timing]
    I --> K[Burn captions into video]
    J --> K
    A --> L[Preserve original audio stream]
    L --> M[Optional loudness normalisation]
    M --> N[Optional background music mix]
    N --> O[Final audio encode]
    K --> P[Final mux]
    O --> P
```

### Audio extraction

- Audio is mapped explicitly from the first audio stream.
- FFmpeg converts it to a mono 16 kHz PCM WAV, a standard input format for Whisper.
- A unique temporary filename is used for every transcription call. This avoids collisions across clips and output platforms.
- Extraction errors include FFmpeg's diagnostic message. Empty WAV files are rejected.
- If a source has no audio, the video renderer does not require an audio filter graph. Whisper captions cannot be generated without audible source audio; the render continues without captions and logs a warning.

### Transcription and caption timing

- faster-whisper performs multilingual recognition and VAD filtering.
- `language: auto` enables language detection. A specific language code can be selected to constrain recognition.
- `language: hinglish` uses Hindi recognition and romanises Devanagari output with `indic-transliteration`.
- Word timestamps are requested when word-synchronised captions are enabled.
- Whisper word results are grouped into short readable lines using word-count, line-length, punctuation and silence-gap limits.
- ASS karaoke timing tags animate each word using Whisper word start/end times. If no word timestamps are returned, the code falls back to the segment's own start/end timestamps.
- Subtitle end times are clipped to the clip duration; negative timestamps are clamped to zero.

### Caption model choices

| Model | General use | Trade-off |
|---|---|---|
| Tiny / Base | Quick drafts | Lower recognition detail |
| Small | Everyday clips | Balanced speed and accuracy |
| Medium | Noisier or faster speech | More memory and processing time |
| Large v3 / Large v3 Turbo | Quality-focused output | Higher hardware requirements |

Speech recognition depends on the source recording. Always review captions for names, accents, code-switching, numbers and specialist terms.

### Output audio

- The original video audio remains the source audio for the exported video.
- Optional `loudnorm` balances programme loudness.
- Optional background music can be mixed under the source track using the configured volume.
- A source with no audio may still receive a background music track if one is enabled and the file exists.
- `audio_sync.offset_ms` is applied after speed-ramp and normalisation. Negative values advance the voice; positive values delay it. Negative correction trims the leading audio and pads the tail so the output duration remains aligned with the video. Whisper-derived ASS and SRT timestamps receive the same offset.

### Layout and crop controls

- `blurred_background` shows the complete cropped source in the foreground and fills the portrait canvas with a blurred copy behind it.
- `fit_full` preserves the complete cropped source and pads the 9:16 canvas in black.
- `crop_fill` fills the full 9:16 canvas and crops overflow using `focus_x` and `focus_y` (0–100%, from left/top to right/bottom).
- `stretch` scales directly to 1080 × 1920 and may distort source proportions.
- `streamer_split` preserves the creator preset's own camera/gameplay regions.
- `layout_settings.crop_top_pct`, `crop_bottom_pct`, `crop_left_pct` and `crop_right_pct` trim the source edges before non-split layouts. The renderer clamps them to safe limits.

## 7. Visual composition and exports

Each selected clip is rendered for each enabled destination:

- **YouTube Shorts:** vertical 1080 × 1920, subtitle safe margin 280 px.
- **Instagram Reels:** vertical 1080 × 1920, subtitle safe margin 390 px.
- **TikTok:** vertical 1080 × 1920, subtitle safe margin 320 px.
- **YouTube Widescreen:** source aspect ratio / standard 16:9 render without the vertical overlay.

Optional visual effects include:

- Blurred-background, fit-full, crop-fill, stretch or streamer-split layout with manual edge cropping.
- Automatic or named creator theme.
- Header title, subtitle hook and accent badge.
- Animated progress bar.
- Colour grading (`vibrant`, `warm`, `cool`, `moody`, `cinematic`).
- Subtle zoom.
- Watermark with YouTube and Instagram handles.
- Subscribe outro card.

Per-clip supporting files can include a JPG thumbnail, animated GIF preview, editable SRT subtitles and a text file containing a suggested title, description and hashtags.

## 8. Output naming and storage

All generated files go into `output/`. Web-created jobs append a short job identifier to the generated clip name so repeated runs do not overwrite one another.

The API exposes media metadata and safe file preview/download routes. Temporary extraction files, caption scripts, overlay images and temporary download fragments are not listed as finished assets.

## 9. Tool discovery and setup

FFmpeg, FFprobe and yt-dlp are resolved from, in order:

1. Explicit environment variables (`AI_VIDEO_FFMPEG`, `AI_VIDEO_FFPROBE`, `AI_VIDEO_YTDLP`).
2. Project-local `venv/Scripts`, `venv/bin` or `tools/` directories.
3. The operating system `PATH`.

The Windows launcher (`start.bat`) resolves WinGet-installed `ffmpeg.exe` and `ffprobe.exe`, exports their full paths as `AI_VIDEO_FFMPEG` / `AI_VIDEO_FFPROBE`, and prepends the containing `bin` directory to PATH before starting Uvicorn. The downloader passes this directory to yt-dlp using `--ffmpeg-location` and also includes it in the yt-dlp child PATH. The web app uses FastAPI and Uvicorn. The frontend is plain HTML, CSS and JavaScript; it does not need npm or a frontend build pipeline.

## 10. Local API map

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | GET | Application health |
| `/api/system` | GET | Local dependency availability |
| `/api/config` | GET | Read project config |
| `/api/config` | PUT | Save defaults |
| `/api/jobs` | POST | Queue one or more URLs |
| `/api/jobs` | GET | List in-memory jobs |
| `/api/jobs/{id}` | GET | Read job status, logs and output list |
| `/api/outputs` | GET | List finished assets |
| `/api/history` | GET | Read export history |
| `/outputs/{filename}` | GET | Preview (`?inline=1`) or download an output |

Final render failures are logged with FFmpeg stdout/stderr, the full command and a signed Windows exit code in `output/*_ffmpeg_error.log`; temporary render assets are kept after a failed render. The app binds to `127.0.0.1` by default because it does not include login/authentication. Do not expose it publicly without adding security controls.

## Optional manual two-region visual composition

The `dual_region_split` layout lets the editor choose two different rectangles from one source video. A local source file can be loaded as a browser-only preview. The top and bottom selection rectangles support mouse drawing, moving, and resizing. The UI stores their normalized coordinates and an adjustable top-panel percentage in `layout_settings`. During rendering, FFmpeg applies each rectangle independently, scales each crop to its panel, stacks them into the vertical canvas, and then applies the existing branding/caption/effect pipeline. The preview file itself is not uploaded or used as the render source; the submitted YouTube URL remains the processing source.
