
import json
from pathlib import Path

OUTPUT = Path("shorts_output")
OUTPUT.mkdir(exist_ok=True)

MIN_DURATION = 20.0
MAX_DURATION = 45.0

MIN_SILENCE = 1.5
SPEECH_PADDING = 0.35
MAX_CUTS = 4

LANGUAGE_PRIORITY = {
    "hi": 1.35,
    "en": 1.0
}

HINDI_REACTIONS = [
    "भाई", "अरे", "क्या",
    "गजब", "कमाल", "जीत गए",
    "मार दिया", "ओ भाई",
    "bhai", "arey", "kya",
    "gazab", "op bhai",
    "kya baat", "maza aa gaya"
]


def priority_score(clip):

    language = clip.get("language", "")
    text = clip.get("transcript", "").lower()

    multiplier = LANGUAGE_PRIORITY.get(
        language, 0
    )

    hindi_matches = sum(
        1 for phrase in HINDI_REACTIONS
        if phrase in text
    )

    bonus = min(hindi_matches * 2, 10)

    return round(
        clip.get("score", 0) * multiplier
        + bonus,
        2
    )


def select_best_highlight(highlights):

    candidates = [
        clip for clip in highlights
        if clip.get("approved_for_testing")
        and clip.get("language") in ["hi", "en"]
        and MIN_DURATION <= clip["duration"]
        <= MAX_DURATION
    ]

    if not candidates:
        raise RuntimeError(
            "No suitable gaming highlights found."
        )

    return max(
        candidates,
        key=priority_score
    )


def detect_silence_gaps(clip):

    start = float(clip["start"])
    duration = float(clip["duration"])

    words = sorted(
        clip.get("words", []),
        key=lambda w: w["start"]
    )

    gaps = []

    if not words:
        return gaps

    previous_end = max(
        0, words[0]["end"] - start
    )

    for word in words[1:]:

        current_start = max(
            0, word["start"] - start
        )

        current_end = min(
            duration, word["end"] - start
        )

        gap = current_start - previous_end

        if gap >= MIN_SILENCE:

            cut_start = (
                previous_end + SPEECH_PADDING
            )

            cut_end = (
                current_start - SPEECH_PADDING
            )

            if cut_end > cut_start:

                gaps.append({
                    "start": round(cut_start, 3),
                    "end": round(cut_end, 3),
                    "duration": round(
                        cut_end - cut_start, 3
                    ),
                    "reason": "long_speech_gap"
                })

        previous_end = max(
            previous_end, current_end
        )

    return gaps


def select_cuts(clip, gaps):

    remaining = float(clip["duration"])

    selected = []

    gaps = sorted(
        gaps,
        key=lambda g: g["duration"],
        reverse=True
    )

    for gap in gaps:

        if len(selected) >= MAX_CUTS:
            break

        if remaining - gap["duration"] < MIN_DURATION:
            continue

        selected.append(gap)

        remaining -= gap["duration"]

    return sorted(
        selected,
        key=lambda g: g["start"]
    )


def build_keep_segments(duration, cuts):

    segments = []
    cursor = 0.0

    for cut in cuts:

        if cut["start"] > cursor:

            segments.append({
                "start": round(cursor, 3),
                "end": cut["start"]
            })

        cursor = cut["end"]

    if cursor < duration:

        segments.append({
            "start": round(cursor, 3),
            "end": round(duration, 3)
        })

    return segments


def remap_time(timestamp, cuts):

    removed = 0.0

    for cut in cuts:

        if timestamp >= cut["end"]:

            removed += cut["duration"]

        elif timestamp > cut["start"]:

            removed += timestamp - cut["start"]

    return round(
        max(0, timestamp - removed), 3
    )


def main():

    source = Path(
        "highlight_output/highlights.json"
    )

    data = json.loads(
        source.read_text(encoding="utf-8")
    )

    clip = select_best_highlight(
        data["highlights"]
    )

    gaps = detect_silence_gaps(clip)

    cuts = select_cuts(clip, gaps)

    keep_segments = build_keep_segments(
        clip["duration"], cuts
    )

    removed = sum(
        cut["duration"] for cut in cuts
    )

    final_duration = round(
        clip["duration"] - removed, 3
    )

    result = {
        "language": clip["language"],
        "original_score": clip["score"],
        "priority_score": priority_score(clip),
        "source_start": clip["start"],
        "source_end": clip["end"],
        "original_duration": clip["duration"],
        "estimated_final_duration": final_duration,
        "removed_duration": round(removed, 3),
        "total_cuts": len(cuts),
        "cuts": cuts,
        "keep_segments": keep_segments,
        "hindi_priority_enabled": True,
        "original_audio_preserved": True,
        "human_review_required": True,
        "approved_for_publishing": False
    }

    path = OUTPUT / "smart_cuts.json"

    path.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Smart editing instructions ready!")
    print("Language:", clip["language"])
    print("Priority score:", priority_score(clip))
    print("Original duration:", clip["duration"])
    print("Detected speech gaps:", len(gaps))
    print("Selected cuts:", len(cuts))
    print("Seconds to remove:", round(removed, 3))
    print("Estimated final duration:", final_duration)
    print("==============================")


if __name__ == "__main__":
    main()
