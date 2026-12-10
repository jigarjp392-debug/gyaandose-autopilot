
import json
import math
import wave
import array
import subprocess

from pathlib import Path
from datetime import datetime, timezone

OUTPUT = Path("smart_cuts_validation_output")
OUTPUT.mkdir(exist_ok=True)

DURATION = 30
SAMPLE_RATE = 16000

MIN_FINAL_DURATION = 20

SILENT_INTERVALS = [
    (8, 11),
    (19, 22)
]


def run_command(command):

    subprocess.run(
        command,
        check=True,
        timeout=300
    )


def create_test_audio(protected=False):

    name = (
        "protected_audio.wav"
        if protected
        else "test_audio.wav"
    )

    destination = OUTPUT / name

    samples = array.array("h")

    for index in range(
        DURATION * SAMPLE_RATE
    ):

        timestamp = index / SAMPLE_RATE

        silent = any(
            start <= timestamp < end
            for start, end in SILENT_INTERVALS
        )

        if silent and not protected:

            value = 0

        else:

            frequency = (
                220 if silent else 440
            )

            value = int(
                7000 * math.sin(
                    2 * math.pi
                    * frequency
                    * timestamp
                )
            )

        samples.append(value)

    with wave.open(
        str(destination), "wb"
    ) as audio:

        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(SAMPLE_RATE)
        audio.writeframes(samples.tobytes())

    return destination


def create_test_video(audio, name):

    destination = OUTPUT / name

    run_command([
        "ffmpeg",
        "-y",
        "-v", "error",
        "-f", "lavfi",
        "-i",
        "testsrc2=size=640x360:rate=30",
        "-i", str(audio),
        "-t", str(DURATION),
        "-c:v", "libx264",
        "-preset", "fast",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        str(destination)
    ])

    return destination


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


def measure_silence(video, start, end):

    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-ss", str(start),
            "-i", str(video),
            "-t", str(end - start),
            "-vn",
            "-af",
            "silencedetect=noise=-35dB:d=0.2",
            "-f", "null",
            "-"
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60
    )

    import re

    durations = re.findall(
        r"silence_duration:\s*([\d.]+)",
        result.stderr
    )

    total = sum(
        float(value)
        for value in durations
    )

    return min(
        1.0,
        total / (end - start)
    )


def create_words():

    return [
        {
            "word": "Oh",
            "start": 2.0,
            "end": 2.4,
            "probability": 0.99
        },
        {
            "word": "my",
            "start": 2.4,
            "end": 2.7,
            "probability": 0.99
        },
        {
            "word": "God!",
            "start": 2.7,
            "end": 3.2,
            "probability": 0.99
        },
        {
            "word": "Amazing",
            "start": 7.4,
            "end": 8.0,
            "probability": 0.99
        },
        {
            "word": "clutch!",
            "start": 11.0,
            "end": 11.6,
            "probability": 0.99
        },
        {
            "word": "Wow!",
            "start": 15.0,
            "end": 15.5,
            "probability": 0.99
        },
        {
            "word": "Crazy",
            "start": 18.4,
            "end": 19.0,
            "probability": 0.99
        },
        {
            "word": "comeback!",
            "start": 22.0,
            "end": 22.8,
            "probability": 0.99
        },
        {
            "word": "Incredible!",
            "start": 27.0,
            "end": 28.0,
            "probability": 0.99
        }
    ]


def build_test_cuts(video):

    cuts = []

    for start, end in SILENT_INTERVALS:

        # Preserve 350 ms around each speech gap.
        cut_start = start + 0.35
        cut_end = end - 0.35

        silence_ratio = measure_silence(
            video,
            cut_start,
            cut_end
        )

        if silence_ratio >= 0.85:

            cuts.append({
                "start": cut_start,
                "end": cut_end,
                "duration": round(
                    cut_end - cut_start, 3
                ),
                "silence_ratio": round(
                    silence_ratio, 4
                )
            })

    return cuts


def build_keep_segments(cuts):

    segments = []
    position = 0.0

    for cut in cuts:

        if cut["start"] > position:

            segments.append({
                "start": position,
                "end": cut["start"]
            })

        position = cut["end"]

    if position < DURATION:

        segments.append({
            "start": position,
            "end": float(DURATION)
        })

    return segments


def remap_timestamp(timestamp, cuts):

    removed = 0.0

    for cut in cuts:

        if timestamp >= cut["end"]:

            removed += (
                cut["end"] - cut["start"]
            )

        elif cut["start"] < timestamp < cut["end"]:

            return None

    return round(timestamp - removed, 3)


def synchronize_words(words, cuts):

    synchronized = []

    for word in words:

        start = remap_timestamp(
            word["start"], cuts
        )

        end = remap_timestamp(
            word["end"], cuts
        )

        if start is None or end is None:
            continue

        if end <= start:
            continue

        updated = dict(word)

        updated["start"] = start
        updated["end"] = end

        synchronized.append(updated)

    return synchronized


def render_trimmed_video(video, segments):

    destination = OUTPUT / "trimmed_test.mp4"

    filters = []
    inputs = []

    for index, segment in enumerate(segments):

        start = segment["start"]
        end = segment["end"]

        filters.append(
            f"[0:v]trim=start={start}:end={end},"
            f"setpts=PTS-STARTPTS[v{index}]"
        )

        filters.append(
            f"[0:a]atrim=start={start}:end={end},"
            f"asetpts=PTS-STARTPTS[a{index}]"
        )

        inputs.append(
            f"[v{index}][a{index}]"
        )

    filters.append(
        "".join(inputs)
        + f"concat=n={len(segments)}:v=1:a=1"
        + "[video][audio]"
    )

    run_command([
        "ffmpeg",
        "-y",
        "-v", "error",
        "-i", str(video),
        "-filter_complex", ";".join(filters),
        "-map", "[video]",
        "-map", "[audio]",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-c:a", "aac",
        "-b:a", "192k",
        str(destination)
    ])

    return destination


def main():

    print("Creating controlled test media")

    audio = create_test_audio()

    protected_audio = create_test_audio(
        protected=True
    )

    source = create_test_video(
        audio, "source_test.mp4"
    )

    protected_source = create_test_video(
        protected_audio,
        "protected_test.mp4"
    )

    print("Testing safe silence removal")

    cuts = build_test_cuts(source)

    assert len(cuts) == 2

    removed_duration = sum(
        cut["end"] - cut["start"]
        for cut in cuts
    )

    expected_duration = (
        DURATION - removed_duration
    )

    assert expected_duration >= MIN_FINAL_DURATION

    print("Testing background audio protection")

    protected_cuts = build_test_cuts(
        protected_source
    )

    assert len(protected_cuts) == 0

    print("Testing subtitle synchronization")

    words = create_words()

    synchronized = synchronize_words(
        words, cuts
    )

    assert len(synchronized) == len(words)

    for word in synchronized:

        assert 0 <= word["start"] < word["end"]

        assert word["end"] <= expected_duration

    comeback = next(
        word
        for word in synchronized
        if word["word"] == "comeback!"
    )

    assert abs(
        comeback["start"] - 17.4
    ) < 0.01

    print("Testing video and audio concatenation")

    segments = build_keep_segments(cuts)

    trimmed = render_trimmed_video(
        source, segments
    )

    media = inspect_video(trimmed)

    actual_duration = float(
        media["format"]["duration"]
    )

    assert abs(
        actual_duration - expected_duration
    ) <= 0.20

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

    video_duration = float(
        video_stream["duration"]
    )

    audio_duration = float(
        audio_stream["duration"]
    )

    av_difference = abs(
        video_duration - audio_duration
    )

    assert av_difference <= 0.20

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "test_type": "Controlled smart cuts validation",

        "synthetic_media": True,

        "original_duration": DURATION,

        "expected_final_duration": round(
            expected_duration, 3
        ),

        "actual_final_duration": round(
            actual_duration, 3
        ),

        "removed_duration": round(
            removed_duration, 3
        ),

        "total_cuts": len(cuts),

        "protected_audio_cuts": len(
            protected_cuts
        ),

        "original_words": len(words),

        "synchronized_words": len(
            synchronized
        ),

        "audio_video_duration_difference": round(
            av_difference, 4
        ),

        "silence_removal_passed": True,

        "background_audio_protection_passed": True,

        "subtitle_timestamp_test_passed": True,

        "audio_video_duration_test_passed": True,

        "minimum_duration_test_passed": True,

        "production_editor_integration_tested": False,

        "reaction_zoom_integration_tested": False,

        "visual_subtitle_rendering_tested": False,

        "approved_for_publishing": 0,

        "cuts": cuts,

        "keep_segments": segments,

        "original_word_timestamps": words,

        "updated_word_timestamps": synchronized
    }

    destination = (
        OUTPUT / "smart_cuts_validation.json"
    )

    destination.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("SMART CUTS VALIDATION PASSED")
    print("Original duration:", DURATION)
    print("Final duration:", actual_duration)
    print("Removed duration:", removed_duration)
    print("Total cuts:", len(cuts))
    print("Protected audio cuts:", len(protected_cuts))
    print("Synchronized words:", len(synchronized))
    print("Approved for publishing: 0")
    print("==============================")


if __name__ == "__main__":

    main()
