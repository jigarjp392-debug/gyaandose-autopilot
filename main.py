
import os
import json
from datetime import datetime, timezone
from pathlib import Path
from google import genai
from google.genai import types

client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"]
)

today = datetime.now(timezone.utc).date().isoformat()

prompt = f"""
You are the AI manager of GyaanDose,
a Hinglish YouTube Shorts channel.

Date: {today}

Evaluate science, technology, space,
history, psychology and interesting facts.

Select the most promising niche.
Generate 3 original YouTube Shorts.

Requirements:
- Natural Hinglish language
- 30 to 60 seconds duration
- Strong opening hook
- Original educational content
- No misleading claims
- Reliable sources for verification
- Visual suggestions
- Call to subscribe

Return valid JSON in this format:

{{
  "date": "{today}",
  "selected_niche": "niche",
  "reason": "selection reason",
  "shorts": [
    {{
      "topic": "topic",
      "title": "YouTube title",
      "script": "complete Hinglish script",
      "description": "video description",
      "hashtags": ["#Shorts", "#GyaanDose"],
      "visuals": ["scene 1", "scene 2"],
      "sources_to_verify": ["source"]
    }}
  ]
}}
"""

response = client.models.generate_content(
    model="gemini-3.5-flash-lite",
    contents=prompt,
    config=types.GenerateContentConfig(
        response_mime_type="application/json"
    )
)

data = json.loads(response.text)

if len(data.get("shorts", [])) != 3:
    raise ValueError("Expected exactly 3 Shorts")

output = Path("output")
output.mkdir(exist_ok=True)

filename = output / f"shorts_{today}.json"

filename.write_text(
    json.dumps(data, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

print("GyaanDose scripts generated successfully!")
print("Selected niche:", data["selected_niche"])
print("Output:", filename)
