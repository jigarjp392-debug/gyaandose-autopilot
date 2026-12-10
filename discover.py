
import os
import json
import urllib.request
import urllib.parse
from pathlib import Path
from datetime import datetime, timezone, timedelta

API_KEY = os.environ["YOUTUBE_API_KEY"]

BASE_URL = "https://www.googleapis.com/youtube/v3"

SEARCHES = [
    ("BGMI Hindi livestream", "Hindi"),
    ("GTA 5 Hindi funny gameplay", "Hindi"),
    ("Minecraft Hindi livestream", "Hindi"),
    ("Free Fire Hindi livestream", "Hindi"),
    ("Minecraft English livestream", "English"),
    ("Valorant English highlights", "English"),
    ("GTA 5 English livestream", "English"),
    ("Fortnite English livestream", "English"),
]

OUTPUT = Path("gaming_output")
OUTPUT.mkdir(exist_ok=True)


def youtube_request(endpoint, params):
    params["key"] = API_KEY

    url = (
        f"{BASE_URL}/{endpoint}?"
        + urllib.parse.urlencode(params)
    )

    with urllib.request.urlopen(
        url, timeout=30
    ) as response:
        return json.load(response)


def discover_videos():
    candidates = {}

    published_after = (
        datetime.now(timezone.utc)
        - timedelta(days=90)
    ).isoformat().replace("+00:00", "Z")

    for query, language in SEARCHES:

        print(f"Searching: {query}")

        results = youtube_request(
            "search",
            {
                "part": "snippet",
                "q": query,
                "type": "video",
                "videoLicense": "creativeCommon",
                "videoDuration": "long",
                "videoCategoryId": "20",
                "order": "viewCount",
                "maxResults": 25,
                "publishedAfter": published_after,
                "relevanceLanguage": (
                    "hi" if language == "Hindi"
                    else "en"
                ),
            }
        )

        ids = [
            item["id"]["videoId"]
            for item in results.get("items", [])
        ]

        if not ids:
            continue

        details = youtube_request(
            "videos",
            {
                "part": (
                    "snippet,statistics,"
                    "status,contentDetails"
                ),
                "id": ",".join(ids),
            }
        )

        for video in details.get("items", []):

            status = video.get("status", {})

            if status.get("license") != "creativeCommon":
                continue

            if status.get("privacyStatus") != "public":
                continue

            snippet = video["snippet"]

            if snippet.get("liveBroadcastContent") in (
                "live", "upcoming"
            ):
                continue

            stats = video.get("statistics", {})

            views = int(stats.get("viewCount", 0))
            likes = int(stats.get("likeCount", 0))
            comments = int(stats.get("commentCount", 0))

            published = datetime.fromisoformat(
                snippet["publishedAt"].replace(
                    "Z", "+00:00"
                )
            )

            age_days = max(
                1,
                (
                    datetime.now(timezone.utc)
                    - published
                ).total_seconds() / 86400
            )

            score = (
                views + likes * 5 + comments * 10
            ) / age_days

            video_id = video["id"]

            candidates[video_id] = {
                "video_id": video_id,
                "title": snippet["title"],
                "channel": snippet["channelTitle"],
                "channel_id": snippet["channelId"],
                "url": (
                    "https://www.youtube.com/watch?v="
                    + video_id
                ),
                "language_candidate": language,
                "views": views,
                "likes": likes,
                "comments": comments,
                "published_at": snippet["publishedAt"],
                "duration": video[
                    "contentDetails"
                ]["duration"],
                "license": "Creative Commons",
                "popularity_score": round(score, 2),
                "rights_verified": False,
                "authorized_source_file": None,
                "approved_for_clipping": False,
            }

    ranked = sorted(
        candidates.values(),
        key=lambda video: video["popularity_score"],
        reverse=True
    )

    return ranked


def main():

    videos = discover_videos()

    hindi = [
        video for video in videos
        if video["language_candidate"] == "Hindi"
    ][:10]

    english = [
        video for video in videos
        if video["language_candidate"] == "English"
    ][:10]

    result = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "total_candidates": len(videos),
        "hindi_candidates": hindi,
        "english_candidates": english,
    }

    filename = OUTPUT / "gaming_candidates.json"

    filename.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("Gaming discovery completed!")
    print(f"Total candidates: {len(videos)}")
    print(f"Hindi shortlist: {len(hindi)}")
    print(f"English shortlist: {len(english)}")
    print(f"Saved to: {filename}")


if __name__ == "__main__":
    main()
