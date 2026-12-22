import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import clipper


class ClipperDownloadTests(unittest.TestCase):
    def test_partial_download_passes_ffmpeg_directory_and_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ffmpeg_dir = Path(temp_dir) / "ffmpeg-bin"
            ffmpeg_dir.mkdir()
            ffmpeg_exe = ffmpeg_dir / "ffmpeg.exe"
            ffprobe_exe = ffmpeg_dir / "ffprobe.exe"
            ffmpeg_exe.write_bytes(b"fake ffmpeg")
            ffprobe_exe.write_bytes(b"fake ffprobe")
            output_prefix = str(Path(temp_dir) / "clip")
            observed = {}

            def fake_run(command, **kwargs):
                observed["command"] = command
                observed["env"] = kwargs["env"]
                Path(output_prefix + ".mp4").write_bytes(b"fake video")

            with patch.object(clipper, "FFMPEG", str(ffmpeg_exe)), \
                 patch.object(clipper, "FFPROBE", str(ffprobe_exe)), \
                 patch.object(clipper, "YTDLP_COMMAND", ["test-yt-dlp"]), \
                 patch.object(clipper.subprocess, "run", side_effect=fake_run):
                result = clipper.download_section(
                    "https://www.youtube.com/watch?v=test123", 530, 560, output_prefix
                )

            command = observed["command"]
            location_index = command.index("--ffmpeg-location") + 1
            self.assertEqual(command[location_index], str(ffmpeg_dir))
            self.assertEqual(result, output_prefix + ".mp4")
            path_entries = observed["env"]["PATH"].split(os.pathsep)
            self.assertEqual(os.path.normcase(path_entries[0]), os.path.normcase(str(ffmpeg_dir)))
            self.assertIn("--download-sections", command)

    def test_binary_directory_accepts_executable_or_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            bin_dir = Path(temp_dir) / "bin"
            bin_dir.mkdir()
            executable = bin_dir / "ffmpeg.exe"
            executable.write_bytes(b"test")
            self.assertEqual(clipper._binary_directory(str(executable)), str(bin_dir))
            self.assertEqual(clipper._binary_directory(str(bin_dir)), str(bin_dir))


if __name__ == "__main__":
    unittest.main()

class ClipperRenderDiagnosticTests(unittest.TestCase):
    def test_render_failure_includes_stderr_and_writes_log(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_file = str(Path(temp_dir) / "sample.mp4")
            failure = clipper.subprocess.CalledProcessError(
                4294967274,
                ["ffmpeg", "-i", "sample.mp4"],
                output="",
                stderr="[AVFilterGraph] Error initializing filter graph: Invalid argument",
            )
            with patch.object(clipper.subprocess, "run", side_effect=failure):
                with self.assertRaises(RuntimeError) as caught:
                    clipper._run_ffmpeg_render(["ffmpeg", "-i", "sample.mp4"], output_file)

            message = str(caught.exception)
            self.assertIn("signed -22", message)
            self.assertIn("Invalid argument", message)
            log_path = Path(temp_dir) / "sample_ffmpeg_error.log"
            self.assertTrue(log_path.is_file())
            self.assertIn("STDERR:", log_path.read_text(encoding="utf-8"))


class ProgressBarFilterTests(unittest.TestCase):
    def test_progress_bar_width_is_never_zero_and_clamped(self):
        filter_text = clipper._progress_bar_filter("tmp_zoom", 30.0, 16, "0x00E5FF")
        self.assertIn("drawbox=x=0:y=1904", filter_text)
        self.assertIn("w='max(1,min(iw,iw*t/30))'", filter_text)
        self.assertIn("h=16", filter_text)
        self.assertTrue(filter_text.endswith("[tmp_pb]"))

    def test_progress_bar_sanitizes_duration_and_height(self):
        filter_text = clipper._progress_bar_filter("base", 0, 9999, "0xFFFFFF")
        self.assertIn("y=0", filter_text)
        self.assertIn("w='max(1,min(iw,iw*t/0.001))'", filter_text)
        self.assertIn("h=1920", filter_text)


class AudioSyncFilterTests(unittest.TestCase):
    def test_negative_offset_advances_audio_and_pads_the_tail(self):
        filter_text = clipper._audio_sync_filter("a_norm", -2000, 30.0)
        self.assertIn("atrim=start=2.000", filter_text)
        self.assertIn("asetpts=PTS-STARTPTS", filter_text)
        self.assertIn("apad=pad_dur=2.000", filter_text)
        self.assertIn("atrim=duration=30.000", filter_text)

    def test_positive_offset_delays_audio_with_silence(self):
        filter_text = clipper._audio_sync_filter("a_norm", 750, 30.0)
        self.assertIn("adelay=delays=750:all=1", filter_text)
        self.assertIn("atrim=duration=30.000", filter_text)

    def test_zero_offset_does_not_add_a_filter(self):
        self.assertIsNone(clipper._audio_sync_filter("a_norm", 0, 30.0))


class LayoutFilterTests(unittest.TestCase):
    def test_edge_crop_filter_uses_user_percentages(self):
        filter_text = clipper._source_crop_filter({
            "crop_top_pct": 10,
            "crop_bottom_pct": 20,
            "crop_left_pct": 5,
            "crop_right_pct": 5,
        })
        self.assertIn("crop=w=", filter_text)
        self.assertIn("iw*(1-0.10000)", filter_text)
        self.assertIn("ih*(1-0.30000)", filter_text)
        self.assertIn("setsar=1", filter_text)

    def test_layout_settings_are_clamped_to_safe_ranges(self):
        settings = clipper._normalise_layout_settings({
            "crop_top_pct": 40,
            "crop_bottom_pct": 40,
            "crop_left_pct": 100,
            "crop_right_pct": 100,
            "focus_x": 300,
            "focus_y": -5,
        })
        self.assertAlmostEqual(settings["crop_top_pct"] + settings["crop_bottom_pct"], 80)
        self.assertAlmostEqual(settings["crop_left_pct"] + settings["crop_right_pct"], 80)
        self.assertEqual(settings["focus_x"], 100)
        self.assertEqual(settings["focus_y"], 0)

    def test_dual_regions_are_normalised_and_split_ratio_clamped(self):
        settings = clipper._normalise_layout_settings({
            "top_region": {"x": 0.9, "y": -0.4, "w": 0.8, "h": 0.9},
            "bottom_region": {"x": 0.1, "y": 0.2, "w": 0.7, "h": 0.6},
            "split_ratio_pct": 99,
        })
        self.assertAlmostEqual(settings["top_region"]["x"], 0.9)
        self.assertAlmostEqual(settings["top_region"]["y"], 0.0)
        self.assertAlmostEqual(settings["top_region"]["w"], 0.1)
        self.assertAlmostEqual(settings["top_region"]["h"], 0.9)
        self.assertEqual(settings["bottom_region"], {"x": 0.1, "y": 0.2, "w": 0.7, "h": 0.6})
        self.assertEqual(settings["split_ratio_pct"], 75)

    def test_region_panel_filter_crops_selected_region_and_fills_panel(self):
        filter_text = clipper._region_panel_filter(
            "0:v", {"x": 0.25, "y": 0.1, "w": 0.5, "h": 0.4}, 760, "top_panel"
        )
        self.assertIn("crop=w='max(2,trunc(iw*0.500000/2)*2)'", filter_text)
        self.assertIn("x='trunc(iw*0.250000/2)*2'", filter_text)
        self.assertIn("y='trunc(ih*0.100000/2)*2'", filter_text)
        self.assertIn("scale=1080:760:force_original_aspect_ratio=increase", filter_text)
        self.assertIn("crop=1080:760,setsar=1[top_panel]", filter_text)

class SourcePreviewTranscodeTests(unittest.TestCase):
    @unittest.skipUnless(
        os.path.isfile(clipper.FFMPEG) or __import__('shutil').which(clipper.FFMPEG),
        'FFmpeg is not installed in the test environment',
    )
    def test_source_preview_is_transcoded_to_ten_second_browser_mp4(self):
        import shutil
        import subprocess
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / 'source.mp4'
            downloaded = Path(temp_dir) / 'downloaded_section.mp4'
            output = Path(temp_dir) / 'source_preview.mp4'
            subprocess.run([
                clipper.FFMPEG, '-y', '-hide_banner', '-f', 'lavfi', '-i',
                'testsrc=size=640x360:rate=24', '-f', 'lavfi', '-i',
                'sine=frequency=440:sample_rate=48000', '-t', '12',
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(source),
            ], check=True, capture_output=True, text=True, timeout=60)
            shutil.copyfile(source, downloaded)
            with patch.object(clipper, 'download_section', return_value=str(downloaded)):
                result = clipper.create_source_preview(
                    'https://www.youtube.com/watch?v=syntheticpreview',
                    moment_seconds=6,
                    video_duration=12,
                    output_path=str(output),
                    preview_seconds=10,
                )
            self.assertEqual(result['start_seconds'], 1)
            self.assertEqual(result['end_seconds'], 11)
            self.assertTrue(output.is_file())
            probe = subprocess.run([
                clipper.FFPROBE, '-v', 'error', '-show_entries', 'format=duration',
                '-of', 'default=noprint_wrappers=1:nokey=1', str(output),
            ], check=True, capture_output=True, text=True, timeout=30)
            self.assertAlmostEqual(float(probe.stdout.strip()), 10.0, delta=0.1)
