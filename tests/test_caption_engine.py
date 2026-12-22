import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import caption_engine


class CaptionEngineTests(unittest.TestCase):
    def _fake_audio(self, _video, output_dir=None):
        handle = tempfile.NamedTemporaryFile(prefix="test_whisper_", suffix=".wav", dir=output_dir, delete=False)
        handle.write(b"RIFF" + (b"0" * 128))
        handle.close()
        return handle.name

    def test_language_normalisation(self):
        self.assertEqual(caption_engine._whisper_language("hi-IN"), "hi")
        self.assertEqual(caption_engine._whisper_language("en-US"), "en")
        self.assertEqual(caption_engine._whisper_language("hinglish"), "hi")
        self.assertIsNone(caption_engine._whisper_language("auto"))

    def test_words_are_grouped_into_readable_lines(self):
        words = [
            SimpleNamespace(word=" Hello", start=0.0, end=0.2),
            SimpleNamespace(word=" there", start=0.22, end=0.5),
            SimpleNamespace(word=" everyone", start=0.55, end=0.95),
            SimpleNamespace(word=" today.", start=1.0, end=1.3),
            SimpleNamespace(word=" Another", start=2.5, end=2.8),
        ]
        groups = caption_engine._collect_word_groups(SimpleNamespace(words=words), max_words=4)
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(groups[0]), 4)
        self.assertIn("\\kf", caption_engine._karaoke_text(groups[0]))

    def test_transcription_uses_word_timing_and_writes_ass(self):
        transcribe_options = {}
        segment = SimpleNamespace(
            start=0.0,
            end=1.4,
            text=" Hello there everyone today.",
            words=[
                SimpleNamespace(word=" Hello", start=0.05, end=0.25),
                SimpleNamespace(word=" there", start=0.28, end=0.52),
                SimpleNamespace(word=" everyone", start=0.58, end=1.0),
                SimpleNamespace(word=" today.", start=1.02, end=1.35),
            ],
        )

        def transcribe(_path, **kwargs):
            transcribe_options.update(kwargs)
            return iter([segment]), SimpleNamespace(language="en", language_probability=0.98)

        model = SimpleNamespace(transcribe=transcribe)
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "captions.ass")
            srt_path = os.path.join(temp_dir, "captions.srt")
            with patch.object(caption_engine, "_extract_audio", side_effect=self._fake_audio):
                with patch.object(caption_engine, "_load_model", return_value=model):
                    caption_engine.generate_subtitles(
                        "source.mp4", output_path, clip_duration=2,
                        language="auto", word_level=True, words_per_line=4,
                        output_srt_path=srt_path,
                    )
            content = Path(output_path).read_text(encoding="utf-8-sig")
            srt_content = Path(srt_path).read_text(encoding="utf-8-sig")

        self.assertTrue(transcribe_options["word_timestamps"])
        self.assertTrue(transcribe_options["vad_filter"])
        self.assertIn("\\kf", content)
        self.assertIn("Hello", content)
        self.assertIn("today.", content)
        self.assertIn("Dynamic,Arial", content)
        self.assertIn("00:00:00,050 --> 00:00:01,350", srt_content)
        self.assertIn("Hello there everyone today.", srt_content)

    def test_speed_ramp_maps_caption_and_srt_timestamps(self):
        segment = SimpleNamespace(
            start=0.25,
            end=0.75,
            text="hello",
            words=[SimpleNamespace(word=" hello", start=0.25, end=0.75)],
        )
        model = SimpleNamespace(
            transcribe=lambda *_args, **_kwargs: (
                iter([segment]), SimpleNamespace(language="en", language_probability=0.95)
            )
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "ramp.ass")
            srt_path = os.path.join(temp_dir, "ramp.srt")
            with patch.object(caption_engine, "_extract_audio", side_effect=self._fake_audio):
                with patch.object(caption_engine, "_load_model", return_value=model):
                    caption_engine.generate_subtitles(
                        "source.mp4", output_path, clip_duration=3.5,
                        language="auto", word_level=True, output_srt_path=srt_path,
                        time_map_slow_factor=0.5, time_map_slow_duration=1.0,
                    )
            srt_content = Path(srt_path).read_text(encoding="utf-8-sig")
        self.assertIn("00:00:00,500 --> 00:00:01,500", srt_content)

    def test_audio_sync_offset_moves_caption_and_srt_timestamps(self):
        segment = SimpleNamespace(
            start=2.20,
            end=2.90,
            text="hello there",
            words=[
                SimpleNamespace(word=" hello", start=2.20, end=2.45),
                SimpleNamespace(word=" there", start=2.50, end=2.90),
            ],
        )
        model = SimpleNamespace(
            transcribe=lambda *_args, **_kwargs: (
                iter([segment]), SimpleNamespace(language="en", language_probability=0.95)
            )
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "sync.ass")
            srt_path = os.path.join(temp_dir, "sync.srt")
            with patch.object(caption_engine, "_extract_audio", side_effect=self._fake_audio):
                with patch.object(caption_engine, "_load_model", return_value=model):
                    caption_engine.generate_subtitles(
                        "source.mp4", output_path, clip_duration=5,
                        language="auto", word_level=True, output_srt_path=srt_path,
                        time_offset_seconds=-2.0,
                    )
            srt_content = Path(srt_path).read_text(encoding="utf-8-sig")
        self.assertIn("00:00:00,200 --> 00:00:00,900", srt_content)

    def test_audio_sync_offset_removes_caption_events_before_zero(self):
        segment = SimpleNamespace(
            start=0.2,
            end=0.8,
            text="hello",
            words=[SimpleNamespace(word=" hello", start=0.2, end=0.8)],
        )
        model = SimpleNamespace(
            transcribe=lambda *_args, **_kwargs: (
                iter([segment]), SimpleNamespace(language="en", language_probability=0.95)
            )
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "sync_zero.ass")
            srt_path = os.path.join(temp_dir, "sync_zero.srt")
            with patch.object(caption_engine, "_extract_audio", side_effect=self._fake_audio):
                with patch.object(caption_engine, "_load_model", return_value=model):
                    caption_engine.generate_subtitles(
                        "source.mp4", output_path, clip_duration=2,
                        language="auto", word_level=True, output_srt_path=srt_path,
                        time_offset_seconds=-1.0,
                    )
            self.assertFalse(Path(srt_path).exists())

    def test_no_empty_srt_is_created(self):
        empty_segment = SimpleNamespace(start=0.0, end=0.0, text="", words=[])
        model = SimpleNamespace(
            transcribe=lambda *_args, **_kwargs: (
                iter([empty_segment]), SimpleNamespace(language="en", language_probability=0.8)
            )
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "empty.ass")
            srt_path = os.path.join(temp_dir, "empty.srt")
            with patch.object(caption_engine, "_extract_audio", side_effect=self._fake_audio):
                with patch.object(caption_engine, "_load_model", return_value=model):
                    caption_engine.generate_subtitles(
                        "source.mp4", output_path, clip_duration=2,
                        language="auto", word_level=True, output_srt_path=srt_path,
                    )
            self.assertFalse(Path(srt_path).exists())

    def test_segment_fallback_when_word_timestamps_are_missing(self):
        segment = SimpleNamespace(start=0.1, end=1.8, text="A full segment without word data", words=None)
        model = SimpleNamespace(
            transcribe=lambda *_args, **_kwargs: (
                iter([segment]), SimpleNamespace(language="en", language_probability=0.9)
            )
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = os.path.join(temp_dir, "fallback.ass")
            with patch.object(caption_engine, "_extract_audio", side_effect=self._fake_audio):
                with patch.object(caption_engine, "_load_model", return_value=model):
                    caption_engine.generate_subtitles("source.mp4", output_path, 2)
            content = Path(output_path).read_text(encoding="utf-8-sig")
        self.assertIn("A full segment without word data", content)
        self.assertNotIn("\\kf", content)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is not installed in this test environment")
    def test_audio_extraction_creates_valid_wav(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "source.mp4")
            subprocess.run([
                shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=320x240:d=1.5",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", source,
            ], check=True, capture_output=True)
            wav = caption_engine._extract_audio(source, temp_dir)
            try:
                self.assertGreater(os.path.getsize(wav), 44)
                with open(wav, "rb") as audio_file:
                    self.assertEqual(audio_file.read(4), b"RIFF")
            finally:
                os.remove(wav)


if __name__ == "__main__":
    unittest.main()
