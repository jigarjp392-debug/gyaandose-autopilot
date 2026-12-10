
import os
import json
import re
import tempfile
import urllib.error

from pathlib import Path
from datetime import datetime, timezone

os.environ["GEMINI_MODEL"] = "gemini-3.5-flash-lite"

import metadata_generator as generator


OUTPUT = Path("metadata_language_output")
OUTPUT.mkdir(exist_ok=True)

MODEL = "gemini-3.5-flash-lite"

TESTS = [
    {
        "id": "hindi",
        "language_code": "hi",
        "expected_language": "Hindi/Hinglish",
        "game": "Minecraft",
        "source_title": "Minecraft synthetic Hindi test",
        "transcript": (
            "भाई ये क्या हो गया! "
            "मैंने जैसे ही दरवाजा खोला, "
            "सामने क्रीपर आ गया। "
            "अरे बाप रे! "
            "मैं किसी तरह बच गया। "
            "ये तो बहुत मजेदार था।"
        )
    },
    {
        "id": "hinglish",
        "language_code": "hi",
        "expected_language": "Hindi/Hinglish",
        "game": "GTA 5",
        "source_title": "GTA 5 synthetic Hinglish test",
        "transcript": (
            "Bhai, what a crazy moment! "
            "Meri car ramp se jump kar gayi. "
            "Oh my God, that landing was insane! "
            "Mujhe laga car crash ho jayegi, "
            "but somehow I landed safely."
        )
    },
    {
        "id": "english",
        "language_code": "en",
        "expected_language": "English",
        "game": "Fantastic Contraption",
        "source_title": (
            "Fantastic Contraption synthetic English test"
        ),
        "transcript": (
            "Oh my God, this machine is crazy! "
            "The ball bounced over the obstacle. "
            "I thought it would fall, "
            "but it actually reached the target. "
            "That was amazing!"
        )
    }
]

HINDI_WORDS = {
    "bhai", "kya", "ye", "yeh", "ka",
    "ki", "ke", "mein", "me", "hai",
    "tha", "thi", "gaya", "gayi",
    "ho", "hua", "nahi", "nahin",
    "arey", "arre", "mera", "meri",
    "maza", "dekho", "bach", "se",
    "aur", "kaise", "kaisa", "wala",
    "bacha", "bachaya", "bachi",
    "zabardast", "lekin", "bilkul",
    "mujhe", "gajab", "bap", "baap"
}

ENGLISH_WORDS = {
    "crazy", "gaming", "moment",
    "jump", "landing", "car",
    "crash", "gameplay", "surprise",
    "amazing", "highlight", "machine",
    "target", "creeper", "escape",
    "unexpected", "safe", "reaction",
    "insane", "survived", "ramp"
}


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


def read_json(path):

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def inspect_language(title, description):

    text = title + " " + description

    text = text.split(
        "\n\nOriginal source:"
    )[0]

    text = re.sub(
        r"#\w+",
        "",
        text
    )

    tokens = set(
        re.findall(
            r"[a-zA-Z]+",
            text.lower()
        )
    )

    hindi_matches = sorted(
        tokens & HINDI_WORDS
    )

    english_matches = sorted(
        tokens & ENGLISH_WORDS
    )

    devanagari = bool(
        re.search(
            r"[\u0900-\u097F]",
            text
        )
    )

    return {
        "devanagari_detected": devanagari,

        "roman_hindi_words": hindi_matches,

        "english_words": english_matches,

        "hindi_signal_detected": (
            devanagari
            or len(hindi_matches) >= 2
        ),

        "mixed_language_signal_detected": (
            (
                devanagari
                or len(hindi_matches) >= 2
            )
            and len(english_matches) >= 1
        )
    }


def create_fixture(test, directory):

    source = {
        "title": test["source_title"],
        "author": "GyaanDose Synthetic Test",
        "source_page": "",
        "license": "Synthetic test only",
        "license_url": "",
        "rights_verified": False,
        "synthetic_media": True,
        "approved_for_publishing": False
    }

    tokens = test["transcript"].split()

    words = []

    for index, token in enumerate(tokens):

        start = round(
            index * 0.45,
            3
        )

        words.append({
            "start": start,
            "end": round(start + 0.4, 3),
            "word": token,
            "probability": 0.99
        })

    transcript = {
        "language": test["language_code"],
        "language_probability": 0.99,
        "duration": 30.0,
        "speech_detected": True,
        "segments": [
            {
                "start": 0.0,
                "end": words[-1]["end"],
                "text": test["transcript"],
                "words": words
            }
        ],
        "synthetic_test_only": True
    }

    short = {
        "language": test["language_code"],
        "source_start": 0.0,
        "source_end": 30.0,
        "duration": 30.0,
        "cuts": [],
        "synthetic_test_only": True,
        "approved_for_publishing": False
    }

    generator.SOURCE = (
        directory / "source_metadata.json"
    )

    generator.TRANSCRIPT = (
        directory / "transcript.json"
    )

    generator.SHORT = (
        directory / "short_metadata.json"
    )

    write_json(
        generator.SOURCE,
        source
    )

    write_json(
        generator.TRANSCRIPT,
        transcript
    )

    write_json(
        generator.SHORT,
        short
    )


def validate_report(report, test, mode):

    assert report["game"] == test["game"]

    assert report["language"] == (
        test["expected_language"]
    )

    assert report["title"].strip()

    assert len(report["title"]) <= 85

    assert report["description"].strip()

    assert len(report["description"]) <= 5000

    assert 3 <= len(
        report["hashtags"]
    ) <= 6

    assert "#Shorts" in report["hashtags"]

    assert 4 <= len(
        report["tags"]
    ) <= 12

    assert len(
        ", ".join(report["tags"])
    ) <= 450

    assert report["highlight_transcript"].strip()

    assert report["metadata_generated"] is True

    assert report["metadata_is_draft"] is True

    assert report["human_review_required"] is True

    assert report[
        "approved_for_publishing"
    ] is False

    assert report[
        "automatic_upload_enabled"
    ] is False

    assert report[
        "source_rights_verified"
    ] is False

    assert report[
        "attribution_fields_complete"
    ] is False

    if mode == "fallback":

        assert report["generation_method"] == (
            "Offline fallback"
        )

    return True


def run_test(test, mode, original_key):

    directory = (
        OUTPUT / test["id"] / mode
    )

    directory.mkdir(
        parents=True,
        exist_ok=True
    )

    result = {
        "test_id": test["id"],
        "mode": mode,
        "passed": False,
        "synthetic_test_only": True,
        "generation_method": None,
        "gemini_generation_passed": False,
        "language_signal_passed": False,
        "human_language_review_required": True,
        "approved_for_publishing": False,
        "error": None
    }

    try:

        with tempfile.TemporaryDirectory() as tmp:

            create_fixture(
                test,
                Path(tmp)
            )

            generator.OUTPUT = directory

            generator.MODEL = MODEL

            generator.API_KEY = (
                original_key
                if mode == "ai"
                else ""
            )

            generator.main()

            report = read_json(
                directory / "youtube_metadata.json"
            )

            validate_report(
                report,
                test,
                mode
            )

            signals = inspect_language(
                report["title"],
                report["description"]
            )

            if test["id"] == "english":

                language_passed = (
                    not signals["devanagari_detected"]
                    and len(
                        signals["roman_hindi_words"]
                    ) < 2
                    and bool(
                        signals["english_words"]
                    )
                )

            elif test["id"] == "hinglish":

                language_passed = signals[
                    "mixed_language_signal_detected"
                ]

            else:

                language_passed = signals[
                    "hindi_signal_detected"
                ]

            ai_passed = (
                report["generation_method"]
                == "Gemini AI"
            )

            result.update({
                "passed": (
                    language_passed
                    and (
                        ai_passed
                        if mode == "ai"
                        else True
                    )
                ),

                "generation_method":
                    report["generation_method"],

                "gemini_generation_passed":
                    ai_passed,

                "fallback_reason":
                    report["fallback_reason"],

                "model": report["model"],

                "title": report["title"],

                "description":
                    report["description"],

                "hashtags": report["hashtags"],

                "tags": report["tags"],

                "language_signals": signals,

                "language_signal_passed":
                    language_passed,

                "metadata_structure_passed": True,

                "publishing_safety_passed": True
            })

    except Exception as error:

        result["error"] = type(error).__name__

    write_json(
        directory / "test_result.json",
        result
    )

    print("==============================")
    print("Test:", test["id"])
    print("Mode:", mode)
    print("Method:", result["generation_method"])
    print("Passed:", result["passed"])
    print("Title:", result.get("title"))
    print("==============================")

    return result


def main():

    original_key = os.environ.get(
        "GEMINI_API_KEY", ""
    ).strip()

    results = []

    for test in TESTS:

        results.append(
            run_test(
                test,
                "ai",
                original_key
            )
        )

        results.append(
            run_test(
                test,
                "fallback",
                original_key
            )
        )

    ai_results = [
        item for item in results
        if item["mode"] == "ai"
    ]

    fallback_results = [
        item for item in results
        if item["mode"] == "fallback"
    ]

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "channel": "GyaanDose",

        "model": MODEL,

        "synthetic_test_only": True,

        "api_key_present": bool(original_key),

        "total_tests": len(results),

        "passed_tests": sum(
            item["passed"]
            for item in results
        ),

        "ai_tests_passed": sum(
            item["passed"]
            for item in ai_results
        ),

        "fallback_tests_passed": sum(
            item["passed"]
            for item in fallback_results
        ),

        "hindi_ai_passed": any(
            item["test_id"] == "hindi"
            and item["passed"]
            for item in ai_results
        ),

        "hinglish_ai_passed": any(
            item["test_id"] == "hinglish"
            and item["passed"]
            for item in ai_results
        ),

        "english_ai_passed": any(
            item["test_id"] == "english"
            and item["passed"]
            for item in ai_results
        ),

        "all_metadata_structures_passed": all(
            item.get(
                "metadata_structure_passed",
                False
            )
            for item in results
        ),

        "publishing_safety_passed": all(
            item.get(
                "publishing_safety_passed",
                False
            )
            for item in results
        ),

        "human_language_review_required": True,

        "factual_accuracy_review_required": True,

        "real_streamer_validation": False,

        "approved_for_publishing": 0,

        "results": results
    }

    write_json(
        OUTPUT / "metadata_language_summary.json",
        report
    )

    print("==============================")
    print("LANGUAGE VALIDATION COMPLETE")
    print("Total tests:", report["total_tests"])
    print("Passed:", report["passed_tests"])
    print("AI passed:", report["ai_tests_passed"])
    print(
        "Fallback passed:",
        report["fallback_tests_passed"]
    )
    print("Hindi AI:", report["hindi_ai_passed"])
    print("Hinglish AI:", report["hinglish_ai_passed"])
    print("English AI:", report["english_ai_passed"])
    print("Approved for publishing: 0")
    print("==============================")

    if report["passed_tests"] != 6:

        raise SystemExit(1)


if __name__ == "__main__":

    main()
