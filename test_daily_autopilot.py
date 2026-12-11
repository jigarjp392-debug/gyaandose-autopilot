"""Synthetic integration checks. All HTTP responses are fixtures."""

from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import content_screen
import curated_short
import daily_autopilot as daily
import youtube_upload as youtube


def approval():
    return {
        "title": "Synthetic racing clip",
        "author": "Test author",
        "source_page": "https://archive.org/details/synthetic-racing-fixture",
        "download_url": "https://archive.org/download/synthetic-racing-fixture/test.mp4",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "permission_evidence": "Synthetic fixture only.",
        "approved_for_testing": True,
        "approved_for_private_upload": True,
        "made_for_kids": False,
        "permission_reviewed": True,
        "rights_verified": True,
        "language_verified": True,
        "game_publisher_rights_reviewed": True,
        "third_party_audio_reviewed": True,
        "commercial_use_permitted": True,
        "derivatives_permitted": True,
        "language": "en",
        "size_bytes": 3,
        "sha1": hashlib.sha1(b"abc").hexdigest(),
    }


def configuration(sources):
    return {"configuration_version": 1, "require_permission_review": True, "sources": sources}


def transcript():
    words = [
        {"start": 6 + index * 0.48, "end": 6.4 + index * 0.48, "word": word, "probability": 0.98}
        for index, word in enumerate("Oh my god that was an amazing clutch nice comeback wow yes".split())
    ]
    return {
        "language": "en", "language_probability": 0.99, "duration": 30,
        "speech_detected": True, "supported_language": True,
        "segments": [{"start": 6, "end": 12.5, "text": "Oh my god, amazing clutch, wow!", "words": words}],
    }


def git_cmd(directory, *args):
    return subprocess.run(
        ["git", "-C", str(directory), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_no_approved_source_does_not_render_or_contact_youtube(self):
        ledger = Mock()
        ledger.load.return_value = {"version": 1, "records": []}
        source = approval()
        source["rights_verified"] = False
        with patch.dict(os.environ, {"GITHUB_RUN_ID": "101"}), patch.object(
            daily, "render"
        ) as render, patch.object(youtube, "connect") as connect:
            result = daily.process(ledger, configuration([source]), "en", self.root, {}, False)

        self.assertEqual(result, "skipped_no_approved_footage")
        render.assert_not_called()
        connect.assert_not_called()
        ledger.persist.assert_not_called()

    def test_curated_queue_requires_reviewed_clip_details(self):
        source = approval()
        history = {"version": 1, "records": []}
        self.assertEqual(daily.approved_sources(configuration([source]), history, "curated", False), [])
        for bad_title in ["रुको", "{\\pos(1,2)}", "123"]:
            source["clip"] = {"kind": "gaming", "english_title": bad_title,
                              "start_seconds": 3, "end_seconds": 15}
            self.assertIsNone(curated_short.clip_details(source))
        source["clip"]["english_title"] = "Watch the Top Float"
        source["clip"]["kind"] = "experiment"
        self.assertEqual(daily.approved_sources(configuration([source]), history, "curated", False), [])
        source["clip"]["kind"] = "gaming"
        candidates = daily.approved_sources(configuration([source]), history, "curated", False)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(curated_short.metadata(candidates[0], source["clip"])["title"],
                         "Watch the Top Float")

    def test_gta_vi_queue_rejects_other_games_and_unlabeled_clips(self):
        history = {"version": 1, "records": []}
        source = approval()
        source["clip"] = {"kind": "gta", "english_title": "A Day in Vice City",
                          "start_seconds": 3, "end_seconds": 15}
        config = dict(configuration([source]), required_game=daily.SCHEDULED_GAME)
        for game in (None, "grand-theft-auto-v", "bgmi"):
            with self.subTest(game=game):
                source["clip"]["game"] = game
                self.assertEqual(daily.approved_sources(config, history, "curated", False), [])
        source["clip"]["game"] = daily.SCHEDULED_GAME
        candidates = daily.approved_sources(config, history, "curated", False)
        self.assertEqual([item["clip"] for item in candidates], [source["clip"]])

    def test_scheduled_clip_duration_includes_only_15_through_20_seconds(self):
        history = {"version": 1, "records": []}
        source = approval()
        source["clip"] = {"kind": "gta", "game": daily.SCHEDULED_GAME,
                          "english_title": "A Day in Vice City", "start_seconds": 3}
        config = dict(configuration([source]), required_game=daily.SCHEDULED_GAME,
                      required_clip_seconds=daily.SCHEDULED_CLIP_SECONDS)
        for duration, accepted in ((14.9, False), (15, True), (17.5, True), (20, True), (20.1, False)):
            with self.subTest(duration=duration):
                source["clip"]["end_seconds"] = 3 + duration
                result = daily.approved_sources(config, history, "curated", False)
                self.assertEqual(bool(result), accepted)

    def test_reaction_clipping_requires_public_approval_bound_to_source_hash(self):
        source = approval()
        source["clip"] = {"kind": "gta", "game": daily.SCHEDULED_GAME,
                          "english_title": "A Day in Vice City", "selection": "reactions"}
        source["approved_for_public_upload"] = True
        config = dict(configuration([source]), required_game=daily.SCHEDULED_GAME,
                      required_clip_seconds=daily.SCHEDULED_CLIP_SECONDS)
        history = {"records": []}
        self.assertFalse(daily.approved_sources(config, history, "curated", False, "public"))
        source["approved_for_automatic_clipping_sha1"] = source["sha1"]
        self.assertTrue(daily.approved_sources(config, history, "curated", False, "public"))
        source["clip"]["game"] = "grand-theft-auto-v"
        self.assertFalse(daily.approved_sources(config, history, "curated", False, "public"))

    def test_reaction_candidates_skip_failed_screen_and_stay_in_duration_bounds(self):
        source = approval()
        source["clip"] = {"kind": "gta", "game": daily.SCHEDULED_GAME,
                          "english_title": "A Day in Vice City", "selection": "reactions"}
        candidates = {"highlights": [
            {"start": 0, "end": 12}, {"start": 15, "end": 45}, {"start": 50, "end": 80}
        ]}
        daily.save_json(self.root / "transcription_output/transcript.json", transcript())
        daily.save_json(self.root / "highlight_output/highlights.json", candidates)

        def write_candidate(_footage, output, window):
            output.parent.mkdir(exist_ok=True)
            output.write_bytes(str(window["start_seconds"]).encode("ascii"))

        with patch.object(daily, "verified_download"), patch.object(
            daily, "probe", return_value=(None, None, 65.5)
        ), patch.object(daily, "run_stage") as stage, patch.object(
            daily, "render_curated", side_effect=write_candidate
        ) as render, patch.object(
            content_screen, "clear_for_publication", side_effect=[False, True]
        ) as screen:
            video, window, rejected = daily.pick_video(
                source, "curated", self.root, {"records": []}, screen_public=True
            )

        self.assertEqual([call.args[0] for call in stage.call_args_list], ["transcribe.py", "highlight.py"])
        self.assertEqual(screen.call_count, 2)
        self.assertEqual(video.read_bytes(), b"50")
        self.assertEqual(window["end_seconds"], 65.5)
        self.assertTrue(rejected)
        for call in render.call_args_list:
            cut = call.args[2]
            self.assertTrue(15 <= cut["end_seconds"] - cut["start_seconds"] <= 20)
        self.assertIn("#GTA6", curated_short.metadata(source, window)["description"])

    def test_download_rejects_bad_hash_size_and_redirect(self):
        source = approval()
        destination = self.root / "video"
        for data in [b"def", b"ab", b"abcd"]:
            with self.subTest(data=data), patch.object(daily, "build_opener") as opener:
                opener.return_value.open.return_value = io.BytesIO(data)
                with self.assertRaises(daily.PipelineError):
                    daily.verified_download(source, destination)
                self.assertFalse(destination.exists())
        request = daily.Request(source["download_url"])
        for url in ["http://archive.org/test", "https://archive.org.evil.invalid/test"]:
            with self.assertRaises(daily.PipelineError):
                daily.SourceRedirect().redirect_request(request, None, 302, "", {}, url)

    def test_curated_description_keeps_attribution_and_relevant_hashtags(self):
        source = approval()
        clip = {"kind": "gta", "english_title": "A Day in Vice City"}
        for configured, expected in [
            (None, "#GTA"),
            ("#GTAVI", "#GTAVI"),
            ("#SHORTS", "#GTA"),
            ("#GTA #Other", "#GTA"),
            ("#GTA\nInjected", "#GTA"),
        ]:
            with self.subTest(configured=configured):
                description = curated_short.metadata(
                    source, dict(clip, topic_hashtag=configured)
                )["description"]
                self.assertIn(f"\n#Shorts #Gaming {expected}\n", description)
                self.assertIn(source["source_page"], description)
                self.assertIn(source["license_url"], description)

    def public_source(self):
        source = approval()
        source["clip"] = {
            "kind": "gaming", "english_title": "That Turn Was Too Close",
            "start_seconds": 3, "end_seconds": 15,
        }
        source["approved_for_public_upload"] = True
        source["public_content_review"] = {
            "source_sha1": source["sha1"], "clip": dict(source["clip"]),
            "nudity": False, "violence": False, "uncertain": False,
        }
        return source

    def test_public_queue_requires_current_full_clip_review(self):
        source = self.public_source()
        history = {"version": 1, "records": []}
        candidates = daily.approved_sources(configuration([source]), history, "curated", False, "public")
        self.assertEqual([candidate["source_page"] for candidate in candidates], [source["source_page"]])
        source["clip"]["end_seconds"] += 1
        self.assertEqual(
            daily.approved_sources(configuration([source]), history, "curated", False, "public"),
            [],
        )
        self.assertEqual(len(daily.approved_sources(
            configuration([source]), history, "curated", False, "private"
        )), 1)

    def test_public_screen_blocks_unsafe_inconclusive_and_failed_results(self):
        video = self.root / "fixture.mp4"
        video.write_bytes(b"synthetic")
        clear = {"nudity": False, "violence": False, "uncertain": False}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fixture"}), patch.object(
            content_screen.requests, "post"
        ) as post:
            response = post.return_value
            response.status_code = 200
            for verdict, expected in [
                (clear, True),
                (dict(clear, nudity=True), False),
                (dict(clear, violence=True), False),
                (dict(clear, uncertain=True), False),
                (dict(clear, violence=0), False),
                ({"nudity": False, "violence": False}, False),
            ]:
                with self.subTest(verdict=verdict):
                    response.json.return_value = {"candidates": [{
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": json.dumps(verdict)}]},
                    }]}
                    self.assertIs(content_screen.clear_for_publication(video), expected)
            self.assertEqual(post.call_args.kwargs["json"]["contents"][0]["parts"][0][
                "videoMetadata"
            ]["fps"], 8)
            response.json.return_value = {"promptFeedback": {"blockReason": "SAFETY"}}
            self.assertFalse(content_screen.clear_for_publication(video))
            response.status_code = 503
            with self.assertRaisesRegex(RuntimeError, "screening"):
                content_screen.clear_for_publication(video)

    def test_blocked_public_screen_never_reserves_or_connects(self):
        video = self.root / "fixture.mp4"
        video.write_bytes(b"synthetic")
        ledger = Mock()
        ledger.load.return_value = {"version": 1, "records": []}
        with patch.dict(os.environ, {"GITHUB_RUN_ID": "104"}), patch.object(
            daily, "render", return_value=video
        ), patch.object(content_screen, "clear_for_publication", return_value=False), patch.object(
            youtube, "connect"
        ) as connect:
            self.assertEqual(daily.process(
                ledger, configuration([self.public_source()]), "curated",
                self.root, {}, False, "public",
            ), "skipped_content_screen")
        ledger.persist.assert_not_called()
        connect.assert_not_called()

    def test_cleared_public_clip_verifies_upload_and_records_url(self):
        repository = self.setup_git_state()
        video = self.root / "fixture.mp4"
        video.write_bytes(b"synthetic")
        report = {}
        with patch.dict(os.environ, {"GITHUB_RUN_ID": "105"}), patch.object(
            daily, "render", return_value=video
        ), patch.object(content_screen, "clear_for_publication", return_value=True), patch.object(
            youtube, "connect"
        ), patch.object(youtube, "upload_public", return_value="Synthetic01") as upload:
            with daily.Ledger(repository, self.root / "state") as ledger:
                self.assertEqual(daily.process(
                    ledger, configuration([self.public_source()]), "curated",
                    self.root, report, False, "public",
                ), "uploaded_public")
                self.assertEqual(ledger.load()["records"][0]["status"], "uploaded_public")
        self.assertEqual(upload.call_args.args[2]["status"]["privacyStatus"], "public")
        self.assertEqual(report["video_url"], "https://youtube.com/shorts/Synthetic01")

    def test_language_confidence_and_speech_gates(self):
        data = transcript()
        self.assertTrue(daily.ready_transcript(data, "en"))
        self.assertFalse(daily.ready_transcript(data, "hi"))
        self.assertFalse(daily.ready_transcript(dict(data, language_probability=0.69), "en"))
        self.assertFalse(daily.ready_transcript(dict(data, segments=[]), "en"))

    def test_verified_synthetic_media_through_highlights_editor_and_metadata(self):
        fixture = self.root / "fixture.mp4"
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30",
                "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000",
                "-t", "30", "-c:v", "libx264", "-c:a", "aac", str(fixture),
            ],
            check=True,
        )
        data = fixture.read_bytes()
        source = dict(approval(), size_bytes=len(data), sha1=hashlib.sha1(data).hexdigest())
        work = self.root / "pipeline"
        work.mkdir()

        run_stage = daily.run_stage

        def synthetic_stage(name, directory, extra_env=None):
            if name == "transcribe.py":
                self.fake_whisper(directory)
            elif name == "metadata_generator.py":
                with patch.dict(os.environ, extra_env):
                    self.fake_gemini(directory)
            else:
                run_stage(name, directory, extra_env)

        with patch.object(daily, "build_opener") as opener, patch.object(
            daily, "run_stage", side_effect=synthetic_stage
        ), patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}):
            opener.return_value.open.return_value = io.BytesIO(data)
            output = daily.render(source, "en", work)
            self.assertTrue(output.is_file())
            metadata = daily.gemini_metadata(work)

        self.assertEqual(metadata["generation_method"], "Gemini AI")
        self.assertIn(source["source_page"], metadata["description"])
        self.assertTrue((work / "shorts_output/subtitles.ass").is_file())
        self.assertEqual(daily.probe(output)[0]["height"], 1920)

    def fake_whisper(self, directory):
        data = transcript()
        first = data["segments"][0]
        words = [SimpleNamespace(**word) for word in first["words"]]
        segment = SimpleNamespace(**dict(first, words=words))
        info = SimpleNamespace(language="en", language_probability=0.99, duration=30)
        model = Mock()
        model.transcribe.return_value = iter([segment]), info
        whisper = SimpleNamespace(WhisperModel=Mock(return_value=model))
        spec = importlib.util.spec_from_file_location(
            "synthetic_transcriber", daily.ROOT / "transcribe.py"
        )
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"faster_whisper": whisper}), patch("pathlib.Path.mkdir"):
            spec.loader.exec_module(module)

        module.SOURCE = directory / "download_output/source_video.webm"
        module.OUTPUT = directory / "transcription_output"
        module.OUTPUT.mkdir()
        module.AUDIO = module.OUTPUT / "source_audio.wav"
        with redirect_stdout(io.StringIO()):
            module.extract_audio()
            module.transcribe_audio()
        self.assertGreater(module.AUDIO.stat().st_size, 0)
        model.transcribe.assert_called_once()

    def fake_gemini(self, directory):
        spec = importlib.util.spec_from_file_location(
            "synthetic_metadata_generator", daily.ROOT / "metadata_generator.py"
        )
        module = importlib.util.module_from_spec(spec)
        with patch("pathlib.Path.mkdir"):
            spec.loader.exec_module(module)

        generated = {
            "title": "Synthetic racing reaction",
            "description": "A gaming highlight with an original reaction.",
            "hashtags": ["Racing", "Gaming", "Shorts"],
            "tags": ["racing", "gaming", "reaction", "highlight", "shorts"],
        }
        module.SOURCE = directory / "download_output/source_metadata.json"
        module.TRANSCRIPT = directory / "transcription_output/transcript.json"
        module.SHORT = directory / "shorts_output/short_metadata.json"
        module.OUTPUT = directory / "metadata_output"
        module.OUTPUT.mkdir()
        response = {"candidates": [{"content": {"parts": [{"text": json.dumps(generated)}]}}]}
        with patch.object(module, "urlopen_with_retry", return_value=io.BytesIO(
            json.dumps(response).encode()
        )), redirect_stdout(io.StringIO()):
            module.main()

    def setup_git_state(self):
        origin = self.root / "origin.git"
        origin.mkdir()
        git_cmd(origin, "init", "--bare")
        repository = self.root / "repo"
        repository.mkdir()
        git_cmd(repository, "init")
        git_cmd(repository, "config", "user.name", "Synthetic")
        git_cmd(repository, "config", "user.email", "synthetic@example.invalid")
        daily.save_json(repository / daily.STATE_PATH, {"version": 1, "records": []})
        git_cmd(repository, "add", daily.STATE_PATH)
        git_cmd(repository, "commit", "-m", "Synthetic initial state")
        git_cmd(repository, "remote", "add", "origin", str(origin))
        git_cmd(repository, "push", "origin", "HEAD:refs/heads/" + daily.STATE_BRANCH)
        return repository

    def test_ambiguous_upload_persists_and_blocks_next_run(self):
        repository = self.setup_git_state()
        video = self.root / "synthetic.mp4"
        video.write_bytes(b"fixture uploaded only to a mock")
        config = configuration([approval()])
        metadata = {"title": "Fixture", "description": "Synthetic", "tags": ["test"]}
        report = {}
        with patch.object(daily, "render", return_value=video), patch.object(
            daily, "gemini_metadata", return_value=metadata
        ), patch.object(youtube, "connect"), patch.object(youtube, "upload_private") as upload:
            def timeout_after_send(*args):
                stored = git_cmd(repository, "ls-remote", "origin", daily.STATE_BRANCH)
                commit = stored.split()[0]
                state = json.loads(git_cmd(repository, "show", f"{commit}:{daily.STATE_PATH}"))
                self.assertEqual(state["records"][0]["status"], "upload_pending")
                self.assertEqual(args[2]["status"]["privacyStatus"], "private")
                raise TimeoutError("Synthetic lost response")

            upload.side_effect = timeout_after_send
            first = self.root / "first"
            first.mkdir()
            with patch.dict(os.environ, {"GITHUB_RUN_ID": "201"}), daily.Ledger(
                repository, first / "state"
            ) as ledger, self.assertRaisesRegex(daily.PipelineError, "outcome unconfirmed"):
                daily.process(ledger, config, "en", first, report, False)

            second = self.root / "second"
            second.mkdir()
            with patch.dict(os.environ, {"GITHUB_RUN_ID": "202"}), daily.Ledger(
                repository, second / "state"
            ) as ledger:
                result = daily.process(ledger, config, "en", second, {}, False)

        self.assertEqual(report["status"], "upload_outcome_unconfirmed")
        self.assertEqual(result, "skipped_no_approved_footage")
        upload.assert_called_once()

    def test_private_success_persists_and_rerun_skips(self):
        repository = self.setup_git_state()
        video = self.root / "synthetic.mp4"
        video.write_bytes(b"synthetic")
        config = configuration([approval()])
        metadata = {"title": "Fixture", "description": "Synthetic", "tags": ["test"]}
        with patch.dict(os.environ, {"GITHUB_RUN_ID": "204"}), patch.object(
            daily, "render", return_value=video
        ) as render, patch.object(
            daily, "gemini_metadata", return_value=metadata
        ), patch.object(youtube, "connect"), patch.object(youtube, "upload_private") as upload:
            with daily.Ledger(repository, self.root / "state") as ledger:
                result = daily.process(ledger, config, "en", self.root, {}, False)
                self.assertEqual(result, "uploaded_private")
            with daily.Ledger(repository, self.root / "fresh-state") as ledger:
                self.assertEqual(ledger.load()["records"][0]["status"], "uploaded_private")
                self.assertEqual(
                    daily.process(ledger, config, "en", self.root, {}, False),
                    "skipped_run_already_reserved",
                )
        render.assert_called_once()
        upload.assert_called_once()

    def test_reservation_failure_prevents_upload(self):
        ledger = Mock()
        ledger.load.return_value = {"version": 1, "records": []}
        ledger.persist.side_effect = daily.PipelineError("Synthetic branch write denied")
        video = self.root / "synthetic.mp4"
        video.write_bytes(b"synthetic")
        metadata = {"title": "Fixture", "description": "Synthetic", "tags": ["test"]}
        with patch.dict(os.environ, {"GITHUB_RUN_ID": "203"}), patch.object(
            daily, "render", return_value=video
        ), patch.object(
            daily, "gemini_metadata", return_value=metadata
        ), patch.object(youtube, "connect"), patch.object(youtube, "upload_private") as upload:
            with self.assertRaisesRegex(daily.PipelineError, "write denied"):
                daily.process(ledger, configuration([approval()]), "en", self.root, {}, False)
        upload.assert_not_called()

    def test_scope_verification_before_channel_lookup(self):
        from google.oauth2.credentials import Credentials

        channel = "UC" + "A" * 22
        env = {
            "YOUTUBE_CHANNEL_ID": channel,
            "YOUTUBE_CLIENT_ID": "fake-client",
            "YOUTUBE_CLIENT_SECRET": "fake-secret",
            "YOUTUBE_REFRESH_TOKEN": "fake-refresh-token",
        }
        api = Mock()
        api.channels().list().execute.return_value = {"items": [{"id": channel}]}

        def refresh(credentials, request):
            credentials.token = "fake-access-token"
            credentials._granted_scopes = sorted(youtube.SCOPES)

        with patch.dict(os.environ, env), patch(
            "googleapiclient.discovery.build", return_value=api
        ) as build, patch.object(Credentials, "refresh", autospec=True) as oauth:
            with self.assertRaisesRegex(RuntimeError, "both YouTube scopes"):
                youtube.connect()
            build.assert_not_called()
            oauth.side_effect = refresh
            self.assertEqual(youtube.connect(), (api, channel))
        api.channels().list.assert_called_with(part="id", mine=True, maxResults=50)
        api.videos.assert_not_called()

    def test_competing_ledger_push_is_rejected(self):
        repository = self.setup_git_state()
        with daily.Ledger(repository, self.root / "state-one") as first, daily.Ledger(
            repository, self.root / "state-two"
        ) as second:
            first.persist(dict(first.load(), synthetic_revision=1), "First synthetic writer")
            with self.assertRaisesRegex(daily.PipelineError, r"\(push\)"):
                second.persist(dict(second.load(), synthetic_revision=2), "Second synthetic writer")

    def test_channel_match_and_private_resumable_request(self):
        import httplib2
        from googleapiclient.discovery import build

        channel = "UC" + "A" * 22
        youtube.verify_destination({"items": [{"id": channel}]}, channel)
        for response in [{}, {"items": [{"id": "other"}]}, {"items": [{"id": channel}], "nextPageToken": "x"}]:
            with self.assertRaisesRegex(RuntimeError, "does not match"):
                youtube.verify_destination(response, channel)

        http = Mock()
        http.request.side_effect = [
            (httplib2.Response({
                "status": "200", "location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=fixture"
            }), b""),
            (httplib2.Response({"status": "201"}), json.dumps({
                "id": "Synthetic01", "snippet": {"channelId": channel}, "status": {"privacyStatus": "private"}
            }).encode()),
        ]
        api = build("youtube", "v3", http=youtube.TokenTransport(http, "fake-token"))
        path = self.root / "short.mp4"
        path.write_bytes(b"fixture")
        body = youtube.upload_body({"title": "Fixture", "description": "Test", "tags": ["test"]}, "GD-test", False)
        youtube.upload_private((api, channel), path, body)
        first, second = http.request.call_args_list
        self.assertEqual(first.kwargs["method"], "POST")
        self.assertIn("notifySubscribers=false", first.args[0])
        self.assertEqual(json.loads(first.kwargs["body"])["status"]["privacyStatus"], "private")
        self.assertEqual(second.kwargs["method"], "PUT")
        self.assertEqual(second.kwargs["headers"]["Authorization"], "Bearer fake-token")

        http.request.side_effect = [
            (httplib2.Response({
                "status": "200", "location": "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=public"
            }), b""),
            (httplib2.Response({"status": "201"}), json.dumps({
                "id": "Synthetic01", "snippet": {"channelId": channel}, "status": {"privacyStatus": "private"}
            }).encode()),
        ]
        body["status"]["privacyStatus"] = "public"
        with self.assertRaisesRegex(RuntimeError, "did not confirm"):
            youtube.upload_public((api, channel), path, body)


if __name__ == "__main__":
    unittest.main()
