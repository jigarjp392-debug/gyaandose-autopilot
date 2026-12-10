
import json
import subprocess
from pathlib import Path

import shorts_editor as editor

from smart_cuts import (
    select_best_highlight,
    priority_score,
    detect_silence_gaps,
    select_cuts,
    build_keep_segments,
    remap_time
)

SOURCE = Path("download_output/source_video.webm")
HIGHLIGHTS = Path("highlight_output/highlights.json")
OUTPUT = Path("shorts_output")
WORK = Path("smart_edit_work")

OUTPUT.mkdir(exist_ok=True)
WORK.mkdir(exist_ok=True)


def protect_game_audio(clip, gaps):

    safe_gaps = []

    for gap in gaps:

        absolute_start = (
            clip["start"] + gap["start"]
        )

        command = [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-ss", str(absolute_start),
            "-i", str(SOURCE),
            "-t", str(gap["duration"]),
            "-vn",
            "-af",
            "silencedetect=noise=-35dB:d=0.2",
            "-f", "null", "-"
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True
        )

        import re

        durations = re.findall(
            r"silence_duration:\s*([\d.]+)",
            result.stderr
        )

        quiet_duration = sum(
            float(value)
            for value in durations
        )

        if quiet_duration >= gap["duration"] * 0.85:

            safe_gaps.append(gap)

        else:

            print(
                "Protecting gameplay audio:",
                gap["start"],
                gap["end"]
            )

    return safe_gaps


def create_trimmed_source(clip, segments):

    destination = WORK / "smart_source.mp4"

    filters = []
    labels = []

    for i, segment in enumerate(segments):

        start = clip["start"] + segment["start"]
        end = clip["start"] + segment["end"]

        filters.append(
            f"[0:v]trim=start={start}:end={end},"
            f"setpts=PTS-STARTPTS[v{i}]"
        )

        filters.append(
            f"[0:a]atrim=start={start}:end={end},"
            f"asetpts=PTS-STARTPTS[a{i}]"
        )

        labels.append(f"[v{i}][a{i}]")

    filters.append(
        "".join(labels)
        + f"concat=n={len(segments)}:"
        "v=1:a=1[v][a]"
    )

    command = [
        "ffmpeg",
        "-y",
        "-i", str(SOURCE),
        "-filter_complex", ";".join(filters),
        "-map", "[v]",
        "-map", "[a]",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "256k",
        str(destination)
    ]

    subprocess.run(command, check=True)

    return destination


def synchronize_words(clip, cuts):

    words = []

    for word in clip.get("words", []):

        start = max(
            0, word["start"] - clip["start"]
        )

        end = min(
            clip["duration"],
            word["end"] - clip["start"]
        )

        new_start = remap_time(start, cuts)
        new_end = remap_time(end, cuts)

        if new_end <= new_start:
            continue

        updated = dict(word)

        updated["start"] = new_start
        updated["end"] = new_end

        words.append(updated)

    return words


def main():

    data = json.loads(
        HIGHLIGHTS.read_text(encoding="utf-8")
    )

    clip = select_best_highlight(
        data["highlights"]
    )

    gaps = detect_silence_gaps(clip)

    safe_gaps = protect_game_audio(
        clip, gaps
    )

    cuts = select_cuts(clip, safe_gaps)

    segments = build_keep_segments(
        clip["duration"], cuts
    )

    removed = sum(
        cut["duration"] for cut in cuts
    )

    final_duration = round(
        clip["duration"] - removed, 3
    )

    updated_clip = dict(clip)

    if cuts:

        trimmed_source = create_trimmed_source(
            clip, segments
        )

        updated_clip["start"] = 0.0
        updated_clip["end"] = final_duration
        updated_clip["duration"] = final_duration

        updated_clip["words"] = synchronize_words(
            clip, cuts
        )

        editor.SOURCE = trimmed_source

    else:

        editor.SOURCE = SOURCE

        print(
            "No safe cuts found. "
            "Preserving original highlight."
        )

    video, effects = editor.render_short(
        updated_clip
    )

    report = {
        "video": str(video),
        "language": clip["language"],
        "original_score": clip["score"],
        "priority_score": priority_score(clip),
        "source_start": clip["start"],
        "source_end": clip["end"],
        "original_duration": clip["duration"],
        "duration": final_duration,
        "removed_duration": round(removed, 3),
        "detected_speech_gaps": len(gaps),
        "safe_speech_gaps": len(safe_gaps),
        "total_cuts": len(cuts),
        "cuts": cuts,
        "keep_segments": segments,
        "resolution": "1080x1920",
        "hindi_priority_enabled": True,
        "audio_protection_enabled": True,
        "original_audio": True,
        "dynamic_subtitles": True,
        "automatic_zoom": bool(effects),
        "total_zoom_effects": len(effects),
        "effects": effects,
        "approved_for_testing": True,
        "approved_for_publishing": False,
        "human_review_required": True
    }

    for filename in [
        "smart_cuts.json",
        "short_metadata.json"
    ]:

        (OUTPUT / filename).write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=False
            ),
            encoding="utf-8"
        )

    print("==============================")
    print("Smart gaming Short completed!")
    print("Language:", clip["language"])
    print("Automatic cuts:", len(cuts))
    print("Seconds removed:", round(removed, 3))
    print("Final duration:", final_duration)
    print("Zoom effects:", len(effects))
    print("==============================")


if __name__ == "__main__":
    main()
