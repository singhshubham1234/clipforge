import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app.app)

    def test_health_endpoint(self):
        response = self.client.get('/api/health')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['ok'])

    def test_frontend_is_served(self):
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('ClipForge AI', response.text)
        self.assertIn('Generate clips', response.text)
        self.assertIn('source-preview-next', response.text)
        self.assertIn('source-preview-player', response.text)
        self.assertIn('source-preview-open-editor', response.text)
        self.assertIn('Generate 10-sec preview', response.text)

    def test_default_config_includes_manual_layout_and_audio_sync(self):
        defaults = app._default_config()
        self.assertIn('crop_top_pct', defaults['layout_settings'])
        self.assertIn('crop_bottom_pct', defaults['layout_settings'])
        self.assertIn('top_region', defaults['layout_settings'])
        self.assertIn('bottom_region', defaults['layout_settings'])
        self.assertEqual(defaults['layout_settings']['split_ratio_pct'], 45)
        self.assertEqual(defaults['audio_sync']['offset_ms'], -2000)

    def test_invalid_non_youtube_url_is_rejected(self):
        response = self.client.post('/api/jobs', json={'urls': ['https://example.com/video.mp4'], 'settings': {}})
        self.assertEqual(response.status_code, 422)

    def test_manual_source_url_is_accepted_for_queueing(self):
        with patch.object(app.jobs, 'create', return_value={'id': 'test-job', 'status': 'queued'}) as create:
            response = self.client.post('/api/jobs', json={
                'urls': ['https://www.youtube.com/watch?v=abc123'],
                'settings': {'num_clips': 1, 'clip_duration_seconds': 30,
                             'platforms': {'youtube_shorts': True}},
            })
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()['id'], 'test-job')
        create.assert_called_once()


    def test_source_preview_rejects_non_youtube_url(self):
        response = self.client.post('/api/source-preview', json={
            'url': 'https://example.com/video.mp4', 'sample_index': 0
        })
        self.assertEqual(response.status_code, 422)

    def test_source_preview_downloads_and_serves_selected_ten_second_sample(self):
        url = 'https://www.youtube.com/watch?v=previewtest123'
        moments = [
            {'timestamp': '02:00', 'seconds': 120, 'likes': 50, 'note': 'Highlight one'},
            {'timestamp': '05:00', 'seconds': 300, 'likes': 30, 'note': 'Highlight two'},
        ]
        created_paths = []
        def fake_preview(**kwargs):
            Path(kwargs['output_path']).write_bytes(b'fake-mp4-preview')
            created_paths.append(Path(kwargs['output_path']))
            return {'path': kwargs['output_path'], 'start_seconds': 115, 'end_seconds': 125, 'duration_seconds': 10}

        app._PREVIEW_ANALYSIS_CACHE.pop(url, None)
        try:
            with patch.object(app.clipper, 'find_top_viral_moments', return_value=(moments, 'Test Video', 'Test Channel', {'duration': 600})) as analyse, \
                 patch.object(app.clipper, 'create_source_preview', side_effect=fake_preview) as download:
                response = self.client.post('/api/source-preview', json={'url': url, 'sample_index': 1})
                self.assertEqual(response.status_code, 200)
                payload = response.json()
                self.assertEqual(payload['title'], 'Test Video')
                self.assertEqual(payload['sample_index'], 1)
                self.assertEqual(payload['highlight_timestamp'], '05:00')
                self.assertEqual(payload['start_seconds'], 115)
                self.assertEqual(payload['end_seconds'], 125)
                analyse.assert_called_once()
                download.assert_called_once()
                media = self.client.get(payload['preview_url'])
                self.assertEqual(media.status_code, 200)
                self.assertEqual(media.content, b'fake-mp4-preview')
        finally:
            app._PREVIEW_ANALYSIS_CACHE.pop(url, None)
            for file in created_paths:
                try: file.unlink()
                except OSError: pass

    def test_system_endpoint_returns_dependency_checks(self):
        response = self.client.get('/api/system')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn('ffmpeg', payload)
        self.assertIn('whisper', payload)
        self.assertIn('yt_dlp', payload)


if __name__ == '__main__':
    unittest.main()
