"""Reliable multilingual audio extraction and Whisper subtitle generation."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

_TRANSCRIPTION_CACHE: dict[str, tuple[list[Any], str, float]] = {}
_TRANSCRIPTION_LOCK = threading.RLock()


class _WhisperWordProxy:
    def __init__(self, word: str, start: float, end: float):
        self.word = word
        self.start = start
        self.end = end


class _WhisperSegmentProxy:
    def __init__(self, start: float, end: float, text: str, words: list[_WhisperWordProxy]):
        self.start = start
        self.end = end
        self.text = text
        self.words = words


def _is_hinglish(language: str | None) -> bool:
    return (language or "").strip().lower() == "hinglish"


def format_ass_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


EMOJI_KEYWORDS = {
    # Wealth / Money
    ("paisa", "paise", "money", "crore", "lakh", "dollar", "rich", "ameer", "rupee"): "💰",
    # Fire / Hype
    ("fire", "aag", "op", "lit", "bawaal", "khatarnak", "epic", "insane"): "🔥",
    # Skull / Death / Fail
    ("dead", "die", "mar", "marr", "mara", "death", "rip", "khatam"): "💀",
    # Car / Vehicles
    ("car", "gaadi", "gadi", "drive", "lamborghini", "speed", "plane", "helicopter"): "🏎️",
    # Police / Crime
    ("police", "cop", "cops", "jail", "arrest", "caught"): "🚓",
    # Laugh / Fun
    ("laugh", "hasi", "joke", "funny", "has", "lmao", "rofl", "lol"): "😂",
    # Shock / Surprise
    ("shock", "what", "kya", "omg", "wtf", "impossible", "unbelievable"): "😱",
    # Anger / Fight
    ("rage", "gussa", "angry", "kill", "fight", "pel"): "😡",
    # Victory / Trophy
    ("win", "jeet", "winner", "trophy", "top", "champion", "legend"): "🏆",
    # Weapon / Aim
    ("gun", "shoot", "goli", "headshot", "sniper", "hit"): "🎯",
    # Brother / Homie
    ("bhai", "bro", "bhaiya", "dude", "friend", "yaar"): "🤝",
    # Love / Heart
    ("love", "dil", "pyaar", "heart"): "❤️",
}


def _enrich_word_with_emoji(word_text: str) -> str:
    clean = re.sub(r"[^\w]", "", word_text.lower())
    if not clean:
        return word_text
    for keywords, emoji in EMOJI_KEYWORDS.items():
        if clean in keywords:
            return f"{word_text} {emoji}"
    return word_text


def _whisper_language(language: str | None) -> str | None:
    language = (language or "auto").strip()
    if language.lower() == "auto":
        return None
    if language.lower() == "hinglish":
        return "hi"
    return language.split("-", 1)[0].lower()


def _romanize_hindi(text: str) -> str:
    try:
        from indic_transliteration.sanscript import DEVANAGARI, ITRANS, transliterate
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Hinglish captions require indic-transliteration. "
            "Install it with: python -m pip install -r requirements.txt"
        ) from exc

    def _conv(match):
        raw = transliterate(match.group(0), DEVANAGARI, ITRANS).lower()
        # Convert ITRANS artifacts into natural Hinglish spelling
        raw = raw.replace(".n", "n").replace(".m", "n").replace("m^", "n").replace("~n", "n").replace("n^", "n")
        raw = raw.replace(".h", "").replace(".d", "d").replace(".t", "t").replace(".r", "r")
        raw = raw.replace("shh", "sh").replace("chh", "chh").replace("jn", "gy")
        raw = re.sub(r"[.~^|]", "", raw)
        # Simplify double vowels common in ITRANS output
        raw = raw.replace("aa", "a").replace("ii", "i").replace("uu", "u")
        # Natural Hindi schwa cleanup on common trailing 'a' (when preceded by consonant, >3 chars)
        replacements = {
            "maim": "main", "mai": "main", "hun": "hoon", "hum": "hoon", "hu": "hoon",
            "nahim": "nahi", "nahin": "nahi", "nah": "nahi",
            "kucha": "kuch", "kahem": "kahe", "kahe": "kahe", "raha": "raha", "rahom": "raha",
            "thoda": "thoda", "tuda": "thoda", "rilaksa": "relax", "gema": "game",
            "aura": "aur", "yaha": "yeh", "vaha": "woh", "kyom": "kyun", "kyon": "kyun",
            "kyomki": "kyunki", "bahuta": "bahut", "ek": "ek", "bhii": "bhi",
            "hotaa": "hota", "karanaa": "karna", "karana": "karna", "bolaa": "bola",
            "dekh": "dekh", "dekho": "dekho", "abhi": "abhi", "ab": "ab", "aba": "ab",
            "tuma": "tum", "hama": "hum", "usaka": "uska", "isaka": "iska",
            "baata": "baat", "saatha": "saath", "haatha": "haath", "kaama": "kaam",
            "naama": "naam", "loga": "log", "dina": "din", "raata": "raat",
            "saba": "sab", "jaba": "jab", "taba": "tab", "kaba": "kab", "kaha": "kaha",
            "acha": "accha", "achchha": "accha", "bhaai": "bhai", "bhaaii": "bhai",
            "yaara": "yaar", "dosta": "dost", "maara": "maar", "mar": "mar",
            "gaadii": "gaadi", "paisaa": "paisa", "paise": "paise", "khela": "khel",
            "samajha": "samajh", "pataa": "pata", "lagaa": "laga", "gayaa": "gaya",
            "hogayaa": "ho gaya", "hogaya": "ho gaya", "aayaa": "aaya", "jaayaa": "jaaya",
        }
        if raw in replacements:
            return replacements[raw]
        # General rule: trim silent trailing 'a' after common consonants on 4+ letter words (except known -a words)
        if len(raw) >= 4 and raw.endswith("a") and raw[-2] not in "aeiouyh":
            if not raw.endswith(("ra", "na", "la", "ga", "ja", "ta", "da", "ya", "wa")):
                raw = raw[:-1]
        return raw

    romanized = re.sub(r"[\u0900-\u097F]+", _conv, text)
    romanized = re.sub(r"\s+", " ", romanized).strip()
    return romanized


def _is_gibberish_token(text: str) -> bool:
    """Filter Whisper audio hallucinations like 'ashchchchch...' or 'omomauauau...'."""
    clean = re.sub(r"[^\w\u0900-\u097F]", "", (text or "").lower())
    if not clean:
        return True
    if len(clean) > 22:
        return True
    # 4+ identical characters in a row (e.g. aaaaa, chchch...)
    if re.search(r"(.)\1{3,}", clean):
        return True
    # Repeated 2-3 char syllable loops (e.g. chchch, auauau, omomom)
    if re.search(r"(.{2,3})\1{2,}", clean):
        return True
    return False


def _ffmpeg_binary() -> str:
    configured = os.environ.get("AI_VIDEO_FFMPEG")
    if configured and Path(configured).is_file():
        return configured

    base_dir = Path(__file__).resolve().parent
    candidates = [
        base_dir / "venv" / "Scripts" / "ffmpeg.exe",
        base_dir / "venv" / "bin" / "ffmpeg",
        base_dir / "tools" / "ffmpeg.exe",
        base_dir / "tools" / "ffmpeg",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg") or "ffmpeg"


@lru_cache(maxsize=6)
def _load_model(model_size: str, device: str = "cpu", compute_type: str = "int8"):
    try:
        from faster_whisper import WhisperModel
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Caption transcription requires faster-whisper. "
            "Install it with: python -m pip install -r requirements.txt"
        ) from exc

    try:
        threads = max(2, os.cpu_count() or 4)
        if device == "cpu":
            return WhisperModel(model_size, device="cpu", compute_type=compute_type, cpu_threads=threads)
        return WhisperModel(model_size, device=device, compute_type=compute_type)
    except Exception as exc:
        if device == "auto":
            raise RuntimeError(
                "Whisper could not initialise its automatic compute device. "
                "Set captions.device to 'cpu' in Settings and try again. "
                f"Details: {exc}"
            ) from exc
        raise RuntimeError(f"Could not load Whisper model '{model_size}': {exc}") from exc


def _escape_ass(text: str) -> str:
    """Escape user/transcript text so it cannot become ASS override syntax."""
    text = str(text).replace("\r", " ").replace("\n", " ")
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").strip()


def _collect_word_groups(segment, max_words: int = 4, max_chars: int = 34, max_gap: float = 0.75, time_transform=None):
    """Group timestamped Whisper words into readable, cleanly timed caption lines."""
    words = []
    for word in getattr(segment, "words", None) or []:
        raw_text = (getattr(word, "word", "") or "").strip()
        start = getattr(word, "start", None)
        end = getattr(word, "end", None)
        if not raw_text or start is None or end is None or float(end) <= float(start):
            continue
        if _is_gibberish_token(raw_text):
            continue
        word_start = float(start)
        word_end = float(end)
        if time_transform:
            word_start = time_transform(word_start)
            word_end = time_transform(word_end)
        # Skip immediate duplicate stutter hallucinations within 0.35s
        if words and raw_text.lower() == words[-1]["text"].lower() and (word_start - words[-1]["end"]) < 0.35:
            words[-1]["end"] = max(words[-1]["end"], word_end)
            continue
        words.append({"text": raw_text, "start": word_start, "end": word_end})

    groups = []
    current = []
    current_chars = 0
    for word in words:
        gap = word["start"] - current[-1]["end"] if current else 0.0
        punctuation_break = bool(current and re.search(r"[.!?][\"')\]]?$", current[-1]["text"]))
        should_break = current and (
            len(current) >= max(1, max_words)
            or current_chars + len(word["text"]) + 1 > max(8, max_chars)
            or gap > max_gap
            or punctuation_break
        )
        if should_break:
            groups.append(current)
            current = []
            current_chars = 0
        current.append(word)
        current_chars += len(word["text"]) + 1
    if current:
        groups.append(current)
    return groups


def _ensure_ass_color(color: str, fallback: str = "&H00FFFFFF") -> str:
    c = str(color or fallback).strip()
    if not c.startswith("&H"):
        return fallback
    return c


def _build_active_word_events(group, start_bound: float, end_bound: float, primary_color: str, highlight_color: str):
    """Emit crisp, non-overlapping ASS events highlighting the currently spoken word."""
    p_col = _ensure_ass_color(primary_color, "&H00FFFFFF")
    h_col = _ensure_ass_color(highlight_color, "&H0000FFFF")
    escaped_words = [_escape_ass(w["text"]) for w in group]
    if not escaped_words:
        return []

    events = []
    n = len(group)
    prev_end = start_bound
    for idx, word in enumerate(group):
        w_start = max(prev_end, float(word["start"]))
        if idx + 1 < n:
            next_start = float(group[idx + 1]["start"])
            w_end = max(w_start + 0.05, min(end_bound, next_start))
        else:
            w_end = max(w_start + 0.05, min(end_bound, float(word["end"])))
        if w_end <= w_start or w_start >= end_bound:
            continue
        w_end = min(w_end, end_bound)
        prev_end = w_end

        parts = []
        for j, txt in enumerate(escaped_words):
            if j == idx:
                parts.append(f"{{\\c{h_col}&\\fscx108\\fscy108}}{txt}{{\\c{p_col}&\\fscx100\\fscy100}}")
            else:
                parts.append(txt)
        events.append((w_start, w_end, " ".join(parts)))
    return events


def _extract_audio(video_path: str, output_dir: str | None = None) -> str:
    """Extract a clean 16 kHz mono PCM WAV and verify that it contains audio."""
    target_dir = output_dir if output_dir and os.path.isdir(output_dir) else None
    handle = tempfile.NamedTemporaryFile(
        prefix="ai_video_transcribe_", suffix=".wav", dir=target_dir, delete=False
    )
    temp_wav = handle.name
    handle.close()

    cmd = [
        _ffmpeg_binary(), "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(video_path), "-map", "0:a:0", "-vn",
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
        "-af", "aresample=async=1:first_pts=0", temp_wav,
    ]
    try:
        result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            detail = (result.stderr or "").strip()
            if not detail:
                detail = "The video may not contain an audio stream."
            raise RuntimeError(f"FFmpeg could not extract the video's audio: {detail[-1200:]}")
        if not os.path.isfile(temp_wav) or os.path.getsize(temp_wav) <= 44:
            raise RuntimeError("Audio extraction finished but the WAV file is empty.")
        return temp_wav
    except FileNotFoundError as exc:
        raise RuntimeError(
            "FFmpeg was not found. Install FFmpeg and add it to PATH, "
            "or set AI_VIDEO_FFMPEG to ffmpeg.exe."
        ) from exc
    except Exception:
        if os.path.exists(temp_wav):
            os.remove(temp_wav)
        raise


def _format_srt_time(seconds: float) -> str:
    milliseconds = max(0, round(float(seconds) * 1000))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds_part, millis = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds_part:02d},{millis:03d}"


def generate_subtitles(
    video_path,
    output_ass_path,
    clip_duration,
    language="auto",
    margin_v=280,
    primary_color="&H00FFFFFF",
    highlight_color="&H0000FFFF",
    model_size="small",
    word_level=True,
    words_per_line=4,
    font_size=56,
    device="cpu",
    compute_type=None,
    beam_size=1,
    output_srt_path=None,
    time_map_slow_factor=1.0,
    time_map_slow_duration=0.0,
    time_offset_seconds=0.0,
    auto_emojis=False,
    play_res_x=1080,
    play_res_y=1920,
):
    """Transcribe the clip and write accurate, word-timed ASS subtitles.

    Word-level timings are requested from Whisper. When they are unavailable,
    the function safely falls back to segment-timed captions.
    """
    hinglish = _is_hinglish(language)
    output_dir = os.path.dirname(os.path.abspath(output_ass_path))
    os.makedirs(output_dir, exist_ok=True)

    if compute_type is None:
        compute_type = "default" if device == "auto" else ("int8" if device == "cpu" else "float16")

    cache_key = f"{os.path.abspath(video_path)}:{_whisper_language(language)}:{model_size}:{device}:{compute_type}"
    cached_transcription = None
    with _TRANSCRIPTION_LOCK:
        if cache_key in _TRANSCRIPTION_CACHE:
            cached_transcription = _TRANSCRIPTION_CACHE[cache_key]

    if cached_transcription:
        segments, detected_lang, detected_prob = cached_transcription
        print(f"  ⚡ Instant Subtitles: reused cached Whisper transcription ({detected_lang})")
    else:
        temp_wav = _extract_audio(video_path, output_dir)
        try:
            model = _load_model(model_size, device, compute_type)
            transcribe_kwargs = {
                "language": _whisper_language(language),
                "beam_size": max(1, min(int(beam_size or 1), 10)),
                "best_of": 1,
                "vad_filter": True,
                "vad_parameters": {"min_silence_duration_ms": 350, "speech_pad_ms": 150},
                "word_timestamps": bool(word_level),
                "condition_on_previous_text": False,
                "no_speech_threshold": 0.6,
                "log_prob_threshold": -1.0,
                "compression_ratio_threshold": 2.2,
                "repetition_penalty": 1.18,
                "no_repeat_ngram_size": 3,
                "hallucination_silence_threshold": 1.2,
                "temperature": 0.0,
            }
            if (language or "").strip().lower() in ("hi", "hindi", "hinglish"):
                transcribe_kwargs["initial_prompt"] = "अरे भाई, क्या हो गया! थोड़ा रिलैक्स करो।"
            try:
                raw_segments, info = model.transcribe(temp_wav, **transcribe_kwargs)
            except TypeError:
                for opt_key in ("repetition_penalty", "no_repeat_ngram_size", "hallucination_silence_threshold", "best_of", "initial_prompt"):
                    transcribe_kwargs.pop(opt_key, None)
                raw_segments, info = model.transcribe(temp_wav, **transcribe_kwargs)
            detected_lang = info.language
            detected_prob = info.language_probability
            print(
                f"  Caption language: {info.language} "
                f"({info.language_probability:.0%} confidence)"
            )
            segments = []
            for raw_seg in raw_segments:
                seg_words = []
                for w in getattr(raw_seg, "words", None) or []:
                    raw_text = (getattr(w, "word", "") or "").strip()
                    w_start = getattr(w, "start", None)
                    w_end = getattr(w, "end", None)
                    if raw_text and w_start is not None and w_end is not None and float(w_end) > float(w_start):
                        if not _is_gibberish_token(raw_text):
                            seg_words.append(_WhisperWordProxy(raw_text, float(w_start), float(w_end)))
                seg_text = (getattr(raw_seg, "text", "") or "").strip()
                if seg_text and not all(_is_gibberish_token(tok) for tok in seg_text.split()):
                    segments.append(_WhisperSegmentProxy(
                        float(raw_seg.start),
                        float(raw_seg.end),
                        seg_text,
                        seg_words
                    ))
            with _TRANSCRIPTION_LOCK:
                _TRANSCRIPTION_CACHE[cache_key] = (segments, detected_lang, detected_prob)
        finally:
            try:
                os.remove(temp_wav)
            except OSError:
                pass

    subtitle_events = []
    srt_events = []
    slow_factor = max(0.5, min(float(time_map_slow_factor or 1.0), 1.0))
    slow_duration = max(0.0, float(time_map_slow_duration or 0.0))
    sync_offset = max(-5.0, min(5.0, float(time_offset_seconds or 0.0)))

    def map_output_time(value):
        value = max(0.0, float(value))
        if slow_duration <= 0 or slow_factor >= 1.0:
            mapped = value
        elif value <= slow_duration:
            mapped = value / slow_factor
        else:
            mapped = slow_duration / slow_factor + (value - slow_duration)
        return max(0.0, mapped + sync_offset)

    last_srt_text = ""
    last_srt_end = -10.0

    for segment in segments:
        seg_start = map_output_time(max(0.0, float(segment.start)))
        seg_end = min(float(clip_duration), map_output_time(float(segment.end)))
        if seg_end <= seg_start:
            continue

        if word_level:
            groups = _collect_word_groups(
                segment, max_words=words_per_line, time_transform=map_output_time
            )
        else:
            groups = []

        if groups:
            for group in groups:
                start = max(seg_start, group[0]["start"])
                end = min(seg_end, group[-1]["end"])
                if end <= start:
                    continue
                if hinglish:
                    for word in group:
                        word["text"] = _romanize_hindi(word["text"])
                if auto_emojis:
                    for word in group:
                        word["text"] = _enrich_word_with_emoji(word["text"])
                plain_text = " ".join(word["text"].strip() for word in group if word["text"].strip()).strip()
                if not plain_text:
                    continue
                if plain_text.lower() == last_srt_text.lower() and (start - last_srt_end) < 0.8:
                    continue
                last_srt_text = plain_text
                last_srt_end = end

                word_events = _build_active_word_events(group, start, end, primary_color, highlight_color)
                if word_events:
                    subtitle_events.extend(word_events)
                else:
                    subtitle_events.append((start, end, _escape_ass(plain_text)))
                srt_events.append((start, end, plain_text))
        else:
            plain_text = " ".join(tok for tok in (getattr(segment, "text", "") or "").split() if not _is_gibberish_token(tok)).strip()
            if hinglish:
                plain_text = _romanize_hindi(plain_text)
            if not plain_text:
                continue
            if plain_text.lower() == last_srt_text.lower() and (seg_start - last_srt_end) < 0.8:
                continue
            last_srt_text = plain_text
            last_srt_end = seg_end
            text = _escape_ass(plain_text)
            if text:
                subtitle_events.append((seg_start, seg_end, text))
                srt_events.append((seg_start, seg_end, plain_text))

    lang_lower = (language or "").strip().lower()
    font_name = "Nirmala UI" if lang_lower in ("hi", "hindi", "auto") else "Arial"
    ass_header = f"""[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: {int(play_res_x)}
PlayResY: {int(play_res_y)}

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Dynamic,{font_name},{int(font_size)},{_ensure_ass_color(primary_color)},{_ensure_ass_color(primary_color)},&H00050505,&H90000000,-1,0,0,0,100,100,0,0,1,5,2,2,55,55,{int(margin_v)},1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""
    events = []
    for start, end, text in sorted(subtitle_events, key=lambda item: item[0]):
        events.append(
            f"Dialogue: 0,{format_ass_time(start)},{format_ass_time(end)},"
            f"Dynamic,,0,0,0,,{text}"
        )

    with open(output_ass_path, "w", encoding="utf-8-sig") as subtitle_file:
        subtitle_file.write(ass_header + "\n".join(events) + "\n")

    if output_srt_path:
        srt_lines = []
        for index, (start, end, text) in enumerate(sorted(srt_events, key=lambda item: item[0]), 1):
            clean_text = str(text).replace("\r", " ").replace("\n", " ").strip()
            if end <= start or not clean_text:
                continue
            srt_lines.extend([
                str(index),
                f"{_format_srt_time(start)} --> {_format_srt_time(end)}",
                clean_text,
                "",
            ])
        if srt_lines:
            with open(output_srt_path, "w", encoding="utf-8-sig") as subtitle_file:
                subtitle_file.write("\n".join(srt_lines))
            print(f"  Editable SRT written: {os.path.basename(output_srt_path)}")
        else:
            print("  No usable speech segments were returned; skipped empty SRT.")

    print(f"  Captions written: {len(events)} timed line(s)")
    return output_ass_path
