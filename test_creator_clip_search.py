"""Cloud discovery fixtures that never contact a platform."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import creator_clip_search as discovery


class CreatorSearchTests(unittest.TestCase):
    def test_only_official_public_creative_commons_gaming_videos_become_leads(self):
        api = Mock()
        channel = discovery.CREATORS["Live Insaan"][0]
        api.channels().list().execute.return_value = {"items": [{
            "id": channel, "contentDetails": {"relatedPlaylists": {"uploads": "fixture"}}
        }]}
        seeds = (
            ("Allowed_001", channel, "20", "public", "creativeCommon"),
            ("Standard001", channel, "20", "public", "youtube"),
            ("WrongOwn001", "different", "20", "public", "creativeCommon"),
            ("Private_001", channel, "20", "private", "creativeCommon"),
            ("NotGames001", channel, "24", "public", "creativeCommon"),
        )
        api.playlistItems().list().execute.return_value = {"items": [
            {"contentDetails": {"videoId": key}} for key, *_ in seeds
        ]}
        api.videos().list().execute.return_value = {"items": [
            {"id": key, "snippet": {"title": key, "channelId": owner, "categoryId": category},
             "status": {"privacyStatus": privacy, "license": license_name}}
            for key, owner, category, privacy, license_name in seeds
        ]}
        result = discovery.youtube_leads(api, channel)
        self.assertEqual(result["checked"], 2)
        self.assertEqual([item["title"] for item in result["leads"]], ["Allowed_001"])
        self.assertNotIn("approved_for_public_upload", result["leads"][0])
        api.videos().insert.assert_not_called()

    def test_completed_gta_vi_broadcasts_are_ranked_by_total_views(self):
        api = Mock()
        channel = discovery.CREATORS["Mythpat"][0]
        api.channels().list().execute.return_value = {"items": [{
            "id": channel, "contentDetails": {"relatedPlaylists": {"uploads": "fixture"}}
        }]}
        fixtures = (
            ("StreamGTAVI", "GTA VI from Vice City", "40", True),
            ("StreamGTA06", "GTA6 Launch", "200", True),
            ("StreamGTA05", "GTA 5 racing", "300", True),
            ("StreamGTA60", "GTA 60 joke", "350", True),
            ("Video_GTAVI", "GTA VI walkthrough", "400", False),
        )
        api.playlistItems().list().execute.return_value = {"items": [
            {"contentDetails": {"videoId": key}} for key, *_ in fixtures
        ]}
        api.videos().list().execute.return_value = {"items": [
            {
                "id": key,
                "snippet": {"title": title, "channelId": channel, "categoryId": "20"},
                "status": {"privacyStatus": "public", "license": "youtube"},
                "statistics": {"viewCount": views},
                "liveStreamingDetails": {"actualEndTime": "2026-11-19T15:30:00Z"} if ended else {},
            }
            for key, title, views, ended in fixtures
        ]}
        result = discovery.youtube_leads(api, channel)
        self.assertEqual([stream["total_video_views"] for stream in result["gta_vi_livestreams"]], [200, 40])
        self.assertEqual(result["leads"], [])

    def test_reports_failed_provider_for_each_creator(self):
        with patch.object(discovery, "youtube_leads", side_effect=TimeoutError), patch.object(
            discovery, "commons_leads", return_value=[]
        ), patch.object(discovery, "archive_leads", return_value=[]):
            report = discovery.search(None)
        self.assertEqual(set(report), {
            "iShowSpeed", "Mythpat", "BeastBoyShub", "CarryMinati", "Techno Gamerz", "Live Insaan"
        })
        for checks in report.values():
            self.assertEqual(checks["YouTube"], {"status": "error", "error_type": "TimeoutError", "leads": []})
            self.assertEqual(checks["Wikimedia Commons"]["status"], "ok")

    def test_discovery_report_cannot_enter_the_upload_queue(self):
        with TemporaryDirectory() as directory, patch.dict(
            os.environ, {"GITHUB_STEP_SUMMARY": ""}
        ), redirect_stdout(io.StringIO()), patch.object(
            discovery, "Path", side_effect=lambda path: Path(directory) / path
        ), patch.object(discovery.youtube, "connect", return_value=(Mock(), None)), patch.object(
            discovery, "search", return_value={
                "CarryMinati": {"YouTube": {"status": "ok", "checked": 1, "leads": [
                    {"source_page": "https://www.youtube.com/watch?v=Allowed_001"}
                ]}}
            }
        ):
            discovery.main()
            report = Path(directory) / "creator_search_output" / "report.json"
            self.assertIn("Unverified leads", json.loads(report.read_text())["scope"])
            self.assertFalse((Path(directory) / "approved_sources.json").exists())


if __name__ == "__main__":
    unittest.main()
