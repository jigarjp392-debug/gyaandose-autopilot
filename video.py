import asyncio
import json
import re
import subprocess
import textwrap
from pathlib import Path

import edge_tts

OUTPUT = Path("output")
VIDEOS = Path("videos")
VIDEOS.mkdir(exist_ok=True)

VOICE = "hi-IN-MadhurNeural"
WIDTH = 1080
HEIGHT = 1920

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def timestamp(seconds):
    ms = int(seconds * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def get_duration(audio):
    result = subprocess.check_output([
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio)
    ])
    return float(result.decode().strip())


async def create_voice(script, audio, captions):
    communicate = edge_tts.Communicate(
        script,
        VOICE,
        rate="+5%",
        boundary="WordBoundary"
    )

    words = []

    with open(audio, "wb") as file:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                file.write(chunk["data"])

            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10000000
                duration = chunk["duration"] / 10000000

                words.append((
                    start,
                    start + duration,
                    chunk["text"]
                ))

    if not words:
        raise RuntimeError("No caption timing received")

    lines = []

    for i in range(0, len(words), 5):
        group = words[i:i + 5]

        start = group[0][0]
        end = group[-1][1]

        caption = " ".join(
            word[2] for word in group
        )

        caption = textwrap.fill(caption, width=24)

        lines.append(
            f"{len(lines) + 1}\n"
            f"{timestamp(start)} --> {timestamp(end)}\n"
            f"{caption}\n"
        )

    captions.write_text(
        "\n".join(lines),
        encoding="utf-8"
    )


def render_video(audio, captions, video, topic_file):
    duration = get_duration(audio)

    filters = (
        "drawgrid=w=120:h=120:t=2:"
        "c=white@0.05,"
        "drawbox=x=0:y=0:w=iw:h=260:"
        "color=0x081020:t=fill,"
        f"drawtext=fontfile={FONT}:"
        "text=GyaanDose:"
        "fontsize=78:fontcolor=0xFFD700:"
        "x=(w-tw)/2:y=80,"
        f"drawtext=fontfile={FONT}:"
        "text=Roz Kuch Naya Jaano:"
        "fontsize=38:fontcolor=white:"
        "x=(w-tw)/2:y=185,"
        f"drawtext=fontfile={FONT}:"
        f"textfile={topic_file}:"
        "expansion=none:"
        "fontsize=52:fontcolor=white:"
        "x=(w-tw)/2:y=440:"
        "line_spacing=18,"
        "drawbox=x=0:y=1700:w=iw:h=220:"
        "color=0x081020:t=fill,"
        f"drawtext=fontfile={FONT}:"
        "text=Subscribe for more:"
        "fontsize=45:fontcolor=0xFFD700:"
        "x=(w-tw)/2:y=1780,"
        f"subtitles={captions}:"
        "force_style='FontName=DejaVu Sans,"
        "FontSize=20,Bold=1,"
        "PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00000000,"
        "Outline=2,Shadow=1,"
        "Alignment=2,MarginV=110',"
        f"drawbox=x=0:y=0:w=iw:h=12:"
        "color=0xFFD700:t=fill"
    )

    subprocess.run([
        "ffmpeg",
        "-y",
        "-f", "lavfi",
        "-i",
        f"color=c=0x101D38:s={WIDTH}x{HEIGHT}:r=30",
        "-i", str(audio),
        "-vf", filters,
        "-t", str(duration),
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-c:a", "aac",
        "-b:a", "192k",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(video)
    ], check=True)


async def main():
    files = sorted(OUTPUT.glob("shorts_*.json"))

    if not files:
        raise FileNotFoundError(
            "No generated Shorts scripts found"
        )

    data = json.loads(
        files[-1].read_text(encoding="utf-8")
    )

    for index, short in enumerate(
        data["shorts"], start=1
    ):
        topic = short["topic"]
        script = short["script"]

        slug = re.sub(
            r"[^a-zA-Z0-9]+", "_", topic
        ).strip("_")[:50]

        name = f"short_{index}_{slug}"

        audio = VIDEOS / f"{name}.mp3"
        captions = VIDEOS / f"{name}.srt"
        video = VIDEOS / f"{name}.mp4"
        topic_file = VIDEOS / f"{name}_topic.txt"

        topic_file.write_text(
            textwrap.fill(topic, width=24),
            encoding="utf-8"
        )

        print(f"Creating Short {index}: {topic}")

        await create_voice(
            script, audio, captions
        )

        render_video(
            audio, captions, video, topic_file
        )

        print(f"Video completed: {video}")

    print("All GyaanDose Shorts created!")


if __name__ == "__main__":
    asyncio.run(main())
