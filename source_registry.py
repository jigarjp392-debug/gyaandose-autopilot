
import json
import re
import hashlib
import argparse
import os

from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit


APPROVED = Path("approved_sources.json")

REGISTRY = Path("source_history.json")

OUTPUT = Path("registry_output")

ALLOWED_LICENSES = {
    "cc by 3.0",
    "cc by 4.0",
    "cc0",
    "cc0 1.0"
}


def now():

    return datetime.now(
        timezone.utc
    ).isoformat()


def read_json(path, default=None):

    if not path.exists():

        if default is not None:
            return default

        raise FileNotFoundError(path)

    return json.loads(
        path.read_text(encoding="utf-8")
    )


def write_json(path, data):

    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    temporary = path.with_suffix(
        path.suffix + ".tmp"
    )

    temporary.write_text(
        json.dumps(
            data,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    os.replace(temporary, path)


def normalize_url(value):

    parsed = urlsplit(
        str(value).strip()
    )

    if parsed.scheme.lower() != "https":
        return ""

    if not parsed.hostname:
        return ""

    return (
        "https://"
        + parsed.netloc.lower()
        + parsed.path.rstrip("/")
        + (
            "?" + parsed.query
            if parsed.query
            else ""
        )
    )


def source_hash(source):

    return str(
        source.get("sha1")
        or source.get("expected_sha1")
        or ""
    ).strip().lower()


def source_identity(source):

    page = normalize_url(
        source.get("source_page", "")
    )

    digest = source_hash(source)

    return hashlib.sha256(
        (page + "|" + digest).encode("utf-8")
    ).hexdigest()


def file_sha256(path):

    digest = hashlib.sha256()

    with Path(path).open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):

            digest.update(chunk)

    return digest.hexdigest()


def load_registry():

    registry = read_json(
        REGISTRY,
        {
            "version": 1,
            "records": []
        }
    )

    assert registry["version"] == 1

    assert isinstance(
        registry["records"], list
    )

    return registry


def duplicate_reason(source, registry):

    page = normalize_url(
        source.get("source_page", "")
    )

    digest = source_hash(source)

    identity = source_identity(source)

    for record in registry["records"]:

        if record.get("source_id") == identity:

            return "source_already_registered"

        if page and page == record.get(
            "source_page"
        ):

            return "source_page_already_used"

        if digest and digest == record.get(
            "source_sha1"
        ):

            return "source_content_already_used"

    return None


def approval_errors(source):

    errors = []

    required_flags = [
        "approved_for_testing",
        "permission_reviewed",
        "rights_verified",
        "language_verified",
        "game_publisher_rights_reviewed",
        "third_party_audio_reviewed",
        "commercial_use_permitted",
        "derivatives_permitted"
    ]

    for flag in required_flags:

        if source.get(flag) is not True:

            errors.append(
                "missing_approval:" + flag
            )

    required_fields = [
        "title",
        "author",
        "source_page",
        "download_url",
        "license",
        "license_url",
        "permission_evidence"
    ]

    for field in required_fields:

        if not str(
            source.get(field, "")
        ).strip():

            errors.append(
                "missing_field:" + field
            )

    license_name = str(
        source.get("license", "")
    ).strip().lower()

    if license_name not in ALLOWED_LICENSES:

        errors.append(
            "license_not_supported"
        )

    if not re.fullmatch(
        r"[a-f0-9]{40}",
        source_hash(source)
    ):

        errors.append(
            "missing_valid_sha1"
        )

    for field in [
        "source_page",
        "download_url",
        "license_url"
    ]:

        if not normalize_url(
            source.get(field, "")
        ):

            errors.append(
                "invalid_url:" + field
            )

    host = urlsplit(
        str(source.get("download_url", ""))
    ).hostname

    if host not in {
        "archive.org",
        "upload.wikimedia.org"
    }:

        errors.append(
            "unsupported_download_host"
        )

    language = str(
        source.get("language", "")
    ).lower()

    if language not in {
        "hi",
        "en",
        "hindi",
        "hinglish",
        "hindi/hinglish",
        "english"
    }:

        errors.append(
            "unsupported_language"
        )

    return errors


def select_sources(sources, registry):

    selected = []

    rejected = []

    hindi = []

    english = []

    seen_pages = set()

    seen_hashes = set()

    for source in sources:

        errors = approval_errors(source)

        duplicate = duplicate_reason(
            source,
            registry
        )

        if duplicate:
            errors.append(duplicate)

        if errors:

            rejected.append({
                "title": source.get("title"),
                "source_page": source.get(
                    "source_page"
                ),
                "reasons": errors
            })

            continue

        language = str(
            source["language"]
        ).lower()

        candidate = dict(source)

        candidate["source_id"] = (
            source_identity(source)
        )

        candidate[
            "approved_for_publishing"
        ] = False

        if language in {
            "hi",
            "hindi",
            "hinglish",
            "hindi/hinglish"
        }:

            hindi.append(candidate)

        else:

            english.append(candidate)

    def priority(source):

        try:

            return float(
                source.get("priority_score", 0)
            )

        except (ValueError, TypeError):

            return 0

    hindi.sort(
        key=priority,
        reverse=True
    )

    english.sort(
        key=priority,
        reverse=True
    )

    for group, limit in [
        (hindi, 2),
        (english, 1)
    ]:

        count = 0

        for source in group:

            if count >= limit:
                break

            page = normalize_url(
                source["source_page"]
            )

            digest = source_hash(source)

            if (
                page in seen_pages
                or digest in seen_hashes
            ):

                rejected.append({
                    "title": source["title"],
                    "source_page": page,
                    "reasons": [
                        "duplicate_daily_selection"
                    ]
                })

                continue

            selected.append(source)

            seen_pages.add(page)

            seen_hashes.add(digest)

            count += 1

    return selected, rejected


def register_source(
    source,
    video_path,
    registry
):

    errors = approval_errors(source)

    if errors:

        raise ValueError(
            "Source approval incomplete"
        )

    duplicate = duplicate_reason(
        source,
        registry
    )

    if duplicate:

        raise ValueError(duplicate)

    video_digest = file_sha256(
        video_path
    )

    for record in registry["records"]:

        if record.get(
            "video_sha256"
        ) == video_digest:

            raise ValueError(
                "duplicate_rendered_video"
            )

    record = {
        "source_id": source_identity(source),

        "source_page": normalize_url(
            source["source_page"]
        ),

        "source_sha1": source_hash(source),

        "video_sha256": video_digest,

        "title": source["title"],

        "registered_at": now(),

        "status": "rendered",

        "youtube_video_id": None,

        "approved_for_publishing": False
    }

    registry["records"].append(record)

    return record


def self_test():

    import tempfile

    from copy import deepcopy

    fixture = {
        "title": "Synthetic test footage",
        "author": "Synthetic creator",
        "source_page": (
            "https://example.com/test-source"
        ),
        "download_url": (
            "https://archive.org/test.mp4"
        ),
        "license": "CC BY 4.0",
        "license_url": (
            "https://creativecommons.org/"
            "licenses/by/4.0/"
        ),
        "sha1": "a" * 40,
        "permission_evidence": (
            "SYNTHETIC TEST ONLY"
        ),
        "language": "hi",
        "approved_for_testing": True,
        "permission_reviewed": True,
        "rights_verified": True,
        "language_verified": True,
        "game_publisher_rights_reviewed": True,
        "third_party_audio_reviewed": True,
        "commercial_use_permitted": True,
        "derivatives_permitted": True
    }

    registry = {
        "version": 1,
        "records": []
    }

    assert approval_errors(fixture) == []

    unapproved = deepcopy(fixture)

    unapproved["rights_verified"] = False

    assert approval_errors(unapproved)

    selected, rejected = select_sources(
        [fixture, deepcopy(fixture), unapproved],
        registry
    )

    assert len(selected) == 1

    assert len(rejected) == 2

    with tempfile.TemporaryDirectory() as tmp:

        video = Path(tmp) / "fixture.mp4"

        video.write_bytes(
            b"synthetic duplicate test"
        )

        register_source(
            fixture,
            video,
            registry
        )

        assert duplicate_reason(
            fixture,
            registry
        )

        same_content = deepcopy(fixture)

        same_content["source_page"] = (
            "https://example.com/another-source"
        )

        assert duplicate_reason(
            same_content,
            registry
        )

        different_source = deepcopy(fixture)

        different_source["source_page"] = (
            "https://example.com/different-source"
        )

        different_source["sha1"] = "b" * 40

        try:

            register_source(
                different_source,
                video,
                registry
            )

        except ValueError as error:

            assert str(error) == (
                "duplicate_rendered_video"
            )

        else:

            raise AssertionError(
                "Duplicate video was accepted"
            )

    print("Registry self-tests passed")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--self-test",
        action="store_true"
    )

    args = parser.parse_args()

    if args.self_test:

        self_test()

    approvals = read_json(APPROVED)

    sources = approvals.get("sources", [])

    registry = load_registry()

    selected, rejected = select_sources(
        sources,
        registry
    )

    hindi_count = sum(
        str(source["language"]).lower()
        in {
            "hi",
            "hindi",
            "hinglish",
            "hindi/hinglish"
        }
        for source in selected
    )

    english_count = (
        len(selected) - hindi_count
    )

    report = {
        "generated_at": now(),
        "channel": "GyaanDose",

        "registered_sources": len(
            registry["records"]
        ),

        "approval_entries": len(sources),

        "selected_sources": len(selected),

        "hindi_hinglish_selected": hindi_count,

        "english_selected": english_count,

        "hindi_hinglish_shortage": (
            2 - hindi_count
        ),

        "english_shortage": (
            1 - english_count
        ),

        "rejected_sources": len(rejected),

        "duplicate_checks_enabled": True,

        "automatic_publishing": False,

        "selected": selected,

        "rejected": rejected
    }

    write_json(
        OUTPUT / "source_selection.json",
        report
    )

    print("==============================")
    print("GYAANDOSE SOURCE REGISTRY")
    print("Approved entries:", len(sources))
    print("Selected:", len(selected))
    print("Hindi/Hinglish:", hindi_count)
    print("English:", english_count)
    print("Publishing: DISABLED")
    print("==============================")


if __name__ == "__main__":

    main()
