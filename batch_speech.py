
import json
import hashlib
import subprocess
import urllib.request
import urllib.parse
import re
import tempfile

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
from faster_whisper import WhisperModel

SOURCE = Path(
    "gaming_source_output/gaming_source_candidates.json"
)

APPROVALS = Path("approved_sources.json")

OUTPUT = Path("speech_output")
OUTPUT.mkdir(exist_ok=True)

MAX_VIDEOS = 5
MAX_BYTES = 100 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024

SAMPLE_SECONDS = 60
MIN_SPEECH_SECONDS = 5
MIN_LANGUAGE_CONFIDENCE = 0.70

ALLOWED_HOSTS = {
    "upload.wikimedia.org",
    "archive.org"
}


def load_json(path):

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def select_candidates(candidates, approvals):

    approved = {
        item["download_url"]: item
        for item in approvals
        if item.get("approved_for_testing") is True
        and item.get("permission_reviewed") is True
        and item.get("permission_evidence")
    }

    selected = []
    seen_pages = set()
    seen_hashes = set()
    total_bytes = 0

    candidates = sorted(
        candidates,
        key=lambda c: (
            bool(c.get("hindi_metadata_detected")),
            bool(c.get("commentary_indicators")),
            c.get("priority_score", 0)
        ),
        reverse=True
    )

    for candidate in candidates:

        url = candidate["download_url"]

        if url not in approved:
            continue

        approval = approved[url]

        if approval.get("sha1") != candidate.get("sha1"):
            continue

        if candidate["license"] not in [
            "CC BY", "CC0"
        ]:
            continue

        size = candidate["size_bytes"]
        checksum = candidate.get("sha1", "").lower()
        page = candidate["source_page"]

        if not re.fullmatch(
            r"[0-9a-f]{40}", checksum
        ):
            continue

        if not 0 < size <= MAX_BYTES:
            continue

        if total_bytes + size > MAX_TOTAL_BYTES:
            continue

        if page in seen_pages:
            continue

        if checksum in seen_hashes:
            continue

        selected.append(candidate)

        seen_pages.add(page)
        seen_hashes.add(checksum)
        total_bytes += size

        if len(selected) >= MAX_VIDEOS:
            break

    return selected


def download_video(candidate, destination):

    url = candidate["download_url"]
    parsed = urllib.parse.urlparse(url)

    if (
        parsed.scheme != "https"
        or parsed.hostname not in ALLOWED_HOSTS
    ):
        raise RuntimeError("Unsupported source URL")

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "GyaanDoseSpeechAnalysis/1.0 "
                "(https://github.com/"
                "jigarjp392-debug/gyaandose-autopilot)"
            )
        }
    )

    checksum = hashlib.sha1()
    downloaded = 0

    with urllib.request.urlopen(
        request, timeout=60
    ) as response:

        final_url = urllib.parse.urlparse(
            response.geturl()
        )

        host = final_url.hostname or ""

        if final_url.scheme != "https":
            raise RuntimeError("Unsafe redirect")

        if not (
            host in ALLOWED_HOSTS
            or host.endswith(".archive.org")
        ):
            raise RuntimeError("Unexpected redirect")

        with destination.open("wb") as file:

            while True:

                chunk = response.read(1024 * 1024)

                if not chunk:
                    break

                downloaded += len(chunk)

                if downloaded > candidate["size_bytes"]:
                    raise RuntimeError(
                        "Download size exceeded"
                    )

                checksum.update(chunk)
                file.write(chunk)

    if downloaded != candidate["size_bytes"]:
        raise RuntimeError("File size mismatch")

    if checksum.hexdigest() != candidate["sha1"].lower():
        raise RuntimeError("SHA1 checksum mismatch")

    return downloaded


def inspect_media(video):

    result = subprocess.run(
        [
            "ffprobe",
            "-v", "error",
            "-show_format",
            "-show_streams",
            "-of", "json",
            str(video)
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=60
    )

    return json.loads(result.stdout)


def extract_audio(video, audio, start, duration):

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v", "error",
            "-ss", str(start),
            "-i", str(video),
            "-t", str(duration),
            "-map", "0:a:0",
            "-vn",
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(audio)
        ],
        check=True,
        timeout=120
    )


def analyze_audio(model, audio):

    segments, info = model.transcribe(
        str(audio),
        task="transcribe",
        beam_size=3,
        vad_filter=True,
        condition_on_previous_text=False
    )

    segments = list(segments)

    speech_seconds = sum(
        max(0, s.end - s.start)
        for s in segments
        if s.text.strip()
    )

    transcript = " ".join(
        s.text.strip()
        for s in segments
        if s.text.strip()
    )

    hindi_characters = len(
        re.findall(
            r"[\u0900-\u097F]",
            transcript
        )
    )

    return {
        "detected_language": info.language,
        "language_probability": round(
            float(info.language_probability), 4
        ),
        "speech_seconds": round(speech_seconds, 2),
        "speech_detected": bool(
            speech_seconds >= MIN_SPEECH_SECONDS
            and transcript
        ),
        "hindi_script_detected": hindi_characters > 0,
        "transcript_preview": transcript[:1000]
    }


def classify(samples):

    valid = [
        sample for sample in samples
        if sample["speech_detected"]
        and sample["language_probability"]
        >= MIN_LANGUAGE_CONFIDENCE
    ]

    if not valid:

        if any(s["speech_detected"] for s in samples):
            return "Uncertain speech"

        return "No sufficient speech detected"

    languages = {
        sample["detected_language"]
        for sample in valid
    }

    if "hi" in languages and "en" in languages:
        return "Possible Hindi-English mixed speech"

    if "hi" in languages:
        return "Likely Hindi"

    if "en" in languages:

        if any(
            s["hindi_script_detected"]
            for s in valid
        ):
            return "Possible Hindi-English mixed speech"

        return "Likely English"

    return "Other language"


def process_candidate(model, candidate):

    result = {
        "title": candidate["title"],
        "author": candidate["author"],
        "source_page": candidate["source_page"],
        "download_url": candidate["download_url"],
        "license": candidate["license"],
        "license_url": candidate["license_url"],
        "download_verified": False,
        "language_verified": False,
        "commentary_verified": False,
        "approved_for_clipping": False,
        "approved_for_publishing": False,
        "human_review_required": True,
        "samples": []
    }

    try:

        with tempfile.TemporaryDirectory() as folder:

            folder = Path(folder)
            video = folder / "source_video"
            audio = folder / "sample.wav"

            downloaded = download_video(
                candidate, video
            )

            result["download_verified"] = True
            result["downloaded_bytes"] = downloaded

            media = inspect_media(video)

            duration = float(
                media["format"]["duration"]
            )

            result["duration"] = round(duration, 2)

            audio_streams = [
                stream for stream in media["streams"]
                if stream["codec_type"] == "audio"
            ]

            if not audio_streams:

                result["classification"] = "No audio"
                result["status"] = "completed"

                return result

            if duration <= 0:
                raise RuntimeError("Invalid duration")

            sample_length = min(
                SAMPLE_SECONDS, duration
            )

            starts = sorted({
                0,
                round(
                    max(
                        0,
                        duration / 2 - sample_length / 2
                    ),
                    2
                ),
                round(
                    max(0, duration - sample_length),
                    2
                )
            })

            for start in starts:

                extract_audio(
                    video,
                    audio,
                    start,
                    sample_length
                )

                sample = analyze_audio(model, audio)

                sample["sample_start"] = start
                sample["sample_duration"] = sample_length

                result["samples"].append(sample)

                print(
                    "Sample:",
                    start,
                    "Language:",
                    sample["detected_language"],
                    "Confidence:",
                    sample["language_probability"],
                    "Speech:",
                    sample["speech_seconds"]
                )

            result["classification"] = classify(
                result["samples"]
            )

            result["status"] = "completed"

    except Exception as error:

        result["status"] = "error"
        result["classification"] = "Analysis failed"
        result["error"] = str(error)

    return result


def main():

    data = load_json(SOURCE)

    approvals = (
        load_json(APPROVALS).get("sources", [])
        if APPROVALS.exists()
        else []
    )

    selected = select_candidates(
        data["candidates"],
        approvals
    )

    results = []

    if selected:

        print("Loading multilingual Whisper model")

        model = WhisperModel(
            "small",
            device="cpu",
            compute_type="int8"
        )

        for index, candidate in enumerate(
            selected, start=1
        ):

            print("==============================")
            print("Processing:", index)
            print("Title:", candidate["title"])

            result = process_candidate(
                model, candidate
            )

            results.append(result)

            print(
                "Classification:",
                result["classification"]
            )

    else:

        print(
            "No eligible approved sources. "
            "Downloads and AI analysis skipped."
        )

    counts = Counter(
        result["classification"]
        for result in results
    )

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "input_candidates": len(data["candidates"]),
        "selected_candidates": len(selected),
        "analyzed_candidates": sum(
            r["status"] == "completed"
            for r in results
        ),
        "likely_hindi": counts["Likely Hindi"],
        "possible_hinglish": counts[
            "Possible Hindi-English mixed speech"
        ],
        "likely_english": counts["Likely English"],
        "analysis_errors": counts["Analysis failed"],
        "classification_counts": dict(counts),
        "approved_for_publishing": 0,
        "human_review_required": True,
        "results": results
    }

    destination = OUTPUT / "speech_report.json"

    destination.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Batch speech screening completed!")
    print("Selected:", len(selected))
    print("Likely Hindi:", report["likely_hindi"])
    print("Possible Hinglish:", report["possible_hinglish"])
    print("Likely English:", report["likely_english"])
    print("Errors:", report["analysis_errors"])
    print("Approved for publishing: 0")
    print("==============================")


if __name__ == "__main__":
    main()
