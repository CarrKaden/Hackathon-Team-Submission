"""Spot cards: the structured answer Claude gives for "where should I park?".

Claude fills in the cards by calling show_spot_cards. ground() then checks them against what the
searches really returned, so a link, a phone number or a "confirmed" label can't be made up.
"""

from __future__ import annotations

import re
import sys

TOOL = {
    "name": "show_spot_cards",
    "description": (
        "Show your final where-to-park answer as cards on the owner's phone. Call it alone, as the "
        "last step, after check_vendor_access. Do not also write the answer as text. "
        "Not for other questions: answer those with a normal text message."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "language": {"type": "string", "enum": ["en", "es"], "description": "The owner's main language."},
            "headline": {"type": "string", "description": "Your top pick and the main reason. One sentence, max 14 words. Don't imply this truck has a space there."},
            "spots": {
                "type": "array",
                "maxItems": 3,
                "description": "Best first. Rank a spot trucks can use above a busier one that is unverified.",
                "items": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "address": {"type": "string", "description": "Where the event happens, for directions. Use the address on the event listing, not the organizer's office. Empty if not found."},
                        "when": {"type": "string", "description": "Day and hours, e.g. 'Sat 11 AM-5 PM'."},
                        "why": {"type": "string", "description": "Why it fits this truck. Max 20 words."},
                        "risk": {"type": "string", "description": "Biggest risk. Max 15 words. Empty if none."},
                        "access": {
                            "type": "string",
                            "enum": ["confirmed", "ask_first", "not_allowed"],
                            "description": (
                                "confirmed: a source about this year's event, or a permanent place, says food trucks or outside food vendors operate there. "
                                "not_allowed: a source says they can't. ask_first: anything else."
                            ),
                        },
                        "access_note": {"type": "string", "description": "What you found about trucks there and what to do next. Max 20 words."},
                        "access_source": {"type": "string", "description": "URL that proves the access label. Empty for ask_first."},
                        "contact": {"type": "string", "description": "One phone, email or URL for the organizer, exactly as found. Empty if not found."},
                        "sources": {"type": "array", "maxItems": 2, "items": {"type": "string"}, "description": "URLs for the event facts."},
                    },
                    "required": ["name", "address", "when", "why", "risk", "access", "access_note", "access_source", "contact", "sources"],
                },
            },
            "alerts": {
                "type": "array",
                "maxItems": 3,
                "description": "Weather and Austin road closures that affect the plan.",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": ["weather", "closure"]},
                        "text": {"type": "string", "description": "Max 20 words."},
                        "source": {"type": "string"},
                    },
                    "required": ["kind", "text", "source"],
                },
            },
            "prep_tip": {"type": "string", "description": "One prep tip. Max 25 words."},
            "followups": {
                "type": "array",
                "maxItems": 3,
                "items": {"type": "string"},
                "description": "Short questions the owner might tap next, in their language. Max 7 words each.",
            },
        },
        "required": ["language", "headline", "spots", "alerts", "prep_tip", "followups"],
    },
}

UNVERIFIED = {
    "en": "I couldn't verify if trucks can sell here. Ask before you go.",
    "es": "No pude verificar si se permiten food trucks. Pregunta antes de ir.",
}
ACCESS = {
    "en": {"confirmed": "Trucks confirmed", "ask_first": "Ask first", "not_allowed": "Not allowed"},
    "es": {"confirmed": "Trucks confirmados", "ask_first": "Pregunta primero", "not_allowed": "No permitido"},
}
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_PHONE = re.compile(r"\(?\d{3}\)?[\s.-]*\d{3}[\s.-]*\d{4}")


def _norm(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url.strip().rstrip("/.,").lower())


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)[-10:]


class Evidence:
    """Every URL and all the text the searches returned in this conversation."""

    def __init__(self) -> None:
        self.text = ""
        self.urls: set[str] = set()
        self.phones: set[str] = set()

    def add(self, text: str) -> None:
        self.text += "\n" + text.lower()
        self.urls |= {_norm(u) for u in _URL.findall(text)}
        self.phones |= {_digits(p) for p in _PHONE.findall(text)}

    def add_output(self, output) -> None:
        """Collect from a tool result. Its strings are read raw, so JSON escapes don't hide anything."""
        if isinstance(output, dict):
            output = output.values()
        if isinstance(output, str):
            self.add(output)
            if output.startswith("http"):
                self.urls.add(_norm(output))  # whole URL, even with brackets in it
        elif hasattr(output, "__iter__"):
            for item in output:
                self.add_output(item)

    def has_url(self, url: str) -> bool:
        return url.startswith(("http://", "https://")) and _norm(url) in self.urls

    def has_contact(self, contact: str) -> bool:
        if contact.startswith("http"):
            return self.has_url(contact)
        if "@" in contact:
            return contact.lower() in self.text
        return len(_digits(contact)) == 10 and _digits(contact) in self.phones


def ground(cards: dict, evidence: Evidence) -> dict:
    """Drop links and contacts the searches never returned; downgrade labels that have no proof."""

    def dropped(what: str, value: str) -> None:
        if value:
            print(f"[check] removed unproven {what}: {value}", file=sys.stderr)

    lang = cards["language"] = "es" if cards.get("language") == "es" else "en"
    cards["spots"] = (cards.get("spots") or [])[:3]
    for s in cards["spots"]:
        for u in s.get("sources") or []:
            if not evidence.has_url(u):
                dropped("source", u)
        s["sources"] = [u for u in s.get("sources") or [] if evidence.has_url(u)]
        contact = (s.get("contact") or "").strip()
        s["contact"] = contact if evidence.has_contact(contact) else ""
        if not s["contact"]:
            dropped("contact", contact)
        if not evidence.has_url(s.get("access_source") or ""):
            s["access_source"] = ""
            if s.get("access") != "ask_first":
                dropped("access label", f"{s['name']}: {s.get('access')}")
                s["access"], s["access_note"] = "ask_first", UNVERIFIED[lang]
    for a in cards.get("alerts") or []:
        if not evidence.has_url(a.get("source") or ""):
            dropped("alert", f"{a.get('text')} {a.get('source')}")
    cards["alerts"] = [a for a in cards.get("alerts") or [] if evidence.has_url(a.get("source") or "")]
    cards["followups"] = (cards.get("followups") or [])[:3]
    return cards


def to_text(cards: dict) -> str:
    """Plain-text version, for the command line and for Claude's memory of the conversation."""
    lines = [cards.get("headline", "")]
    for i, s in enumerate(cards["spots"], 1):
        lines += ["", f"{i}. {s['name']} ({s.get('when', '')}) [{ACCESS[cards['language']][s['access']]}]"]
        lines += [f"   {s[k]}" for k in ("address", "why", "risk", "access_note", "contact") if s.get(k)]
        lines += [f"   {u}" for u in dict.fromkeys([*s["sources"], s["access_source"]]) if u]
    if cards["alerts"]:
        lines += [""] + [f"! {a['text']} {a['source']}" for a in cards["alerts"]]
    if cards.get("prep_tip"):
        lines += ["", cards["prep_tip"]]
    return "\n".join(lines).strip()


