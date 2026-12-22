# Tests

Run from the project root:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

The caption tests use mocked Whisper models to test timing, audio-offset correction, and ASS/SRT output without downloading an AI model. Runtime tests cover safe manual crop expressions, audio advance/delay filter construction, FFmpeg discovery and render diagnostics. The project was also smoke-tested with real FFmpeg renders for blurred-background, fit-full, crop-fill and stretch layouts using a synthetic two-second delayed-audio source.
