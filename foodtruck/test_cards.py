"""Offline checks that cards can't show unproven claims: uv run python -m unittest foodtruck.test_cards"""

import unittest

from foodtruck.cards import Evidence, ground, to_text


def make(**spot) -> dict:
    base = {"name": "Market", "address": "", "when": "Sat", "why": "", "risk": "", "access": "confirmed",
            "access_note": "Trucks welcome", "access_source": "https://real.com/vendors", "contact": "", "sources": []}
    return {"language": "en", "headline": "Go", "spots": [{**base, **spot}], "alerts": [], "prep_tip": "", "followups": []}


class GroundTest(unittest.TestCase):
    def setUp(self):
        self.evidence = Evidence()
        self.evidence.add_output({"results": [{"url": "https://real.com/vendors/", "content": "Call (512) 555-0142\nor Info@real.com"}]})

    def spot(self, **kw):
        return ground(make(**kw), self.evidence)["spots"][0]

    def test_confirmed_needs_a_source_we_saw(self):
        self.assertEqual(self.spot()["access"], "confirmed")
        for access in ("confirmed", "not_allowed"):
            fake = self.spot(access=access, access_source="https://made-up.com")
            self.assertEqual((fake["access"], fake["access_source"]), ("ask_first", ""))
            self.assertNotEqual(fake["access_note"], "Trucks welcome")

    def test_www_and_slash_do_not_matter(self):
        self.assertEqual(self.spot(access_source="https://www.real.com/vendors/")["access"], "confirmed")

    def test_contacts_must_appear_in_results(self):
        for good in ("512-555-0142", "info@real.com", "https://real.com/vendors"):
            self.assertEqual(self.spot(contact=good)["contact"], good)
        for bad in ("512-555-9999", "x@real.com", "https://made-up.com", "javascript:alert(1)", "0142"):
            self.assertEqual(self.spot(contact=bad)["contact"], "")

    def test_unseen_links_and_alerts_are_dropped(self):
        self.assertEqual(self.spot(sources=["https://made-up.com", "https://real.com/vendors"])["sources"], ["https://real.com/vendors"])
        cards = make()
        cards["alerts"] = [{"kind": "weather", "text": "Storm", "source": "https://made-up.com"}]
        self.assertEqual(ground(cards, self.evidence)["alerts"], [])

    def test_text_version_keeps_the_label(self):
        self.assertIn("Trucks confirmed", to_text(ground(make(), self.evidence)))


if __name__ == "__main__":
    unittest.main()
