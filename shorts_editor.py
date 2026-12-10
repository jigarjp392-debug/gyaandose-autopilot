
import json
import subprocess
from pathlib import Path

SOURCE = Path("download_output/source_video.webm")
HIGHLIGHTS = Path("highlight_output/highlights.json")
OUTPUT = Path("shorts_output")

OUTPUT.mkdir(exist_ok=True)


def ass_time(seconds):

    cs = max(0, round(seconds * 100))

    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)

    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def clean_word(text):

    return (
        text.replace("\\", "")
        .replace("{", "")
        .replace("}", "")
        .replace("\n", " ")
        .replace("\r", " ")
        .strip()
    )


def create_subtitles(clip):

    start = clip["start"]
    duration = clip["duration"]

    words = []

    for word in clip["words"]:

        a = max(0, word["start"] - start)
        b = min(duration, word["end"] - start)

        text = clean_word(word["word"])

        if text and b > a:
            words.append({
                "start": a,
                "end": b,
                "text": text
            })

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans,76,&H00FFFFFF,&H0000FFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,2,2,70,70,390,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events = []

    for offset in range(0, len(words), 3):

        group = words[offset:offset + 3]

        for i, current in enumerate(group):

            parts = []

            for j, word in enumerate(group):

                color = (
                    r"{\c&H00FFFF&}"
                    if i == j
                    else r"{\c&HFFFFFF&}"
                )

                parts.append(
                    color + word["text"].upper()
                )

            text = " ".join(parts)

            a = ass_time(current["start"])
            b = ass_time(current["end"])

            if a == b:
                continue

            events.append(
                f"Dialogue: 0,{a},{b},"
                f"Default,,0,0,0,,{text}"
            )

    path = OUTPUT / "subtitles.ass"

    path.write_text(
        header + "\n".join(events),
        encoding="utf-8"
    )

    return path


def render_short(clip):

    subtitles = create_subtitles(clip)

    destination = OUTPUT / "gaming_short_01.mp4"

    filters = (
        "[0:v]split=2[bg][fg];"
        "[bg]scale=360:640:"
        "force_original_aspect_ratio=increase,"
        "crop=360:640,"
        "boxblur=15:2,"
        "scale=1080:1920,"
        "setsar=1[background];"
        "[fg]scale=1080:1920:"
        "force_original_aspect_ratio=decrease:"
        "force_divisible_by=2,"
        "setsar=1[foreground];"
        "[background][foreground]"
        "overlay=(W-w)/2:(H-h)/2,"
        f"ass={subtitles.as_posix()},"
        "fps=30[v]"
    )

    command = [
        "ffmpeg",
        "-y",
        "-ss", str(clip["start"]),
        "-i", str(SOURCE),
        "-t", str(clip["duration"]),
        "-filter_complex", filters,
        "-map", "[v]",
        "-map", "0:a:0",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "21",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-ar", "48000",
        "-movflags", "+faststart",
        str(destination)
    ]

    subprocess.run(command, check=True)

    print("Short created:", destination)

    return destination


def main():

    if not SOURCE.exists():
        raise FileNotFoundError(
            "Original gaming video not found."
        )

    data = json.loads(
        HIGHLIGHTS.read_text(encoding="utf-8")
    )

    candidates = [
        clip for clip in data["highlights"]
        if clip.get("approved_for_testing")
        and 20 <= clip["duration"] <= 45
    ]

    if not candidates:
        raise RuntimeError(
            "No suitable test highlights found."
        )

    clip = max(
        candidates,
        key=lambda item: item["score"]
    )

    print("Selected strongest highlight")
    print("Start:", clip["start"])
    print("End:", clip["end"])
    print("Score:", clip["score"])

    video = render_short(clip)

    metadata = {
        "video": str(video),
        "start": clip["start"],
        "end": clip["end"],
        "duration": clip["duration"],
        "language": clip["language"],
        "score": clip["score"],
        "resolution": "1080x1920",
        "original_audio": True,
        "dynamic_subtitles": True,
        "approved_for_testing": True,
        "approved_for_publishing": False,
        "human_review_required": True
    }

    (OUTPUT / "short_metadata.json").write_text(
        json.dumps(
            metadata,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("GyaanDose test Short completed!")
    print("==============================")


if __name__ == "__main__":
    main()
