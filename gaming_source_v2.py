
import json
import re

from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

import open_source_discover as source

OUTPUT = Path("gaming_source_output")
OUTPUT.mkdir(exist_ok=True)

QUERIES = [
    "gaming gameplay commentary",
    "video game livestream",
    "gaming funny moments",
    "gaming streamer commentary",
    "Hindi gaming gameplay",
    "Hinglish gaming gameplay",
    "Minecraft gameplay",
    "Minecraft commentary",
    "Luanti gameplay",
    "Minetest gameplay",
    "SuperTuxKart gameplay",
    "GTA 5 gameplay",
    "Xonotic gameplay",
    "OpenArena gameplay",
    "0 A.D. gameplay",
    "Fantastic Contraption gameplay",
    "OpenTTD gameplay",
    "Battle for Wesnoth gameplay",
    "FlightGear gameplay",
    "Simulator gameplay"
]

GAMES = [
    "minecraft",
    "luanti",
    "minetest",
    "supertuxkart",
    "gta",
    "grand theft auto",
    "xonotic",
    "openarena",
    "0 a.d.",
    "fantastic contraption",
    "openttd",
    "battle for wesnoth",
    "flightgear",
    "simulator",
    "free fire",
    "bgmi",
    "pubg",
    "valorant",
    "roblox",
    "fortnite"
]

EXCLUDED = [
    "casino",
    "gambling",
    "betting",
    "sportsbook",
    "poker",
    "blackjack",
    "roulette",
    "baccarat",
    "teen patti",
    "andar bahar",
    "slot machine",
    "high rollers",
    "live dealer",
    "real money gaming"
]

COMMENTARY = [
    "commentary",
    "livestream",
    "live stream",
    "streamer",
    "reaction",
    "voice",
    "funny moments",
    "let's play",
    "lets play",
    "walkthrough",
    "playthrough"
]

MAX_SHORTLIST = 40
MAX_PER_GAME = 8

original_language_score = source.language_score


def contains(text, keyword):

    return bool(
        re.search(
            r"(?<!\w)"
            + re.escape(keyword)
            + r"(?!\w)",
            text.lower()
        )
    )


def enable_broad_discovery():

    source.QUERIES = QUERIES

    # Allow all languages during discovery.
    # Actual language will be checked later.
    source.language_score = lambda text: 1


def evaluate(candidate):

    title = candidate.get(
        "title", ""
    ).lower()

    description = candidate.get(
        "description", ""
    ).lower()

    text = title + " " + description

    if any(
        contains(text, word)
        for word in EXCLUDED
    ):

        return None, "Gambling content"

    games = [
        game for game in GAMES
        if contains(text, game)
    ]

    gameplay_terms = [
        "gameplay",
        "gaming",
        "video game",
        "playthrough",
        "walkthrough",
        "let's play",
        "lets play"
    ]

    if not games and not any(
        contains(text, word)
        for word in gameplay_terms
    ):

        return None, "Gaming relevance unclear"

    if candidate.get("author") in [
        "", "Unknown", None
    ]:

        return None, "Creator information missing"

    commentary_matches = [
        word for word in COMMENTARY
        if contains(text, word)
    ]

    language = candidate.get(
        "declared_language", ""
    )

    hindi_metadata = bool(
        original_language_score(language)
        or original_language_score(text)
    )

    score = 0

    if games:

        score += 20

    if hindi_metadata:

        score += 30

    score += min(
        len(commentary_matches) * 8,
        24
    )

    if candidate["license"] == "CC BY":

        score += 10

    elif candidate["license"] == "CC0":

        score += 8

    if candidate["platform"] == (
        "Wikimedia Commons"
    ):

        score += 5

    if candidate.get("sha1"):

        score += 5

    candidate["priority_score"] = score

    candidate["detected_games"] = games

    candidate["commentary_indicators"] = (
        commentary_matches
    )

    candidate["hindi_metadata_detected"] = (
        hindi_metadata
    )

    candidate["speech_analysis"] = {
        "status": "pending",
        "method": "faster-whisper",
        "target_languages": ["hi", "en"],
        "detected_language": None,
        "speech_detected": None,
        "language_probability": None
    }

    candidate["rights_verified"] = False
    candidate["language_verified"] = False
    candidate["commentary_verified"] = False

    candidate["approved_for_testing"] = False
    candidate["approved_for_clipping"] = False
    candidate["approved_for_publishing"] = False

    candidate["human_review_required"] = True

    return candidate, "Accepted for review"


def main():

    enable_broad_discovery()

    source.ERRORS.clear()

    try:

        commons = source.discover_commons()

        archive = source.discover_archive()

    finally:

        source.language_score = (
            original_language_score
        )

    candidates = commons + archive

    accepted = []
    rejected = Counter()
    seen = set()

    for candidate in candidates:

        url = candidate["download_url"]

        if url in seen:

            rejected["Duplicate URL"] += 1
            continue

        seen.add(url)

        result, reason = evaluate(candidate)

        if result is None:

            rejected[reason] += 1
            continue

        accepted.append(result)

    accepted.sort(
        key=lambda item: item["priority_score"],
        reverse=True
    )

    shortlist = []
    game_counts = Counter()

    for candidate in accepted:

        games = candidate["detected_games"]

        game = games[0] if games else "Other"

        if game_counts[game] >= MAX_PER_GAME:

            continue

        shortlist.append(candidate)

        game_counts[game] += 1

        if len(shortlist) >= MAX_SHORTLIST:

            break

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "discovery_version": 2,
        "target_languages": [
            "Hindi",
            "Hinglish",
            "English"
        ],
        "search_queries_per_platform": len(
            QUERIES
        ),
        "commons_candidates": len(commons),
        "archive_candidates": len(archive),
        "total_discovered": len(candidates),
        "passed_filter": len(accepted),
        "rejected_candidates": sum(
            rejected.values()
        ),
        "rejection_reasons": dict(rejected),
        "shortlisted_candidates": len(shortlist),
        "game_distribution": dict(game_counts),
        "hindi_metadata_candidates": sum(
            bool(c["hindi_metadata_detected"])
            for c in shortlist
        ),
        "speech_analysis_pending": len(shortlist),
        "verified_hindi_candidates": 0,
        "verified_english_candidates": 0,
        "approved_for_testing": 0,
        "approved_for_publishing": 0,
        "error_count": len(source.ERRORS),
        "errors": source.ERRORS,
        "human_review_required": True,
        "candidates": shortlist
    }

    path = OUTPUT / "gaming_source_candidates.json"

    path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Gaming source discovery completed!")
    print("Wikimedia:", len(commons))
    print("Internet Archive:", len(archive))
    print("Total discovered:", len(candidates))
    print("Passed filter:", len(accepted))
    print("Rejected:", sum(rejected.values()))
    print("Shortlisted:", len(shortlist))
    print("Hindi metadata candidates:",
          report["hindi_metadata_candidates"])
    print("Speech analysis pending:", len(shortlist))
    print("Request errors:", len(source.ERRORS))
    print("Approved for publishing: 0")

    for candidate in shortlist[:10]:

        print("------------------------------")
        print("Title:", candidate["title"])
        print("Author:", candidate["author"])
        print("Platform:", candidate["platform"])
        print("License:", candidate["license"])
        print("Games:", candidate["detected_games"])
        print("Score:", candidate["priority_score"])
        print("Speech analysis: Pending")

    print("==============================")


if __name__ == "__main__":
    main()
