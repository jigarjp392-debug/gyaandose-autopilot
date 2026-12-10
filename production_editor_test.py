
import json
import shutil
import subprocess
import re

from pathlib import Path
from datetime import datetime, timezone

import smart_cuts_validation as fixture

OUTPUT = Path("production_test_output")
OUTPUT.mkdir(exist_ok=True)

SOURCE_DIR = Path("download_output")
TRANSCRIPT_DIR = Path("transcription_output")
HIGHLIGHT_DIR = Path("highlight_output")
SHORTS_DIR = Path("shorts_output")


def write_json(path, data):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    path.write_text(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )


def run_command(command):

    subprocess.run(
        command,
        check=True,
        timeout=900
    )


def prepare_source(protected=False):

    audio = fixture.create_test_audio(
        protected=protected
    )

    video = fixture.create_test_video(
        audio,
        "production_source.mp4"
    )

    SOURCE_DIR.mkdir(exist_ok=True)

    destination = SOURCE_DIR / "source_video.webm"

    run_command([
        "ffmpeg",
        "-y",
        "-v", "error",
        "-i", str(video),
        "-c:v", "libvpx-vp9",
        "-deadline", "realtime",
        "-cpu-used", "5",
        "-b:v", "1M",
        "-c:a", "libopus",
        "-b:a", "96k",
        str(destination)
    ])

    metadata = {
        "title": "Synthetic production editor test",
        "author": "GyaanDose test fixture",
        "license": "Synthetic test media",
        "duration": 30,
        "download_verified": True,
        "approved_for_testing": True,
        "approved_for_publishing": False,
        "synthetic_media": True
    }

    write_json(
        SOURCE_DIR / "source_metadata.json",
        metadata
    )

    return destination


def prepare_transcript():

    words = fixture.create_words()

    segments = []

    for index, word in enumerate(words):

        segments.append({
            "id": index,
            "start": word["start"],
            "end": word["end"],
            "text": word["word"],
            "words": [word]
        })

    transcript = {
        "language": "en",
        "language_probability": 0.99,
        "duration": 30,
        "supported_language": True,
        "speech_detected": True,
        "total_segments": len(segments),
        "segments": segments,
        "words": words,
        "human_review_required": True,
        "approved_for_publishing": False,
        "synthetic_test_only": True
    }

    write_json(
        TRANSCRIPT_DIR / "transcript.json",
        transcript
    )

    return words


def prepare_highlight(words):

    clip = {
        "id": 1,
        "start": 0.0,
        "end": 30.0,
        "duration": 30.0,
        "language": "en",
        "score": 30.0,
        "mean_word_confidence": 0.99,
        "words": words,
        "text": " ".join(
            word["word"]
            for word in words
        ),
        "approved_for_testing": True,
        "approved_for_publishing": False
    }

    report = {
        "language": "en",
        "duration": 30,
        "total_candidates": 1,
        "selected_count": 1,
        "total_selected": 1,
        "highlights": [clip],
        "selected_highlights": [clip],
        "selected_clips": [clip],
        "candidates": [clip],
        "approved_for_publishing": False,
        "synthetic_test_only": True
    }

    write_json(
        HIGHLIGHT_DIR / "highlights.json",
        report
    )


def inspect_video(path):

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_format",
            "-show_streams",
            "-of", "json",
            str(path)
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60
    )

    return json.loads(result.stdout)


def verify_subtitles(path):

    assert path.exists(), (
        "Subtitle file missing"
    )

    content = path.read_text(
        encoding="utf-8-sig"
    )

    events = [
        line
        for line in content.splitlines()
        if line.startswith("Dialogue:")
    ]

    assert events, (
        "No subtitle dialogue events"
    )

    assert re.search(
        r"\\(?:1?c)&H",
        content,
        re.IGNORECASE
    ), "Dynamic subtitle color tags missing"

    return len(events)


def verify_video(video):

    media = inspect_video(video)

    video_stream = next(
        stream
        for stream in media["streams"]
        if stream["codec_type"] == "video"
    )

    audio_stream = next(
        stream
        for stream in media["streams"]
        if stream["codec_type"] == "audio"
    )

    assert video_stream["width"] == 1080
    assert video_stream["height"] == 1920

    assert video_stream["codec_name"] == "h264"
    assert audio_stream["codec_name"] == "aac"

    duration = float(
        media["format"]["duration"]
    )

    assert 20 <= duration <= 45

    video_duration = float(
        video_stream["duration"]
    )

    audio_duration = float(
        audio_stream["duration"]
    )

    difference = abs(
        video_duration - audio_duration
    )

    assert difference <= 0.20

    run_command([
        "ffmpeg",
        "-v", "error",
        "-xerror",
        "-i", str(video),
        "-map", "0:v:0",
        "-map", "0:a:0",
        "-f", "null",
        "-"
    ])

    return {
        "duration": round(duration, 3),
        "width": video_stream["width"],
        "height": video_stream["height"],
        "video_codec": video_stream["codec_name"],
        "audio_codec": audio_stream["codec_name"],
        "frame_rate": video_stream["avg_frame_rate"],
        "audio_video_duration_difference": round(
            difference, 4
        ),
        "file_size_bytes": video.stat().st_size,
        "decoding_passed": True
    }


def run_production_test(protected=False):

    test_name = (
        "protected_audio"
        if protected
        else "positive_smart_cuts"
    )

    destination = OUTPUT / test_name

    destination.mkdir(
        parents=True,
        exist_ok=True
    )

    print("==============================")
    print("Running test:", test_name)

    if SHORTS_DIR.exists():

        shutil.rmtree(SHORTS_DIR)

    SHORTS_DIR.mkdir(exist_ok=True)

    prepare_source(protected)

    words = prepare_transcript()

    prepare_highlight(words)

    # Execute the actual production editor.
    run_command([
        "python",
        "-u",
        "smart_editor.py"
    ])

    metadata_path = (
        SHORTS_DIR / "short_metadata.json"
    )

    assert metadata_path.exists()

    metadata = json.loads(
        metadata_path.read_text(
            encoding="utf-8"
        )
    )

    assert (
        metadata["approved_for_publishing"]
        is False
    )

    total_cuts = metadata["total_cuts"]

    removed_duration = metadata[
        "removed_duration"
    ]

    if protected:

        assert total_cuts == 0

        assert abs(
            removed_duration
        ) <= 0.01

    else:

        assert total_cuts == 2

        assert abs(
            removed_duration - 4.6
        ) <= 0.15

    videos = sorted(
        SHORTS_DIR.glob("gaming_short_*.mp4")
    )

    assert videos, (
        "Production Short missing"
    )

    video = videos[0]

    video_info = verify_video(video)

    expected_duration = (
        30.0 if protected else 25.4
    )

    assert abs(
        video_info["duration"]
        - expected_duration
    ) <= 0.25

    subtitles = SHORTS_DIR / "subtitles.ass"

    subtitle_events = verify_subtitles(
        subtitles
    )

    effects = metadata.get(
        "effects", []
    )

    assert metadata.get(
        "total_zoom_effects", 0
    ) >= 1

    assert effects, (
        "No reaction zoom effects detected"
    )

    for effect in effects:

        assert 0 <= effect["start"]

        assert effect["end"] > effect["start"]

        assert (
            effect["end"]
            <= video_info["duration"] + 0.25
        )

    for filename in [
        "short_metadata.json",
        "smart_cuts.json",
        "subtitles.ass",
        "effects.json"
    ]:

        source = SHORTS_DIR / filename

        if source.exists():

            shutil.copy2(
                source,
                destination / filename
            )

    shutil.copy2(
        video,
        destination / "test_short.mp4"
    )

    result = {
        "test_name": test_name,
        "passed": True,
        "synthetic_media": True,
        "production_editor_executed": True,
        "original_duration": 30,
        "expected_duration": expected_duration,
        "total_cuts": total_cuts,
        "removed_duration": removed_duration,
        "subtitle_events": subtitle_events,
        "dynamic_subtitle_tags_detected": True,
        "total_zoom_effects": metadata[
            "total_zoom_effects"
        ],
        "effects": effects,
        "video_info": video_info,
        "visual_review_required": True,
        "approved_for_publishing": False
    }

    write_json(
        destination / "test_result.json",
        result
    )

    print("PASSED:", test_name)

    return result


def main():

    results = []

    positive = run_production_test(
        protected=False
    )

    results.append(positive)

    protected = run_production_test(
        protected=True
    )

    results.append(protected)

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "test_type": (
            "Production smart editor integration"
        ),

        "synthetic_media": True,

        "total_tests": 2,

        "passed_tests": len(results),

        "production_editor_integration_passed": True,

        "positive_smart_cuts_passed": True,

        "background_audio_protection_passed": True,

        "subtitle_generation_passed": True,

        "reaction_effect_generation_passed": True,

        "vertical_video_rendering_passed": True,

        "video_decoding_passed": True,

        "visual_synchronization_verified": False,

        "approved_for_publishing": 0,

        "human_review_required": True,

        "results": results
    }

    write_json(
        OUTPUT / "production_integration.json",
        report
    )

    print("==============================")
    print("PRODUCTION EDITOR TESTS PASSED")
    print("Tests passed: 2/2")
    print("Positive cuts:", positive["total_cuts"])
    print("Protected cuts:", protected["total_cuts"])
    print("Resolution: 1080x1920")
    print("Approved for publishing: 0")
    print("==============================")


if __name__ == "__main__":

    main()

