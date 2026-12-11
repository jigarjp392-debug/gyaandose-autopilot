"""Find source leads on hosted runners without granting rights to publish."""

import json
import os
from pathlib import Path
import re
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

import youtube_upload as youtube


CREATORS = {
    "iShowSpeed": ("UCWsDFcIhY2DBi3GB5uykGXA", ("iShowSpeed",)),
    "Mythpat": ("UCx6F-rETGiz7xf_vkMmX2yQ", ("Mythpat",)),
    "BeastBoyShub": ("UCI86prlqXhbkREDMTaORvLQ", ("BeastBoyShub",)),
    "CarryMinati": ("UC0IWRLai-BAwci_e9MylNGw", ("CarryMinati", "CarryisLive")),
    "Techno Gamerz": ("UCX8pnu3DYUnx8qy8V_c6oHg", ("Techno Gamerz", "Ujjwal Gamer")),
    "Live Insaan": ("UCFwKgzKe-EdTz83r6wzhmOw", ("Live Insaan", "LiveInsaan")),
}
RESULT_LIMIT = 12
GTA_VI_TITLE = re.compile(r"\b(?:GTA|Grand Theft Auto)\s*[-:]?\s*(?:VI|6)\b", re.IGNORECASE)
USER_AGENT = "GyaanDose/1.0 (https://github.com/jigarjp392-debug/gyaandose-autopilot)"


def public_json(host, path, params):
    request = Request(f"https://{host}{path}?{urlencode(params, doseq=True)}",
                      headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        if urlsplit(response.url).hostname != host or urlsplit(response.url).scheme != "https":
            raise RuntimeError("Unexpected discovery endpoint.")
        body = response.read(2_000_001)
    if len(body) > 2_000_000:
        raise RuntimeError("The discovery response exceeded its size limit.")
    result = json.loads(body)
    if "error" in result or "errors" in result:
        raise RuntimeError("The discovery provider returned an error.")
    return result


def youtube_leads(api, channel_id):
    if api is None:
        raise RuntimeError("The YouTube connection is unavailable.")
    channels = api.channels().list(part="contentDetails", id=channel_id).execute(num_retries=1)
    items = channels["items"]
    if len(items) != 1 or items[0]["id"] != channel_id:
        raise RuntimeError("The discovery channel did not match the creator's channel.")
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    items = api.playlistItems().list(
        part="contentDetails", playlistId=uploads, maxResults=RESULT_LIMIT,
    ).execute(num_retries=1)["items"]
    ids = [item["contentDetails"]["videoId"] for item in items]
    if not ids:
        return {"checked": 0, "leads": [], "gta_vi_livestreams": []}
    videos = api.videos().list(
        part="snippet,status,statistics,liveStreamingDetails", id=",".join(ids)
    ).execute(num_retries=1)
    gaming = [
        video for video in videos["items"]
        if video["id"] in ids
        and re.fullmatch(r"[A-Za-z0-9_-]{11}", video["id"])
        and video["snippet"]["channelId"] == channel_id
        and video["snippet"]["categoryId"] == "20"
        and video["status"]["privacyStatus"] == "public"
    ]
    streams = [
        {"title": video["snippet"]["title"],
         "source_page": "https://www.youtube.com/watch?v=" + video["id"],
         "total_video_views": int(video.get("statistics", {}).get("viewCount", "0"))}
        for video in gaming
        if video.get("liveStreamingDetails", {}).get("actualEndTime")
        and GTA_VI_TITLE.search(video["snippet"]["title"])
    ]
    streams.sort(key=lambda stream: (-stream["total_video_views"], stream["source_page"]))
    return {"checked": len(gaming), "gta_vi_livestreams": streams, "leads": [
        {"title": video["snippet"]["title"], "source_page": "https://www.youtube.com/watch?v=" + video["id"],
         "license_claim": "YouTube creativeCommon"}
        for video in gaming if video["status"].get("license") == "creativeCommon"
    ]}


def commons_leads(aliases):
    terms = " OR ".join(f'"{alias}"' for alias in aliases)
    query = public_json("commons.wikimedia.org", "/w/api.php", {
        "action": "query", "format": "json", "list": "search", "srnamespace": 6,
        "srsearch": f"({terms}) filetype:video", "srlimit": RESULT_LIMIT, "srprop": "",
    })["query"]
    return [
        {"title": item["title"],
         "source_page": "https://commons.wikimedia.org/wiki/" + quote(item["title"].replace(" ", "_"), safe=":"),
         "license_claim": "Unverified Commons search match"}
        for item in query["search"]
    ]


def archive_leads(aliases):
    terms = " OR ".join(f'creator:"{alias}"' for alias in aliases)
    data = public_json("archive.org", "/advancedsearch.php", {
        "q": f"mediatype:movies AND ({terms})",
        "fl[]": ["identifier", "title", "licenseurl"],
        "rows": RESULT_LIMIT,
        "output": "json",
    })["response"]
    return [
        {"title": item.get("title") or item["identifier"],
         "source_page": "https://archive.org/details/" + quote(item["identifier"], safe=""),
         "license_claim": item.get("licenseurl") or "No license listed"}
        for item in data["docs"]
    ]


def search(api):
    results = {}
    for creator, (channel_id, aliases) in CREATORS.items():
        checks = results[creator] = {}
        for provider, lookup, arg in (
            ("YouTube", youtube_leads, channel_id),
            ("Wikimedia Commons", commons_leads, aliases),
            ("Internet Archive", archive_leads, aliases),
        ):
            try:
                result = lookup(api, arg) if provider == "YouTube" else lookup(arg)
                checks[provider] = {"status": "ok", **(
                    result if provider == "YouTube" else {"leads": result}
                )}
            except Exception as exc:
                checks[provider] = {"status": "error", "error_type": type(exc).__name__, "leads": []}
    return results


def main():
    try:
        api, _ = youtube.connect()
    except Exception:
        api = None
    results = search(api)
    report = {"scope": "Unverified leads only. The upload queue was not changed.", "creators": results}
    folder = Path("creator_search_output")
    folder.mkdir(exist_ok=True)
    (folder / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    lines = ["## GyaanDose cloud clip search", "", "Search results do not authorize publication.", ""]
    for creator, checks in results.items():
        labels = []
        for provider, outcome in checks.items():
            if outcome["status"] == "error":
                labels.append(f"{provider} unavailable ({outcome['error_type']})")
            elif provider == "YouTube":
                labels.append(f"{outcome['checked']} public gaming videos checked, "
                              f"{len(outcome['leads'])} marked Creative Commons, "
                              f"{len(outcome.get('gta_vi_livestreams', []))} GTA VI broadcasts ranked by total views")
            else:
                labels.append(f"{provider} returned {len(outcome['leads'])} leads")
        lines.append(f"- **{creator}** — " + "; ".join(labels))
    summary = "\n".join(lines) + "\n"
    print(summary, end="")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as output:
            output.write(summary)
    if any(all(outcome["status"] == "error" for outcome in checks.values()) for checks in results.values()):
        raise SystemExit("At least one creator could not be searched on any provider.")


if __name__ == "__main__":
    main()
