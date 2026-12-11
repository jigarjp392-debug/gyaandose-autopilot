"""Cut approved action windows and keep only the source recording's audio."""

import math
import re
import subprocess

TOPIC_HASHTAGS = {
    "bgmi": "#BGMI",
    "gta": "#GTA",
    "gaming": "#GamingShorts",
    "ishowspeed": "#IShowSpeed",
}

def clip_details(source, *, allow_reactions=False):
    clip = source.get("clip")
    if not isinstance(clip, dict):
        return None

    title = clip.get("english_title")
    start, end = clip.get("start_seconds"), clip.get("end_seconds")
    if (
        clip.get("kind") not in {"bgmi", "gta", "gaming", "ishowspeed"}
        or not isinstance(title, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ,.!?':&()-]{0,79}", title)
        or not re.search(r"[A-Za-z]", title)
    ):
        return None
    if clip.get("selection") == "reactions":
        if allow_reactions and "start_seconds" not in clip and "end_seconds" not in clip:
            return clip
        return None
    if (
        type(start) not in (int, float)
        or type(end) not in (int, float)
        or not math.isfinite(start)
        or not math.isfinite(end)
        or start < 0
        or not 8 <= end - start <= 45
    ):
        return None
    return clip


def metadata(source, clip):
    hashtag = clip.get("topic_hashtag")
    if (
        not isinstance(hashtag, str)
        or not re.fullmatch(r"#[A-Za-z][A-Za-z0-9]{1,29}", hashtag)
        or hashtag.lower() in {"#shorts", "#gaming"}
    ):
        hashtag = TOPIC_HASHTAGS.get(clip["kind"], TOPIC_HASHTAGS["gaming"])
    hashtags = ["#Shorts", "#Gaming", hashtag]
    if clip.get("game") == "grand-theft-auto-vi" and hashtag.lower() not in {"#gta6", "#gtavi"}:
        hashtags.append("#GTA6")
    return {
        "title": clip["english_title"],
        "description": (
            "Edited excerpt with the creator's original audio."
            f"\n\n{' '.join(hashtags)}"
            f"\n\nOriginal: {source['title']} by {source['author']}"
            f"\nSource: {source['source_page']}"
            f"\nLicense: {source['license']} ({source['license_url']})"
            "\nChanges: excerpt, English title overlay, and vertical reframing."
        ),
        "tags": [clip["kind"], "shorts"],
    }


def render(source_video, output, clip, env):
    start = clip["start_seconds"]
    duration = clip["end_seconds"] - start
    output.parent.mkdir(parents=True, exist_ok=True)
    title = clip["english_title"]
    # The approved title accepts plain ASCII punctuation only, so it cannot
    # insert ASS markup or another subtitle event.
    (output.parent / "title.ass").write_text(
        f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,Noto Sans,66,&H00FFFFFF,&H00FFFFFF,&H00101010,&H00101010,-1,0,0,0,100,100,0,0,1,4,1,8,90,90,225,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:03.00,Title,,0,0,0,,{title}
""",
        encoding="utf-8",
    )
    video_filter = (
        "[0:v:0]fps=30,split=2[foreground][backdrop];"
        "[backdrop]scale=270:480:force_original_aspect_ratio=increase,"
        "crop=270:480,boxblur=14:2,scale=1080:1920,setsar=1[background];"
        "[foreground]scale=1080:1920:force_original_aspect_ratio=decrease,"
        "setsar=1[content];"
        "[background][content]overlay=(W-w)/2:(H-h)/2,ass=title.ass[v]"
    )
    # Keep the full clip under the moderation request limit after base64 encoding.
    rate_limit = ["-maxrate", "3200k", "-bufsize", "6400k"] if clip.get("selection") == "reactions" else []
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-ss", str(start),
            "-i", str(source_video.resolve()), "-t", str(duration),
            "-filter_complex", video_filter, "-map", "[v]", "-map", "0:a:0",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", *rate_limit, "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(output.resolve()),
        ],
        check=True, cwd=output.parent, env=env, timeout=180,
    )
