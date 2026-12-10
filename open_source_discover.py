
import json
import re
import time
import html
import urllib.request
import urllib.parse

from pathlib import Path
from datetime import datetime, timezone

OUTPUT = Path("open_source_output")
OUTPUT.mkdir(exist_ok=True)

COMMONS_API = (
    "https://commons.wikimedia.org/w/api.php"
)

ARCHIVE_API = (
    "https://archive.org/advancedsearch.php"
)

MAX_BYTES = 500 * 1024 * 1024

QUERIES = [
    "Hindi gaming",
    "Hindi gameplay",
    "Hinglish gaming",
    "Hindi gaming commentary",
    "Hindi Minecraft gameplay",
    "Hindi Luanti gameplay",
    "Hindi Minetest gameplay",
    "Hindi SuperTuxKart gameplay",
    "Hindi GTA gameplay",
    "Hindi gaming livestream",
    "हिंदी गेमिंग",
    "हिंदी गेमप्ले"
]

VIDEO_EXTENSIONS = (
    ".mp4", ".webm", ".mkv",
    ".ogv", ".mov", ".avi"
)

ERRORS = []


def request_json(url, params=None):

    if params:

        url += "?" + urllib.parse.urlencode(
            params, doseq=True
        )

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "GyaanDoseGamingDiscovery/1.0 "
                "(https://github.com/"
                "jigarjp392-debug/"
                "gyaandose-autopilot)"
            ),
            "Accept": "application/json"
        }
    )

    time.sleep(1)

    with urllib.request.urlopen(
        request, timeout=45
    ) as response:

        return json.load(response)


def clean(value):

    if isinstance(value, list):

        value = " ".join(
            str(item) for item in value
        )

    return html.unescape(
        re.sub(
            r"<[^>]+>",
            " ",
            str(value or "")
        )
    ).strip()


def identify_license(value):

    value = clean(value).lower()

    urls = re.findall(
        r"https?://creativecommons\.org/"
        r"[^\s\"<>]+",
        value
    )

    for url in urls:

        path = urllib.parse.urlparse(
            url
        ).path

        if re.fullmatch(
            r"/licenses/by/[1-4]\.0/?",
            path
        ):

            return "CC BY", url

        if re.fullmatch(
            r"/publicdomain/zero/1\.0/?",
            path
        ):

            return "CC0", url

        if re.fullmatch(
            r"/publicdomain/mark/1\.0/?",
            path
        ):

            return "Public Domain Mark", url

    return None, None


def language_score(text):

    text = clean(text).lower()

    keywords = [
        "hindi", "hinglish",
        "हिंदी", "हिन्दी",
        "हिंग्लिश"
    ]

    if text in ["hi", "hin", "hi-in"]:

        return 10

    if any(
        keyword in text
        for keyword in keywords
    ):

        return 10

    return 0


def make_candidate(
    platform, title, author,
    source_page, download_url,
    license_name, license_url,
    size, description, language,
    checksum
):

    score = language_score(
        title + " " + description
    )

    score += language_score(language)

    if license_name == "CC BY":

        score += 5

    return {
        "platform": platform,
        "title": title,
        "author": author,
        "source_page": source_page,
        "download_url": download_url,
        "license": license_name,
        "license_url": license_url,
        "size_bytes": size,
        "sha1": checksum,
        "description": description[:2000],
        "declared_language": language,
        "priority_score": score,
        "direct_download_discovered": True,
        "license_metadata_detected": True,
        "download_verified": False,
        "rights_verified": False,
        "language_verified": False,
        "commentary_verified": False,
        "approved_for_testing": False,
        "approved_for_clipping": False,
        "approved_for_publishing": False,
        "human_review_required": True,
        "attribution_draft": (
            f"{title} by {author}. "
            f"Source: {source_page}. "
            f"License metadata: "
            f"{license_name} ({license_url})."
        )
    }


def discover_commons():

    found = {}

    for query in QUERIES:

        print("Wikimedia search:", query)

        try:

            data = request_json(
                COMMONS_API,
                {
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": (
                        query + " filetype:video"
                    ),
                    "gsrnamespace": 6,
                    "gsrlimit": 10,
                    "prop": "imageinfo",
                    "iiprop": (
                        "url|mime|size|sha1|"
                        "extmetadata"
                    ),
                    "iiextmetadatalanguage": "en",
                    "format": "json",
                    "formatversion": 2
                }
            )

            if "error" in data:

                raise RuntimeError(
                    str(data["error"])
                )

            pages = data.get(
                "query", {}
            ).get("pages", [])

            for page in pages:

                infos = page.get(
                    "imageinfo", []
                )

                if not infos:

                    continue

                info = infos[0]

                if not info.get(
                    "mime", ""
                ).startswith("video/"):

                    continue

                size = int(
                    info.get("size", 0)
                )

                if not 0 < size <= MAX_BYTES:

                    continue

                url = info.get("url", "")

                if not url.startswith(
                    "https://upload.wikimedia.org/"
                ):

                    continue

                metadata = info.get(
                    "extmetadata", {}
                )

                def field(name):

                    return clean(
                        metadata.get(
                            name, {}
                        ).get("value", "")
                    )

                if field("Restrictions"):

                    continue

                license_name, license_url = (
                    identify_license(
                        field("LicenseUrl")
                    )
                )

                if not license_name:

                    continue

                title = page.get("title", "")

                description = field(
                    "ImageDescription"
                )

                if not language_score(
                    title + " " + description
                ):

                    continue

                candidate = make_candidate(
                    "Wikimedia Commons",
                    title,
                    field("Artist")
                    or "Unknown",
                    info.get(
                        "descriptionurl", ""
                    ),
                    url,
                    license_name,
                    license_url,
                    size,
                    description,
                    "",
                    info.get("sha1", "")
                )

                found[url] = candidate

        except Exception as error:

            ERRORS.append({
                "platform": "Wikimedia Commons",
                "query": query,
                "error": str(error)
            })

    return list(found.values())


def discover_archive():

    identifiers = set()
    found = {}

    for query in QUERIES:

        print("Internet Archive search:", query)

        try:

            data = request_json(
                ARCHIVE_API,
                {
                    "q": (
                        'mediatype:movies AND '
                        f'({query}) AND '
                        'licenseurl:*'
                    ),
                    "fl[]": ["identifier"],
                    "rows": 10,
                    "page": 1,
                    "output": "json"
                }
            )

            if "response" not in data:

                raise RuntimeError(
                    "Missing search response"
                )

            for item in data["response"].get(
                "docs", []
            ):

                identifier = item.get(
                    "identifier"
                )

                if identifier:

                    identifiers.add(identifier)

        except Exception as error:

            ERRORS.append({
                "platform": "Internet Archive",
                "query": query,
                "error": str(error)
            })

    for identifier in sorted(identifiers):

        try:

            safe_id = urllib.parse.quote(
                identifier, safe=""
            )

            data = request_json(
                "https://archive.org/metadata/"
                + safe_id
            )

            metadata = data.get(
                "metadata", {}
            )

            restricted = clean(
                metadata.get(
                    "access-restricted-item",
                    ""
                )
            ).lower()

            if restricted in [
                "true", "1", "yes"
            ]:

                continue

            license_name, license_url = (
                identify_license(
                    metadata.get(
                        "licenseurl", ""
                    )
                )
            )

            if not license_name:

                continue

            title = clean(
                metadata.get("title")
            )

            description = clean(
                metadata.get("description")
            )

            language = clean(
                metadata.get("language")
            )

            if not (
                language_score(language)
                or language_score(
                    title + " " + description
                )
            ):

                continue

            author = clean(
                metadata.get("creator")
            ) or "Unknown"

            for file in data.get("files", []):

                name = file.get("name", "")

                if file.get(
                    "source"
                ) != "original":

                    continue

                if clean(
                    file.get("private")
                ).lower() in [
                    "true", "1", "yes"
                ]:

                    continue

                if not name.lower().endswith(
                    VIDEO_EXTENSIONS
                ):

                    continue

                size = int(
                    file.get("size") or 0
                )

                if not 0 < size <= MAX_BYTES:

                    continue

                url = (
                    "https://archive.org/download/"
                    + safe_id
                    + "/"
                    + urllib.parse.quote(
                        name, safe="/"
                    )
                )

                candidate = make_candidate(
                    "Internet Archive",
                    title,
                    author,
                    "https://archive.org/details/"
                    + safe_id,
                    url,
                    license_name,
                    license_url,
                    size,
                    description,
                    language,
                    file.get("sha1", "")
                )

                found[url] = candidate

        except Exception as error:

            ERRORS.append({
                "platform": "Internet Archive",
                "identifier": identifier,
                "error": str(error)
            })

    return list(found.values())


def main():

    commons = discover_commons()
    archive = discover_archive()

    candidates = commons + archive

    candidates.sort(
        key=lambda item: item["priority_score"],
        reverse=True
    )

    report = {
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "target_language": "Hindi/Hinglish",
        "platforms": [
            "Wikimedia Commons",
            "Internet Archive"
        ],
        "commons_candidates": len(commons),
        "archive_candidates": len(archive),
        "total_candidates": len(candidates),
        "approved_candidates": 0,
        "approved_for_publishing": 0,
        "error_count": len(ERRORS),
        "errors": ERRORS,
        "human_review_required": True,
        "candidates": candidates
    }

    destination = (
        OUTPUT / "open_source_candidates.json"
    )

    destination.write_text(
        json.dumps(
            report,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Open-license discovery completed!")
    print("Wikimedia candidates:", len(commons))
    print("Archive candidates:", len(archive))
    print("Total candidates:", len(candidates))
    print("Approved candidates: 0")
    print("Request errors:", len(ERRORS))

    for candidate in candidates[:10]:

        print("------------------------------")
        print("Title:", candidate["title"])
        print("Author:", candidate["author"])
        print("Platform:", candidate["platform"])
        print("License:", candidate["license"])
        print("Score:", candidate["priority_score"])

    print("==============================")


if __name__ == "__main__":
    main()
