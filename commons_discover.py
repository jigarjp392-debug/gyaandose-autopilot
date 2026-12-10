
import json
import re
import html
import time
import urllib.request
import urllib.parse
from pathlib import Path
from datetime import datetime, timezone

API_URL = "https://commons.wikimedia.org/w/api.php"

USER_AGENT = (
    "GyaanDoseGaming/1.0 "
    "(https://github.com/jigarjp392-debug/"
    "gyaandose-autopilot)"
)

OUTPUT = Path("commons_output")
OUTPUT.mkdir(exist_ok=True)

SEARCHES = [
    "gaming gameplay",
    "video game gameplay",
    "gaming commentary",
    "gaming livestream",
    "Minecraft gameplay",
    "Minetest gameplay",
    "Luanti gameplay",
    "SuperTuxKart gameplay",
    "OpenArena gameplay",
    "Xonotic gameplay",
    "0 A.D. gameplay",
    "Hindi gaming",
    "English gaming",
]

ALLOWED_LICENSES = {
    "cc-by-4.0",
    "cc-by-3.0",
    "cc-by-2.5",
    "cc-by-2.0",
    "cc-by-1.0",
    "cc-by-sa-4.0",
    "cc-by-sa-3.0",
    "cc-by-sa-2.5",
    "cc-by-sa-2.0",
    "cc-by-sa-1.0",
    "cc0",
    "public domain",
}


def clean_text(value):
    value = re.sub(r"<[^>]+>", " ", value)
    return " ".join(html.unescape(value).split())


def api_request(params):

    params["format"] = "json"
    params["formatversion"] = "2"

    url = (
        API_URL + "?"
        + urllib.parse.urlencode(params)
    )

    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT}
    )

    for attempt in range(3):

        try:
            with urllib.request.urlopen(
                request, timeout=60
            ) as response:

                result = json.load(response)

                if "error" in result:
                    raise RuntimeError(
                        str(result["error"])
                    )

                return result

        except Exception:

            if attempt == 2:
                raise

            time.sleep(5 * (attempt + 1))


def get_metadata(metadata, key):

    return clean_text(
        metadata.get(key, {}).get("value", "")
    )


def discover():

    candidates = {}
    successful_searches = 0

    for search in SEARCHES:

        print(f"Searching: {search}")

        try:

            result = api_request({
                "action": "query",
                "generator": "search",
                "gsrsearch": (
                    search + " filetype:video"
                ),
                "gsrnamespace": "6",
                "gsrlimit": "30",
                "prop": "imageinfo",
                "iiprop": (
                    "url|mime|size|extmetadata"
                ),
                "iiextmetadatalanguage": "en",
            })

            successful_searches += 1

        except Exception as error:

            print(f"Search failed: {error}")
            continue

        pages = result.get(
            "query", {}
        ).get("pages", [])

        for page in pages:

            info_list = page.get("imageinfo", [])

            if not info_list:
                continue

            info = info_list[0]

            mime = info.get("mime", "")

            if not mime.startswith("video/"):
                continue

            metadata = info.get("extmetadata", {})

            license_id = get_metadata(
                metadata, "License"
            ).lower()

            license_name = get_metadata(
                metadata, "LicenseShortName"
            )

            if license_id not in ALLOWED_LICENSES:
                continue

            download_url = info.get("url", "")

            if not download_url.startswith(
                "https://upload.wikimedia.org/"
            ):
                continue

            size = info.get("size", 0)

            # Avoid very large cloud downloads.
            if size > 500 * 1024 * 1024:
                continue

            title = page.get("title", "")

            description = get_metadata(
                metadata, "ImageDescription"
            )

            author = get_metadata(
                metadata, "Artist"
            )

            license_url = get_metadata(
                metadata, "LicenseUrl"
            )

            candidate = {
                "title": title,
                "search_query": search,
                "description": description,
                "author": author,
                "source_page": info.get(
                    "descriptionurl", ""
                ),
                "download_url": download_url,
                "license": license_name,
                "license_id": license_id,
                "license_url": license_url,
                "file_type": mime,
                "size_mb": round(
                    size / 1024 / 1024, 2
                ),
                "width": info.get("width", 0),
                "height": info.get("height", 0),
                "share_alike": (
                    "cc-by-sa" in license_id
                ),
                "attribution_required": (
                    license_id.startswith("cc-by")
                ),
                "attribution_text": get_metadata(
                    metadata, "Attribution"
                ),
                "restrictions": get_metadata(
                    metadata, "Restrictions"
                ),
                "credit": get_metadata(
                    metadata, "Credit"
                ),
                "language_verified": False,
                "commentary_verified": False,
                "rights_verified": False,
                "approved_for_clipping": False,
            }

            candidates[title] = candidate

        time.sleep(1)

    if successful_searches == 0:
        raise RuntimeError(
            "All Wikimedia searches failed."
        )

    return list(candidates.values())


def main():

    videos = discover()

    result = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "source": "Wikimedia Commons",
        "total_candidates": len(videos),
        "approved_for_clipping": 0,
        "videos": videos,
    }

    filename = OUTPUT / "commons_candidates.json"

    filename.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("----------------------------")
    print("Gaming discovery completed!")
    print(f"Videos found: {len(videos)}")
    print(f"Saved to: {filename}")
    print("Rights verification pending.")
    print("----------------------------")


if __name__ == "__main__":
    main()
