"""Run the approved-source pipeline in an isolated directory."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import content_screen
import curated_short
import source_registry as registry
import youtube_upload as youtube

ROOT = Path(__file__).resolve().parent
STATE_BRANCH = "gyaandose-upload-state"
STATE_PATH = "source_history.json"
MAX_BYTES = 100 * 1024 * 1024
SCHEDULED_GAME = "grand-theft-auto-vi"
SCHEDULED_CLIP_SECONDS = (25, 30)
SLOTS = {"30 6 * * *", "30 11 * * *", "30 15 * * *"}
SAFE_MEDIA_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT", "HF_HOME")


class PipelineError(RuntimeError):
    pass


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def git(directory, *args):
    result = subprocess.run(
        ["git", "-C", str(directory), *args], capture_output=True, text=True, timeout=90
    )
    if result.returncode:
        raise PipelineError(f"Upload state Git operation failed ({args[0]}).")
    return result.stdout.strip()


class Ledger:
    def __init__(self, repository, directory, preview=False):
        self.repository = repository
        self.directory = directory
        self.preview = preview
        self.path = repository / STATE_PATH

    def __enter__(self):
        if not self.preview:
            git(self.repository, "fetch", "--no-tags", "origin", "refs/heads/" + STATE_BRANCH)
            git(self.repository, "worktree", "add", "--detach", str(self.directory), "FETCH_HEAD")
            self.path = self.directory / STATE_PATH
        return self

    def __exit__(self, *_):
        if not self.preview:
            git(self.repository, "worktree", "remove", "--force", str(self.directory))

    def load(self):
        data = read_json(self.path)
        if (
            data.get("version") != 1
            or not isinstance(data.get("records"), list)
            or any(
                not isinstance(record, dict)
                or not re.fullmatch(r"[a-f0-9]{64}", str(record.get("source_id", "")))
                or not re.fullmatch(r"[a-f0-9]{40}", str(record.get("source_sha1", "")))
                or not registry.normalize_url(record.get("source_page", ""))
                or not re.fullmatch(r"[a-f0-9]{64}", str(record.get("video_sha256", "")))
                or record.get("status") not in {
                    "rendered", "upload_pending", "uploaded_private", "uploaded_public"
                }
                for record in data["records"]
            )
        ):
            raise PipelineError("Upload state is malformed.")
        return data

    def persist(self, data, message):
        save_json(self.path, data)
        git(self.directory, "add", "--", STATE_PATH)
        git(
            self.directory, "-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-m", message, "--", STATE_PATH
        )
        # A competing writer advances the remote branch and this push fails.
        # Upload is allowed only after Git acknowledges the reservation push.
        git(self.directory, "push", "origin", "HEAD:refs/heads/" + STATE_BRANCH)


def public_review_matches(source):
    clip = curated_short.clip_details(source)
    review = source.get("public_content_review")
    return (
        clip is not None
        and source.get("approved_for_public_upload") is True
        and isinstance(review, dict)
        and review.get("source_sha1") == registry.source_hash(source)
        and review.get("clip") == clip
        and all(review.get(flag) is False for flag in content_screen.FLAGS)
    )


def automatic_clip(source):
    clip = curated_short.clip_details(source, allow_reactions=True)
    if (
        clip is not None and clip.get("selection") == "reactions"
        and clip.get("kind") == "gta" and clip.get("game") == SCHEDULED_GAME
    ):
        return clip
    return None


def approved_sources(config, history, language, preview, visibility="private"):
    if (
        config.get("configuration_version") != 1
        or config.get("require_permission_review") is not True
        or not isinstance(config.get("sources"), list)
    ):
        raise PipelineError("Approved source registry is malformed.")

    required_game = config.get("required_game")
    required_duration = config.get("required_clip_seconds")
    sources = [
        source for source in config["sources"]
        if isinstance(source, dict)
        and (
            preview or (
                (
                    public_review_matches(source)
                    or (
                        language == "curated"
                        and automatic_clip(source) is not None
                        and source.get("approved_for_public_upload") is True
                        and source.get("approved_for_automatic_clipping_sha1") == registry.source_hash(source)
                    )
                ) if visibility == "public"
                else source.get("approved_for_private_upload") is True
            )
        )
        and (
            language != "curated"
            and required_game is None and required_duration is None
            or (
                (clip := curated_short.clip_details(source) or (
                    automatic_clip(source) if language == "curated" else None
                )) is not None
                and (required_game is None or clip.get("game") == required_game)
                and (
                    required_duration is None
                    or clip.get("selection") == "reactions"
                    or required_duration[0] <= clip["end_seconds"] - clip["start_seconds"] <= required_duration[1]
                )
            )
        )
        and type(source.get("size_bytes")) is int
        and 0 < source["size_bytes"] <= MAX_BYTES
    ]
    candidates, _ = registry.select_sources(sources, history)
    if language == "curated":
        return candidates
    return [
        source for source in candidates
        if ("en" if source["language"].lower() in {"en", "english"} else "hi") == language
    ]


def safe_url(url, *, archive_redirects=False):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    allowed = host in {"archive.org", "upload.wikimedia.org"}
    if archive_redirects and host.endswith(".archive.org"):
        allowed = True
    return (
        parsed.scheme == "https" and allowed and parsed.port in (None, 443)
        and parsed.username is None and parsed.password is None
        and not parsed.fragment
    )


class SourceRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        archive = urlsplit(req.full_url).hostname
        if not safe_url(newurl, archive_redirects=archive != "upload.wikimedia.org"):
            raise PipelineError("The download redirect is outside the approved hosts.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def verified_download(source, destination):
    if not safe_url(source["download_url"]):
        raise PipelineError("The approved entry requires a supported HTTPS download URL.")

    request = Request(
        source["download_url"],
        headers={"User-Agent": "GyaanDoseAutopilot/1.0 (github.com/jigarjp392-debug/gyaandose-autopilot)"},
    )
    sha1 = hashlib.sha1()
    count = 0
    deadline = time.monotonic() + 240
    try:
        with build_opener(SourceRedirect()).open(request, timeout=30) as response:
            with destination.open("xb") as file:
                while chunk := response.read1(1024 * 1024):
                    count += len(chunk)
                    if count > source["size_bytes"] or time.monotonic() > deadline:
                        raise PipelineError("Download exceeded its approved size or time limit.")
                    sha1.update(chunk)
                    file.write(chunk)
        if count != source["size_bytes"] or sha1.hexdigest() != registry.source_hash(source):
            raise PipelineError("Source size or SHA-1 did not match the approved entry.")
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def media_env():
    return {name: os.environ[name] for name in SAFE_MEDIA_ENV if name in os.environ}


def run_stage(name, directory, extra_env=None):
    result = subprocess.run(
        [sys.executable, str(ROOT / name)],
        cwd=directory,
        env=media_env() | (extra_env or {}),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=900,
    )
    if result.returncode:
        raise PipelineError(f"{name} failed. Check the corresponding standalone workflow.")


def probe(path):
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-protocol_whitelist", "file",
            "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
            "-show_streams", "-show_format", "-of", "json", str(path),
        ],
        capture_output=True, text=True, env=media_env(), check=True, timeout=45,
    )
    data = json.loads(result.stdout)
    video = next(
        (s for s in data["streams"] if s["codec_type"] == "video"
         and not s.get("disposition", {}).get("attached_pic")), {}
    )
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), {})
    duration = float(data["format"]["duration"])
    if not video or not audio or not math.isfinite(duration):
        raise PipelineError("Footage must contain valid video and audio streams.")
    return video, audio, duration


def ready_transcript(transcript, language):
    if transcript["language"] != language or not transcript["speech_detected"]:
        return False
    if not 0.70 <= transcript["language_probability"] <= 1:
        return False
    return sum(segment["end"] - segment["start"] for segment in transcript["segments"]) >= 5


def render(source, language, directory):
    input_dir = directory / "download_output"
    input_dir.mkdir()
    footage = input_dir / "source_video.webm"
    verified_download(source, footage)
    _, _, duration = probe(footage)
    clip = curated_short.clip_details(source) if language == "curated" else None
    if clip:
        if clip["end_seconds"] > duration:
            raise PipelineError("Approved cut extends past the end of the footage.")
        output = directory / "shorts_output/curated_short.mp4"
        render_curated(footage, output, clip)
        return output

    if not 20 <= duration <= 600:
        raise PipelineError("Approved source video must be 20 seconds to 10 minutes.")

    save_json(input_dir / "source_metadata.json", source)
    run_stage("transcribe.py", directory)
    transcript = read_json(directory / "transcription_output/transcript.json")
    if not ready_transcript(transcript, language):
        return None

    run_stage("highlight.py", directory)
    highlights = read_json(directory / "highlight_output/highlights.json")
    if not highlights["highlights"]:
        return None

    run_stage("smart_editor.py", directory)
    output = directory / "shorts_output/gaming_short_01.mp4"
    validate_render(output, 20, 45.15)
    return output


def render_curated(footage, output, clip):
    curated_short.render(footage, output, clip, media_env())
    expected_duration = clip["end_seconds"] - clip["start_seconds"]
    validate_render(output, expected_duration - 0.15, expected_duration + 0.15)


def render_options(source, language, directory):
    clip = automatic_clip(source) if language == "curated" else None
    if clip is None:
        video = render(source, language, directory)
        if video is not None:
            yield video, curated_short.clip_details(source)
        return

    input_dir = directory / "download_output"
    input_dir.mkdir()
    footage = input_dir / "source_video.webm"
    verified_download(source, footage)
    _, _, duration = probe(footage)
    minimum, maximum = SCHEDULED_CLIP_SECONDS
    if not minimum <= duration <= 600:
        return

    save_json(input_dir / "source_metadata.json", source)
    run_stage("transcribe.py", directory)
    transcript = read_json(directory / "transcription_output/transcript.json")
    source_language = "en" if source["language"].lower() in {"en", "english"} else "hi"
    if not ready_transcript(transcript, source_language):
        return
    run_stage("highlight.py", directory)
    highlights = read_json(directory / "highlight_output/highlights.json")
    for index, highlight in enumerate(highlights["highlights"]):
        start = highlight["start"]
        # Leave room for encoder frame rounding at both duration limits.
        end = min(duration, highlight["end"], start + maximum - 0.15)
        if not 0 <= start <= end - minimum - 0.15:
            continue
        window = dict(clip, start_seconds=start, end_seconds=end)
        output = directory / "shorts_output" / f"reaction-{index}.mp4"
        render_curated(footage, output, window)
        yield output, window


def pick_video(source, language, directory, history, screen_public):
    screened_out = False
    for video, clip in render_options(source, language, directory):
        digest = registry.file_sha256(video)
        if any(record.get("video_sha256") == digest for record in history["records"]):
            continue
        if screen_public and not content_screen.clear_for_publication(video):
            screened_out = True
            continue
        return video, clip, screened_out
    return None, None, screened_out


def validate_render(output, minimum, maximum):
    video, audio, duration = probe(output)
    if (
        (video.get("width"), video.get("height"), video.get("codec_name")) != (1080, 1920, "h264")
        or audio.get("codec_name") != "aac"
        or not minimum <= duration <= maximum
        or abs(float(video["duration"]) - float(audio["duration"])) > 0.25
    ):
        raise PipelineError("The rendered Short failed format or duration validation.")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=media_env(),
        check=True, timeout=180,
    )


def gemini_metadata(directory):
    key = os.environ.get("GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    if not key or not re.fullmatch(r"gemini-[a-z0-9.-]+", model):
        raise PipelineError("Set GEMINI_API_KEY and use a valid Gemini model name.")
    run_stage("metadata_generator.py", directory, {"GEMINI_API_KEY": key, "GEMINI_MODEL": model})
    metadata = read_json(directory / "metadata_output/youtube_metadata.json")
    if (
        metadata["generation_method"] != "Gemini AI"
        or metadata["attribution_fields_complete"] is not True
        or metadata["source_rights_verified"] is not True
    ):
        raise PipelineError("Gemini metadata or attribution could not be verified.")
    return metadata


def process(ledger, config, language, directory, report, preview, visibility="private"):
    history = ledger.load()
    run_id = os.environ.get("GITHUB_RUN_ID") if not preview else None
    if not preview and not re.fullmatch(r"[0-9]+", run_id or ""):
        raise PipelineError("Uploads require a GitHub Actions run ID.")
    if run_id and any(record.get("run_id") == run_id for record in history["records"]):
        return "skipped_run_already_reserved"

    candidates = approved_sources(config, history, language, preview, visibility)
    screened_out = False
    for index, source in enumerate(candidates):
        work = directory / f"candidate-{index}"
        work.mkdir()
        video, clip, candidate_screened_out = pick_video(
            source, language, work, history, not preview and visibility == "public"
        )
        screened_out |= candidate_screened_out
        if video is None:
            continue

        if language == "curated":
            metadata = curated_short.metadata(source, clip)
        else:
            metadata = gemini_metadata(work)
        if preview:
            return "preview_ready"

        audience = source.get("made_for_kids")
        if type(audience) is not bool:
            raise PipelineError("The source entry requires a made_for_kids decision.")
        connection = youtube.connect()
        record = registry.register_source(source, video, history)
        marker = "GD-" + record["source_id"]
        body = youtube.upload_body(metadata, marker, audience, visibility)

        # Retain only duplicate keys and the public Actions run number.
        record.pop("title", None)
        record.pop("youtube_video_id", None)
        record.update(status="upload_pending", run_id=run_id)
        ledger.persist(history, f"Reserve GyaanDose {visibility} upload")
        report.update(status="upload_outcome_unconfirmed", reference=marker)

        try:
            if visibility == "public":
                video_id = youtube.upload_public(connection, video, body)
            else:
                youtube.upload_private(connection, video, body)
            record["status"] = f"uploaded_{visibility}"
            ledger.persist(history, f"Confirm GyaanDose {visibility} upload")
        except Exception:
            raise PipelineError("Upload outcome unconfirmed. Reservation retained. Review YouTube Studio.") from None

        if visibility == "public":
            report["video_url"] = "https://youtube.com/shorts/" + video_id
        return record["status"]

    if screened_out:
        return "skipped_content_screen"
    return "skipped_no_approved_footage" if not candidates else "skipped_no_eligible_highlight"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", choices=["curated", "hi", "en"])
    args = parser.parse_args()
    schedule = os.environ.get("SCHEDULE", "")
    language = args.preview or ("curated" if schedule in SLOTS else None)
    if not language:
        raise SystemExit("Choose a preview language or use a configured schedule.")

    report_path = ROOT / "daily_output/daily_report.json"
    report = {"language": language, "status": "failed_before_upload"}
    try:
        config = read_json(ROOT / "approved_sources.json")
        if args.preview is None:
            config["required_game"] = SCHEDULED_GAME
            config["required_clip_seconds"] = SCHEDULED_CLIP_SECONDS
        # A disabled scheduled run still validates and uses the approved registry
        # but creates no upload reservation and never calls YouTube.
        public_enabled = os.environ.get("ENABLE_PUBLIC_UPLOAD") == "true"
        private_enabled = os.environ.get("ENABLE_PRIVATE_UPLOAD") == "true"
        visibility = "public" if public_enabled else "private"
        preview = args.preview is not None or not (public_enabled or private_enabled)
        report["mode"] = "preview" if preview else visibility
        if not approved_sources(config, {"records": []}, language, preview, visibility):
            report["status"] = "skipped_no_approved_footage"
        else:
            with tempfile.TemporaryDirectory(prefix="gyaandose-") as folder:
                work = Path(folder)
                with Ledger(ROOT, work / "state", preview=preview) as ledger:
                    report["status"] = process(
                        ledger, config, language, work, report, preview, visibility
                    )
    except (PipelineError, RuntimeError) as error:
        raise SystemExit(str(error)) from None
    except Exception as error:
        raise SystemExit(f"Daily pipeline failed ({type(error).__name__}).") from None
    finally:
        save_json(report_path, report)
        print("Daily status:", report["status"])


if __name__ == "__main__":
    main()
