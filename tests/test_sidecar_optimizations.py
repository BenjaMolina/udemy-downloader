import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from udemy_downloader.Session import HttpStatusError, Session
from udemy_downloader.Udemy import Udemy, build_drm_quality_candidates


def _make_stub_udemy(**attrs):
    """Create a bare Udemy instance without invoking filesystem/logger side effects."""
    obj = object.__new__(Udemy)
    obj.logger = logging.getLogger("test-udemy")
    obj.load_from_file = False
    obj.course_url = "https://www.udemy.com/course/my-course-slug/learn/"
    obj.course_id_override = None
    obj.lecture_id_filter = None
    obj.course_id = None
    obj.portal_name = "www"
    obj.course_title = None
    obj.course_slug = None
    obj.course_data = None
    obj.quality = 1080
    obj.home_dir = Path(tempfile.gettempdir())
    obj.session = MagicMock()
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


class TestBuildDrmQualityCandidates(unittest.TestCase):
    def test_defaults_to_highest_with_descending_fallbacks(self):
        sources = [
            {"height": "720", "format_id": "v720,a1"},
            {"height": "1440", "format_id": "v1440,a1"},
            {"height": "1080", "format_id": "v1080,a1"},
        ]
        result = build_drm_quality_candidates(sources, None)
        self.assertEqual([s["height"] for s in result], ["1440", "1080", "720"])

    def test_selects_target_quality_and_lower_fallbacks_only(self):
        sources = [
            {"height": "480", "format_id": "v480,a1"},
            {"height": "720", "format_id": "v720,a1"},
            {"height": "1080", "format_id": "v1080,a1"},
            {"height": "1440", "format_id": "v1440,a1"},
        ]
        result = build_drm_quality_candidates(sources, 1080)
        self.assertEqual([s["height"] for s in result], ["1080", "720", "480"])

    def test_tie_break_prefers_lower_resolution(self):
        sources = [
            {"height": "1440", "format_id": "v1440,a1"},
            {"height": "720", "format_id": "v720,a1"},
        ]
        result = build_drm_quality_candidates(sources, 1080)
        self.assertEqual([s["height"] for s in result], ["720"])

    def test_empty_sources_returns_empty_list(self):
        self.assertEqual(build_drm_quality_candidates([], 1080), [])


class TestSessionPostErrorLogging(unittest.TestCase):
    def test_raises_http_status_error_and_logs_body_at_error_level(self):
        session = object.__new__(Session)
        fake_response = MagicMock()
        fake_response.ok = False
        fake_response.status_code = 403
        fake_response.reason = "Forbidden"
        fake_response.text = '{"detail": "HDCP / L1 required"}'
        session._session = MagicMock()
        session._session.post.return_value = fake_response

        with self.assertLogs("udemy-downloader", level="ERROR") as logs:
            with self.assertRaises(HttpStatusError) as ctx:
                session._post("https://example.test/license", b"challenge")

        self.assertEqual(ctx.exception.status_code, 403)
        self.assertIn("HDCP / L1 required", ctx.exception.body)
        self.assertTrue(any("HDCP / L1 required" in line for line in logs.output))


class TestSingleLectureFastPath(unittest.TestCase):
    def test_get_course_info_skips_api_when_course_id_supplied(self):
        udemy = _make_stub_udemy(course_id_override=6196311)
        udemy.extract_course_info = MagicMock()

        udemy.get_course_info()

        udemy.extract_course_info.assert_not_called()
        self.assertEqual(udemy.course_id, 6196311)
        self.assertEqual(udemy.portal_name, "www")
        self.assertEqual(udemy.course_slug, "my-course-slug")

    def test_get_course_content_fetches_single_lecture_when_filtered(self):
        udemy = _make_stub_udemy(course_id=6196311, lecture_id_filter=57717697)
        udemy.extract_course_content = MagicMock()
        fake_resp = MagicMock()
        fake_resp.ok = True
        fake_resp.json.return_value = {
            "id": 57717697,
            "title": "What are Integration Patterns",
            "asset": {"asset_type": "Video", "media_sources": []},
        }
        udemy.session._get.return_value = fake_resp

        udemy.get_course_content()

        udemy.extract_course_content.assert_not_called()
        self.assertEqual(len(udemy.course_data["results"]), 1)
        entry = udemy.course_data["results"][0]
        self.assertEqual(entry["_class"], "lecture")
        self.assertEqual(entry["id"], 57717697)
        self.assertEqual(entry["object_index"], 1)

    def test_get_course_content_falls_back_when_single_lecture_request_fails(self):
        udemy = _make_stub_udemy(course_id=6196311, lecture_id_filter=57717697)
        fake_resp = MagicMock()
        fake_resp.ok = False
        fake_resp.status_code = 404
        udemy.session._get.return_value = fake_resp
        udemy.extract_course_content = MagicMock(
            return_value={"results": [{"_class": "lecture", "id": 57717697}]}
        )

        udemy.get_course_content()

        udemy.extract_course_content.assert_called_once()
        self.assertEqual(len(udemy.course_data["results"]), 1)


class TestDrmLicense403Fallback(unittest.TestCase):
    def test_falls_back_to_lower_quality_and_cleans_encrypted_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            chapter_dir = Path(tmp)
            manifest = chapter_dir / "manifest.mpd"
            manifest.write_text("<MPD/>", encoding="utf-8")
            lecture_path = chapter_dir / "01 - Test.mov"
            enc_vid = chapter_dir / "57717697.encrypted.mp4"
            enc_aud = chapter_dir / "57717697.encrypted.m4a"

            udemy = _make_stub_udemy(quality=1080)
            calls = []

            def fake_handle_segments(
                url, format_id, lecture_id, title, out_path, cdir, cleanup_manifest=True
            ):
                calls.append((format_id, cleanup_manifest, enc_vid.exists(), manifest.exists()))
                if format_id == "v1080,a1":
                    enc_vid.write_bytes(b"encrypted-1080")
                    enc_aud.write_bytes(b"encrypted-audio")
                    return "license_403"
                return True

            udemy.handle_segments = MagicMock(side_effect=fake_handle_segments)

            lecture = {
                "id": 57717697,
                "lecture_title": "What are Integration Patterns",
                "is_encrypted": True,
                "video_sources": [
                    {
                        "height": "1080",
                        "format_id": "v1080,a1",
                        "download_url": f"file://{manifest}",
                    },
                    {
                        "height": "720",
                        "format_id": "v720,a1",
                        "download_url": f"file://{manifest}",
                    },
                ],
            }

            ok = udemy.process_lecture(lecture, lecture_path, chapter_dir)

            self.assertTrue(ok)
            self.assertEqual(len(calls), 2)
            # First attempt: 1080p, manifest kept alive for fallback
            self.assertEqual(calls[0], ("v1080,a1", False, False, True))
            # Second attempt: 720p, encrypted remnants cleared before retry, manifest still present
            self.assertEqual(calls[1], ("v720,a1", False, False, True))
            # Manifest cleaned up once fallback loop finishes
            self.assertFalse(manifest.exists())

    def test_does_not_fallback_on_non_403_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            chapter_dir = Path(tmp)
            udemy = _make_stub_udemy(quality=1080)
            udemy.handle_segments = MagicMock(return_value=False)

            lecture = {
                "id": 99,
                "lecture_title": "Test",
                "is_encrypted": True,
                "video_sources": [
                    {"height": "1080", "format_id": "v1080,a1", "download_url": "https://x/m.mpd"},
                    {"height": "720", "format_id": "v720,a1", "download_url": "https://x/m.mpd"},
                ],
            }

            ok = udemy.process_lecture(lecture, chapter_dir / "out.mov", chapter_dir)

            self.assertFalse(ok)
            self.assertEqual(udemy.handle_segments.call_count, 1)


if __name__ == "__main__":
    unittest.main()
