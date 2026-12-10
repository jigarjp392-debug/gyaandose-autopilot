
import json
import re

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

CANDIDATES = Path(
    "gaming_source_output/gaming_source_candidates.json"
)

SPEECH_REPORT = Path(
    "speech_output/speech_report.json"
)

APPROVALS = Path("approved_sources.json")

OUTPUT = Path("selection_output")
OUTPUT.mkdir(exist_ok=True)

DAILY_HINDI_TARGET = 2
DAILY_ENGLISH_TARGET = 1

MIN_CONFIDENCE = 0.70
MIN_SPEECH_SECONDS = 5
MIN_VIDEO_DURATION = 20

ALLOWED_LICENSES = {
    "CC BY",
    "CC0"
}

HINDI_CLASSES = {
    "Likely Hindi",
    "Possible Hindi-English mixed speech"
}

ENGLISH_CLASSES = {
    "Likely English"
}

REACTION_WORDS = [
    "oh my god",
    "oh my gosh",
    "crazy",
    "amazing",
    "clutch",
    "comeback",
    "what",
    "wow",
    "no way",
    "incredible",
    "bhai",
    "arey",
    "kya",
    "bhai kya",
    "भाई",
    "अरे",
    "क्या",
    "कमाल",
    "शानदार",
    "मजेदार",
    "क्लच",
    "कमबैक",
    "अमेजिन"
]


def load_json(path):

    if not path.exists():
        raise FileNotFoundError(
            f"Required input missing: {path}"
        )

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def get_language_group(result):

    classification = result.get(
        "classification", ""
    )

    if classification in HINDI_CLASSES:
        return "Hindi/Hinglish"

    if classification in ENGLISH_CLASSES:
        return "English"

    return None


def count_reactions(text):

    text = text.lower()

    matches = []

    for word in REACTION_WORDS:

        if re.search(
            r"(?<!\w)" + re.escape(word) + r"(?!\w)",
            text
        ):

            matches.append(word)

    return matches


def evaluate_candidate(
    candidate,
    result,
    approval
):

    if not approval:
        return None, "Source approval missing"

    if approval.get(
        "approved_for_testing"
    ) is not True:

        return None, "Testing approval missing"

    if approval.get(
        "permission_reviewed"
    ) is not True:

        return None, "Permission review missing"

    if not approval.get("permission_evidence"):

        return None, "Permission evidence missing"

    if candidate.get("license") not in ALLOWED_LICENSES:

        return None, "Unsupported license"

    if approval.get("sha1") != candidate.get("sha1"):

        return None, "Approval checksum mismatch"

    checksum = candidate.get("sha1", "")

    if not re.fullmatch(
        r"[0-9a-fA-F]{40}",
        checksum
    ):

        return None, "Invalid source checksum"

    if not result:

        return None, "Speech analysis missing"

    if result.get("status") != "completed":

        return None, "Speech analysis incomplete"

    if result.get("download_verified") is not True:

        return None, "Download not verified"

    if result.get("source_page") != candidate.get(
        "source_page"
    ):

        return None, "Source page mismatch"

    if result.get("license") != candidate.get(
        "license"
    ):

        return None, "License mismatch"

    if result.get("downloaded_bytes") != candidate.get(
        "size_bytes"
    ):

        return None, "Source size mismatch"

    if result.get("duration", 0) < MIN_VIDEO_DURATION:

        return None, "Video too short"

    language_group = get_language_group(result)

    if not language_group:

        return None, "Unsupported speech classification"

    valid_samples = [

        sample

        for sample in result.get("samples", [])

        if sample.get("speech_detected") is True

        and sample.get(
            "language_probability", 0
        ) >= MIN_CONFIDENCE

        and sample.get(
            "speech_seconds", 0
        ) >= MIN_SPEECH_SECONDS

        and sample.get(
            "detected_language"
        ) in ["hi", "en"]

    ]

    if not valid_samples:

        return None, "Insufficient confident speech"

    languages = {
        sample["detected_language"]
        for sample in valid_samples
    }

    if language_group == "Hindi/Hinglish":

        if "hi" not in languages and not any(
            sample.get("hindi_script_detected")
            for sample in valid_samples
        ):

            return None, "Hindi speech evidence missing"

    if language_group == "English":

        if "en" not in languages:

            return None, "English speech evidence missing"

    average_confidence = sum(

        sample["language_probability"]

        for sample in valid_samples

    ) / len(valid_samples)

    speech_ratios = []

    for sample in valid_samples:

        duration = sample.get("sample_duration", 0)

        if duration > 0:

            speech_ratios.append(
                min(
                    1.0,
                    sample["speech_seconds"] / duration
                )
            )

    average_speech_ratio = (

        sum(speech_ratios) / len(speech_ratios)

        if speech_ratios else 0

    )

    transcript = " ".join(

        sample.get("transcript_preview", "")

        for sample in valid_samples

    )

    reactions = count_reactions(transcript)

    language_bonus = (

        30 if language_group == "Hindi/Hinglish"

        else 0

    )

    source_score = min(

        20,

        max(0, candidate.get("priority_score", 0)) / 5

    )

    confidence_score = average_confidence * 30

    speech_score = average_speech_ratio * 20

    reaction_score = min(20, len(reactions) * 4)

    final_score = round(

        language_bonus

        + source_score

        + confidence_score

        + speech_score

        + reaction_score,

        2

    )

    selected = {

        "title": candidate["title"],

        "author": candidate["author"],

        "platform": candidate.get("platform"),

        "source_page": candidate["source_page"],

        "download_url": candidate["download_url"],

        "sha1": checksum,

        "size_bytes": candidate["size_bytes"],

        "license": candidate["license"],

        "license_url": candidate["license_url"],

        "duration": result["duration"],

        "language_group": language_group,

        "speech_classification": result["classification"],

        "average_language_confidence": round(
            average_confidence, 4
        ),

        "average_speech_ratio": round(
            average_speech_ratio, 4
        ),

        "valid_audio_samples": len(valid_samples),

        "reaction_keywords": reactions,

        "total_reaction_keywords": len(reactions),

        "selection_score": final_score,

        "score_breakdown": {

            "language_priority": language_bonus,

            "source_relevance": round(source_score, 2),

            "language_confidence": round(
                confidence_score, 2
            ),

            "speech_density": round(speech_score, 2),

            "reaction_keywords": reaction_score

        },

        "permission_reviewed": True,

        "permission_evidence": approval[
            "permission_evidence"
        ],

        "attribution_draft": candidate.get(
            "attribution_draft"
        ),

        "download_verified": True,

        "language_verified": False,

        "commentary_verified": False,

        "selected_for_testing": True,

        "approved_for_clipping": False,

        "approved_for_publishing": False,

        "human_review_required": True

    }

    return selected, None


def select_daily_sources(eligible):

    hindi = sorted(

        [

            item for item in eligible

            if item["language_group"] == "Hindi/Hinglish"

        ],

        key=lambda item: item["selection_score"],

        reverse=True

    )

    english = sorted(

        [

            item for item in eligible

            if item["language_group"] == "English"

        ],

        key=lambda item: item["selection_score"],

        reverse=True

    )

    selected = []

    seen_pages = set()

    seen_hashes = set()

    def add_group(items, target):

        count = 0

        for item in items:

            if count >= target:
                break

            page = item["source_page"]

            checksum = item["sha1"].lower()

            if page in seen_pages:
                continue

            if checksum in seen_hashes:
                continue

            selected.append(item)

            seen_pages.add(page)

            seen_hashes.add(checksum)

            count += 1

        return count

    hindi_count = add_group(
        hindi, DAILY_HINDI_TARGET
    )

    english_count = add_group(
        english, DAILY_ENGLISH_TARGET
    )

    return selected, hindi_count, english_count


def main():

    candidates = load_json(
        CANDIDATES
    )["candidates"]

    speech = load_json(
        SPEECH_REPORT
    )["results"]

    config = load_json(APPROVALS)

    if config.get("automatic_publishing") is not False:

        raise RuntimeError(
            "Automatic publishing must remain disabled"
        )

    approvals = {

        item["download_url"]: item

        for item in config.get("sources", [])

    }

    speech_by_url = {

        item["download_url"]: item

        for item in speech

    }

    eligible = []

    rejected = Counter()

    seen_urls = set()

    for candidate in candidates:

        url = candidate["download_url"]

        if url in seen_urls:

            rejected["Duplicate source URL"] += 1

            continue

        seen_urls.add(url)

        result = speech_by_url.get(url)

        approval = approvals.get(url)

        selected, reason = evaluate_candidate(

            candidate,

            result,

            approval

        )

        if selected:

            eligible.append(selected)

        else:

            rejected[reason] += 1

    eligible.sort(

        key=lambda item: item["selection_score"],

        reverse=True

    )

    selected, hindi_count, english_count = (
        select_daily_sources(eligible)
    )

    report = {

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "selection_version": 1,

        "total_input_candidates": len(candidates),

        "speech_analyzed_candidates": len(speech),

        "eligible_candidates": len(eligible),

        "rejected_candidates": sum(rejected.values()),

        "rejection_reasons": dict(rejected),

        "daily_target": {

            "Hindi/Hinglish": DAILY_HINDI_TARGET,

            "English": DAILY_ENGLISH_TARGET

        },

        "selected_hindi_hinglish": hindi_count,

        "selected_english": english_count,

        "total_selected": len(selected),

        "unfilled_hindi_slots": (
            DAILY_HINDI_TARGET - hindi_count
        ),

        "unfilled_english_slots": (
            DAILY_ENGLISH_TARGET - english_count
        ),

        "daily_target_met": (

            hindi_count == DAILY_HINDI_TARGET

            and english_count == DAILY_ENGLISH_TARGET

        ),

        "automatic_publishing": False,

        "approved_for_clipping": 0,

        "approved_for_publishing": 0,

        "human_review_required": True,

        "eligible_sources": eligible,

        "selected_sources": selected

    }

    destination = OUTPUT / "daily_selection.json"

    destination.write_text(

        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),

        encoding="utf-8"

    )

    print("==============================")

    print("GyaanDose automatic source selection")

    print("Input candidates:", len(candidates))

    print("Speech reports:", len(speech))

    print("Eligible candidates:", len(eligible))

    print("Hindi/Hinglish selected:", hindi_count)

    print("English selected:", english_count)

    print("Total selected:", len(selected))

    print("Daily target met:", report["daily_target_met"])

    print("Approved for publishing: 0")

    print("==============================")

    if not selected:

        print(
            "No eligible sources. "
            "Editing and publishing must remain blocked."
        )

    for item in selected:

        print("------------------------------")

        print("Title:", item["title"])

        print("Language:", item["language_group"])

        print("Score:", item["selection_score"])

    print("Report saved:", destination)


if __name__ == "__main__":

    main()
