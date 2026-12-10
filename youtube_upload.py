"""Check the authorized channel and send a single upload attempt."""

import os
import re
from urllib.parse import urlsplit

SCOPES = {
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
}
CHUNK_SIZE = 5 * 1024 * 1024


class TokenTransport:
    def __init__(self, http, token):
        self.http = http
        self.token = token

    def request(self, uri, method="GET", body=None, headers=None):
        parsed = urlsplit(uri)
        if parsed.scheme != "https" or parsed.netloc not in {
            "youtube.googleapis.com", "www.googleapis.com"
        }:
            raise RuntimeError("Unexpected YouTube API endpoint.")
        headers = dict(headers or {})
        headers["Authorization"] = "Bearer " + self.token
        return self.http.request(uri, method=method, body=body, headers=headers)


def connect():
    import httplib2
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    expected = os.environ.get("YOUTUBE_CHANNEL_ID", "")
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", expected):
        raise RuntimeError("Set YOUTUBE_CHANNEL_ID to the GyaanDose UC channel ID.")

    secrets = ["YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"]
    for name in secrets:
        if not os.environ.get(name):
            raise RuntimeError(f"Missing repository secret {name}.")

    credentials = Credentials(
        token=None,
        refresh_token=os.environ[secrets[2]],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ[secrets[0]],
        client_secret=os.environ[secrets[1]],
        scopes=sorted(SCOPES),
    )

    try:
        credentials.refresh(Request())
    except Exception:
        raise RuntimeError("YouTube OAuth refresh failed.") from None

    if not SCOPES.issubset(credentials.granted_scopes or []):
        raise RuntimeError("The refreshed token did not confirm both YouTube scopes.")

    # Use the same access token for the destination check and upload.
    # Do not use a transport that silently refreshes and replays requests.
    http = httplib2.Http(timeout=60)
    http.follow_redirects = False
    api = build(
        "youtube", "v3", http=TokenTransport(http, credentials.token), cache_discovery=False
    )
    request = api.channels().list(part="id", mine=True, maxResults=50)
    try:
        response = request.execute(num_retries=0)
    except Exception:
        raise RuntimeError("YouTube channel lookup failed.") from None

    verify_destination(response, expected)
    return api, expected


def verify_destination(response, expected):
    if response.get("nextPageToken") or [
        item.get("id") for item in response.get("items", [])
    ] != [expected]:
        raise RuntimeError("Authorized YouTube channel does not match YOUTUBE_CHANNEL_ID.")


def upload_body(metadata, marker, made_for_kids, visibility="private"):
    if visibility not in {"private", "public"}:
        raise RuntimeError("Unexpected upload visibility.")
    title = metadata["title"]
    description = metadata["description"] + "\n\nGyaanDose reference: " + marker
    tags = metadata["tags"]
    if not title.strip() or len(title) > 100 or "<" in title or ">" in title:
        raise RuntimeError("Invalid YouTube title.")
    if len(description.encode("utf-8")) > 5000 or any(c in description for c in "<>"):
        raise RuntimeError("Invalid YouTube description.")
    if sum(len(tag.encode("utf-8")) + 3 for tag in tags) > 500:
        raise RuntimeError("YouTube tags exceed the limit.")
    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "20",
        },
        "status": {
            "privacyStatus": visibility,
            "selfDeclaredMadeForKids": made_for_kids,
        },
    }


def upload_private(connection, video, body):
    return upload(connection, video, body, "private")


def upload_public(connection, video, body):
    return upload(connection, video, body, "public")


def upload(connection, video, body, visibility):
    from googleapiclient.http import MediaFileUpload

    if body["status"]["privacyStatus"] != visibility:
        raise RuntimeError("Upload request visibility does not match the expected visibility.")
    api, expected = connection
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=CHUNK_SIZE, resumable=True)
    request = api.videos().insert(
        part="snippet,status", body=body, media_body=media, notifySubscribers=False
    )
    # The client probes the same resumable session after some errors when
    # called again. Stop on the first error and preserve the durable reservation.
    max_steps = (video.stat().st_size + CHUNK_SIZE - 1) // CHUNK_SIZE + 1
    for _ in range(max_steps):
        _, result = request.next_chunk(num_retries=0)
        if result is not None:
            if (
                re.fullmatch(r"[A-Za-z0-9_-]{11}", result.get("id", ""))
                and result.get("snippet", {}).get("channelId") == expected
                and result.get("status", {}).get("privacyStatus") == visibility
            ):
                return result["id"]
            raise RuntimeError("Upload response did not confirm the expected video and visibility.")
    raise RuntimeError("Upload did not return a final response.")


if __name__ == "__main__":
    try:
        connect()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    except Exception:
        raise SystemExit("YouTube connection check failed.") from None
    print("Both YouTube scopes and the configured channel were verified. No video uploaded.")
