"""Record real live answers as the demo backup. Run it shortly before presenting:

    uv run python -m foodtruck.save_demo

The app offers these, clearly labeled as saved, if a live request fails.
"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from foodtruck.agent import chat
from foodtruck.app import SAVED

QUESTIONS = {"en": "Where should I park this weekend?", "es": "¿Dónde me estaciono este fin de semana?"}

if __name__ == "__main__":
    saved = {}
    for lang, question in QUESTIONS.items():
        answer = chat([{"role": "user", "content": question}])
        if not answer["cards"]:
            raise SystemExit(f"No spot cards for {question!r}; the old backup was kept. Try again.")
        saved[lang] = {"saved_at": datetime.now(ZoneInfo("America/Chicago")).isoformat(timespec="minutes"), "question": question, **answer}
    SAVED.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(saved)} answers to {SAVED}")
