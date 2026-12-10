
import json
import re
from pathlib import Path

SOURCE = Path(
    "transcription_output/transcript.json"
)

OUTPUT = Path("highlight_output")
OUTPUT.mkdir(exist_ok=True)

REACTIONS = {
    "oh my god": 10,
    "oh my gosh": 10,
    "this is crazy": 9,
    "no way": 10,
    "what the": 8,
    "let's go": 9,
    "insane": 8,
    "unbelievable": 9,
    "amazing": 7,
    "whoops": 6,
    "wait": 4,
    "wow": 7,
    "nice": 4,
    "i love": 5,
    "clutch": 9,
    "headshot": 8,
    "victory": 8,
    "winner": 8,
    "crazy": 6,
    "bro": 3,
    "oh": 2,
    "भाई": 3,
    "अरे": 4,
    "क्या": 3,
    "ओ भाई": 8,
    "हे भगवान": 9,
    "कमाल": 7,
    "गजब": 8,
    "जीत गए": 9,
    "मार दिया": 8,
    "मजा आ गया": 8,
    "bhai": 3,
    "kya": 3,
    "arey": 4,
    "gazab": 8,
    "op bhai": 8
}


def reaction_score(text):

    text = text.lower()
    matches = []
    score = 0

    for phrase, weight in sorted(
        REACTIONS.items(),
        key=lambda item: len(item[0]),
        reverse=True
    ):

        pattern = (
            r"(?<!\w)"
            + re.escape(phrase)
            + r"(?!\w)"
        )

        found = re.findall(pattern, text)

        if found:
            score += weight * len(found)
            matches.append(phrase)

            text = re.sub(
                pattern, " ", text
            )

    return score, matches


def detect_highlights():

    data = json.loads(
        SOURCE.read_text(encoding="utf-8")
    )

    duration = float(data["duration"])
    segments = data["segments"]

    candidates = []

    if (
        data["language"] in ["en", "hi"]
        and data["speech_detected"]
        and duration >= 20
    ):

        for anchor in segments:

            score, matches = reaction_score(
                anchor["text"]
            )

            if score < 4:
                continue

            start = max(
                0, anchor["start"] - 6
            )

            end = min(
                duration, start + 30
            )

            if end - start < 30:
                start = max(0, end - 30)

            included = [
                s for s in segments
                if s["start"] < end
                and s["end"] > start
            ]

            text = " ".join(
                s["text"] for s in included
            )

            total_score, keywords = (
                reaction_score(text)
            )

            if total_score < 8:
                continue

            words = [
                w
                for s in included
                for w in s.get("words", [])
                if w["start"] >= start
                and w["end"] <= end
            ]

            confidence = (
                sum(
                    w.get("probability", 0)
                    for w in words
                ) / len(words)
                if words else 0
            )

            if confidence < 0.50:
                continue

            final_score = (
                total_score * confidence
            )

            candidates.append({
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(
                    end - start, 3
                ),
                "score": round(
                    final_score, 2
                ),
                "language": data["language"],
                "reaction_keywords": keywords,
                "word_confidence": round(
                    confidence, 3
                ),
                "transcript": text,
                "words": words,
                "approved_for_testing": True,
                "approved_for_publishing": False
            })

    candidates.sort(
        key=lambda c: c["score"],
        reverse=True
    )

    selected = []

    for candidate in candidates:

        overlap = any(
            candidate["start"] < old["end"]
            and candidate["end"] > old["start"]
            for old in selected
        )

        if not overlap:
            selected.append(candidate)

        if len(selected) == 3:
            break

    result = {
        "source_duration": duration,
        "language": data["language"],
        "detection_method": "reaction_keywords",
        "total_candidates": len(candidates),
        "selected_highlights": len(selected),
        "human_review_required": True,
        "highlights": selected
    }

    (OUTPUT / "highlights.json").write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Highlight detection completed!")
    print("Candidates:", len(candidates))
    print("Selected:", len(selected))

    for i, clip in enumerate(selected, 1):

        print("------------------------------")
        print("Highlight:", i)
        print("Start:", clip["start"])
        print("End:", clip["end"])
        print("Duration:", clip["duration"])
        print("Score:", clip["score"])
        print("Keywords:", clip["reaction_keywords"])

    print("==============================")


if __name__ == "__main__":
    detect_highlights()
