
import json
import re

from pathlib import Path
from collections import Counter

SOURCE = Path("hindi_output/hindi_candidates.json")
OUTPUT = Path("hindi_output")

OUTPUT.mkdir(exist_ok=True)

GAMING_KEYWORDS = [
    "gta", "gta 5", "gta v",
    "minecraft", "bgmi", "pubg",
    "free fire", "valorant",
    "fortnite", "roblox",
    "palworld", "gaming",
    "gameplay", "simulator",
    "clutch", "headshot",
    "rank push", "speedrun",
    "walkthrough", "esports",
    "गेमिंग", "गेमप्ले"
]

EXCLUDED_KEYWORDS = [
    "podcast", "movie reaction",
    "movie review", "trailer reaction",
    "political", "election",
    "mann ki baat", "news broadcast",
    "press conference",
    "bollywood", "interview",
    "cash game", "poker",
    "anime reaction", "movie trailer"
]

PREFERRED_CHANNELS = [
    "varun the gamer",
    "varun the gamer 2.0",
    "sumitop",
    "sumitop extra",
    "hsayop",
    "naajayaz gamer",
    "ajmeer ali",
    "deep ryze",
    "himanshuxgaming",
    "ind kunal",
    "danavabhi yt"
]

MIN_VIEWS = 1000
MAX_PER_CHANNEL = 3
SHORTLIST_LIMIT = 30


def normalize(text):

    return " ".join(
        str(text).lower().split()
    )


def contains_keyword(text, keyword):

    return bool(
        re.search(
            r"(?<!\w)"
            + re.escape(keyword)
            + r"(?!\w)",
            text
        )
    )


def filter_candidate(candidate):

    title = normalize(
        candidate.get("title", "")
    )

    channel = normalize(
        candidate.get("channel", "")
    )

    language = normalize(
        candidate.get(
            "declared_audio_language", ""
        )
    )

    if not (
        language == "hi"
        or language.startswith("hi-")
    ):

        return False, "Hindi audio not declared"

    if candidate.get(
        "youtube_license"
    ) != "creativeCommon":

        return False, "Unsupported license"

    if any(
        contains_keyword(title, word)
        for word in EXCLUDED_KEYWORDS
    ):

        return False, "Non-gaming content"

    gaming_matches = [
        word for word in GAMING_KEYWORDS
        if contains_keyword(title, word)
    ]

    if not gaming_matches:

        return False, "Gaming relevance unclear"

    if candidate.get("views", 0) < MIN_VIEWS:

        return False, "Below minimum views"

    candidate["gaming_keywords"] = (
        gaming_matches
    )

    score = float(
        candidate.get("score", 0)
    )

    if channel in PREFERRED_CHANNELS:

        score *= 1.15

    candidate["filtered_score"] = round(
        score, 2
    )

    return True, "Passed discovery filter"


def check_source(candidate):

    missing = []

    if not candidate.get("rights_verified"):

        missing.append(
            "Copyright ownership not verified"
        )

    if not candidate.get("language_verified"):

        missing.append(
            "Actual Hindi speech not verified"
        )

    if not candidate.get(
        "authorized_source_file"
    ):

        missing.append(
            "Authorized video file unavailable"
        )

    missing.extend([
        "Game publisher rights review required",
        "Third-party audio review required"
    ])

    candidate["source_verification"] = {
        "license_metadata_detected": (
            candidate.get("youtube_license")
            == "creativeCommon"
        ),
        "verification_status": "pending",
        "missing_requirements": missing,
        "human_review_required": True
    }

    candidate["approved_for_clipping"] = False

    candidate["approved_for_publishing"] = False

    return candidate


def main():

    if not SOURCE.exists():

        raise FileNotFoundError(
            "Run Hindi discovery first."
        )

    data = json.loads(
        SOURCE.read_text(encoding="utf-8")
    )

    candidates = data["candidates"]

    accepted = []
    rejected = Counter()
    seen = set()

    for original in candidates:

        candidate = dict(original)

        video_id = candidate.get("video_id")

        if not video_id:

            rejected["Missing video ID"] += 1
            continue

        if video_id in seen:

            rejected["Duplicate video"] += 1
            continue

        seen.add(video_id)

        passed, reason = filter_candidate(
            candidate
        )

        if not passed:

            rejected[reason] += 1
            continue

        candidate = check_source(candidate)

        accepted.append(candidate)

    accepted.sort(
        key=lambda c: c["filtered_score"],
        reverse=True
    )

    shortlist = []
    channel_counts = Counter()

    for candidate in accepted:

        channel = candidate.get(
            "channel_id",
            candidate.get("channel", "")
        )

        if channel_counts[channel] >= MAX_PER_CHANNEL:

            continue

        shortlist.append(candidate)

        channel_counts[channel] += 1

        if len(shortlist) >= SHORTLIST_LIMIT:

            break

    result = {
        "target_language": "Hindi/Hinglish",
        "total_input_candidates": len(candidates),
        "passed_gaming_filter": len(accepted),
        "rejected_candidates": sum(
            rejected.values()
        ),
        "rejection_reasons": dict(rejected),
        "shortlisted_candidates": len(shortlist),
        "maximum_per_channel": MAX_PER_CHANNEL,
        "approved_for_clipping": 0,
        "approved_for_publishing": 0,
        "human_review_required": True,
        "candidates": shortlist
    }

    path = OUTPUT / "hindi_shortlist.json"

    path.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Hindi gaming filtering completed!")
    print("Input candidates:", len(candidates))
    print("Passed filter:", len(accepted))
    print("Rejected:", sum(rejected.values()))
    print("Shortlisted:", len(shortlist))
    print("Approved for clipping: 0")

    print("Rejection reasons:")

    for reason, count in rejected.items():

        print(reason, ":", count)

    for i, candidate in enumerate(
        shortlist[:10], 1
    ):

        print("------------------------------")
        print("Rank:", i)
        print("Channel:", candidate["channel"])
        print("Title:", candidate["title"])
        print("Views:", candidate["views"])
        print("Score:", candidate["filtered_score"])
        print("Source verification: Pending")

    print("==============================")


if __name__ == "__main__":
    main()
