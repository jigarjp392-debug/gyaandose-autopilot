
import asyncio
import json
import subprocess

from pathlib import Path
from datetime import datetime, timezone

import edge_tts
import batch_speech

from faster_whisper import WhisperModel

OUTPUT = Path("language_validation_output")
OUTPUT.mkdir(exist_ok=True)

TEST_CASES = [
    {
        "id": "hindi",
        "expected_language": "hi",
        "voice": "hi-IN-MadhurNeural",
        "text": (
            "अरे भाई! ये क्या हो गया? "
            "मैंने ऐसा खेल पहले कभी नहीं देखा। "
            "आखिरी समय पर उसने पूरा मुकाबला पलट दिया। "
            "क्या शानदार वापसी थी भाई! "
            "मुझे तो बिल्कुल यकीन नहीं हो रहा है। "
            "ये मुकाबला बहुत ही मजेदार था।"
        )
    },
    {
        "id": "hinglish",
        "expected_language": "mixed",
        "voice": "hi-IN-MadhurNeural",
        "text": (
            "भाई, क्या amazing clutch था! "
            "Last second में पूरा game पलट दिया। "
            "उसका reaction देखो भाई। "
            "What an incredible comeback! "
            "उसने इतनी जल्दी पूरा level complete कर दिया। "
            "This is absolutely crazy! "
            "भाई, ये gaming moment बहुत ही शानदार था।"
        )
    },
    {
        "id": "english",
        "expected_language": "en",
        "voice": "en-US-GuyNeural",
        "text": (
            "Oh my God! What an incredible comeback! "
            "He completely turned the game around "
            "in the final few seconds. "
            "That was an absolutely amazing clutch. "
            "I cannot believe what just happened. "
            "This is one of the funniest gaming "
            "moments I have ever seen."
        )
    }
]


async def generate_audio(test):

    mp3 = OUTPUT / (test["id"] + ".mp3")
    wav = OUTPUT / (test["id"] + ".wav")

    for attempt in range(3):

        try:

            communicate = edge_tts.Communicate(
                text=test["text"],
                voice=test["voice"],
                rate="+0%"
            )

            await communicate.save(str(mp3))

            if mp3.stat().st_size == 0:
                raise RuntimeError("Empty generated audio")

            break

        except Exception:

            if attempt == 2:
                raise

            await asyncio.sleep(5 * (attempt + 1))

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v", "error",
            "-i", str(mp3),
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(wav)
        ],
        check=True,
        timeout=120
    )

    return wav


def create_silent_audio():

    destination = OUTPUT / "silence.wav"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v", "error",
            "-f", "lavfi",
            "-i", "anullsrc=r=16000:cl=mono",
            "-t", "15",
            "-c:a", "pcm_s16le",
            str(destination)
        ],
        check=True,
        timeout=60
    )

    return destination


def evaluate(test, sample):

    expected = test["expected_language"]

    language = sample["detected_language"]

    confidence = sample["language_probability"]

    speech = sample["speech_detected"]

    classification = batch_speech.classify(
        [sample]
    )

    if expected == "mixed":

        if (
            speech
            and language in ["hi", "en"]
            and confidence >= 0.70
        ):

            if classification == (
                "Possible Hindi-English mixed speech"
            ):
                status = "passed"
            else:
                status = "partial"

        else:
            status = "failed"

    else:

        status = (
            "passed"
            if speech
            and language == expected
            and confidence >= 0.70
            else "failed"
        )

    return {
        "test_id": test["id"],
        "expected_language": expected,
        "voice": test["voice"],
        "reference_text": test["text"],
        "classification": classification,
        "status": status,
        "synthetic_audio": True,
        "approved_for_publishing": False,
        "analysis": sample
    }


async def main():

    print("Loading multilingual Whisper AI")

    model = WhisperModel(
        "small",
        device="cpu",
        compute_type="int8"
    )

    results = []

    for test in TEST_CASES:

        print("==============================")
        print("Running test:", test["id"])

        try:

            audio = await generate_audio(test)

            sample = batch_speech.analyze_audio(
                model, audio
            )

            result = evaluate(test, sample)

        except Exception as error:

            result = {
                "test_id": test["id"],
                "expected_language": (
                    test["expected_language"]
                ),
                "status": "error",
                "error": str(error),
                "synthetic_audio": True,
                "approved_for_publishing": False
            }

        results.append(result)

        print(
            json.dumps(
                result,
                indent=2,
                ensure_ascii=False
            )
        )

    print("==============================")
    print("Running silence protection test")

    try:

        silent_audio = create_silent_audio()

        sample = batch_speech.analyze_audio(
            model, silent_audio
        )

        silence_result = {
            "test_id": "silence",
            "expected_language": None,
            "classification": batch_speech.classify(
                [sample]
            ),
            "status": (
                "passed"
                if not sample["speech_detected"]
                else "failed"
            ),
            "synthetic_audio": True,
            "approved_for_publishing": False,
            "analysis": sample
        }

    except Exception as error:

        silence_result = {
            "test_id": "silence",
            "status": "error",
            "error": str(error),
            "approved_for_publishing": False
        }

    results.append(silence_result)

    by_id = {
        result["test_id"]: result
        for result in results
    }

    core_tests_passed = all(
        by_id[name]["status"] == "passed"
        for name in [
            "hindi",
            "english",
            "silence"
        ]
    )

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "test_type": "Synthetic language validation",
        "model": "faster-whisper-small",
        "device": "cpu",
        "minimum_language_confidence": 0.70,
        "total_tests": len(results),
        "passed_tests": sum(
            r["status"] == "passed"
            for r in results
        ),
        "partial_tests": sum(
            r["status"] == "partial"
            for r in results
        ),
        "failed_tests": sum(
            r["status"] == "failed"
            for r in results
        ),
        "error_tests": sum(
            r["status"] == "error"
            for r in results
        ),
        "core_tests_passed": core_tests_passed,
        "hindi_test_passed": (
            by_id["hindi"]["status"] == "passed"
        ),
        "english_test_passed": (
            by_id["english"]["status"] == "passed"
        ),
        "hinglish_test_status": (
            by_id["hinglish"]["status"]
        ),
        "silence_test_passed": (
            by_id["silence"]["status"] == "passed"
        ),
        "real_streamer_validation": False,
        "approved_for_publishing": 0,
        "test_only": True,
        "results": results
    }

    destination = OUTPUT / "language_validation.json"

    destination.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Language validation completed!")
    print("Total tests:", report["total_tests"])
    print("Passed:", report["passed_tests"])
    print("Partial:", report["partial_tests"])
    print("Failed:", report["failed_tests"])
    print("Errors:", report["error_tests"])
    print("Hindi:", report["hindi_test_passed"])
    print("English:", report["english_test_passed"])
    print("Hinglish:", report["hinglish_test_status"])
    print("Silence:", report["silence_test_passed"])
    print("Approved for publishing: 0")
    print("==============================")

    if not core_tests_passed:
        raise SystemExit("Core language validation failed")


if __name__ == "__main__":
    asyncio.run(main())
