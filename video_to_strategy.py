import json
import os
import sys
from google import genai


def extract_strategy_from_youtube(
    youtube_url: str,
    output_path: str = "active_strategy.json",
    model_name: str = "gemini-3.5-flash-lite",
):
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable set नहीं है।")

    client = genai.Client(api_key=api_key)

    prompt = """
    इस YouTube ट्रेडिंग वीडियो को ध्यान से देखो और सुनो।
    इसमें जो रणनीति बताई गई है, उसके नियम निकालो और केवल वैध JSON में दो:
    {
      "strategy_name": "",
      "market_bias": "BULLISH | BEARISH | CONTEXT_BASED",
      "candles": [],
      "context_required": "",
      "entry_rule": "",
      "stop_loss_rule": "",
      "target_rule": "",
      "no_trade_condition": "",
      "risk_constraints": {
        "max_trades_per_day": 1,
        "max_lots": 1
      },
      "notes": ""
    }
    """

    response = client.models.generate_content(
        model=model_name,
        contents=[youtube_url, prompt],
    )

    raw_text = (response.text or "").strip()
    cleaned = (
        raw_text.removeprefix("```json")
        .removeprefix("```")
        .removesuffix("```")
        .strip()
    )

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        parsed = {"raw_output": raw_text}

    if not isinstance(parsed, dict):
        parsed = {"raw_output": parsed}

    parsed.setdefault("source_url", youtube_url)
    parsed["risk_constraints"] = {
        "max_trades_per_day": 1,
        "max_lots": 1,
    }

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(parsed, f, indent=2, ensure_ascii=False)

    return parsed


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("उपयोग: python video_to_strategy.py <youtube_url>")
        sys.exit(1)

    url = sys.argv[1]
    result = extract_strategy_from_youtube(url)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    
