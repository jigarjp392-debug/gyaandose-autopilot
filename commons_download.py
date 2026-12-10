
import json
import hashlib
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

OUTPUT = Path("download_output")
OUTPUT.mkdir(exist_ok=True)

USER_AGENT = (
    "GyaanDoseGaming/1.0 "
    "(https://github.com/jigarjp392-debug/"
    "gyaandose-autopilot)"
)

VIDEO = {
    "title": "Fantastic Contraption - Gord's Lobster",
    "author": "Sarah Northway",
    "source_page": (
        "https://commons.wikimedia.org/wiki/"
        "File:Fantastic_Contraption_-_Gord%27s_Lobster.webm"
    ),
    "download_url": (
        "https://upload.wikimedia.org/wikipedia/"
        "commons/1/14/"
        "Fantastic_Contraption_-_Gord%27s_Lobster.webm"
    ),
    "license": "CC BY-SA 3.0",
    "license_url": (
        "https://creativecommons.org/licenses/by-sa/3.0/"
    ),
    "permission_ticket": "2016041110017522",
    "expected_bytes": 23493531,
    "expected_sha1": (
        "29760cdc07325d7740094b9f512949f8adcd7afe"
    ),
    "share_alike": True,
    "attribution_required": True,
    "permission_record_verified": True,
    "language_verified": False,
    "commentary_verified": False,
    "approved_for_testing": True,
    "approved_for_publishing": False,
}


def download_video():

    filename = OUTPUT / "source_video.webm"
    temporary = OUTPUT / "source_video.part"

    request = urllib.request.Request(
        VIDEO["download_url"],
        headers={"User-Agent": USER_AGENT}
    )

    print("Downloading:", VIDEO["title"])

    downloaded = 0
    checksum = hashlib.sha1()

    try:

        with urllib.request.urlopen(
            request, timeout=120
        ) as response:

            with temporary.open("wb") as file:

                while True:

                    chunk = response.read(1024 * 1024)

                    if not chunk:
                        break

                    downloaded += len(chunk)

                    if downloaded > VIDEO["expected_bytes"]:
                        raise RuntimeError(
                            "Unexpected file size."
                        )

                    file.write(chunk)
                    checksum.update(chunk)

                    print(
                        f"Downloaded: "
                        f"{downloaded / 1024 / 1024:.2f} MB"
                    )

        if downloaded != VIDEO["expected_bytes"]:
            raise RuntimeError(
                "Incomplete or changed source file."
            )

        if checksum.hexdigest() != VIDEO["expected_sha1"]:
            raise RuntimeError(
                "Source checksum verification failed."
            )

        temporary.replace(filename)

    except Exception:

        temporary.unlink(missing_ok=True)
        raise

    print("Download successful!")
    print("File integrity verified.")

    return filename


def save_metadata(filename):

    metadata = dict(VIDEO)

    metadata["local_file"] = str(filename)

    metadata["downloaded_at"] = datetime.now(
        timezone.utc
    ).isoformat()

    metadata["download_verified"] = True

    metadata["size_mb"] = round(
        filename.stat().st_size / 1024 / 1024, 2
    )

    metadata["attribution"] = (
        f"{VIDEO['title']} by {VIDEO['author']}\n"
        f"Source: {VIDEO['source_page']}\n"
        f"License: {VIDEO['license']}\n"
        f"{VIDEO['license_url']}"
    )

    metadata_file = OUTPUT / "source_metadata.json"

    metadata_file.write_text(
        json.dumps(
            metadata,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    attribution_file = OUTPUT / "attribution.txt"

    attribution_file.write_text(
        metadata["attribution"],
        encoding="utf-8"
    )

    print("Metadata saved.")
    print("Creator attribution saved.")


def main():

    filename = download_video()
    save_metadata(filename)

    print("----------------------------")
    print("GyaanDose download completed!")
    print("Video:", filename)
    print("Ready for audio analysis.")
    print("Public uploading remains disabled.")
    print("----------------------------")


if __name__ == "__main__":
    main()

