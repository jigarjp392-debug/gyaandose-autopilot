
import os
import json
import urllib.request
import urllib.parse

from pathlib import Path
from datetime import datetime, timezone, timedelta

API_KEY = os.environ.get("YOUTUBE_API_KEY")

OUTPUT = Path("hindi_output")
OUTPUT.mkdir(exist_ok=True)

BASE = "https://www.googleapis.com/youtube/v3"

QUERIES = [
    "Hindi gaming funny moments",
    "Hindi gaming livestream highlights",
    "Hindi GTA 5 funny moments",
    "Hindi Minecraft gameplay",
    "Hindi BGMI clutch moments",
    "Hindi Free Fire gameplay",
    "Hinglish gaming reactions",
    "Techno Gamerz gameplay",
    "GamerFleet gaming",
    "Live Insaan gaming",
    "Mythpat gaming",
    "Total Gaming gameplay",
    "Dynamo Gaming highlights",
    "MortaL BGMI gameplay",
    "Chapati Hindustani Gamer gameplay"
]


def api_request(endpoint, params):

    params["key"] = API_KEY

    url = (
        BASE + "/" + endpoint + "?"
        + urllib.parse.urlencode(params)
    )

    with urllib.request.urlopen(
        url, timeout=30
    ) as response:

        return json.load(response)


def search_videos():

    published_after = (
        datetime.now(timezone.utc)
        - timedelta(days=180)
    ).strftime("%Y-%m-%dT%H:%M:%SZ")

    found = {}

    for query in QUERIES:

        print("Searching:", query)

        result = api_request(
            "search",
            {
                "part": "snippet",
                "q": query,
                "type": "video",
                "videoLicense": "creativeCommon",
                "videoDuration": "long",
                "relevanceLanguage": "hi",
                "regionCode": "IN",
                "publishedAfter": published_after,
                "maxResults": 20,
                "order": "relevance"
            }
        )

        for item in result.get("items", []):

            video_id = item["id"]["videoId"]

            if video_id not in found:

                found[video_id] = {
                    "video_id": video_id,
                    "matched_queries": []
                }

            found[video_id][
                "matched_queries"
            ].append(query)

    return found


def get_video_details(found):

    ids = list(found)
    candidates = []

    for offset in range(0, len(ids), 50):

        batch = ids[offset:offset + 50]

        result = api_request(
            "videos",
            {
                "part": (
                    "snippet,statistics,"
                    "status,contentDetails"
                ),
                "id": ",".join(batch)
            }
        )

        for item in result.get("items", []):

            status = item.get("status", {})

            if status.get("license") != "creativeCommon":
                continue

            snippet = item["snippet"]
            stats = item.get("statistics", {})

            video_id = item["id"]

            views = int(
                stats.get("viewCount", 0)
            )

            likes = int(
                stats.get("likeCount", 0)
            )

            comments = int(
                stats.get("commentCount", 0)
            )

            published = datetime.fromisoformat(
                snippet["publishedAt"].replace(
                    "Z", "+00:00"
                )
            )

            age = max(
                1,
                (
                    datetime.now(timezone.utc)
                    - published
                ).days
            )

            score = (
                views
                + likes * 5
                + comments * 10
            ) / age

            language = snippet.get(
                "defaultAudioLanguage", ""
            )

            if language.lower().startswith("hi"):
                score *= 1.35

            candidates.append({
                "video_id": video_id,
                "title": snippet["title"],
                "channel": snippet["channelTitle"],
                "channel_id": snippet["channelId"],
                "url": (
                    "https://www.youtube.com/watch?v="
                    + video_id
                ),
                "published_at": snippet["publishedAt"],
                "duration": item.get(
                    "contentDetails", {}
                ).get("duration"),
                "declared_audio_language": language,
                "views": views,
                "likes": likes,
                "comments": comments,
                "score": round(score, 2),
                "matched_queries": found[video_id][
                    "matched_queries"
                ],
                "youtube_license": "creativeCommon",
                "language_verified": False,
                "rights_verified": False,
                "authorized_source_file": None,
                "approved_for_clipping": False,
                "approved_for_publishing": False
            })

    return sorted(
        candidates,
        key=lambda c: c["score"],
        reverse=True
    )


def main():

    if not API_KEY:

        raise RuntimeError(
            "YOUTUBE_API_KEY is missing."
        )

    found = search_videos()

    candidates = get_video_details(found)

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "target_language": "Hindi/Hinglish",
        "total_search_queries": len(QUERIES),
        "total_candidates": len(candidates),
        "approved_candidates": 0,
        "candidates": candidates,
        "human_review_required": True
    }

    path = OUTPUT / "hindi_candidates.json"

    path.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Hindi gaming discovery completed!")
    print("Candidates:", len(candidates))

    for candidate in candidates[:10]:

        print("------------------------------")
        print("Channel:", candidate["channel"])
        print("Title:", candidate["title"])
        print("Score:", candidate["score"])
        print("Views:", candidate["views"])

    print("==============================")


if __name__ == "__main__":
    main()
