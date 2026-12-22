"""
Universal Multi-Platform AI Video Clipper & Dynamic Overlay Engine
=================================================================
ALL FEATURES (toggle each via config.json):
  ✅ Dynamic creator themes (auto-detect OR preset)
  ✅ Platform-specific safe zones (YouTube Shorts, Instagram Reels, TikTok)
  ✅ Watermark (YouTube channel + Instagram ID)
  ✅ Progress bar (animated glowing bar)
  ✅ Auto captions / subtitles
  ✅ Auto Thumbnail generation
  ✅ Color Grading (vibrant / warm / cool / moody / cinematic)
  ✅ Zoom Effect (subtle zoom-in)
  ✅ Subscribe Outro overlay
  ✅ Background Music mixing
  ✅ Audio Normalize (loudnorm)
  ✅ Speed Ramp (slow intro effect)
  ✅ Preview GIF generation
  ✅ Clip History logging (history.json)
  ✅ Batch Mode (multiple URLs in one run)
"""

import sys, os, re, glob, json, argparse, subprocess, datetime, shutil, uuid, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

from caption_engine import generate_subtitles

BASE_DIR     = os.path.dirname(os.path.abspath(__file__))
VENV_DIR     = os.path.join(BASE_DIR, "venv")
OUTPUT_DIR   = os.path.join(BASE_DIR, "output")
CONFIG_PATH  = os.path.join(BASE_DIR, "config.json")
HISTORY_PATH = os.path.join(BASE_DIR, "history.json")


def _resolve_binary(name, env_key, local_candidates):
    configured = (os.environ.get(env_key) or "").strip().strip('"')
    if configured and os.path.isfile(configured):
        return os.path.abspath(configured)
    for candidate in local_candidates:
        path = os.path.join(BASE_DIR, candidate)
        if os.path.isfile(path):
            return os.path.abspath(path)
    found = shutil.which(name)
    return os.path.abspath(found) if found else name


def _binary_directory(binary):
    """Return the folder containing an executable, or None if unresolved."""
    if not binary:
        return None
    if os.path.isfile(binary):
        return os.path.dirname(os.path.abspath(binary))
    if os.path.isdir(binary):
        return os.path.abspath(binary)
    found = shutil.which(binary)
    return os.path.dirname(os.path.abspath(found)) if found else None


FFMPEG = _resolve_binary("ffmpeg", "AI_VIDEO_FFMPEG", [
    os.path.join("venv", "Scripts", "ffmpeg.exe"),
    os.path.join("venv", "bin", "ffmpeg"),
    os.path.join("tools", "ffmpeg.exe"),
    os.path.join("tools", "ffmpeg"),
])
FFPROBE = _resolve_binary("ffprobe", "AI_VIDEO_FFPROBE", [
    os.path.join("venv", "Scripts", "ffprobe.exe"),
    os.path.join("venv", "bin", "ffprobe"),
    os.path.join("tools", "ffprobe.exe"),
    os.path.join("tools", "ffprobe"),
])
# yt-dlp's partial-download feature checks FFmpeg inside its own process.
# Put the directory containing ffmpeg.exe/ffprobe.exe on PATH as well as
# passing --ffmpeg-location, so both discovery methods work on Windows.
FFMPEG_DIR = _binary_directory(FFMPEG)
if FFMPEG_DIR:
    current_path = os.environ.get("PATH", "")
    path_entries = current_path.split(os.pathsep) if current_path else []
    if os.path.normcase(FFMPEG_DIR) not in {os.path.normcase(item.strip('"')) for item in path_entries}:
        os.environ["PATH"] = FFMPEG_DIR + (os.pathsep + current_path if current_path else "")
YTDLP_BINARY = _resolve_binary("yt-dlp", "AI_VIDEO_YTDLP", [
    os.path.join("venv", "Scripts", "yt-dlp.exe"),
    os.path.join("venv", "bin", "yt-dlp"),
])
YTDLP_COMMAND = [YTDLP_BINARY] if os.path.isfile(YTDLP_BINARY) or shutil.which(YTDLP_BINARY) else [sys.executable, "-m", "yt_dlp"]

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ──────────────────────────────────────────────────────────────
#  PRESET CREATOR THEMES
# ──────────────────────────────────────────────────────────────
PRESET_THEMES = {
    "ishowspeed": {
        "primary_color":   (255, 30, 39, 255),
        "secondary_color": (255, 215, 0, 255),
        "header_bg":       (20, 10, 12, 255),
        "progress_color":  "#FF1E27",
        "sub_primary":     "&H0000FFFF",
        "sub_highlight":   "&H001E1EFF",
        "cam_crop":        "crop=220:185:0:280",
        "badge_text":      "[ SPEED WENT WILD ]"
    },
    "carryminati": {
        "primary_color":   (0, 229, 255, 255),
        "secondary_color": (255, 45, 85, 255),
        "header_bg":       (15, 15, 24, 255),
        "progress_color":  "#00E5FF",
        "sub_primary":     "&H0000FFFF",
        "sub_highlight":   "&H0000FF00",
        "cam_crop":        "crop=210:190:5:265",
        "badge_text":      "[ GAMEPLAY CUTSCENE ]"
    },
    "mythpat": {
        "primary_color":   (138, 43, 226, 255),
        "secondary_color": (0, 255, 255, 255),
        "header_bg":       (22, 14, 30, 255),
        "progress_color":  "#8A2BE2",
        "sub_primary":     "&H0000FFFF",
        "sub_highlight":   "&H0000FF00",
        "cam_crop":        "crop=300:180:975:0",
        "badge_text":      "[ FUNNY MOMENT ]"
    },
    "mrbeast": {
        "primary_color":   (0, 120, 255, 255),
        "secondary_color": (255, 60, 180, 255),
        "header_bg":       (10, 14, 28, 255),
        "progress_color":  "#0078FF",
        "sub_primary":     "&H00FFFFFF",
        "sub_highlight":   "&H000078FF",
        "cam_crop":        "crop=240:180:0:260",
        "badge_text":      "[ BEAST MODE ]"
    }
}

# ──────────────────────────────────────────────────────────────
#  COLOR GRADING PRESETS
# ──────────────────────────────────────────────────────────────
COLOR_GRADING_PRESETS = {
    "vibrant":   "eq=saturation=1.4:contrast=1.1:brightness=0.05",
    "warm":      "eq=saturation=1.2:contrast=1.05:gamma_r=1.1:gamma_b=0.9",
    "cool":      "eq=saturation=1.1:contrast=1.05:gamma_r=0.9:gamma_b=1.1",
    "moody":     "eq=saturation=0.75:contrast=1.3:brightness=-0.05",
    "cinematic": "eq=saturation=0.9:contrast=1.2:brightness=0.02",
}

# ──────────────────────────────────────────────────────────────
#  THEME DETECTION
# ──────────────────────────────────────────────────────────────
def detect_theme(config, video_title="", uploader=""):
    cfg_creator  = (config.get("creator") or "auto").strip().lower()
    uploader_clean = uploader.strip() or "Creator"
    tag_name = re.sub(r'[^a-zA-Z0-9]', '', uploader_clean).lower()

    def _build(key, name, title_override="", sub_override=""):
        t = dict(PRESET_THEMES[key])
        t["creator_name"] = name.upper()
        t["header_title"] = config.get("styling", {}).get("header_title") or title_override or f"{name.upper()} MOMENT"
        t["sub_header"]   = config.get("styling", {}).get("sub_header")   or sub_override  or "WAIT FOR HIS REACTION!"
        t["hashtags_yt"]  = f"#shorts #{tag_name} #gaming #viral #trending"
        t["hashtags_ig"]  = f"#reels #explorepage #{tag_name} #viral #trending"
        t["hashtags_tt"]  = f"#fyp #foryou #{tag_name} #viral"
        return t

    # 1. Manual preset in config
    if cfg_creator in PRESET_THEMES:
        return _build(cfg_creator, cfg_creator)

    # 2. Auto-detect from title + uploader
    combined = f"{video_title} {uploader}".lower()
    if "speed" in combined or "ishowspeed" in combined:
        return _build("ishowspeed", "ishowspeed", "SPEED WENT CRAZY 🔴", "WAIT FOR HIS REACTION!")
    if "carry" in combined or "carryislive" in combined:
        return _build("carryminati", "carryminati", "CARRYMINATI HIGHLIGHT 🔥", "WAIT FOR HIS REACTION 😂")
    if "mythpat" in combined:
        return _build("mythpat", "mythpat", "MYTH FUNNY MOMENT 😂", "WAIT FOR THE END!")
    if "beast" in combined or "mrbeast" in combined:
        return _build("mrbeast", "mrbeast", "BEAST GOES WILD 🤯", "YOU WON'T BELIEVE THIS!")

    # 3. Dynamic fallback for ANY random creator
    words = video_title.split()[:4]
    header_text = config.get("styling", {}).get("header_title") or (" ".join(words) if words else f"{uploader_clean.upper()} HIGHLIGHT")
    sub_text    = config.get("styling", {}).get("sub_header") or "WAIT FOR THE END! 🔥"

    return {
        "creator_name":   uploader_clean.upper(),
        "header_title":   header_text.upper(),
        "sub_header":     sub_text.upper(),
        "badge_text":     f"[ {uploader_clean.upper()} ]",
        "primary_color":  (0, 229, 255, 255),
        "secondary_color":(255, 215, 0, 255),
        "header_bg":      (18, 18, 24, 255),
        "progress_color": "#00E5FF",
        "sub_primary":    "&H0000FFFF",
        "sub_highlight":  "&H0000FF00",
        "cam_crop":       "crop=210:190:5:265",
        "hashtags_yt":    f"#shorts #{tag_name} #viral #trending #video",
        "hashtags_ig":    f"#reels #explorepage #{tag_name} #viral #trending",
        "hashtags_tt":    f"#fyp #foryou #{tag_name} #viral"
    }

# ──────────────────────────────────────────────────────────────
#  CONFIG LOADER
# ──────────────────────────────────────────────────────────────
def load_config():
    default = {
        "url": "",
        "urls": [],
        "creator": "auto",
        "num_clips": 1,
        "clip_duration_seconds": 30,
        "layout_template": "auto",
        "layout_settings": {
            "crop_top_pct": 0,
            "crop_bottom_pct": 0,
            "crop_left_pct": 0,
            "crop_right_pct": 0,
            "focus_x": 50,
            "focus_y": 50,
            "top_region": {"x": 0.28, "y": 0.02, "w": 0.44, "h": 0.45},
            "bottom_region": {"x": 0.22, "y": 0.05, "w": 0.56, "h": 0.90},
            "split_ratio_pct": 45,
        },
        "platforms": {
            "youtube_shorts": True,
            "youtube_shorts_fullblur": False,
            "instagram_reels": False,
            "tiktok": False,
            "youtube_widescreen": False
        },
        "audio_language": "hi",
        "captions": {
            "enabled": True,
            "position": "between_split",
            "font_size": 56,
            "language": "auto",
            "model": "small",
            "device": "cpu",
            "compute_type": "int8",
            "beam_size": 1,
            "word_level": True,
            "words_per_line": 3,
            "export_srt": True,
            "auto_emojis": False
        },
        "progress_bar": {
            "enabled": True,
            "height_pixels": 12
        },
        "styling": {
            "header_title": "",
            "sub_header": ""
        },
        "watermark": {
            "enabled": False,
            "youtube_channel": "",
            "instagram_id": "",
            "position": "bottom_right",
            "appear_at_second": 2,
            "disappear_at_second": -3,
            "font_size": 28,
            "opacity": 0.85
        },
        "thumbnail": {
            "enabled": True,
            "at_second": 5
        },
        "color_grading": {
            "enabled": False,
            "preset": "vibrant"
        },
        "zoom_effect": {
            "enabled": False,
            "intensity": 1.05
        },
        "subscribe_outro": {
            "enabled": False,
            "duration_seconds": 3,
            "text": "SUBSCRIBE FOR MORE!",
            "color": "#FF0000"
        },
        "background_music": {
            "enabled": False,
            "file": "music/background.mp3",
            "volume": 0.15
        },
        "audio_normalize": {
            "enabled": True
        },
        "audio_sync": {
            "enabled": False,
            "offset_ms": 0
        },
        "video_outro": {
            "enabled": True
        },
        "branding": {
            "enabled": True,
            "logo_path": "assets/logo.png"
        },
        "smart_hook": {
            "enabled": True,
            "text": "🔥 WAIT FOR THIS...",
            "duration_seconds": 2.5
        },
        "speed_ramp": {
            "enabled": False,
            "slow_factor": 0.75,
            "slow_duration_seconds": 3
        },
        "preview_gif": {
            "enabled": False,
            "duration_seconds": 4,
            "fps": 12
        },
        "clip_history": {
            "enabled": True
        }
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)

            def deep_merge(base, override):
                for key, value in (override or {}).items():
                    if isinstance(value, dict) and isinstance(base.get(key), dict):
                        deep_merge(base[key], value)
                    else:
                        base[key] = value
                return base

            deep_merge(default, user_cfg)
        except Exception as e:
            print(f"⚠️ Warning: Could not parse config.json ({e}). Using defaults.")
    return default

# ──────────────────────────────────────────────────────────────
#  TIME HELPERS
# ──────────────────────────────────────────────────────────────
def parse_time_to_seconds(t_str):
    parts = list(map(int, t_str.split(':')))
    if len(parts) == 3: return parts[0]*3600 + parts[1]*60 + parts[2]
    if len(parts) == 2: return parts[0]*60 + parts[1]
    return int(t_str)

def seconds_to_hms(s):
    h = s // 3600; m = (s % 3600) // 60; sec = s % 60
    return f"{h:02d}:{m:02d}:{sec:02d}"

def seconds_to_tag(s):
    h = s // 3600; m = (s % 3600) // 60; sec = s % 60
    return f"{h:02d}h{m:02d}m{sec:02d}s" if h > 0 else f"{m:02d}m{sec:02d}s"

# ──────────────────────────────────────────────────────────────
#  MULTI-MODAL VIRAL MOMENT DETECTION
# ──────────────────────────────────────────────────────────────
VIRAL_KEYWORDS_WEIGHTS = {
    # High laughter / comedy (Hinglish + Hindi + English)
    '😂': 160, '🤣': 200, '😭': 80, '💀': 140, 'rofl': 120, 'lmao': 130, 'lol': 60,
    'has has ke': 220, 'pet dukh': 220, 'lotpot': 200, 'pagal ho gaya': 160,
    'hasi': 100, 'mar gaya': 120, 'reaction': 90, 'shakal': 90, 'comedy': 70,
    'funny': 90, 'funniest': 160, 'hilarious': 160, 'died laughing': 180,
    # High hype / roast / gaming actions
    '🔥': 110, '😱': 130, '🤯': 160, '💯': 80, 'roast': 160, 'pel diya': 220,
    'bawaal': 160, 'khatarnak': 160, 'gajab': 130, 'epic': 130, 'insane': 150,
    'climax': 170, 'rage': 130, 'op': 90, 'legend': 110, 'goat': 110,
    'god level': 160, 'chala gaya': 130, 'khatam': 130, 'ye kya tha': 150,
    'bhai bhai': 90, 'unbelievable': 130, 'shocked': 130, 'wtf': 110, 'omg': 90,
    'no way': 100, 'destroyed': 130, 'best part': 160, 'fav part': 160,
}


def _calculate_comment_sentiment(text):
    text_lower = str(text or "").lower()
    score = 0
    cues = []
    for cue, weight in VIRAL_KEYWORDS_WEIGHTS.items():
        count = text_lower.count(cue)
        if count > 0:
            score += weight * min(count, 3)
            cues.append(cue)
    return score, cues


def _clip_windows_overlap(sec1, sec2, clip_duration, lead_in=8, min_gap_buffer=20):
    """Return True if two moments would produce overlapping or virtually adjacent clips."""
    dur = max(5, int(clip_duration or 35))
    s1 = max(0, sec1 - lead_in)
    e1 = s1 + dur
    s2 = max(0, sec2 - lead_in)
    e2 = s2 + dur
    return max(s1, s2) < min(e1, e2) + min_gap_buffer


def _load_runtime_config(config=None):
    """Return active config dict, falling back to CONFIG_PATH if config is omitted."""
    if isinstance(config, dict):
        return config
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _get_youtube_auth_options(config=None):
    """Build optional yt-dlp authentication options from user-configured cookies, env var, or browser."""
    cfg = _load_runtime_config(config)
    auth = cfg.get("youtube_auth") or {}
    mode = str(auth.get("mode", "none") or "none").strip().lower()
    env_cookies = (os.environ.get("CLIPFORGE_YOUTUBE_COOKIES") or "").strip()
    if env_cookies:
        default_cookie_path = os.path.join(BASE_DIR, "cookies.txt")
        if not os.path.isfile(default_cookie_path) or os.path.getsize(default_cookie_path) == 0:
            try:
                with open(default_cookie_path, "w", encoding="utf-8") as fh:
                    fh.write(env_cookies + "\n")
            except OSError:
                pass
        if mode == "none" and os.path.isfile(default_cookie_path) and os.path.getsize(default_cookie_path) > 0:
            mode = "cookies_file"

    if mode == "cookies_file":
        raw_path = str(auth.get("cookies_file") or "cookies.txt").strip().strip('"')
        if raw_path:
            cookie_path = raw_path if os.path.isabs(raw_path) else os.path.join(BASE_DIR, raw_path)
            if os.path.isfile(cookie_path) and os.path.getsize(cookie_path) > 0:
                return {
                    "ytdlp_opts": {"cookiefile": cookie_path},
                    "cli_args": ["--cookies", cookie_path],
                }
    elif mode == "browser":
        browser = str(auth.get("browser") or "").strip().lower()
        if browser in {"chrome", "edge", "firefox", "brave", "opera", "chromium", "vivaldi"}:
            return {
                "ytdlp_opts": {"cookiesfrombrowser": (browser,)},
                "cli_args": ["--cookies-from-browser", browser],
            }

    return {"ytdlp_opts": {}, "cli_args": []}


def _ytdlp_js_runtime_options():
    """Prefer Deno (yt-dlp default >= 2.3) and fall back to Node.js when installed."""
    if shutil.which("deno"):
        return {"ytdlp_opts": {"js_runtimes": {"deno": {}}}, "cli_args": ["--js-runtimes", "deno"]}
    if shutil.which("node"):
        return {"ytdlp_opts": {"js_runtimes": {"node": {}}}, "cli_args": ["--js-runtimes", "node"]}
    return {"ytdlp_opts": {}, "cli_args": []}


def find_top_viral_moments(url, num_clips=3, min_gap_seconds=90, clip_duration=35, return_info=False, config=None):
    clip_dur_int = max(10, int(clip_duration or 35))
    print(f"\n🔍 Analyzing video for top {num_clips} viral moments (duration: {clip_dur_int}s each)...")

    # Support local video files (OBS recordings, MP4, MKV)
    if os.path.isfile(url):
        title = Path(url).stem
        uploader = "Local Video"
        try:
            res = subprocess.run([
                FFPROBE, "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", url
            ], capture_output=True, text=True, timeout=15)
            duration = int(float(res.stdout.strip() or 0))
        except Exception:
            duration = 300
        start_bound = 5
        end_bound = max(start_bound + clip_dur_int, duration - 5)
        usable_range = max(10, end_bound - start_bound)

        # Enforce strict non-overlapping step for local files
        min_step = clip_dur_int + 20
        max_possible_clips = max(1, usable_range // min_step)
        target_count = min(num_clips, max_possible_clips)
        step = max(min_step, usable_range // max(1, target_count + 1))

        distinct_moments = []
        for i in range(1, target_count + 1):
            s = min(end_bound - int(clip_dur_int // 2), start_bound + i * step)
            if any(_clip_windows_overlap(s, m['seconds'], clip_dur_int, min_gap_buffer=20) for m in distinct_moments):
                continue
            distinct_moments.append({
                'timestamp': seconds_to_hms(s),
                'seconds': s,
                'likes': 100,
                'score': 100,
                'note': f"Highlight {len(distinct_moments) + 1}",
                'cues': ['⚡'],
            })
        print(f"\n🎯 Selected Top {len(distinct_moments)} Non-Overlapping Moments from local file:")
        for i, m in enumerate(distinct_moments, 1):
            print(f"  #{i}: [{m['timestamp']}] → {m['note']}")
        if return_info:
            return distinct_moments, title, uploader, {"title": title, "duration": duration}
        return distinct_moments, title, uploader

    import yt_dlp
    auth_opts = _get_youtube_auth_options(config)
    js_opts = _ytdlp_js_runtime_options()
    yt_clients = ['default'] if auth_opts["ytdlp_opts"] else ['default', 'web_safari']
    base_opts = {
        'skip_download': True,
        'quiet': True,
        'no_warnings': True,
        'noplaylist': True,
        'extractor_args': {'youtube': {'player_client': yt_clients}},
    }
    base_opts.update(js_opts["ytdlp_opts"])
    base_opts.update(auth_opts["ytdlp_opts"])
    try:
        comment_opts = dict(base_opts)
        comment_opts.update({
            'getcomments': True,
            'extractor_args': {
                'youtube': {
                    'player_client': yt_clients,
                    'comment_sort': ['top'],
                    'max_comments': ['300', 'all', '300', '10'],
                }
            },
        })
        with yt_dlp.YoutubeDL(comment_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        print(f"  ⚠️ Top comments could not be loaded; using video replay data instead ({exc}).")
        try:
            with yt_dlp.YoutubeDL(base_opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as base_exc:
            err_l = str(base_exc).lower()
            if "not a bot" in err_l or "no player url" in err_l:
                alt_opts = dict(base_opts)
                alt_opts['extractor_args'] = {'youtube': {'player_client': ['web_safari', 'tv']}}
                try:
                    with yt_dlp.YoutubeDL(alt_opts) as ydl:
                        info = ydl.extract_info(url, download=False)
                except Exception:
                    raise base_exc
            else:
                raise

    title    = info.get('title', 'Video')
    uploader = info.get('uploader', '')
    duration = info.get('duration', 0)
    print(f"🎬 Title: {title}")
    print(f"👤 Channel: {uploader}")
    print(f"⏱️ Duration: {duration//60}m {duration%60}s")

    start_bound = 45 if duration > 180 else 10
    end_bound = max(start_bound + 30, duration - 60 if duration > 180 else duration - 10)
    usable_range = max(30, end_bound - start_bound)

    # Calculate smart non-overlapping minimum gap:
    min_safe_separation = clip_dur_int + 25
    ideal_scene_gap = usable_range // max(1, int(num_clips * 1.5))
    effective_min_gap = max(min_safe_separation, min(int(min_gap_seconds or 90), ideal_scene_gap))

    pattern = re.compile(r'(\b\d{1,2}:\d{2}(?::\d{2})?\b)')
    raw_candidates = []

    # 1. Parse comments with sentiment & index-detection
    for c in info.get('comments', []):
        text = c.get('text', '')
        likes = c.get('like_count', 0) or 0
        matches = pattern.findall(text)
        if not matches:
            continue

        sentiment_score, cues = _calculate_comment_sentiment(text)
        is_bulk_index = len(matches) >= 3
        bulk_penalty = 1.0 / (len(matches) * 2.5) if is_bulk_index else 1.0
        clean_snippet = " ".join(text.replace("\n", " ").split())[:80]

        for m in matches:
            sec = parse_time_to_seconds(m)
            if duration > 120 and (sec < start_bound or sec > end_bound):
                continue
            if sec > duration:
                continue

            effective_likes = likes * bulk_penalty
            item_score = (effective_likes + 1.0) * (1.0 + sentiment_score / 100.0)

            raw_candidates.append({
                'timestamp': m,
                'seconds': sec,
                'likes': likes,
                'effective_likes': effective_likes,
                'sentiment_score': sentiment_score,
                'cues': cues,
                'score': item_score,
                'snippet': clean_snippet,
                'is_bulk': is_bulk_index,
            })

    # 2. Cluster candidates within an expanded scene window (prevents duplicate nearby clips)
    clusters = []
    cluster_window = max(75, clip_dur_int + 15)
    for cand in sorted(raw_candidates, key=lambda x: x['seconds']):
        matched = None
        for cl in clusters:
            if abs(cand['seconds'] - cl['center_sec']) <= cluster_window:
                matched = cl
                break
        if matched:
            matched['items'].append(cand)
            tot_s = sum(it['score'] * it['seconds'] for it in matched['items'])
            tot_w = sum(it['score'] for it in matched['items'])
            matched['center_sec'] = int(tot_s / max(1, tot_w))
        else:
            clusters.append({
                'center_sec': cand['seconds'],
                'items': [cand],
            })

    # 3. Heatmap Local Maxima (Peak Detection)
    heatmap = info.get('heatmap') or []
    heatmap_peaks = []
    if heatmap and len(heatmap) >= 3:
        for idx_pt in range(1, len(heatmap) - 1):
            val = float(heatmap[idx_pt].get('value', 0))
            prev_v = float(heatmap[idx_pt - 1].get('value', 0))
            next_v = float(heatmap[idx_pt + 1].get('value', 0))
            if val > prev_v and val > next_v and val >= 0.2:
                peak_st = int(heatmap[idx_pt].get('start_time', 0))
                if start_bound <= peak_st <= end_bound:
                    heatmap_peaks.append({'seconds': peak_st, 'value': val})

    # Integrate Heatmap Boost into Clusters
    for cl in clusters:
        for hp in heatmap_peaks:
            if abs(cl['center_sec'] - hp['seconds']) <= 45:
                cl['heatmap_boost'] = 1.0 + 2.5 * hp['value']
                break
        else:
            cl['heatmap_boost'] = 1.0

    # Score clusters
    scored_clusters = []
    for cl in clusters:
        items = cl['items']
        base_score = sum(it['score'] for it in items)
        unique_comments = len(items)
        mention_multiplier = 1.0 + 0.6 * (unique_comments - 1)
        any_cues = [cue for it in items for cue in it['cues']]
        cue_bonus = 1.8 if any_cues else 1.0
        final_score = base_score * mention_multiplier * cue_bonus * cl.get('heatmap_boost', 1.0)
        best_item = max(items, key=lambda x: x['score'])
        note = f"{best_item['snippet']}"
        if unique_comments > 1:
            note += f" ({unique_comments} mentions)"

        scored_clusters.append({
            'timestamp': seconds_to_hms(cl['center_sec']),
            'seconds': cl['center_sec'],
            'likes': int(best_item['likes']),
            'score': final_score,
            'note': note,
            'cues': any_cues,
        })

    scored_clusters.sort(key=lambda x: x['score'], reverse=True)

    # 4. Selection respecting strict non-overlap and scene separation
    distinct_moments = []
    for sc in scored_clusters:
        sec = sc['seconds']
        if any(_clip_windows_overlap(sec, m['seconds'], clip_dur_int, min_gap_buffer=20) for m in distinct_moments):
            continue
        if any(abs(sec - m['seconds']) < effective_min_gap for m in distinct_moments):
            continue
        distinct_moments.append(sc)
        if len(distinct_moments) >= num_clips:
            break

    # 5. Fallback from top Heatmap peaks if more clips needed
    if len(distinct_moments) < num_clips and heatmap_peaks:
        sorted_peaks = sorted(heatmap_peaks, key=lambda x: x['value'], reverse=True)
        for hp in sorted_peaks:
            st = hp['seconds']
            if any(_clip_windows_overlap(st, m['seconds'], clip_dur_int, min_gap_buffer=20) for m in distinct_moments):
                continue
            if any(abs(st - m['seconds']) < effective_min_gap for m in distinct_moments):
                continue
            distinct_moments.append({
                'timestamp': seconds_to_hms(st),
                'seconds': st,
                'likes': int(hp['value'] * 100),
                'score': hp['value'] * 100,
                'note': f"Viewer Replay Peak ({int(hp['value'] * 100)}% density)",
                'cues': ['🔥'],
            })
            if len(distinct_moments) >= num_clips:
                break

    # 6. Fallback from YouTube Chapters with action titles
    if len(distinct_moments) < num_clips:
        chapters = info.get('chapters') or []
        for ch in chapters:
            ch_st = int(ch.get('start_time', 0))
            ch_title = ch.get('title', '')
            if ch_st < start_bound or ch_st > end_bound:
                continue
            if any(_clip_windows_overlap(ch_st, m['seconds'], clip_dur_int, min_gap_buffer=20) for m in distinct_moments):
                continue
            if any(abs(ch_st - m['seconds']) < effective_min_gap for m in distinct_moments):
                continue
            ch_sentiment, ch_cues = _calculate_comment_sentiment(ch_title)
            if ch_sentiment > 0 or any(k in ch_title.lower() for k in ('fight', 'boss', 'rage', 'funny', 'fail', 'win', 'roast', 'climax')):
                distinct_moments.append({
                    'timestamp': seconds_to_hms(ch_st),
                    'seconds': ch_st,
                    'likes': 50,
                    'score': 50 + ch_sentiment,
                    'note': f"Chapter: {ch_title}",
                    'cues': ch_cues or ['⭐'],
                })
                if len(distinct_moments) >= num_clips:
                    break

    # 7. Fallback evenly spaced highlights if still under clip count (strictly non-overlapping)
    if len(distinct_moments) < num_clips:
        needed = num_clips - len(distinct_moments)
        step = max(min_safe_separation, usable_range // max(1, needed + 1))
        for i in range(1, needed + 1):
            s = min(end_bound - int(clip_dur_int // 2), start_bound + i * step)
            if any(_clip_windows_overlap(s, m['seconds'], clip_dur_int, min_gap_buffer=20) for m in distinct_moments):
                for delta in (-30, 30, -60, 60, -90, 90):
                    cand = s + delta
                    if start_bound <= cand <= end_bound and not any(_clip_windows_overlap(cand, m['seconds'], clip_dur_int, min_gap_buffer=20) for m in distinct_moments):
                        s = cand
                        break
                else:
                    continue
            distinct_moments.append({
                'timestamp': seconds_to_hms(s),
                'seconds': s,
                'likes': 0,
                'score': 0,
                'note': f"Highlight moment {len(distinct_moments) + 1}",
                'cues': [],
            })
            if len(distinct_moments) >= num_clips:
                break

    # 8. Dense fill only if non-overlapping space exists
    if len(distinct_moments) < num_clips:
        step_dense = max(min_safe_separation, usable_range // max(1, num_clips))
        for cur in range(start_bound, end_bound - int(clip_dur_int // 2), step_dense):
            if any(_clip_windows_overlap(cur, m['seconds'], clip_dur_int, min_gap_buffer=15) for m in distinct_moments):
                continue
            distinct_moments.append({
                'timestamp': seconds_to_hms(cur),
                'seconds': cur,
                'likes': 0,
                'score': 0,
                'note': f"Clip {len(distinct_moments) + 1}",
                'cues': [],
            })
            if len(distinct_moments) >= num_clips:
                break

    print(f"\n🎯 Selected Top {len(distinct_moments)} Non-Overlapping Viral Moments:")
    for i, m in enumerate(distinct_moments, 1):
        cues_str = f" [{' '.join(m.get('cues', []))}]" if m.get('cues') else ""
        print(f"  #{i}: [{m['timestamp']}]{cues_str} ({m.get('score', 0):.0f} viral score) → {m['note']}")

    if return_info:
        return distinct_moments, title, uploader, info
    return distinct_moments, title, uploader

# ──────────────────────────────────────────────────────────────
#  DOWNLOAD
# ──────────────────────────────────────────────────────────────
def _parse_rate(rate_str):
    """Parse an FFprobe fractional rate like '60000/1001' into float Hz."""
    text = str(rate_str or "").strip()
    if not text:
        return 0.0
    if "/" in text:
        num, den = text.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d else 0.0
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _inspect_media_streams(media_path, check_packets=False):
    """Inspect video/audio durations, frame counts, FPS, and frozen packet gaps."""
    stats = {
        "has_video": False,
        "has_audio": False,
        "v_dur": 0.0,
        "a_dur": 0.0,
        "v_frames": 0,
        "r_fps": 0.0,
        "avg_fps": 0.0,
        "eff_fps": 0.0,
        "max_pkt_dur": 0.0,
        "audio_lang": "",
    }
    if not media_path or not os.path.isfile(media_path):
        return stats
    try:
        res = subprocess.run(
            [
                FFPROBE, "-v", "error",
                "-show_entries", "format=duration:stream=codec_type,nb_frames,duration,avg_frame_rate,r_frame_rate,tags",
                "-of", "json", media_path,
            ],
            capture_output=True, text=True, timeout=20,
        )
        if res.returncode == 0 and res.stdout:
            data = json.loads(res.stdout)
            fmt_dur = float((data.get("format") or {}).get("duration") or 0.0)
            for st in data.get("streams") or []:
                ctype = st.get("codec_type")
                if ctype == "video" and not stats["has_video"]:
                    stats["has_video"] = True
                    stats["v_dur"] = float(st.get("duration") or fmt_dur or 0.0)
                    stats["v_frames"] = int(st.get("nb_frames") or 0)
                    stats["r_fps"] = _parse_rate(st.get("r_frame_rate"))
                    stats["avg_fps"] = _parse_rate(st.get("avg_frame_rate"))
                elif ctype == "audio" and not stats["has_audio"]:
                    stats["has_audio"] = True
                    stats["a_dur"] = float(st.get("duration") or fmt_dur or 0.0)
                    stats["audio_lang"] = str((st.get("tags") or {}).get("language") or "").strip()
            ref_dur = max(stats["v_dur"], stats["a_dur"], fmt_dur)
            if stats["v_frames"] > 0 and ref_dur > 0:
                stats["eff_fps"] = stats["v_frames"] / ref_dur
            else:
                stats["eff_fps"] = stats["avg_fps"] or stats["r_fps"]
    except Exception:
        pass

    if check_packets and stats["has_video"]:
        try:
            pkt_res = subprocess.run(
                [
                    FFPROBE, "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "packet=duration_time", "-of", "csv=p=0", media_path,
                ],
                capture_output=True, text=True, timeout=20,
            )
            if pkt_res.returncode == 0 and pkt_res.stdout:
                max_dur = 0.0
                for line in pkt_res.stdout.splitlines():
                    val = line.strip().rstrip(",")
                    if not val or val == "N/A":
                        continue
                    try:
                        d = float(val)
                        if d > max_dur:
                            max_dur = d
                    except ValueError:
                        continue
                stats["max_pkt_dur"] = max_dur
        except Exception:
            pass
    return stats


def _assess_section_health(media_path, expected_dur):
    """Return (ok, reason, stats) checking for truncated or frozen video streams."""
    stats = _inspect_media_streams(media_path, check_packets=True)
    if not stats["has_video"] or stats["v_dur"] < 1.0 or (stats["v_frames"] > 0 and stats["v_frames"] < 5):
        return False, "missing or empty video stream", stats
    if stats["max_pkt_dur"] > 3.0:
        return False, f"frozen video frame gap ({stats['max_pkt_dur']:.2f}s single packet)", stats
    if stats["has_audio"] and (stats["a_dur"] - stats["v_dur"]) > 2.0:
        return False, f"video ended early ({stats['v_dur']:.2f}s vs audio {stats['a_dur']:.2f}s)", stats
    if stats["r_fps"] >= 15.0 and stats["eff_fps"] > 0 and stats["eff_fps"] < (stats["r_fps"] * 0.45):
        return False, f"collapsed effective framerate ({stats['eff_fps']:.1f} fps vs {stats['r_fps']:.1f} fps)", stats
    if expected_dur >= 6.0 and stats["v_dur"] < (expected_dur * 0.85):
        return False, f"short video section ({stats['v_dur']:.2f}s vs expected {expected_dur:.1f}s)", stats
    return True, "ok", stats


def _build_ytdlp_format_selector(config=None, fallback_https_720=False):
    """Build yt-dlp format selector preferring reliable HTTPS DASH streams and configured audio language."""
    cfg = _load_runtime_config(config)
    raw_lang = str(
        cfg.get("audio_language")
        or (cfg.get("captions") or {}).get("audio_language")
        or "hi"
    ).strip().lower()
    lang = re.sub(r"[^a-z]", "", raw_lang)
    max_h = 720 if fallback_https_720 else 1080
    if not lang or lang == "auto":
        return (
            f"bv*[height<={max_h}][protocol^=http]+ba[protocol^=http]/"
            f"bv*[height<={max_h}]+ba/b[height<={max_h}]",
            "auto",
        )
    fmt = (
        f"bv*[height<={max_h}][protocol^=http]+ba[language^={lang}][protocol^=http]/"
        f"bv*[height<={max_h}]+ba[language^={lang}]/"
        f"b[height<={max_h}][language^={lang}]/"
        f"bv*[height<={max_h}][protocol^=http]+ba[protocol^=http]/"
        f"bv*[height<={max_h}][protocol*=m3u8]+ba[language^={lang}][protocol*=m3u8]/"
        f"bv*[height<={max_h}]+ba/b[height<={max_h}]"
    )
    return fmt, lang


def download_section(url, start_sec, end_sec, target_prefix, config=None, exact_cut=False):
    start_str = seconds_to_hms(start_sec)
    end_str   = seconds_to_hms(end_sec)
    expected_dur = max(1.0, float(end_sec) - float(start_sec))
    print(f"⬇️ Downloading section {start_str} → {end_str}" + (" (exact cut)..." if exact_cut else "..."))

    # Fast local file extraction (OBS recordings, MP4, MKV)
    if os.path.isfile(url):
        target = f"{target_prefix}.mp4"
        cmd = [
            FFMPEG, "-y",
            "-ss", str(start_sec),
            "-i", url,
            "-t", str(max(1, end_sec - start_sec)),
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            target
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return target

    # yt-dlp expects the folder containing ffmpeg.exe and ffprobe.exe here.
    # Also pass that folder through PATH for its partial-download capability.
    ffmpeg_dir = _binary_directory(FFMPEG)
    if not ffmpeg_dir:
        raise RuntimeError(
            "FFmpeg is not available to ClipForge. Install FFmpeg, then restart "
            "ClipForge so it can detect ffmpeg.exe and ffprobe.exe."
        )
    child_env = os.environ.copy()
    child_path = child_env.get("PATH", "")
    child_entries = child_path.split(os.pathsep) if child_path else []
    if os.path.normcase(ffmpeg_dir) not in {os.path.normcase(item.strip('"')) for item in child_entries}:
        child_env["PATH"] = ffmpeg_dir + (os.pathsep + child_path if child_path else "")

    auth_opts = _get_youtube_auth_options(config)
    js_opts = _ytdlp_js_runtime_options()
    primary_fmt, audio_lang = _build_ytdlp_format_selector(config, fallback_https_720=False)
    fallback_fmt, _ = _build_ytdlp_format_selector(config, fallback_https_720=True)
    if audio_lang != "auto":
        print(f"  🌐 Preferred YouTube audio track: [{audio_lang}] (auto fallback to default if unavailable)")
    print(f"🔧 yt-dlp FFmpeg folder: {ffmpeg_dir}")

    dl_timeout = max(300, int(expected_dur * 6 + 180))
    last_error = None
    extra_yt_args = []
    attempts = [(primary_fmt, "primary HTTPS"), (fallback_fmt, "720p HTTPS fallback")]
    for idx, (fmt_selector, label) in enumerate(attempts):
        for stale in glob.glob(f"{target_prefix}.*"):
            try:
                os.remove(stale)
            except OSError:
                pass
        # Never pass --force-keyframes-at-cuts over remote streams: it forces slow
        # software re-encoding during download and causes mid-stream video freezes.
        # FFmpeg edit-lists from fast stream-copy align decoded playback cleanly.
        cmd = YTDLP_COMMAND + [
            "--ffmpeg-location", ffmpeg_dir,
            "-f", fmt_selector,
            "--download-sections", f"*{start_str}-{end_str}",
            "--merge-output-format", "mp4",
            "--no-part", "--retries", "3", "--fragment-retries", "3",
            "-o", f"{target_prefix}.%(ext)s",
            "--force-overwrites", "--no-warnings", "--verbose",
        ] + js_opts["cli_args"] + extra_yt_args + auth_opts["cli_args"] + [url]
        try:
            subprocess.run(
                cmd, check=True, capture_output=True, text=True,
                timeout=dl_timeout, env=child_env,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            detail = (getattr(exc, "stderr", None) or getattr(exc, "stdout", None) or str(exc))
            if not auth_opts["cli_args"] and "not a bot" in str(detail).lower():
                extra_yt_args = ["--extractor-args", "youtube:player_client=web_safari,tv"]
            last_error = (
                f"Video section download failed ({label}): {str(detail)[-2600:]}\n"
                f"Configured FFmpeg: {FFMPEG}\nConfigured FFprobe: {FFPROBE}\n"
                f"FFmpeg folder supplied to yt-dlp: {ffmpeg_dir}"
            )
            if idx + 1 < len(attempts):
                print(f"  ⚠️ Download attempt ({label}) failed/timed out — retrying with {attempts[idx + 1][1]}...")
                continue
            raise RuntimeError(last_error) from exc

        valid = [f for f in glob.glob(f"{target_prefix}.*") if not f.endswith((".part", ".ytdl"))]
        if not valid:
            last_error = f"Download finished ({label}) for {target_prefix}, but no media file was produced."
            if idx + 1 < len(attempts):
                print(f"  ⚠️ No output file ({label}) — retrying with {attempts[idx + 1][1]}...")
                continue
            raise FileNotFoundError(last_error)

        picked = max(valid, key=os.path.getsize)
        ok, reason, stats = _assess_section_health(picked, expected_dur)
        if not ok:
            # Accept natural end-of-video short clips on final attempt if audio and video match cleanly without frozen packets
            natural_eof = (
                idx + 1 == len(attempts)
                and stats["has_video"]
                and stats["v_dur"] >= 1.0
                and stats["max_pkt_dur"] <= 3.0
                and (not stats["has_audio"] or abs(stats["a_dur"] - stats["v_dur"]) <= 2.0)
            )
            if not natural_eof:
                last_error = f"Downloaded section had an incomplete video stream ({reason})."
                print(f"  ⚠️ {last_error}")
                if idx + 1 < len(attempts):
                    print(f"  🔄 Retrying download with {attempts[idx + 1][1]}...")
                    continue
                raise RuntimeError(last_error)

        if stats["audio_lang"]:
            print(f"  🎧 Downloaded audio language: [{stats['audio_lang']}]")
        print(f"  ✅ Verified source section: {stats['v_dur']:.2f}s video ({stats['v_frames']} frames)")
        return picked

    raise RuntimeError(last_error or f"Download failed for {target_prefix}.")


def create_source_preview(url, moment_seconds, video_duration, output_path, preview_seconds=10, config=None):
    """Download a short source sample around a selected highlight and make it browser-friendly.

    The preview is deliberately silent and low-bitrate: it is only used to choose crop
    regions in the browser. Final exports continue to use the original source download.
    """
    preview_seconds = max(2, min(10, int(preview_seconds or 10)))
    try:
        duration = max(0.0, float(video_duration or 0))
        sample_length = min(float(preview_seconds), duration) if duration else float(preview_seconds)
        center = max(0.0, float(moment_seconds or 0))
        start = max(0.0, center - sample_length / 2.0)
        if duration > 0:
            start = min(start, max(0.0, duration - sample_length))
        end = start + sample_length
        # yt-dlp section timestamps are whole-second timestamps in this project.
        start_int = max(0, int(start))
        end_int = max(start_int + 1, int(round(end)))
        if duration > 0:
            end_int = min(end_int, max(start_int + 1, int(duration + 0.999)))

        raw_prefix = os.path.join(OUTPUT_DIR, f"temp_source_preview_{uuid.uuid4().hex[:10]}")
        downloaded = None
        output_path = os.path.abspath(output_path)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        try:
            downloaded = download_section(url, start_int, end_int, raw_prefix, config=config)
            command = [
                FFMPEG, "-y", "-hide_banner", "-i", downloaded,
                "-t", str(max(1, end_int - start_int)),
                "-map", "0:v:0", "-an", "-sn", "-dn",
                "-vf", "scale=w='min(960,iw)':h=-2",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "27",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", output_path,
            ]
            result = subprocess.run(command, capture_output=True, text=True, timeout=600)
            if result.returncode != 0 or not os.path.isfile(output_path) or os.path.getsize(output_path) == 0:
                detail = (result.stderr or result.stdout or "FFmpeg did not create the preview file")[-2200:]
                raise RuntimeError(f"Could not prepare browser preview: {detail}")
        finally:
            if downloaded and os.path.isfile(downloaded):
                try:
                    os.remove(downloaded)
                except OSError:
                    pass
        return {
            "path": output_path,
            "start_seconds": start_int,
            "end_seconds": end_int,
            "duration_seconds": max(0, end_int - start_int),
        }
    except Exception:
        # A failed preview must not leave partial browser assets behind.
        if os.path.isfile(output_path):
            try:
                os.remove(output_path)
            except OSError:
                pass
        raise

# ──────────────────────────────────────────────────────────────
#  OVERLAY IMAGE (Header + Borders)
# ──────────────────────────────────────────────────────────────
def _load_project_font(size, bold=True, display=False):
    names = []
    if display:
        names.extend(["impact.ttf", r"C:\Windows\Fonts\impact.ttf"])
    if bold:
        names.extend([
            "arialbd.ttf", "Nirmala.ttf", "NirmalaUI.ttf", "DejaVuSans-Bold.ttf",
            r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\Nirmala.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ])
    else:
        names.extend([
            "arial.ttf", "Nirmala.ttf", "DejaVuSans.ttf",
            r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\Nirmala.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ])
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except (OSError, ValueError):
            continue
    return ImageFont.load_default()


def _safe_draw_text(draw, xy, text, font, fill, anchor="mm"):
    # Strip astral-plane emojis & variation selectors that PIL TTF fonts draw as '□' tofu boxes
    text = "".join(
        ch for ch in str(text or "")
        if ord(ch) <= 0xFFFF and ord(ch) != 0xFE0F and not (0xD800 <= ord(ch) <= 0xDFFF)
    )
    text = re.sub(r"\s+", " ", text).strip()
    try:
        draw.text(xy, text, font=font, fill=fill, anchor=anchor)
    except (UnicodeEncodeError, ValueError):
        ascii_text = text.encode("ascii", errors="ignore").decode("ascii")
        draw.text(xy, ascii_text, font=font, fill=fill, anchor=anchor)


def _escape_drawtext(value):
    text = str(value or "")
    for source, replacement in (("\\", "\\\\"), ("'", "\\'"), (":", "\\:"),
                                ("%", "\\%"), (",", "\\,"), (";", "\\;"),
                                ("[", "\\["), ("]", "\\]")):
        text = text.replace(source, replacement)
    return text


def remove_clip_silence(raw_clip, threshold_db=-32, min_silence_dur=0.8):
    """Detect dead air (long silences) and trim them out while keeping A/V in sync."""
    try:
        cmd_detect = [
            FFMPEG, "-i", raw_clip,
            "-af", f"silencedetect=noise={threshold_db}dB:d={min_silence_dur}",
            "-f", "null", "-"
        ]
        res = subprocess.run(cmd_detect, capture_output=True, text=True, timeout=60)
        lines = (res.stderr or "").splitlines()
        silences = []
        current_start = None
        for line in lines:
            if "silence_start:" in line:
                m = re.search(r"silence_start:\s*([0-9.]+)", line)
                if m:
                    current_start = float(m.group(1))
            elif "silence_end:" in line and current_start is not None:
                m = re.search(r"silence_end:\s*([0-9.]+)", line)
                if m:
                    end = float(m.group(1))
                    if end - current_start >= min_silence_dur:
                        silences.append((current_start, end))
                    current_start = None

        if not silences:
            return raw_clip

        print(f"  ✂️ AI Jump Cut: Trimming {len(silences)} dead-air pause(s)...")
        cond = "+".join(f"between(t,{s:.3f},{e:.3f})" for s, e in silences[:12])
        trimmed_out = os.path.splitext(raw_clip)[0] + "_jumpcut.mp4"
        cmd_trim = [
            FFMPEG, "-y", "-i", raw_clip,
            "-vf", f"select='not({cond})',setpts=N/FRAME_RATE/TB",
            "-af", f"aselect='not({cond})',asetpts=N/SR/TB",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20",
            "-c:a", "aac", "-b:a", "192k",
            trimmed_out
        ]
        subprocess.run(cmd_trim, check=True, capture_output=True, timeout=120)
        if os.path.isfile(trimmed_out) and os.path.getsize(trimmed_out) > 500:
            os.replace(trimmed_out, raw_clip)
            print("  ✅ Dead air removed successfully!")
    except Exception as e:
        print(f"  ⚠️ Silence removal skipped: {e}")
    return raw_clip


def _find_drawtext_fontfile():
    candidates = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path.replace("\\", "/").replace(":", r"\:")
    return None


def generate_unique_clip_header(moment, clip_idx, total_clips, creator_name="CREATOR", video_title="", user_title="", user_sub=""):
    """
    Generates a unique, high-CTR viral headline and hook subtitle for each individual clip.
    Guarantees that no two clips share repetitive titles like 'CARRY ROAST'.
    """
    clean_user_title = str(user_title or "").strip()
    clean_user_sub   = str(user_sub or "").strip()

    # User manual override (if explicitly provided in settings)
    if clean_user_title and clean_user_title.upper() not in ("NONE", "OFF", "HIDE", "EMPTY"):
        if "{n}" in clean_user_title or "{idx}" in clean_user_title:
            u_t = clean_user_title.replace("{n}", str(clip_idx)).replace("{idx}", str(clip_idx))
        elif total_clips > 1:
            u_t = f"{clean_user_title} #{clip_idx}"
        else:
            u_t = clean_user_title
        u_s = clean_user_sub or f"PART #{clip_idx} · WAIT FOR END! 🔥"
        return u_t[:28].upper(), u_s[:34].upper()

    note = moment.get("note", "") if isinstance(moment, dict) else ""
    cues = moment.get("cues", []) if isinstance(moment, dict) else []

    # 1. Contextual extraction from viewer comments or chapters
    if note:
        text = re.sub(r'\b\d{1,2}:\d{2}(?::\d{2})?\b', '', note)
        text = re.sub(r'\(\d+\s*mentions?\)', '', text, flags=re.I)
        text = re.sub(r'^(chapter:|viewer replay peak|highlight moment|clip|highlight)\s*[:\-]?\s*', '', text, flags=re.I)
        text = re.sub(r'\b\d+%\s*density\b', '', text, flags=re.I)
        text = re.sub(r'[^\w\s!?❤️🔥😂💀😱🎉💥🏎️🚓]', ' ', text)
        text = ' '.join(text.split()).strip()

        # Ensure text has meaningful descriptive content
        if len(text) >= 4 and not any(text.lower().startswith(x) for x in ['density', 'moment', 'peak', 'clip']):
            words = text.split()
            clean_title = ' '.join(words[:4]).upper()
            cue_icon = cues[0] if (cues and len(cues) > 0) else ''
            if cue_icon and cue_icon not in clean_title:
                clean_title = f"{clean_title} {cue_icon}"
            elif not any(e in clean_title for e in ['🔥', '😂', '💀', '😱', '💥', '🚓', '🎯', '✨']):
                clean_title = f"{clean_title} 🔥"

            low_t = text.lower()
            if any(w in low_t for w in ['dance', 'nach', 'music', 'song']):
                sub = "LOOK AT THOSE MOVES! 💃"
            elif any(w in low_t for w in ['cop', 'police', 'jail', 'arrest', 'chase']):
                sub = "THE ESCAPE OF THE CENTURY 🚓"
            elif any(w in low_t for w in ['roast', 'pel', 'hasi', 'laugh', 'funny', 'joke', 'bichchu']):
                sub = "WAIT FOR HIS REACTION 😂"
            elif any(w in low_t for w in ['rage', 'gussa', 'mar', 'dead', 'fail', 'lose']):
                sub = "HE LOST HIS MIND! 💀"
            elif any(w in low_t for w in ['clutch', 'win', 'op', 'god', 'headshot']):
                sub = "ABSOLUTE GOD LEVEL PLAY ⚡"
            elif any(w in low_t for w in ['intro', 'start', 'entry']):
                sub = "BEST INTRO MOMENT EVER! 🎬"
            else:
                sub = f"VIRAL HIGHLIGHT #{clip_idx} · WATCH TILL END 🔥"
            return clean_title[:28], sub[:34]

    # 2. Diverse rotating viral headline pool (High CTR, Gaming & Streaming)
    c_name = (creator_name or "CREATOR").upper()
    VIRAL_TEMPLATES = [
        ("YE KYA HO GAYA?! 😱", "WAIT FOR HIS REACTION 😂"),
        ("FULL RAGE MOMENT 🤬", "HE LOST HIS MIND HERE! 💀"),
        ("CLUTCH OR CHOKE? 🔥", "LOOK AT THOSE REFLEXES ⚡"),
        ("INSANE PLOT TWIST 🤯", "DON'T MISS THE ENDING!"),
        ("NEXT LEVEL COMEDY 🤣", "TRY NOT TO LAUGH CHALLENGE"),
        ("BHAI NE PEL DIYA 💥", "ABSOLUTE GOD LEVEL PLAY"),
        ("CANNOT STOP LAUGHING 😭", "THIS CUTSCENE WAS CRAZY"),
        ("MISSION IMPOSSIBLE 🎯", "HOW DID HE SURVIVE THIS?!"),
        ("5 STAR POLICE CHASE 🚓", "THE ESCAPE OF THE CENTURY"),
        ("UNSTOPPABLE BEAST ⚡", "HE WENT FULL DEMON MODE 🔥"),
        ("BIGGEST BRAIN MOVE 🧠", "1000 IQ MOMENT ON STREAM"),
        ("TOTAL CHAOS LIVE 💣", "EVERYTHING WENT WRONG! 😂"),
        ("HE WAS NOT READY 💀", "INSTANT REGRET ON 4K"),
        ("EPIC CUTSCENE FAIL 🤣", "BRO THOUGHT HE WON 😭"),
        (f"{c_name} HIGHLIGHT 🏆", f"MOMENT #{clip_idx} · PURE ENTERTAINMENT"),
        ("WAIT TILL THE END ⏳", "YOU WON'T BELIEVE WHAT HAPPENED"),
        ("PURE NOSTALGIA VIBES ✨", "LEGENDARY STREAM MOMENT"),
        ("HOW IS THIS POSSIBLE?! 🚀", "UNREAL REACTION CAUGHT LIVE"),
    ]
    fb_title, fb_sub = VIRAL_TEMPLATES[(clip_idx - 1) % len(VIRAL_TEMPLATES)]
    return fb_title[:28], fb_sub[:34]


def _wrap_overlay_lines(draw, text, font, max_width, max_lines=2):
    words = str(text or "").split()
    if not words:
        return []
    lines = []
    cur = words[0]
    for w in words[1:]:
        test = f"{cur} {w}"
        bbox = draw.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) <= max_width or len(lines) + 1 >= max_lines:
            cur = test
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines[:max_lines]


def create_overlay_image(theme, title, sub_title, layout, overlay_path, layout_settings=None, hide_header=False, hide_center_badge=False, has_top_logo=False, brand_logo_path=None):
    W, H = 1080, 1920
    overlay = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    draw    = ImageDraw.Draw(overlay)

    # 1. SLEEK FLOATING GLASS PILL HEADER (Leaves 100% video visible)
    clean_title = str(title or "").strip().upper()
    if clean_title in ("NONE", "OFF", "HIDE", "EMPTY"):
        hide_header = True

    if layout == "full_blur_shorts":
        logo_rendered = False
        if has_top_logo and brand_logo_path and os.path.isfile(brand_logo_path):
            try:
                l_img = Image.open(brand_logo_path).convert("RGBA")
                l_size = 172
                l_img.thumbnail((l_size, l_size), Image.Resampling.LANCZOS)
                lw, lh = l_img.size
                # If nearly square & corners are opaque, apply smooth circular mask to remove dark box corners
                corners = [l_img.getpixel((0, 0))[3], l_img.getpixel((lw - 1, 0))[3], l_img.getpixel((0, lh - 1))[3]]
                if abs(lw - lh) <= 8 and max(corners) > 200:
                    mask = Image.new("L", (lw, lh), 0)
                    mdraw = ImageDraw.Draw(mask)
                    mdraw.ellipse((2, 2, lw - 3, lh - 3), fill=255)
                    l_img.putalpha(mask)
                lx = (W - lw) // 2
                ly = 145
                overlay.alpha_composite(l_img, (lx, ly))
                logo_rendered = True
            except Exception:
                logo_rendered = False

        if not hide_header and clean_title:
            safe_title = "".join(
                ch for ch in clean_title[:44]
                if ord(ch) <= 0xFFFF and ord(ch) != 0xFE0F and not (0xD800 <= ord(ch) <= 0xDFFF)
            )
            safe_title = re.sub(r"\s+", " ", safe_title).strip() or "HIGHLIGHT"
            clean_sub = str(sub_title or "WATCH TILL END!").strip()[:42].upper()
            font_t = _load_project_font(44, bold=True, display=True)
            font_s = _load_project_font(25, bold=True)
            title_lines = _wrap_overlay_lines(draw, safe_title, font_t, max_width=860, max_lines=2)
            line_h = 52
            text_block_h = max(1, len(title_lines)) * line_h
            card_w = 940
            card_h = text_block_h + 74
            px1 = (W - card_w) // 2
            py1 = 345 if (logo_rendered or has_top_logo) else 255
            px2 = px1 + card_w
            py2 = py1 + card_h

            border_col = theme["primary_color"][:3] + (210,)
            try:
                draw.rounded_rectangle([(px1, py1), (px2, py2)], radius=26, fill=(10, 14, 24, 215), outline=border_col, width=3)
            except Exception:
                draw.rectangle([(px1, py1), (px2, py2)], fill=(10, 14, 24, 215), outline=border_col, width=3)

            y_cursor = py1 + 42
            for ln in title_lines:
                _safe_draw_text(draw, (W // 2, y_cursor), ln, font_t, (255, 255, 255, 255))
                y_cursor += line_h
            _safe_draw_text(draw, (W // 2, py2 - 26), clean_sub, font_s, theme["secondary_color"])
        overlay.save(overlay_path)
        return

    if not hide_header and clean_title:
        clean_title = clean_title[:28]
        clean_sub   = str(sub_title or "WAIT FOR THE END!").strip()[:36].upper()
        pill_w = min(740, max(520, len(clean_title) * 22))
        pill_h = 76
        px1 = (W - pill_w) // 2
        py1 = 40
        px2 = px1 + pill_w
        py2 = py1 + pill_h

        # Frosted glass background with neon accent outline
        try:
            draw.rounded_rectangle([(px1, py1), (px2, py2)], radius=38, fill=(12, 16, 26, 225), outline=theme["primary_color"][:3] + (190,), width=2)
        except Exception:
            draw.rectangle([(px1, py1), (px2, py2)], fill=(12, 16, 26, 225), outline=theme["primary_color"][:3] + (190,), width=2)

        font_t = _load_project_font(30, bold=True, display=True)
        font_s = _load_project_font(20, bold=True)
        _safe_draw_text(draw, (W // 2, py1 + 24), f"●  {clean_title}", font_t, (255, 255, 255, 255))
        _safe_draw_text(draw, (W // 2, py1 + 54), clean_sub, font_s, theme["secondary_color"])

    # 2. GLOWING NEON CENTER DIVIDER & SEPARATOR BADGE
    is_split_mode = (layout_settings.get("region_mode", "both") if isinstance(layout_settings, dict) else "both") == "both"
    if layout in ("dual_region_split", "streamer_split") and is_split_mode:
        split_ratio = float(layout_settings.get("split_ratio_pct", 50) or 50) / 100.0 if (layout_settings and isinstance(layout_settings, dict)) else 0.5
        center_y = int(1920 * split_ratio)

        # Subtle gradient shadow above and below divider
        for i in range(16):
            alpha = int((1.0 - (i / 16.0)) * 80)
            draw.line([(0, center_y - 16 + i), (W, center_y - 16 + i)], fill=(0, 0, 0, alpha), width=1)
            draw.line([(0, center_y + 16 - i), (W, center_y + 16 - i)], fill=(0, 0, 0, alpha), width=1)

        # Outer glow line
        draw.line([(30, center_y), (W - 30, center_y)], fill=theme["primary_color"][:3] + (90,), width=8)
        # Inner neon beam
        draw.line([(0, center_y), (W, center_y)], fill=theme["primary_color"], width=3)
        # White-hot core beam
        draw.line([(W // 4, center_y), (3 * W // 4, center_y)], fill=(255, 255, 255, 220), width=1)

        # Center Badge Pill (skip when captions sit between streamer & gameplay)
        if not hide_center_badge:
            badge_text = "VIRAL MOMENT"
            bw, bh = 156, 38
            bx1 = (W - bw) // 2
            by1 = center_y - (bh // 2)
            bx2 = bx1 + bw
            by2 = by1 + bh
            try:
                draw.rounded_rectangle([(bx1, by1), (bx2, by2)], radius=19, fill=(10, 14, 22, 250), outline=theme["primary_color"], width=2)
            except Exception:
                draw.rectangle([(bx1, by1), (bx2, by2)], fill=(10, 14, 22, 250), outline=theme["primary_color"], width=2)

            font_b = _load_project_font(18, bold=True, display=True)
            _safe_draw_text(draw, (W // 2, center_y), badge_text, font_b, theme["primary_color"])

    overlay.save(overlay_path)

# ──────────────────────────────────────────────────────────────
#  SUBSCRIBE OUTRO IMAGE
# ──────────────────────────────────────────────────────────────
def create_outro_image(outro_cfg, outro_path):
    W, H = 1080, 1920
    img  = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Dark gradient at bottom
    for i in range(320):
        alpha = int((i / 320) * 220)
        draw.rectangle([(0, H-320+i), (W, H-319+i)], fill=(0, 0, 0, alpha))

    color_hex = outro_cfg.get("color", "#FF0000").lstrip('#')
    r, g, b   = int(color_hex[0:2],16), int(color_hex[2:4],16), int(color_hex[4:6],16)
    brand_col = (r, g, b, 255)
    text_msg  = outro_cfg.get("text", "SUBSCRIBE FOR MORE!")

    font_big = _load_project_font(80, bold=True, display=True)
    font_med = _load_project_font(38, bold=True)
    font_btn = _load_project_font(44, bold=True)

    _safe_draw_text(draw, (W//2, H-240), "SUBSCRIBE", font_big, brand_col)
    _safe_draw_text(draw, (W//2, H-160), text_msg, font_med, (255,255,255,255))

    # Rounded subscribe button
    bx1, by1 = W//2-180, H-120
    bx2, by2 = W//2+180, H-55
    try:
        draw.rounded_rectangle([(bx1,by1),(bx2,by2)], radius=30, fill=brand_col)
    except:
        draw.rectangle([(bx1,by1),(bx2,by2)], fill=brand_col)
    _safe_draw_text(draw, ((bx1+bx2)//2, (by1+by2)//2), "SUBSCRIBE", font_btn, (255,255,255,255))

    img.save(outro_path)

# ──────────────────────────────────────────────────────────────
#  THUMBNAIL GENERATOR
# ──────────────────────────────────────────────────────────────
def generate_thumbnail(raw_file, output_path, at_second=5):
    cmd = [
        FFMPEG, "-y",
        "-ss", str(at_second),
        "-i", raw_file,
        "-vframes", "1",
        "-vf", "scale=1280:720",
        "-q:v", "2",
        output_path
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        print(f"  🖼️  Thumbnail → {os.path.basename(output_path)}")
    except Exception as e:
        print(f"  ⚠️  Thumbnail failed: {e}")

# ──────────────────────────────────────────────────────────────
#  PREVIEW GIF GENERATOR
# ──────────────────────────────────────────────────────────────
def generate_preview_gif(raw_file, output_path, gif_duration=4, fps=12):
    palette = output_path.replace(".gif", "_palette.png")
    try:
        subprocess.run([
            FFMPEG, "-y", "-t", str(gif_duration), "-i", raw_file,
            "-vf", f"fps={fps},scale=360:-1:flags=lanczos,palettegen", palette
        ], check=True, capture_output=True)
        subprocess.run([
            FFMPEG, "-y", "-t", str(gif_duration), "-i", raw_file, "-i", palette,
            "-lavfi", f"fps={fps},scale=360:-1:flags=lanczos[x];[x][1:v]paletteuse",
            output_path
        ], check=True, capture_output=True)
        if os.path.exists(palette): os.remove(palette)
        print(f"  🎞️  Preview GIF → {os.path.basename(output_path)}")
    except Exception as e:
        print(f"  ⚠️  GIF preview failed: {e}")

# ──────────────────────────────────────────────────────────────
#  CLIP HISTORY LOGGER
# ──────────────────────────────────────────────────────────────
def log_clip_history(url, creator_name, platform, output_file, duration):
    history = []
    if os.path.exists(HISTORY_PATH):
        try:
            with open(HISTORY_PATH, "r", encoding="utf-8") as f:
                history = json.load(f)
        except:
            history = []
    history.append({
        "timestamp":       datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "url":             url,
        "creator":         creator_name,
        "platform":        platform,
        "output_file":     os.path.basename(output_file),
        "duration_seconds": duration
    })
    with open(HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2, ensure_ascii=False)


def _progress_bar_filter(input_label, duration, height_pixels, color, output_label="tmp_pb"):
    """Build a progress-bar filter whose width is valid on the first frame.

    FFmpeg evaluates drawbox width at t=0 for the first frame. A raw
    ``iw*(t/duration)`` expression is therefore zero, which newer FFmpeg
    builds reject as an invalid drawbox size. Keep the bar at least one pixel
    wide and clamp it to the frame width for the whole clip.
    """
    safe_duration = max(0.001, float(duration))
    bar_height = max(1, min(1920, int(height_pixels)))
    y_pos = 1920 - bar_height
    width_expr = f"max(1,min(iw,iw*t/{safe_duration:g}))"
    return (
        f"[{input_label}]drawbox=x=0:y={y_pos}:w='{width_expr}':"
        f"h={bar_height}:color={color}@1:t=fill[{output_label}]"
    )


def detect_face_crop_region(media_path, fallback=None):
    """Detect the speaker/streamer face in the media and return a normalized crop box."""
    default_box = fallback or {"x": 0.28, "y": 0.02, "w": 0.44, "h": 0.45, "detected": False}
    model_path = os.path.join(BASE_DIR, "assets", "face_detection_yunet.onnx")
    if not os.path.isfile(model_path) or not os.path.isfile(media_path):
        return default_box

    try:
        import cv2
        frame = None
        ext = os.path.splitext(media_path)[1].lower()
        if ext in (".jpg", ".jpeg", ".png", ".webp"):
            frame = cv2.imread(media_path)
        else:
            cap = cv2.VideoCapture(media_path)
            if cap.isOpened():
                total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 60)
                fps = max(1.0, float(cap.get(cv2.CAP_PROP_FPS) or 25))
                target_frame = min(total_frames - 1, max(0, int(fps * 2)))
                cap.set(cv2.CAP_PROP_POS_FRAMES, target_frame)
                ret, frame = cap.read()
                cap.release()

        if frame is None or frame.size == 0:
            return default_box

        img_h, img_w = frame.shape[:2]
        if img_w <= 0 or img_h <= 0:
            return default_box

        scale = min(1.0, 640.0 / max(img_w, img_h))
        det_w, det_h = int(img_w * scale), int(img_h * scale)
        small_frame = cv2.resize(frame, (det_w, det_h), interpolation=cv2.INTER_AREA)

        detector = cv2.FaceDetectorYN.create(model_path, "", (det_w, det_h), score_threshold=0.6)
        _, faces = detector.detect(small_frame)

        if faces is None or len(faces) == 0:
            return default_box

        best_face = max(faces, key=lambda f: float(f[2]) * float(f[3]))
        fx = float(best_face[0]) / scale
        fy = float(best_face[1]) / scale
        fw = float(best_face[2]) / scale
        fh = float(best_face[3]) / scale

        target_crop_h = fh * 2.4
        target_crop_w = target_crop_h * (16.0 / 9.0)

        face_cx = fx + (fw / 2.0)
        crop_x = max(0.0, face_cx - (target_crop_w / 2.0))
        crop_y = max(0.0, fy - (fh * 0.45))
        crop_w = min(img_w - crop_x, target_crop_w)
        crop_h = min(img_h - crop_y, target_crop_h)

        norm_x = round(crop_x / img_w, 4)
        norm_y = round(crop_y / img_h, 4)
        norm_w = round(crop_w / img_w, 4)
        norm_h = round(crop_h / img_h, 4)

        return {
            "x": max(0.0, min(0.95, norm_x)),
            "y": max(0.0, min(0.95, norm_y)),
            "w": max(0.15, min(1.0 - norm_x, norm_w)),
            "h": max(0.15, min(1.0 - norm_y, norm_h)),
            "detected": True,
        }
    except Exception as exc:
        print(f"  ⚠️ Face detection fallback: {exc}")
        return default_box


def _normalise_region(region, default):
    """Clamp a user-selected source crop rectangle to normalized 0..1 coordinates."""
    region = region if isinstance(region, dict) else {}
    try:
        x = float(region.get("x", default["x"]))
        y = float(region.get("y", default["y"]))
        w = float(region.get("w", default["w"]))
        h = float(region.get("h", default["h"]))
    except (TypeError, ValueError):
        x, y, w, h = default["x"], default["y"], default["w"], default["h"]
    x = max(0.0, min(0.95, x))
    y = max(0.0, min(0.95, y))
    w = max(0.05, min(1.0 - x, w))
    h = max(0.05, min(1.0 - y, h))
    return {"x": x, "y": y, "w": w, "h": h}


def _normalise_layout_settings(settings):
    """Clamp crop/focus controls and mouse-selected split regions."""
    settings = settings if isinstance(settings, dict) else {}
    values = {
        "crop_top_pct": float(settings.get("crop_top_pct", 0) or 0),
        "crop_bottom_pct": float(settings.get("crop_bottom_pct", 0) or 0),
        "crop_left_pct": float(settings.get("crop_left_pct", 0) or 0),
        "crop_right_pct": float(settings.get("crop_right_pct", 0) or 0),
        "focus_x": float(settings.get("focus_x", 50) or 0),
        "focus_y": float(settings.get("focus_y", 50) or 0),
        "top_region": _normalise_region(
            settings.get("top_region"),
            {"x": 0.28, "y": 0.02, "w": 0.44, "h": 0.45},
        ),
        "bottom_region": _normalise_region(
            settings.get("bottom_region"),
            {"x": 0.22, "y": 0.05, "w": 0.56, "h": 0.90},
        ),
        "split_ratio_pct": float(settings.get("split_ratio_pct", 50) or 50),
        "region_mode": str(settings.get("region_mode", "both") or "both").lower(),
        "crop_fit_mode": str(settings.get("crop_fit_mode", "cover") or "cover").lower(),
    }
    for key in ("crop_top_pct", "crop_bottom_pct", "crop_left_pct", "crop_right_pct"):
        values[key] = max(0.0, min(40.0, values[key]))
    # Leave at least 20% of the source frame in each dimension.
    if values["crop_top_pct"] + values["crop_bottom_pct"] > 80:
        scale = 80.0 / (values["crop_top_pct"] + values["crop_bottom_pct"])
        values["crop_top_pct"] *= scale
        values["crop_bottom_pct"] *= scale
    if values["crop_left_pct"] + values["crop_right_pct"] > 80:
        scale = 80.0 / (values["crop_left_pct"] + values["crop_right_pct"])
        values["crop_left_pct"] *= scale
        values["crop_right_pct"] *= scale
    values["focus_x"] = max(0.0, min(100.0, values["focus_x"]))
    values["focus_y"] = max(0.0, min(100.0, values["focus_y"]))
    values["split_ratio_pct"] = max(15.0, min(75.0, values["split_ratio_pct"]))
    return values


def _region_panel_filter(input_label, region, panel_height, output_label, fit_mode="cover"):
    """Crop one normalized source rectangle and place it inside its output split panel."""
    region = _normalise_region(region, {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})
    crop_w = f"max(2,trunc(iw*{region['w']:.6f}/2)*2)"
    crop_h = f"max(2,trunc(ih*{region['h']:.6f}/2)*2)"
    crop_x = f"trunc(iw*{region['x']:.6f}/2)*2"
    crop_y = f"trunc(ih*{region['y']:.6f}/2)*2"
    panel_height = max(2, int(panel_height) // 2 * 2)
    if str(fit_mode or "cover").lower() == "contain":
        return (
            f"[{input_label}]crop=w='{crop_w}':h='{crop_h}':x='{crop_x}':y='{crop_y}',"
            f"scale=1080:{panel_height}:force_original_aspect_ratio=decrease:flags=fast_bilinear,"
            f"pad=1080:{panel_height}:(ow-iw)/2:(oh-ih)/2:#080c14,setsar=1[{output_label}]"
        )
    return (
        f"[{input_label}]crop=w='{crop_w}':h='{crop_h}':x='{crop_x}':y='{crop_y}',"
        f"scale=1080:{panel_height}:force_original_aspect_ratio=increase:flags=fast_bilinear,"
        f"crop=1080:{panel_height},setsar=1[{output_label}]"
    )


def _source_crop_filter(settings):
    """Return a safe FFmpeg crop filter for the user's edge-crop controls."""
    values = _normalise_layout_settings(settings)
    top = values["crop_top_pct"]
    bottom = values["crop_bottom_pct"]
    left = values["crop_left_pct"]
    right = values["crop_right_pct"]
    if not any(value > 0 for value in (top, bottom, left, right)):
        return None

    # Crop expressions are rounded down to even pixels for 4:2:0 sources.
    width_expr = f"max(2,trunc(iw*(1-{(left + right) / 100:.5f})/2)*2)"
    height_expr = f"max(2,trunc(ih*(1-{(top + bottom) / 100:.5f})/2)*2)"
    x_expr = f"trunc(iw*{left / 100:.5f}/2)*2"
    y_expr = f"trunc(ih*{top / 100:.5f}/2)*2"
    return (
        f"crop=w='{width_expr}':h='{height_expr}':"
        f"x='{x_expr}':y='{y_expr}',setsar=1"
    )


def _audio_sync_filter(input_label, offset_ms, duration, output_label="a_synced"):
    """Build an audio time correction while keeping the output duration stable.

    Negative values advance audio (remove leading audio and move the rest earlier).
    Positive values delay audio (insert silence at the start).
    """
    offset_ms = max(-5000, min(5000, int(offset_ms or 0)))
    duration = max(0.1, float(duration))
    if offset_ms == 0:
        return None
    if offset_ms < 0:
        advance = min(abs(offset_ms) / 1000.0, max(0.0, duration - 0.05))
        return (
            f"[{input_label}]atrim=start={advance:.3f},asetpts=PTS-STARTPTS,"
            f"apad=pad_dur={advance:.3f},atrim=duration={duration:.3f}[{output_label}]"
        )
    delay = min(offset_ms, int(duration * 1000))
    return (
        f"[{input_label}]asetpts=PTS-STARTPTS,adelay=delays={delay}:all=1,"
        f"atrim=duration={duration:.3f}[{output_label}]"
    )


def _has_audio_stream(media_path):
    """Return whether FFprobe can see an audio stream; tolerate missing ffprobe."""
    try:
        result = subprocess.run(
            [FFPROBE, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index", "-of", "csv=p=0", media_path],
            capture_output=True, text=True, timeout=30,
        )
        return result.returncode == 0 and bool((result.stdout or "").strip())
    except (OSError, subprocess.SubprocessError):
        # Older FFmpeg builds generally ship ffprobe alongside ffmpeg. If it is
        # unavailable, preserve the historical optional audio mapping behavior.
        return True

_DETECTED_ENCODER_ARGS = None


def _get_video_encode_args(quality=23):
    """Detect fastest working H.264 encoder (QSV/NVENC/AMF hardware or fast libx264)."""
    global _DETECTED_ENCODER_ARGS
    if _DETECTED_ENCODER_ARGS is not None:
        return list(_DETECTED_ENCODER_ARGS)

    candidates = [
        ("h264_qsv", ["-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", str(quality), "-look_ahead", "0", "-pix_fmt", "nv12"]),
        ("h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p3", "-cq", str(quality), "-pix_fmt", "yuv420p"]),
        ("h264_amf", ["-c:v", "h264_amf", "-quality", "speed", "-rc", "cqp", "-qp_i", str(quality), "-qp_p", str(quality), "-pix_fmt", "yuv420p"]),
    ]
    for enc, args in candidates:
        try:
            probe = subprocess.run(
                [FFMPEG, "-y", "-f", "lavfi", "-i", "color=c=black:s=640x360:d=0.1,format=yuv420p"] + args + ["-f", "null", "-"],
                capture_output=True, text=True, timeout=8,
            )
            if probe.returncode == 0:
                _DETECTED_ENCODER_ARGS = args
                print(f"  ⚡ Fast GPU encoder active: {enc}")
                return list(args)
        except Exception:
            pass

    _DETECTED_ENCODER_ARGS = ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(quality), "-threads", "0", "-pix_fmt", "yuv420p"]
    return list(_DETECTED_ENCODER_ARGS)


def _fallback_to_cpu_x264(cmd):
    """Replace hardware encoder flags with safe CPU libx264 flags if hardware encode fails."""
    hw_encs = {"h264_qsv", "h264_nvenc", "h264_amf"}
    if not any(enc in cmd for enc in hw_encs):
        return None
    cleaned = []
    skip_next = False
    drop_with_val = {"-c:v", "-preset", "-global_quality", "-look_ahead", "-cq", "-quality", "-rc", "-qp_i", "-qp_p", "-pix_fmt"}
    for i, tok in enumerate(cmd):
        if skip_next:
            skip_next = False
            continue
        if tok in drop_with_val:
            skip_next = True
            continue
        cleaned.append(tok)
    out_target = cleaned[-1]
    return cleaned[:-1] + ["-c:v", "libx264", "-preset", "superfast", "-crf", "22", "-threads", "0", "-pix_fmt", "yuv420p", out_target]


# ──────────────────────────────────────────────────────────────
#  FFmpeg render runner with actionable diagnostics
# ──────────────────────────────────────────────────────────────
def _run_ffmpeg_render(cmd, output_file):
    """Run the final render, falling back to CPU x264 on hardware encode errors."""
    try:
        return subprocess.run(
            cmd,
            cwd=OUTPUT_DIR,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.CalledProcessError as exc:
        cpu_cmd = _fallback_to_cpu_x264(cmd)
        if cpu_cmd:
            try:
                print("  ⚠️ Hardware encode fallback → retrying with fast CPU libx264...")
                return subprocess.run(
                    cpu_cmd,
                    cwd=OUTPUT_DIR,
                    check=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            except subprocess.CalledProcessError as exc2:
                exc = exc2
                cmd = cpu_cmd
        stderr = (exc.stderr or "").strip()
        stdout = (exc.stdout or "").strip()
        signed_code = exc.returncode
        if isinstance(signed_code, int) and signed_code > 0x7FFFFFFF:
            signed_code -= 0x100000000

        log_path = os.path.splitext(os.path.abspath(output_file))[0] + "_ffmpeg_error.log"
        diagnostic = [
            f"FFmpeg render failed. Windows exit code: {exc.returncode}; signed code: {signed_code}",
            f"Working directory: {OUTPUT_DIR}",
            "",
            "COMMAND:",
            subprocess.list2cmdline(cmd),
            "",
            "STDOUT:",
            stdout or "(empty)",
            "",
            "STDERR:",
            stderr or "(empty)",
        ]
        try:
            with open(log_path, "w", encoding="utf-8", errors="replace") as log_file:
                log_file.write("\n".join(diagnostic))
                log_file.write("\n")
        except OSError as log_exc:
            print(f"  Warning: could not save FFmpeg diagnostics: {log_exc}")
            log_path = "(could not write diagnostic log)"

        detail = stderr or stdout or "FFmpeg returned a non-zero exit code without diagnostic text."
        raise RuntimeError(
            f"FFmpeg render failed (exit code {exc.returncode}; signed {signed_code}).\n"
            f"FFmpeg stderr/stdout:\n{detail[-12000:]}\n"
            f"Full diagnostic log: {log_path}\n"
            "Temporary render assets have been left in the output folder for diagnosis."
        ) from exc


# ──────────────────────────────────────────────────────────────
#  MAIN RENDER FUNCTION (all features chained)
# ──────────────────────────────────────────────────────────────
def render_platform_video(raw_file, output_file, duration, config, theme, platform_type="youtube_shorts", clip_title=None, clip_sub=None, hide_header=False):

    # ── Layout ────────────────────────────────────────────────
    cfg_layout = config.get("layout_template", "auto")
    if platform_type == "youtube_shorts_fullblur" or cfg_layout == "full_blur_shorts":
        layout = "full_blur_shorts"
    elif cfg_layout == "auto":
        creator_str = config.get("creator", "").lower()
        theme_creator = theme.get("creator_name", "").lower()
        streamer_names = ["ishowspeed", "speed", "carryminati", "carry", "carryislive", "mythpat", "technogamerz", "mortal", "dynamo"]
        is_streamer = any(s in creator_str for s in streamer_names) or any(s in theme_creator for s in streamer_names)
        layout = "streamer_split" if is_streamer else "blurred_background"
    else:
        layout = cfg_layout

    print(f"  🧩 Video layout: {layout}")

    title     = clip_title or config.get("styling",{}).get("header_title") or theme["header_title"]
    sub_title = clip_sub   or config.get("styling",{}).get("sub_header")   or theme["sub_header"]
    hide_hdr  = hide_header or bool(config.get("styling", {}).get("hide_header", False))

    # ── Collect ffmpeg inputs ─────────────────────────────────
    inputs = [raw_file]  # index 0
    layout_settings = _normalise_layout_settings(config.get("layout_settings", {}))

    branding_cfg = config.get("branding", {})
    branding_enabled = branding_cfg.get("enabled", True)
    logo_file = os.path.join(BASE_DIR, branding_cfg.get("logo_path", "assets/logo.png"))
    has_brand_logo = bool(branding_enabled and os.path.isfile(logo_file))

    # Overlay PNG → index 1
    overlay_path = os.path.join(OUTPUT_DIR, f"temp_overlay_{platform_type}_{uuid.uuid4().hex[:8]}.png")
    cap_cfg_preview = config.get("captions", {})
    cap_pos_preview = str(cap_cfg_preview.get("position", "between_split")).strip().lower()
    is_split_mode = layout in ("dual_region_split", "streamer_split")
    hide_center_badge = bool(
        cap_cfg_preview.get("enabled", True)
        and (cap_pos_preview in ("between_split", "middle", "center") or (cap_pos_preview == "auto" and is_split_mode))
    )
    create_overlay_image(
        theme, title, sub_title, layout, overlay_path, layout_settings,
        hide_header=hide_hdr, hide_center_badge=hide_center_badge,
        has_top_logo=has_brand_logo, brand_logo_path=logo_file if has_brand_logo else None
    )
    inputs.append(overlay_path)

    # Subscribe outro image → next index (if enabled)
    outro_cfg     = config.get("subscribe_outro", {})
    outro_enabled = outro_cfg.get("enabled", False)
    outro_path    = None
    outro_idx     = None
    if outro_enabled:
        outro_path = os.path.join(OUTPUT_DIR, f"temp_outro_{platform_type}_{uuid.uuid4().hex[:8]}.png")
        create_outro_image(outro_cfg, outro_path)
        inputs.append(outro_path)
        outro_idx = len(inputs) - 1

    # Brand Logo → next index (embedded directly into overlay PNG for full_blur_shorts)
    logo_idx = None
    if has_brand_logo and layout != "full_blur_shorts":
        inputs.append(logo_file)
        logo_idx = len(inputs) - 1

    # Background music → next index (if enabled + file exists)
    bg_cfg     = config.get("background_music", {})
    bg_enabled = bg_cfg.get("enabled", False)
    music_file = os.path.join(BASE_DIR, bg_cfg.get("file", "music/background.mp3"))
    music_idx  = None
    if bg_enabled and os.path.exists(music_file):
        inputs.append(music_file)
        music_idx = len(inputs) - 1
    elif bg_enabled:
        print(f"  ⚠️  Background music file not found: {music_file} — skipping music.")

    # ── Build filter_complex ──────────────────────────────────
    filter_parts = []

    # 1. SPEED RAMP (slow intro)
    ramp_cfg     = config.get("speed_ramp", {})
    ramp_enabled = ramp_cfg.get("enabled", False)
    src_v = "0:v"
    src_a = "0:a"
    has_audio = _has_audio_stream(raw_file)
    raw_stats = _inspect_media_streams(raw_file)
    actual_v_dur = float(raw_stats.get("v_dur") or 0.0)
    eff_clip_duration = float(duration)
    if actual_v_dur >= 1.0 and actual_v_dur < (eff_clip_duration - 0.15):
        print(f"  ℹ️ Clip source video is {actual_v_dur:.2f}s (target {eff_clip_duration:.1f}s) — matching A/V duration.")
        eff_clip_duration = actual_v_dur

    render_duration = eff_clip_duration
    ramp_factor = 1.0
    ramp_slow_duration = 0.0
    if ramp_enabled:
        sf = max(0.5, min(float(ramp_cfg.get("slow_factor", 0.75)), 0.95))
        slow_dur = max(0.25, float(ramp_cfg.get("slow_duration_seconds", 3)))
        slow_dur = min(slow_dur, max(0.25, eff_clip_duration - 0.25))
        pts_mult = round(1.0 / sf, 4)
        ramp_factor = sf
        ramp_slow_duration = slow_dur
        render_duration = eff_clip_duration + slow_dur * (pts_mult - 1.0)
        filter_parts += [
            f"[0:v]trim=0:{slow_dur},setpts={pts_mult}*PTS[v_slow]",
            f"[0:v]trim={slow_dur},setpts=PTS-STARTPTS[v_rest]",
            f"[v_slow][v_rest]concat=n=2:v=1:a=0[v_ramped]",
        ]
        src_v = "v_ramped"
        if has_audio:
            filter_parts += [
                f"[0:a]atrim=0:{slow_dur},atempo={sf}[a_slow]",
                f"[0:a]atrim={slow_dur},asetpts=PTS-STARTPTS[a_rest]",
                f"[a_slow][a_rest]concat=n=2:v=0:a=1[a_ramped]",
            ]
            src_a = "a_ramped"

    # 2. USER CROP + BASE LAYOUT
    layout_settings = _normalise_layout_settings(config.get("layout_settings", {}))
    layout_source = src_v
    if layout not in {"streamer_split", "dual_region_split"}:
        crop_filter = _source_crop_filter(layout_settings)
        if crop_filter:
            filter_parts.append(f"[{src_v}]{crop_filter}[src_cropped]")
            layout_source = "src_cropped"

    if layout in ("dual_region_split", "streamer_split"):
        region_mode = str(layout_settings.get("region_mode", "both") or "both").lower()
        top_reg = layout_settings.get("top_region", {"x": 0.28, "y": 0.02, "w": 0.44, "h": 0.45})
        bottom_reg = layout_settings.get("bottom_region", {"x": 0.22, "y": 0.05, "w": 0.56, "h": 0.90})

        # AI Auto Face-Centering
        auto_face = config.get("auto_face_detect", {}).get("enabled", True)
        is_default_top = (
            abs(float(top_reg.get("x", 0.28)) - 0.28) < 0.01 and
            abs(float(top_reg.get("y", 0.02)) - 0.02) < 0.01 and
            abs(float(top_reg.get("w", 0.44)) - 0.44) < 0.01 and
            abs(float(top_reg.get("h", 0.45)) - 0.45) < 0.01
        )
        if auto_face and is_default_top:
            try:
                face_box = detect_face_crop_region(raw_file, fallback=top_reg)
                if face_box and face_box.get("detected"):
                    top_reg = face_box
                    print(f"  🎯 AI Auto Face-Centering active: x={top_reg['x']}, y={top_reg['y']}, w={top_reg['w']}, h={top_reg['h']}")
            except Exception as e:
                print(f"  ⚠️ Face detect bypass: {e}")

        fit_mode = layout_settings.get("crop_fit_mode", "cover")
        if region_mode == "top_only":
            top_part = _region_panel_filter(src_v, top_reg, 1920, "single_top", fit_mode=fit_mode)
            filter_parts += [
                top_part,
                f"[single_top][1:v]overlay=x=0:y=0[tmp3]"
            ]
        elif region_mode == "bottom_only":
            bottom_part = _region_panel_filter(src_v, bottom_reg, 1920, "single_bottom", fit_mode=fit_mode)
            filter_parts += [
                bottom_part,
                f"[single_bottom][1:v]overlay=x=0:y=0[tmp3]"
            ]
        else:
            # Dual split mode (both regions)
            split_ratio = float(layout_settings.get("split_ratio_pct", 50) or 50) / 100.0
            divider_h = 8
            center_y = int(1920 * split_ratio)
            top_panel_h = max(200, ((center_y - (divider_h // 2)) // 2) * 2)
            bottom_panel_h = max(200, ((1920 - top_panel_h - divider_h) // 2) * 2)

            if layout == "streamer_split" and not auto_face and is_default_top:
                top_part = f"[{src_v}]{theme['cam_crop']},scale=1080:{top_panel_h}:force_original_aspect_ratio=increase:flags=fast_bilinear,crop=1080:{top_panel_h},setsar=1[dual_top]"
            else:
                top_part = _region_panel_filter(src_v, top_reg, top_panel_h, "dual_top", fit_mode=fit_mode)
            bottom_part = _region_panel_filter(src_v, bottom_reg, bottom_panel_h, "dual_bottom", fit_mode=fit_mode)
            # Pad bottom to exact 1920 - top_panel_h - divider_h height and vstack with 8px divider
            pad_top_h = top_panel_h + divider_h
            actual_bottom_h = 1920 - pad_top_h
            if actual_bottom_h != bottom_panel_h:
                bottom_part = _region_panel_filter(src_v, bottom_reg, actual_bottom_h, "dual_bottom", fit_mode=fit_mode)

            filter_parts += [
                top_part,
                f"[dual_top]pad=1080:{pad_top_h}:0:0:#0f0f14[dual_top_pad]",
                bottom_part,
                f"[dual_top_pad][dual_bottom]vstack=inputs=2[dual_body]",
                f"[dual_body][1:v]overlay=x=0:y=0[tmp3]",
            ]
    elif layout == "floating_pip":
        pip_w, pip_h = 420, 330
        pip_x, pip_y = 620, 140
        top_crop = _region_panel_filter(src_v, layout_settings["top_region"], pip_h, "pip_cam_raw")
        filter_parts += [
            f"[{layout_source}]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=6:2,scale=1080:1920:flags=fast_bilinear[bg]",
            f"[{layout_source}]scale=1080:1920:force_original_aspect_ratio=decrease[fg]",
            f"[bg][fg]overlay=x=(W-w)/2:y=(H-h)/2[game_bg]",
            top_crop,
            f"[pip_cam_raw]scale={pip_w}:{pip_h}:force_original_aspect_ratio=increase,crop={pip_w}:{pip_h},setsar=1[pip_cam]",
            f"[game_bg][pip_cam]overlay=x={pip_x}:y={pip_y}[pip_placed]",
            f"[pip_placed]drawbox=x={pip_x-3}:y={pip_y-3}:w={pip_w+6}:h={pip_h+6}:color={theme['progress_color'].replace('#', '0x')}:t=3[pip_bordered]",
            f"[pip_bordered][1:v]overlay=x=0:y=0[tmp3]",
        ]
    elif layout == "full_blur_shorts":
        border_hex = theme["progress_color"].replace("#", "0x")
        filter_parts += [
            f"[{layout_source}]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=10:2,scale=1080:1920:flags=fast_bilinear,eq=brightness=-0.18:saturation=1.18,setsar=1[bg]",
            f"[{layout_source}]scale=1080:1920:force_original_aspect_ratio=decrease,setsar=1,pad=iw:ih+4:0:2:color={border_hex}@0.82[fg]",
            f"[bg][fg]overlay=x=(W-w)/2:y=(H-h)/2[base_layout]",
            f"[base_layout][1:v]overlay=x=0:y=0[tmp3]",
        ]
    elif layout == "blurred_background":
        filter_parts += [
            f"[{layout_source}]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=6:2,scale=1080:1920:flags=fast_bilinear[bg]",
            f"[{layout_source}]scale=1080:1920:force_original_aspect_ratio=decrease[fg]",
            f"[bg][fg]overlay=x=(W-w)/2:y=(H-h)/2[base_layout]",
            f"[base_layout][1:v]overlay=x=0:y=0[tmp3]",
        ]
    elif layout == "fit_full":
        filter_parts += [
            f"[{layout_source}]scale=1080:1920:force_original_aspect_ratio=decrease,"
            f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[base_layout]",
            f"[base_layout][1:v]overlay=x=0:y=0[tmp3]",
        ]
    elif layout == "crop_fill":
        focus_x = layout_settings["focus_x"] / 100.0
        focus_y = layout_settings["focus_y"] / 100.0
        filter_parts += [
            f"[{layout_source}]scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920:x='(in_w-out_w)*{focus_x:.3f}':"
            f"y='(in_h-out_h)*{focus_y:.3f}',setsar=1[base_layout]",
            f"[base_layout][1:v]overlay=x=0:y=0[tmp3]",
        ]
    elif layout == "stretch":
        filter_parts += [
            f"[{layout_source}]scale=1080:1920:flags=fast_bilinear,setsar=1[base_layout]",
            f"[base_layout][1:v]overlay=x=0:y=0[tmp3]",
        ]
    else:
        # Unknown values safely fall back to the full-frame blurred treatment.
        filter_parts += [
            f"[{layout_source}]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=6:2,scale=1080:1920:flags=fast_bilinear[bg]",
            f"[{layout_source}]scale=1080:1920:force_original_aspect_ratio=decrease[fg]",
            f"[bg][fg]overlay=x=(W-w)/2:y=(H-h)/2[base_layout]",
            f"[base_layout][1:v]overlay=x=0:y=0[tmp3]",
        ]
    last_v = "tmp3"

    # 3. COLOR GRADING
    cg_cfg = config.get("color_grading", {})
    if cg_cfg.get("enabled", False):
        cg_filter = COLOR_GRADING_PRESETS.get(cg_cfg.get("preset","vibrant"))
        if cg_filter:
            filter_parts.append(f"[{last_v}]{cg_filter}[tmp_cg]")
            last_v = "tmp_cg"

    # 4. ZOOM EFFECT
    zm_cfg = config.get("zoom_effect", {})
    if zm_cfg.get("enabled", False):
        intensity = zm_cfg.get("intensity", 1.05)
        zw, zh = int(1080*intensity), int(1920*intensity)
        filter_parts.append(f"[{last_v}]scale={zw}:{zh},crop=1080:1920[tmp_zoom]")
        last_v = "tmp_zoom"

    # 5. PROGRESS BAR
    pb_cfg = config.get("progress_bar", {})
    if pb_cfg.get("enabled", True):
        pb_h   = pb_cfg.get("height_pixels", 12)
        pb_col = (pb_cfg.get("color") or theme["progress_color"]).replace("#", "0x")
        filter_parts.append(_progress_bar_filter(last_v, render_duration, pb_h, pb_col))
        last_v = "tmp_pb"

    # 6. CAPTIONS
    cap_cfg    = config.get("captions", {})
    cap_pos    = str(cap_cfg.get("position", "between_split")).strip().lower()
    region_mode_cap = str(layout_settings.get("region_mode", "both") or "both").lower() if isinstance(layout_settings, dict) else "both"
    is_split   = layout in ("dual_region_split", "streamer_split") and region_mode_cap == "both"
    is_middle  = is_split and (cap_pos in ("between_split", "middle", "center", "auto"))

    if is_middle:
        split_ratio = float(layout_settings.get("split_ratio_pct", 50) or 50) / 100.0 if (layout_settings and isinstance(layout_settings, dict)) else 0.5
        center_y = int(1920 * split_ratio)
        fsize = int(cap_cfg.get("font_size", 56) or 56)
        # In ASS with Alignment 2 (bottom-center), MarginV is the offset from the bottom of the 1920 canvas.
        # Setting safe_margin = 1920 - center_y - (fsize * 0.45) vertically centers the text on the split line.
        safe_margin = max(100, min(1820, int(1920 - center_y - (fsize * 0.45))))
        print(f"  💬 Caption placement: between streamer & gameplay (center_y={center_y}, margin_v={safe_margin})")
    elif layout == "full_blur_shorts" and cap_pos != "top":
        safe_margin = 435
        print(f"  💬 Caption placement: bottom blur zone below full-screen video (margin_v={safe_margin})")
    elif cap_pos == "top":
        safe_margin = 1920 - 320
        print(f"  💬 Caption placement: top (margin_v={safe_margin})")
    else:
        safe_margin = 260
        print(f"  💬 Caption placement: bottom (margin_v={safe_margin})")
    ass_file_rel = None
    sidecar = os.path.splitext(output_file)[0] + "_captions.srt"
    if os.path.exists(sidecar):
        try: os.remove(sidecar)
        except OSError: pass
    if cap_cfg.get("enabled", True):
        ass_abs = os.path.join(OUTPUT_DIR, f"captions_{platform_type}_{uuid.uuid4().hex[:8]}.ass")
        try:
            audio_sync_cfg = config.get("audio_sync", {})
            caption_audio_offset = (
                max(-5000, min(5000, int(audio_sync_cfg.get("offset_ms", 0) or 0))) / 1000.0
                if audio_sync_cfg.get("enabled", False) else 0.0
            )
            generate_subtitles(
                raw_file, ass_abs, clip_duration=render_duration,
                language=cap_cfg.get("language", "auto"),
                margin_v=safe_margin,
                primary_color=cap_cfg.get("primary_color", "&H00FFFFFF"),
                highlight_color=cap_cfg.get("highlight_color", theme["sub_primary"]),
                model_size=cap_cfg.get("model", "small"),
                word_level=cap_cfg.get("word_level", True),
                words_per_line=cap_cfg.get("words_per_line", 3),
                font_size=cap_cfg.get("font_size", 56),
                device=cap_cfg.get("device", "cpu"),
                compute_type=cap_cfg.get("compute_type", "int8"),
                beam_size=cap_cfg.get("beam_size", 1),
                output_srt_path=(os.path.splitext(output_file)[0] + "_captions.srt") if cap_cfg.get("export_srt", True) else None,
                time_map_slow_factor=ramp_factor,
                time_map_slow_duration=ramp_slow_duration,
                time_offset_seconds=caption_audio_offset,
                auto_emojis=cap_cfg.get("auto_emojis", False),
            )
            if os.path.exists(ass_abs) and os.path.getsize(ass_abs) > 50:
                ass_file_rel = os.path.basename(ass_abs)
                filter_parts.append(f"[{last_v}]subtitles={ass_file_rel}[tmp_cap]")
                last_v = "tmp_cap"
        except Exception as e:
            print(f"  ⚠️  Caption note: {e}")

    # 7. WATERMARK
    wm_cfg = config.get("watermark", {})
    if wm_cfg.get("enabled", False):
        yt_ch  = wm_cfg.get("youtube_channel","").strip()
        ig_id  = wm_cfg.get("instagram_id","").strip()
        pos    = wm_cfg.get("position","bottom_right")
        appear = wm_cfg.get("appear_at_second", 2)
        disapp = wm_cfg.get("disappear_at_second", -3)
        fsize  = wm_cfg.get("font_size", 28)
        alpha  = wm_cfg.get("opacity", 0.85)
        disapp_abs = disapp if disapp >= 0 else max(0, render_duration + disapp)
        wm_lines = []
        if yt_ch: wm_lines.append(f"YT: {yt_ch}")
        if ig_id: wm_lines.append(f"IG: {ig_id}")
        wm_text = _escape_drawtext("   |   ".join(wm_lines))
        pos_map = {
            "bottom_right": ("1080-tw-30", "1920-th-100"),
            "bottom_left":  ("30",          "1920-th-100"),
            "top_right":    ("1080-tw-30",  "220"),
            "top_left":     ("30",          "220"),
        }
        x_expr, y_expr = pos_map.get(pos, pos_map["bottom_right"])
        fontfile_arg = ""
        fontfile_path = _find_drawtext_fontfile()
        if fontfile_path:
            fontfile_arg = f"fontfile='{fontfile_path}':"
        filter_parts.append(
            f"[{last_v}]drawtext={fontfile_arg}"
            f"text='{wm_text}':fontsize={fsize}:fontcolor=white@{alpha}:"
            f"bordercolor=black@{alpha}:borderw=2:"
            f"x={x_expr}:y={y_expr}:"
            f"enable='between(t,{appear},{disapp_abs})'[tmp_wm]"
        )
        last_v = "tmp_wm"

    # 8. SUBSCRIBE OUTRO OVERLAY
    if outro_enabled and outro_idx is not None:
        outro_dur   = outro_cfg.get("duration_seconds", 3)
        outro_start = max(0, render_duration - outro_dur)
        filter_parts.append(
            f"[{last_v}][{outro_idx}:v]overlay=x=0:y=0:enable='gte(t,{outro_start})'[tmp_outro]"
        )
        last_v = "tmp_outro"

    # 9. AUTO BRANDING (ShubhamVerse Logo)
    if logo_idx is not None:
        if layout == "full_blur_shorts":
            filter_parts.append(
                f"[{logo_idx}:v]scale=165:165:force_original_aspect_ratio=decrease,format=rgba,colorchannelmixer=aa=0.96[logo_s];"
                f"[{last_v}][logo_s]overlay=x=(W-w)/2:y=105[tmp_logo]"
            )
        else:
            logo_y = 20 if layout == "dual_region_split" else 45
            logo_scale = 100 if layout == "dual_region_split" else 110
            filter_parts.append(
                f"[{logo_idx}:v]scale={logo_scale}:-1,format=rgba,colorchannelmixer=aa=0.92[logo_s];"
                f"[{last_v}][logo_s]overlay=x=30:y={logo_y}[tmp_logo]"
            )
        last_v = "tmp_logo"

    # 10. SMART HOOK (Visual Banner in first 2.5s)
    hook_cfg = config.get("smart_hook", {})
    if hook_cfg.get("enabled", True):
        raw_hk = "".join(ch for ch in str(hook_cfg.get("text", "WAIT FOR THIS...")) if ord(ch) <= 0xFFFF and ord(ch) != 0xFE0F and not (0xD800 <= ord(ch) <= 0xDFFF)).strip() or "WAIT FOR THIS..."
        hook_text = _escape_drawtext(raw_hk)
        hook_dur = float(hook_cfg.get("duration_seconds", 2.5))
        hook_y = 155 if layout == "dual_region_split" else (555 if layout == "full_blur_shorts" else 230)
        fontfile_path = _find_drawtext_fontfile()
        fontfile_arg = f"fontfile='{fontfile_path}':" if fontfile_path else ""
        filter_parts.append(
            f"[{last_v}]drawbox=x=(1080-520)/2:y={hook_y}:w=520:h=70:color=black@0.82:t=fill:enable='between(t,0,{hook_dur})'[hk_bg];"
            f"[hk_bg]drawtext={fontfile_arg}text='{hook_text}':fontsize=34:fontcolor=0x00FFFF:"
            f"x=(1080-tw)/2:y={hook_y}+(70-th)/2:enable='between(t,0,{hook_dur})'[tmp_hk]"
        )
        last_v = "tmp_hk"

    # ── AUDIO PIPELINE ────────────────────────────────────────
    norm_cfg     = config.get("audio_normalize", {})
    norm_enabled = norm_cfg.get("enabled", True)
    studio_cfg   = config.get("studio_voice", {})
    studio_enabled = studio_cfg.get("enabled", True)
    audio_out    = None   # None → use stream specifier "0:a?"

    sync_cfg = config.get("audio_sync", {})
    sync_enabled = bool(sync_cfg.get("enabled", False))
    sync_offset_ms = max(-5000, min(5000, int(sync_cfg.get("offset_ms", 0) or 0))) if sync_enabled else 0
    need_audio_filter = (
        (has_audio and (ramp_enabled or norm_enabled or studio_enabled or (bg_enabled and music_idx is not None) or sync_offset_ms != 0))
        or (not has_audio and bg_enabled and music_idx is not None)
    )
    if need_audio_filter:
        if has_audio:
            cur_a = src_a   # either "0:a" or "a_ramped"
            if studio_enabled:
                filter_parts.append(
                    f"[{cur_a}]highpass=f=80,equalizer=f=320:t=q:w=1.0:g=-2.5,"
                    f"equalizer=f=2800:t=q:w=1.2:g=3.5,"
                    f"acompressor=threshold=-18dB:ratio=3:attack=5:release=50[a_studio]"
                )
                cur_a = "a_studio"
            if norm_enabled:
                filter_parts.append(f"[{cur_a}]loudnorm=I=-16:TP=-1.5:LRA=11[a_norm]")
                cur_a = "a_norm"
        else:
            cur_a = None

        # A negative offset advances late dialogue; a positive offset delays early dialogue.
        # The same offset is applied to Whisper/ASS/SRT timestamps above so captions
        # remain attached to the shifted voice instead of drifting away from it.
        if cur_a and sync_offset_ms:
            sync_filter = _audio_sync_filter(cur_a, sync_offset_ms, render_duration)
            if sync_filter:
                filter_parts.append(sync_filter)
                cur_a = "a_synced"
                direction = "advanced" if sync_offset_ms < 0 else "delayed"
                print(f"  🔊 Audio sync correction: {direction} by {abs(sync_offset_ms)} ms")

        if bg_enabled and music_idx is not None:
            music_vol = max(0.0, min(float(bg_cfg.get("volume", 0.15)), 1.0))
            if has_audio:
                filter_parts.append(f"[{music_idx}:a]volume={music_vol}[a_music]")
            else:
                filter_parts.append(
                    f"[{music_idx}:a]volume={music_vol},atrim=duration={render_duration},"
                    f"asetpts=PTS-STARTPTS[a_music]"
                )
            if cur_a:
                filter_parts.append(f"[{cur_a}][a_music]amix=inputs=2:duration=first:dropout_transition=2[a_mix]")
            else:
                filter_parts.append(f"[a_music]anull[a_mix]")
            cur_a = "a_mix"

        audio_out = cur_a

    # ── BUILD FFmpeg COMMAND (with single-pass outro if enabled) ──
    vid_outro_cfg = config.get("video_outro", {})
    outro_map = {
        "youtube_shorts": "youtube_shorts.mp4",
        "youtube_shorts_fullblur": "youtube_shorts.mp4",
        "instagram_reels": "instagram_reels.mp4",
        "tiktok": "tiktok.mp4",
    }
    vid_outro_file = os.path.join(BASE_DIR, "outros", outro_map.get(platform_type, "")) if outro_map.get(platform_type) else ""
    append_outro_inline = bool(vid_outro_cfg.get("enabled", True) and vid_outro_file and os.path.isfile(vid_outro_file))
    outro_dur = max(1.0, min(15.0, float(vid_outro_cfg.get("duration_seconds", 5.4) or 5.4)))

    input_args = []
    for inp in inputs:
        if music_idx is not None and inp == music_file and not has_audio:
            input_args += ["-stream_loop", "-1", "-i", inp]
        else:
            input_args += ["-i", inp]

    if append_outro_inline:
        vid_outro_idx = len(inputs)
        input_args += ["-i", vid_outro_file]
        main_a_label = audio_out if audio_out else ("0:a" if has_audio else None)
        if main_a_label:
            main_a_norm = (
                f"[{main_a_label}]atrim=duration={render_duration:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo[main_a_out]"
            )
        else:
            main_a_norm = f"anullsrc=r=48000:cl=stereo:d={render_duration:.3f}[main_a_out]"
        filter_parts += [
            f"[{last_v}]trim=duration={render_duration:.3f},setpts=PTS-STARTPTS,setsar=1,fps=25,format=yuv420p[main_v_out]",
            main_a_norm,
            f"[{vid_outro_idx}:v]trim=duration={outro_dur:.2f},setpts=PTS-STARTPTS,scale=1080:1920:force_original_aspect_ratio=decrease:flags=fast_bilinear,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,format=yuv420p[outro_v_in]",
            f"[{vid_outro_idx}:a]atrim=duration={outro_dur:.2f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[outro_a_in]",
            f"[main_v_out][main_a_out][outro_v_in][outro_a_in]concat=n=2:v=1:a=1[vout][aout]",
        ]
        audio_map = "[aout]"
    else:
        filter_parts.append(
            f"[{last_v}]trim=duration={render_duration:.3f},setpts=PTS-STARTPTS,setsar=1,fps=25,format=yuv420p[vout]"
        )
        if has_audio or audio_out:
            main_a_label = audio_out if audio_out else "0:a"
            filter_parts.append(
                f"[{main_a_label}]atrim=duration={render_duration:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo[aout_solo]"
            )
            audio_map = "[aout_solo]"
        else:
            audio_map = None

    full_filter = ";".join(filter_parts)

    cmd = [FFMPEG, "-y"] + input_args + [
        "-filter_complex", full_filter,
        "-map", "[vout]",
    ]
    if audio_map:
        cmd += ["-map", audio_map]
    cmd += _get_video_encode_args(22) + [
        "-c:a", "aac", "-b:a", "192k",
    ]
    if not append_outro_inline:
        cmd.append("-shortest")
    cmd.append(output_file)
    _run_ffmpeg_render(cmd, output_file)
    out_stats = _inspect_media_streams(output_file, check_packets=True)
    if out_stats["max_pkt_dur"] > 3.0 or (out_stats["has_audio"] and (out_stats["a_dur"] - out_stats["v_dur"]) > 2.5):
        raise RuntimeError(
            f"Rendered video failed playback check (video={out_stats['v_dur']:.2f}s, "
            f"audio={out_stats['a_dur']:.2f}s, max_frame_gap={out_stats['max_pkt_dur']:.2f}s)."
        )

    # ── CLEANUP TEMP FILES ────────────────────────────────────
    for tmp in [overlay_path, outro_path]:
        if tmp and os.path.exists(tmp):
            try: os.remove(tmp)
            except: pass
    if ass_file_rel:
        p = os.path.join(OUTPUT_DIR, ass_file_rel)
        if os.path.exists(p):
            try: os.remove(p)
            except: pass
    return sidecar if cap_cfg.get("enabled", True) and cap_cfg.get("export_srt", True) and os.path.isfile(sidecar) else None

# ──────────────────────────────────────────────────────────────
#  WIDESCREEN EXPORT (with Subtitles, Single-pass Outro & Fast Encode)
# ──────────────────────────────────────────────────────────────
def render_widescreen(raw_file, output_file, duration=None, config=None, theme=None):
    cfg = config or {}
    branding_cfg = cfg.get("branding", {})
    branding_enabled = branding_cfg.get("enabled", True)
    logo_file = os.path.join(BASE_DIR, branding_cfg.get("logo_path", "assets/logo.png"))

    inputs = [raw_file]
    filter_parts = [
        "[0:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1[base_w]"
    ]
    last_v = "base_w"

    if branding_enabled and os.path.isfile(logo_file):
        logo_idx = len(inputs)
        inputs.append(logo_file)
        filter_parts.append(f"[{logo_idx}:v]scale=120:-1,format=rgba,colorchannelmixer=aa=0.92[logo_w]")
        filter_parts.append(f"[{last_v}][logo_w]overlay=x=45:y=45[v_logo]")
        last_v = "v_logo"

    cap_cfg = cfg.get("captions", {})
    sidecar = os.path.splitext(output_file)[0] + "_captions.srt"
    if os.path.exists(sidecar):
        try: os.remove(sidecar)
        except OSError: pass

    ass_file_rel = None
    render_dur = float(duration or cfg.get("clip_duration_seconds", 30) or 30)
    wide_stats = _inspect_media_streams(raw_file)
    if wide_stats["v_dur"] >= 1.0 and wide_stats["v_dur"] < (render_dur - 0.15):
        print(f"  ℹ️ Widescreen source video is {wide_stats['v_dur']:.2f}s (target {render_dur:.1f}s) — matching A/V duration.")
        render_dur = wide_stats["v_dur"]
    if cap_cfg.get("enabled", True):
        ass_abs = os.path.join(OUTPUT_DIR, f"captions_wide_{uuid.uuid4().hex[:8]}.ass")
        try:
            audio_sync_cfg = cfg.get("audio_sync", {})
            caption_audio_offset = (
                max(-5000, min(5000, int(audio_sync_cfg.get("offset_ms", 0) or 0))) / 1000.0
                if audio_sync_cfg.get("enabled", False) else 0.0
            )
            sub_hl = cap_cfg.get("highlight_color") or (theme.get("sub_primary") if isinstance(theme, dict) else "&H0000FFFF")
            generate_subtitles(
                raw_file, ass_abs, clip_duration=render_dur,
                language=cap_cfg.get("language", "auto"),
                margin_v=70,
                primary_color=cap_cfg.get("primary_color", "&H00FFFFFF"),
                highlight_color=sub_hl,
                model_size=cap_cfg.get("model", "small"),
                word_level=cap_cfg.get("word_level", True),
                words_per_line=cap_cfg.get("words_per_line", 4),
                font_size=min(56, int(cap_cfg.get("font_size", 52) or 52)),
                device=cap_cfg.get("device", "cpu"),
                compute_type=cap_cfg.get("compute_type", "int8"),
                beam_size=cap_cfg.get("beam_size", 1),
                output_srt_path=sidecar if cap_cfg.get("export_srt", True) else None,
                time_offset_seconds=caption_audio_offset,
                auto_emojis=cap_cfg.get("auto_emojis", False),
                play_res_x=1920,
                play_res_y=1080,
            )
            if os.path.exists(ass_abs) and os.path.getsize(ass_abs) > 50:
                ass_file_rel = os.path.basename(ass_abs)
                filter_parts.append(f"[{last_v}]subtitles={ass_file_rel}[v_cap]")
                last_v = "v_cap"
        except Exception as e:
            print(f"  ⚠️  Widescreen caption note: {e}")

    has_audio = _has_audio_stream(raw_file)
    vid_outro_cfg = cfg.get("video_outro", {})
    vid_outro_file = os.path.join(BASE_DIR, "outros", "youtube_widescreen.mp4")
    append_outro_inline = bool(vid_outro_cfg.get("enabled", True) and os.path.isfile(vid_outro_file))
    outro_dur = max(1.0, min(15.0, float(vid_outro_cfg.get("duration_seconds", 5.4) or 5.4)))

    if append_outro_inline:
        outro_idx = len(inputs)
        inputs.append(vid_outro_file)
        main_a_norm = (
            f"[0:a]atrim=duration={render_dur:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[main_a_out]"
            if has_audio else f"anullsrc=r=48000:cl=stereo:d={render_dur:.3f}[main_a_out]"
        )
        filter_parts += [
            f"[{last_v}]trim=duration={render_dur:.3f},setpts=PTS-STARTPTS,setsar=1,fps=25,format=yuv420p[main_v_out]",
            main_a_norm,
            f"[{outro_idx}:v]trim=duration={outro_dur:.2f},setpts=PTS-STARTPTS,scale=1920:1080:force_original_aspect_ratio=decrease:flags=fast_bilinear,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,format=yuv420p[outro_v_in]",
            f"[{outro_idx}:a]atrim=duration={outro_dur:.2f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[outro_a_in]",
            f"[main_v_out][main_a_out][outro_v_in][outro_a_in]concat=n=2:v=1:a=1[vout][aout]",
        ]
        audio_map = "[aout]"
    else:
        filter_parts.append(
            f"[{last_v}]trim=duration={render_dur:.3f},setpts=PTS-STARTPTS,setsar=1,fps=25,format=yuv420p[vout]"
        )
        if has_audio:
            filter_parts.append(
                f"[0:a]atrim=duration={render_dur:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[aout_solo]"
            )
            audio_map = "[aout_solo]"
        else:
            audio_map = None

    input_args = []
    for inp in inputs:
        input_args += ["-i", inp]

    cmd = [FFMPEG, "-y"] + input_args + [
        "-filter_complex", ";".join(filter_parts),
        "-map", "[vout]",
    ]
    if audio_map:
        cmd += ["-map", audio_map]
    cmd += _get_video_encode_args(21) + [
        "-c:a", "aac", "-b:a", "192k",
    ]
    if not append_outro_inline:
        cmd.append("-shortest")
    cmd.append(output_file)
    _run_ffmpeg_render(cmd, output_file)
    out_stats = _inspect_media_streams(output_file, check_packets=True)
    if out_stats["max_pkt_dur"] > 3.0 or (out_stats["has_audio"] and (out_stats["a_dur"] - out_stats["v_dur"]) > 2.5):
        raise RuntimeError(
            f"Rendered widescreen video failed playback check (video={out_stats['v_dur']:.2f}s, "
            f"audio={out_stats['a_dur']:.2f}s, max_frame_gap={out_stats['max_pkt_dur']:.2f}s)."
        )

    if ass_file_rel:
        p = os.path.join(OUTPUT_DIR, ass_file_rel)
        if os.path.exists(p):
            try: os.remove(p)
            except: pass
    return sidecar if cap_cfg.get("enabled", True) and cap_cfg.get("export_srt", True) and os.path.isfile(sidecar) else None


def append_platform_outro(video_path, platform_type, outro_duration=2.0):
    """Append the platform-specific video outro (YouTube Shorts, Instagram Reels, etc.) if available."""
    if not os.path.isfile(video_path):
        return video_path

    outro_map = {
        "youtube_shorts": "youtube_shorts.mp4",
        "youtube_shorts_fullblur": "youtube_shorts.mp4",
        "instagram_reels": "instagram_reels.mp4",
        "tiktok": "tiktok.mp4",
        "youtube_widescreen": "youtube_widescreen.mp4",
    }
    outro_filename = outro_map.get(platform_type)
    if not outro_filename:
        return video_path

    outros_dir = os.path.join(BASE_DIR, "outros")
    outro_path = os.path.join(outros_dir, outro_filename)
    if not os.path.isfile(outro_path):
        return video_path

    temp_appended = os.path.splitext(video_path)[0] + "_with_outro_tmp.mp4"
    is_widescreen = (platform_type == "youtube_widescreen")
    width, height = (1920, 1080) if is_widescreen else (1080, 1920)
    outro_dur = max(1.0, min(10.0, float(outro_duration or 2.0)))

    cmd = [
        FFMPEG, "-y",
        "-i", video_path,
        "-t", f"{outro_dur:.2f}",
        "-i", outro_path,
        "-filter_complex",
        f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25[v0];"
        f"[1:v]scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25[v1];"
        f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo[a0];"
        f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo[a1];"
        f"[v0][a0][v1][a1]concat=n=2:v=1:a=1[vout][aout]",
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        temp_appended
    ]
    try:
        print(f"  🎬 Appending {platform_type} outro video ({outro_dur:.1f}s from {outro_filename})...")
        subprocess.run(cmd, check=True, capture_output=True, text=True, cwd=OUTPUT_DIR)
        if os.path.isfile(temp_appended) and os.path.getsize(temp_appended) > 1000:
            os.replace(temp_appended, video_path)
            print(f"  ✅ Outro appended successfully ({outro_dur:.1f}s)!")
    except Exception as exc:
        print(f"  ⚠️ Could not append outro: {exc}")
        if os.path.isfile(temp_appended):
            try:
                os.remove(temp_appended)
            except OSError:
                pass
    return video_path

# ──────────────────────────────────────────────────────────────
#  METADATA FILE & VIRAL TITLE GENERATOR
# ──────────────────────────────────────────────────────────────
def generate_viral_titles(clip_title, note, cues):
    clean_title = re.sub(r'\s*#Shorts\s*', '', clip_title or 'Viral Moment', flags=re.I).strip()
    clean_note = re.sub(r'\(.*?\)', '', note or '').strip()
    clean_note = re.sub(r'\b\d{1,2}:\d{2}(?::\d{2})?\b', '', clean_note).strip()
    cues_str = " ".join(cues[:2]) if cues else "🔥"
    titles = [
        f"{clean_title} #Shorts",
        f"Wait For His Reaction! 💀 {clean_note[:32]}" if clean_note and len(clean_note) > 4 else f"{clean_title} 😱 #Viral",
        f"{clean_title} {cues_str} #Trending",
    ]
    return titles


def write_metadata_file(meta_path, title, platform_name, hashtags, moment_data=None):
    moment = moment_data or {}
    score = moment.get("score", 50)
    virality_score = min(99, max(70, int(60 + math.log10(max(5, score)) * 12)))
    cues = moment.get("cues", [])
    note = moment.get("note", title)
    titles = generate_viral_titles(title, note, cues)

    with open(meta_path, "w", encoding="utf-8") as f:
        f.write("=====================================================\n")
        f.write(f"  🎬 {platform_name.upper()} VIRAL METADATA\n")
        f.write(f"  ⚡ AI Virality Potential: {virality_score}/100 {'🔥' * max(1, virality_score // 20)}\n")
        f.write("=====================================================\n\n")
        f.write("📌 RECOMMENDED TITLES (Choose the best):\n")
        for idx, t in enumerate(titles, 1):
            f.write(f"  Option {idx}: {t}\n")
        f.write("\n🏷️ VIRAL HASHTAGS:\n")
        f.write(f"{hashtags}\n\n")
        f.write("📝 OPTIMIZED DESCRIPTION:\n")
        f.write(f"{titles[0]}\n\n")
        f.write("Subscribe to ShubhamVerse for daily gaming highlights and viral clips!\n")
        f.write(f"{hashtags}\n")

# ──────────────────────────────────────────────────────────────
#  PROCESS ONE URL
# ──────────────────────────────────────────────────────────────
def process_url(url, config):
    num_clips = config.get("num_clips", 1)
    clip_dur  = config.get("clip_duration_seconds", 30)
    platforms = config.get("platforms", {"youtube_shorts": True, "instagram_reels": True, "tiktok": True})

    print("=" * 68)
    print("🎬 Universal Multi-Platform AI Video Clipper")
    print(f"🔗 URL: {url}")
    print(f"🎞️  Clips: {num_clips} | Duration: {clip_dur}s each")
    print(f"📱 Platforms: {', '.join([k for k,v in platforms.items() if v])}")
    print("=" * 68)

    manual = config.get("manual_moment")
    if manual:
        manual_start = max(0, int(manual.get("start", 0)))
        manual_end = max(manual_start + 5, int(manual.get("end", manual_start + clip_dur)))
        clip_dur = manual_end - manual_start
        config["clip_duration_seconds"] = clip_dur
        if manual.get("title"):
            config.setdefault("styling", {})["header_title"] = str(manual["title"])
        moments = [{
            "timestamp": seconds_to_hms(manual_start),
            "seconds": manual_start,
            "end_seconds": manual_end,
            "exact_cut": True,
            "likes": 0,
            "note": "Manually selected timestamp",
        }]
        video_title, uploader = "Manual Clip", config.get("creator", "Creator")
        print(f"\n✂️ Manual timestamp selected: {seconds_to_hms(manual_start)} → {seconds_to_hms(manual_end)} (exact {clip_dur}s)")
    else:
        moments, video_title, uploader = find_top_viral_moments(url, num_clips=num_clips, clip_duration=clip_dur, config=config)
    theme = detect_theme(config, video_title, uploader)
    print(f"\n🎨 Creator Theme: [{theme['creator_name']}]")
    print(f"🏷️  Header: '{theme['header_title']}'")

    # Clean old temp files
    for old in glob.glob(os.path.join(OUTPUT_DIR, "temp_raw_*")):
        try: os.remove(old)
        except: pass

    generated_files = []
    history_enabled = config.get("clip_history", {}).get("enabled", True)

    for idx, m in enumerate(moments, 1):
        sec    = m['seconds']
        ts_tag = seconds_to_tag(sec)
        ctag   = re.sub(r'[^a-zA-Z0-9]', '', theme['creator_name']).lower()
        suffix = (config.get("naming", {}).get("job_id") or "").strip()
        base   = f"{ctag}_clip_{idx}_{ts_tag}" + (f"_{suffix}" if suffix else "")

        # Generate 100% unique title & hook for each individual clip (no repeated titles)
        clip_title, clip_sub = generate_unique_clip_header(
            moment=m,
            clip_idx=idx,
            total_clips=len(moments),
            creator_name=theme.get("creator_name", "CREATOR"),
            video_title=video_title,
            user_title=config.get("styling", {}).get("header_title", ""),
            user_sub=config.get("styling", {}).get("sub_header", "")
        )
        hide_hdr = bool(config.get("styling", {}).get("hide_header", False))

        print(f"\n[{idx}/{len(moments)}] Processing moment at {m['timestamp']} ({ts_tag})...")
        print(f"  🏷️ Unique Title: '{clip_title}' | Hook: '{clip_sub}'" + (" [Top header hidden]" if hide_hdr else ""))

        if m.get("exact_cut"):
            start_s = max(0, int(m["seconds"]))
            end_s = max(start_s + 5, int(m["end_seconds"]))
        else:
            lead_in = 8
            start_s = max(0, sec - lead_in)
            end_s = start_s + max(5, int(clip_dur))
        raw_pfx  = os.path.join(OUTPUT_DIR, f"temp_raw_{uuid.uuid4().hex[:10]}_{idx}")
        raw_clip = download_section(url, start_s, end_s, raw_pfx, config=config, exact_cut=bool(m.get("exact_cut")))

        # Smart Silence Removal (Jump Cut AI)
        if config.get("silence_removal", {}).get("enabled", False):
            raw_clip = remove_clip_silence(raw_clip)

        # ── Thumbnail ─────────────────────────────────────────
        thumb_cfg = config.get("thumbnail", {})
        if thumb_cfg.get("enabled", True):
            thumb_at  = thumb_cfg.get("at_second", 5)
            thumb_out = os.path.join(OUTPUT_DIR, f"{base}_thumbnail.jpg")
            generate_thumbnail(raw_clip, thumb_out, at_second=min(thumb_at, clip_dur-2))
            generated_files.append(thumb_out)

        # ── Preview GIF ───────────────────────────────────────
        gif_cfg = config.get("preview_gif", {})
        if gif_cfg.get("enabled", False):
            gif_out = os.path.join(OUTPUT_DIR, f"{base}_preview.gif")
            generate_preview_gif(raw_clip, gif_out,
                                 gif_duration=gif_cfg.get("duration_seconds", 4),
                                 fps=gif_cfg.get("fps", 12))
            generated_files.append(gif_out)

        # ── Platform renders (YouTube Shorts, Full-Screen Blur Shorts & Long Video) ─
        PLATFORM_JOBS = [
            ("youtube_shorts",          f"{base}_YouTube_Shorts.mp4",   "YouTube Shorts",            "📱", theme["hashtags_yt"]),
            ("youtube_shorts_fullblur", f"{base}_Shorts_Full_Blur.mp4", "Shorts · Full Screen Blur", "🎬", theme["hashtags_yt"]),
        ]
        for pkey, fname, pname, icon, htags in PLATFORM_JOBS:
            if not platforms.get(pkey, False): continue
            out_path = os.path.join(OUTPUT_DIR, fname)
            print(f"  {icon} Rendering {pname} → {fname}")
            subtitle_sidecar = render_platform_video(
                raw_clip, out_path, clip_dur, config, theme,
                platform_type=pkey,
                clip_title=clip_title,
                clip_sub=clip_sub,
                hide_header=hide_hdr
            )
            generated_files.append(out_path)
            if subtitle_sidecar:
                generated_files.append(subtitle_sidecar)

            meta_path = os.path.join(OUTPUT_DIR, fname.replace(".mp4", "_metadata.txt"))
            write_metadata_file(meta_path, f"{clip_title} #Shorts", pname, htags, moment_data=m)
            generated_files.append(meta_path)

            if history_enabled:
                log_clip_history(url, theme["creator_name"], pname, out_path, clip_dur)

        # ── Widescreen (YouTube Long Video 16:9) ───────────────
        if platforms.get("youtube_widescreen", False):
            wide_out = os.path.join(OUTPUT_DIR, f"{base}_Wide_16x9.mp4")
            print(f"  🖥️  Rendering 16:9 YouTube Long Video → {os.path.basename(wide_out)}")
            wide_srt = render_widescreen(raw_clip, wide_out, duration=clip_dur, config=config, theme=theme)
            generated_files.append(wide_out)
            if wide_srt:
                generated_files.append(wide_srt)
            wide_meta = wide_out.replace(".mp4", "_metadata.txt")
            write_metadata_file(wide_meta, f"{clip_title}", "YouTube Long Video", theme["hashtags_yt"], moment_data=m)
            generated_files.append(wide_meta)
            if history_enabled:
                log_clip_history(url, theme["creator_name"], "YouTube Long Video", wide_out, clip_dur)

        # Cleanup raw download
        if os.path.exists(raw_clip):
            try: os.remove(raw_clip)
            except: pass

    print("\n" + "=" * 68)
    print("✨ ALL DONE!")
    for f in generated_files:
        print(f"  📁 {os.path.basename(f)}")
    print("=" * 68)
    return generated_files

# ──────────────────────────────────────────────────────────────
#  MAIN
# ──────────────────────────────────────────────────────────────
def main():
    config = load_config()

    parser = argparse.ArgumentParser(description="Universal Multi-Platform Creator Viral Clipper")
    parser.add_argument("url",         nargs="?",  default=None, help="YouTube URL (overrides config)")
    parser.add_argument("--creator",   default=None)
    parser.add_argument("--num-clips", type=int, default=None)
    parser.add_argument("--duration",  type=int, default=None)
    parser.add_argument("--start", default=None, help="Manual clip start time, e.g. 01:23")
    parser.add_argument("--end", default=None, help="Manual clip end time, e.g. 01:55")
    parser.add_argument("--title", default=None, help="Manual clip title")
    args = parser.parse_args()

    if args.creator:   config["creator"]                 = args.creator
    if args.num_clips: config["num_clips"]               = args.num_clips
    if args.duration:  config["clip_duration_seconds"]   = args.duration

    # Collect URLs — batch mode supported!
    urls = []
    if args.url:
        urls = [args.url]
    elif config.get("urls"):
        urls = [u for u in config["urls"] if u.strip()]
    elif config.get("url","").strip():
        urls = [config["url"].strip()]

    if not urls:
        print("❌ Error: No YouTube URL provided in config.json or CLI.")
        sys.exit(1)

    print(f"\n📦 Batch Mode: {len(urls)} URL(s) to process\n" if len(urls) > 1 else "")

    for i, url in enumerate(urls, 1):
        if len(urls) > 1:
            print(f"\n{'='*68}\n📌 URL {i}/{len(urls)}: {url}\n{'='*68}")
        if args.start and args.end:
            start_sec = parse_time_to_seconds(args.start)
            end_sec = parse_time_to_seconds(args.end)
            if end_sec <= start_sec:
                parser.error("--end must be later than --start")
            config["manual_moment"] = {"start": start_sec, "end": end_sec, "title": args.title or "Manual clip"}
        process_url(url, config)

if __name__ == "__main__":
    main()
