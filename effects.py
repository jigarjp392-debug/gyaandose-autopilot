
import json
import re
from pathlib import Path

OUTPUT = Path("shorts_output")
OUTPUT.mkdir(exist_ok=True)

REACTIONS = {
    "oh my god": 1.25,
    "oh my gosh": 1.25,
    "this is crazy": 1.25,
    "no way": 1.25,
    "let's go": 1.25,
    "what the": 1.22,
    "whoops": 1.18,
    "wow": 1.20,
    "insane": 1.22,
    "amazing": 1.20,
    "clutch": 1.25,
    "headshot": 1.25,
    "crazy": 1.20,
    "oh bhai": 1.25,
    "op bhai": 1.25,
    "gazab": 1.22,
    "ओ भाई": 1.25,
    "हे भगवान": 1.25,
    "गजब": 1.22,
    "कमाल": 1.20,
    "मार दिया": 1.25,
    "जीत गए": 1.25
}


def normalize(text):

    return re.sub(
        r"[^\w\s\u0900-\u097F']",
        "",
        text.lower()
    ).strip()


def detect_effects(clip):

    words = clip.get("words", [])
    start = float(clip["start"])
    duration = float(clip["duration"])

    candidates = []

    phrases = sorted(
        REACTIONS,
        key=lambda p: len(p.split()),
        reverse=True
    )

    for i in range(len(words)):

        for phrase in phrases:

            count = len(phrase.split())
            group = words[i:i + count]

            if len(group) != count:
                continue

            spoken = " ".join(
                normalize(w["word"])
                for w in group
            )

            if spoken != phrase:
                continue

            confidence = sum(
                w.get("probability", 0)
                for w in group
            ) / count

            if confidence < 0.45:
                continue

            reaction_time = (
                float(group[0]["start"]) - start
            )

            effect_start = max(
                0, reaction_time - 0.15
            )

            effect_end = min(
                duration, effect_start + 1.8
            )

            if effect_end - effect_start < 0.8:
                continue

            candidates.append({
                "type": "reaction_zoom",
                "trigger": phrase,
                "start": round(effect_start, 3),
                "end": round(effect_end, 3),
                "zoom": REACTIONS[phrase],
                "confidence": round(confidence, 3)
            })

            break

    candidates.sort(
        key=lambda e: (-e["zoom"], e["start"])
    )

    selected = []

    for effect in candidates:

        too_close = any(
            abs(effect["start"] - old["start"]) < 3
            for old in selected
        )

        if too_close:
            continue

        selected.append(effect)

        if len(selected) >= 5:
            break

    selected.sort(key=lambda e: e["start"])

    return selected


def build_zoom_expression(effects):

    expression = "1"

    for effect in effects:

        a = effect["start"]
        b = effect["end"]
        strength = effect["zoom"] - 1

        length = b - a

        pulse = (
            f"if(between(t,{a},{b}),"
            f"{strength}*pow("
            f"sin(PI*(t-{a})/{length}),2),0)"
        )

        expression += "+" + pulse

    return expression


def main():

    source = Path(
        "highlight_output/highlights.json"
    )

    data = json.loads(
        source.read_text(encoding="utf-8")
    )

    candidates = [
        clip for clip in data["highlights"]
        if clip.get("approved_for_testing")
        and 20 <= clip["duration"] <= 45
    ]

    if not candidates:
        raise RuntimeError(
            "No suitable highlights found."
        )

    clip = max(
        candidates,
        key=lambda c: c["score"]
    )

    effects = detect_effects(clip)

    result = {
        "clip_start": clip["start"],
        "clip_end": clip["end"],
        "duration": clip["duration"],
        "total_effects": len(effects),
        "effects": effects,
        "zoom_expression": build_zoom_expression(
            effects
        ),
        "approved_for_publishing": False
    }

    path = OUTPUT / "effects.json"

    path.write_text(
        json.dumps(
            result,
            indent=2,
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    print("==============================")
    print("Automatic editing effects ready!")
    print("Total zoom effects:", len(effects))

    for effect in effects:
        print(
            effect["trigger"],
            effect["start"],
            effect["end"],
            effect["zoom"]
        )

    print("==============================")


if __name__ == "__main__":
    main()
