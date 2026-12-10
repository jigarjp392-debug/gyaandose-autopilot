
import os
import json
import argparse

from pathlib import Path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


def authenticate():

    names = [
        "YOUTUBE_CLIENT_ID",
        "YOUTUBE_CLIENT_SECRET",
        "YOUTUBE_REFRESH_TOKEN"
    ]

    for name in names:
        if not os.environ.get(name):
            raise RuntimeError(
                f"Missing GitHub secret: {name}"
            )

    credentials = Credentials(
        token=None,
        refresh_token=os.environ[
            "YOUTUBE_REFRESH_TOKEN"
        ],
        token_uri=(
            "https://oauth2.googleapis.com/token"
        ),
        client_id=os.environ[
            "YOUTUBE_CLIENT_ID"
        ],
        client_secret=os.environ[
            "YOUTUBE_CLIENT_SECRET"
        ],
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload"
        ]
    )

    try:
        credentials.refresh(Request())

    except Exception:
        raise RuntimeError(
            "YouTube authentication failed. "
            "Check OAuth secrets and token expiry."
        ) from None

    print("YouTube OAuth authentication successful")

    return credentials


def upload_video(credentials):

    video = Path(
        "shorts_output/gaming_short_01.mp4"
    )

    metadata = json.loads(
        Path(
            "metadata_output/youtube_metadata.json"
        ).read_text(encoding="utf-8")
    )

    source = json.loads(
        Path(
            "download_output/source_metadata.json"
        ).read_text(encoding="utf-8")
    )

    if source.get(
        "approved_for_publishing"
    ) is not True:

        raise RuntimeError(
            "Source is not approved for publishing"
        )

    if metadata.get(
        "approved_for_publishing"
    ) is not True:

        raise RuntimeError(
            "Metadata is not approved for publishing"
        )

    if metadata.get(
        "source_rights_verified"
    ) is not True:

        raise RuntimeError(
            "Source rights are not verified"
        )

    if not video.is_file():

        raise RuntimeError("Video file missing")

    youtube = build(
        "youtube",
        "v3",
        credentials=credentials,
        cache_discovery=False
    )

    body = {
        "snippet": {
            "title": metadata["title"],
            "description": metadata["description"],
            "tags": metadata["tags"],
            "categoryId": "20"
        },
        "status": {
            "privacyStatus": "private"
        }
    }

    media = MediaFileUpload(
        str(video),
        mimetype="video/mp4",
        chunksize=5 * 1024 * 1024,
        resumable=True
    )

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media
    )

    response = None

    while response is None:

        progress, response = request.next_chunk()

        if progress:

            print(
                "Upload progress:",
                int(progress.progress() * 100),
                "%"
            )

    print("Private video uploaded successfully")
    print("Video ID:", response["id"])


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--upload",
        action="store_true"
    )

    args = parser.parse_args()

    credentials = authenticate()

    if args.upload:

        upload_video(credentials)

    else:

        print("Authentication test PASSED")
        print("Video upload: DISABLED")
        print("No video uploaded")


if __name__ == "__main__":

    main()
