
import json
import subprocess
from pathlib import Path
from faster_whisper import WhisperModel

SOURCE = Path("download_output/source_video.webm")

OUTPUT = Path("transcription_output")
OUTPUT.mkdir(exist_ok=True)

AUDIO = OUTPUT / "source_audio.wav"


def extract_audio():

    if not SOURCE.exists():
        raise FileNotFoundError(
            "Source video not found."
        )

    print("Extracting original audio...")

    subprocess.run([
        "ffmpeg",
        "-y",
        "-i", str(SOURCE),
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        str(AUDIO)
    ], check=True)

    print("Audio extraction completed.")


def transcribe_audio():

    print("Loading Whisper AI model...")

    model = WhisperModel(
        "small",
        device="cpu",
        compute_type="int8"
    )

    print("Detecting speech and language...")

    segments, info = model.transcribe(
        str(AUDIO),
        task="transcribe",
        beam_size=5,
        word_timestamps=True,
        vad_filter=True,
        condition_on_previous_text=False
    )

    results = []

    for segment in segments:

        words = []

        for word in segment.words or []:

            words.append({
                "start": round(word.start, 3),
                "end": round(word.end, 3),
                "word": word.word.strip(),
                "probability": round(
                    word.probability, 3
                )
            })

        results.append({
            "start": round(segment.start, 3),
            "end": round(segment.end, 3),
            "text": segment.text.strip(),
            "words": words
        })

        print(
            f"[{segment.start:.2f} - "
            f"{segment.end:.2f}] "
            f"{segment.text}"
        )

    supported_language = (
        info.language in ["hi", "en"]
    )

    result = {
        "language": info.language,
        "language_probability": round(
            info.language_probability, 3
        ),
        "duration": round(info.duration, 3),
        "supported_language": supported_language,
        "speech_detected": bool(results),
        "total_segments": len(results),
        "segments": results,
        "human_review_required": True,
        "approved_for_publishing": False
    }

    filename = OUTPUT / "transcript.json"

    filename.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    full_text = "\n".join(
        segment["text"]
        for segment in results
    )

    (OUTPUT / "transcript.txt").write_text(
        full_text,
        encoding="utf-8"
    )

    print("----------------------------")
    print("AI transcription completed!")
    print("Language:", info.language)
    print("Confidence:", info.language_probability)
    print("Speech segments:", len(results))
    print("Supported language:", supported_language)
    print("----------------------------")


if __name__ == "__main__":
    extract_audio()
    transcribe_audio()
