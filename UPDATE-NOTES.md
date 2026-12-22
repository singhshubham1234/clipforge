# ClipForge AI — Integrated update notes

This is the complete ClipForge Creator Studio project bundle. It includes the frontend, FastAPI backend, caption engine, video downloader, renderer, configuration, history, tests, and Windows setup scripts.

## Fixes integrated in this full ZIP

- yt-dlp receives the FFmpeg `bin` directory through `--ffmpeg-location`.
- The yt-dlp child process gets the FFmpeg directory prepended to its `PATH`, allowing partial section downloads to discover FFmpeg on Windows.
- `start.bat` auto-detects `ffmpeg.exe` and `ffprobe.exe` from PATH, passes their full paths into the application environment, and prepends the binary directory to PATH. This also supports the WinGet package layout.
- Failed final renders now show FFmpeg stderr/stdout and convert unsigned Windows exit codes to their signed form for easier diagnosis.
- Fixed the progress-bar `drawbox` filter: its old width expression evaluated to zero on the first frame (`t=0`), which FFmpeg 9.1 rejects. The new expression keeps the initial width at one pixel and clamps it to the video frame width.
- Failed renders write a full `*_ffmpeg_error.log` file in `output/` and preserve temporary subtitle/overlay assets for inspection.
- Automated tests cover FFmpeg path handling and render diagnostic logging.
- Added an adjustable voice/lip-sync correction. The current default advances the source audio by 2 seconds (`audio_sync.offset_ms=-2000`) for the reported late voice; use `0 ms` for already-synchronised source clips. ASS and editable SRT caption timestamps receive the same correction.
- Added independent top, bottom, left and right crop percentages, plus focus controls for the crop-fill layout. Layout options now include blurred background, fit full frame, fill/crop, stretch and streamer split.
- Smoke-tested the blurred-background, fit-full, crop-fill and stretch layouts with FFmpeg 7.1.5 using a synthetic source with two seconds of leading audio silence. Each render produced a 1080 × 1920 file with matching six-second video and audio durations.
- Added regression tests for positive/negative audio offsets, matching caption timestamp correction, crop filter construction and safe crop bounds.
- Added an adjustable voice/lip-sync correction. The current default advances the source audio by 2 seconds (`audio_sync.offset_ms=-2000`) for the reported late voice; use `0 ms` for clips that are already synchronised. ASS and editable SRT caption timestamps move by the same amount.
- Added independent top, bottom, left and right crop percentages, plus focus controls for the crop-fill layout. The available vertical layouts now include blurred background, fit full frame, fill/crop, stretch and streamer split.
- Smoke-tested the blurred-background, fit-full, crop-fill and stretch layouts with FFmpeg 7.1.5 using a synthetic source containing two seconds of leading audio silence. Each render produced a 1080 × 1920 file with matching six-second video and audio durations.
- Added regression tests for positive/negative audio offsets, matching caption timestamp correction, crop filter construction and safe crop bounds.

## Fresh installation

1. Extract this ZIP to a folder.
2. Install FFmpeg with FFprobe. With WinGet: `winget install --id Gyan.FFmpeg -e --source winget`.
3. Open a new terminal.
4. Run `setup.bat` once.
5. Run `start.bat`.
6. Open `http://127.0.0.1:8765`.

## Updating an existing installation

Back up `config.json`, `history.json`, `output/` and `music/` before replacing project source files. Extract this complete project into a new folder for the safest migration; copy your own config/history/music back after checking the new app. Do not copy an old `venv` folder. Run `setup.bat` in the new folder.

## Tests

Run from the project root: `venv\Scripts\python.exe -m unittest discover -s tests -v`.

The render diagnostic instrumentation reports the root FFmpeg message but does not pre-emptively change or disable the user's filters. If rendering still fails, the saved `*_ffmpeg_error.log` is required to select a precise filter-level correction.

## Mouse-selected dual-region layout

- Added `dual_region_split` / **Two custom video regions · mouse editor**.
- Added local-video preview, scrubbing, pointer-drawn crop rectangles, drag-to-move, eight resize handles, and explicit draw-new-box mode.
- Added separate top and bottom source regions plus an adjustable vertical panel-height ratio.
- Added a live 9:16 output canvas preview.
- Saved crop rectangles as normalized `x`, `y`, `w`, `h` values under `layout_settings.top_region` and `layout_settings.bottom_region`.
- Added FFmpeg dual-crop rendering: each selected region is cropped independently, scaled to its output panel, and stacked below the title header.
- Kept existing layouts and prior audio-sync, FFmpeg discovery, diagnostics, captions, and progress-bar fixes.


## Automatic 10-second YouTube source preview (v2.2)

- Pasting a valid YouTube URL into the Create screen automatically starts source-preview preparation after a short debounce.
- The server analyses up to three distinct candidate highlights using the existing comment/replay/fallback logic, then downloads a 10-second section around the selected moment using yt-dlp and FFmpeg.
- The preview is transcoded to a small silent H.264 MP4 (960px maximum width, fast-start) so it can be played reliably in the browser. This preview is only for framing; final clip extraction still uses the original full-resolution source.
- The 10-second preview appears directly below the source URL and is loaded into the existing mouse-based two-region crop editor. The user can watch it immediately, click **Open mouse crop editor**, pause/seek, draw/move/resize top and bottom crop boxes, or load a local file as an override.
- **Next sample** cycles through the other detected moments without repeating the highlight analysis for 30 minutes. A manual refresh action is also available.
- Source preview files are served only from the dedicated `output/source_previews/` folder.
- Added API coverage for URL validation, candidate selection, preview file serving and frontend controls.

- Validation for this update: 30 automated tests passed, including an actual local FFmpeg transcode smoke test for the 10-second browser preview. Live YouTube retrieval is environment-dependent and must be checked on the user computer.
