"""
Automated Unit and Integration Tests for player_schedule.py
"""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

try:
    from player_schedule import (
        check_tournament_roster,
        fetch_player_bio,
        generate_schedule_html,
        geocode_location,
        haversine_distance,
        match_level,
        scan_schedule,
        search_player_uaid_by_name,
    )
    HAS_PLAYER_SCHEDULE = True
except ImportError:
    HAS_PLAYER_SCHEDULE = False


@unittest.skipUnless(HAS_PLAYER_SCHEDULE, "player_schedule module only available on player-schedule branch")
class TestPlayerScheduleUnit(unittest.TestCase):
    def test_haversine_distance(self):
        # Distance to itself is 0
        self.assertAlmostEqual(haversine_distance(40.0, -75.0, 40.0, -75.0), 0.0, places=2)

        # Distance between Philadelphia (39.9526, -75.1652) and New York City (40.7128, -74.0060)
        # is approximately 80.5 miles
        dist = haversine_distance(39.9526, -75.1652, 40.7128, -74.0060)
        self.assertTrue(75.0 < dist < 85.0, f"Expected ~80 miles, got {dist}")

    def test_match_level_wildcards(self):
        item = {"level": {"name": "Level 4"}, "name": "Test Open"}
        self.assertTrue(match_level(item, "all"))
        self.assertTrue(match_level(item, "any"))
        self.assertTrue(match_level(item, "*"))
        self.assertTrue(match_level(item, ""))

    def test_match_level_specific(self):
        item_l6 = {"level": {"name": "Level 6"}, "name": "B/G 12s L6 Open"}
        item_l7 = {"level": {"name": "Level 7"}, "name": "Intermediate L7"}
        item_no_level = {"name": "Local Unrated Tourney"}

        # Level 6
        self.assertTrue(match_level(item_l6, "6"))
        self.assertTrue(match_level(item_l6, "Level 6"))
        self.assertFalse(match_level(item_l7, "6"))

        # Multiple levels (e.g. 5,6)
        self.assertTrue(match_level(item_l6, "5,6"))
        self.assertTrue(match_level(item_l6, "5, 6"))
        self.assertFalse(match_level(item_l7, "5,6"))

        # Level in events list
        item_event_l6 = {
            "name": "General Championship",
            "events": [{"level": {"name": "Level 6"}}, {"level": {"name": "Level 7"}}],
        }
        self.assertTrue(match_level(item_event_l6, "6"))
        self.assertTrue(match_level(item_event_l6, "7"))
        self.assertFalse(match_level(item_event_l6, "4"))

        # Non-numeric custom text match
        item_custom = {"level": {"name": "Open Championship"}}
        self.assertTrue(match_level(item_custom, "Open"))
        self.assertFalse(match_level(item_custom, "Masters"))

    def test_match_level_null_safety(self):
        # Malformed items should not raise exceptions
        self.assertFalse(match_level(None, "6"))  # type: ignore
        self.assertFalse(match_level({}, "6"))
        self.assertFalse(match_level({"level": None, "events": None}, "6"))
        self.assertFalse(match_level({"events": [None, "invalid"]}, "6"))

    def test_generate_schedule_html_empty(self):
        data = {
            "player": "Test Player",
            "uaid": "12345",
            "origin": "Princeton, NJ",
            "radius": 50,
            "level": "6",
            "matches": [],
        }
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            temp_path = f.name
        try:
            generate_schedule_html(data, temp_path)
            with open(temp_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("Test Player", content)
            self.assertIn("empty-state", content)
            self.assertIn("No upcoming registered tournaments found", content)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_generate_schedule_html_with_cards_and_escaping(self):
        data = {
            "player": "Jane <Doe> & Friends",
            "uaid": "99999",
            "origin": "Philadelphia, PA",
            "radius": 25,
            "level": "Level 6",
            "wtn_single": "24.5",
            "wtn_double": "28.0",
            "matches": [
                {
                    "name": "B12s <Spring> Classic",
                    "level": "Level 6",
                    "dates": "2026-10-01 to 2026-10-02",
                    "distance": 12.34,
                    "location": "Center Court, PA",
                    "totalEntrants": 32,
                    "url": "https://playtennis.usta.com/tournament/123",
                }
            ],
        }
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            temp_path = f.name
        try:
            generate_schedule_html(data, temp_path)
            with open(temp_path, "r", encoding="utf-8") as f:
                content = f.read()
            # Escaping check
            self.assertIn("Jane &lt;Doe&gt; &amp; Friends", content)
            self.assertIn("B12s &lt;Spring&gt; Classic", content)
            self.assertNotIn("<script>", content)
            # Badges and data
            self.assertIn("12.3 mi away", content)
            self.assertIn("32 players", content)
            self.assertIn("Singles 24.5", content)
            self.assertIn("Doubles 28.0", content)
            self.assertIn("https://playtennis.usta.com/tournament/123", content)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_check_tournament_roster_mocked(self):
        mock_wrapper = {
            "distance": 15.5,
            "item": {
                "id": "A1B2C3D4-1234-5678-9ABC-DEF012345678",
                "name": "Mock Tournament",
                "level": {"name": "Level 6"},
                "startDateTime": "2026-09-15T08:00:00Z",
                "endDateTime": "2026-09-17T18:00:00Z",
                "primaryLocation": {"town": "Princeton", "county": "NJ"},
            },
        }

        mock_graphql_response = {
            "data": {
                "paginatedPublicTournamentRegistrations": {
                    "totalItems": 1,
                    "items": [
                        {
                            "playerName": "Target Player",
                            "playerFirstName": "Target",
                            "playerLastName": "Player",
                            "playerCustomIds": [{"key": "ustaId", "value": "2019999999"}],
                        }
                    ],
                }
            }
        }

        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.read.return_value = json.dumps(mock_graphql_response).encode("utf-8")
            mock_resp.__enter__.return_value = mock_resp
            mock_urlopen.return_value = mock_resp

            # Case 1: Target UAID present in roster
            match = check_tournament_roster(mock_wrapper, "2019999999")
            self.assertIsNotNone(match)
            self.assertEqual(match["name"], "Mock Tournament")
            self.assertEqual(match["playerName"], "Target Player")
            self.assertEqual(match["distance"], 15.5)
            self.assertEqual(match["location"], "Princeton, NJ")

            # Case 2: Target UAID not present
            no_match = check_tournament_roster(mock_wrapper, "0000000000")
            self.assertIsNone(no_match)

    def test_search_player_uaid_by_name_mocked(self):
        mock_response = {
            "data": [
                {
                    "name": "Roger Federer",
                    "uaid": "111222333",
                    "city": "Basel",
                    "state": "CH",
                }
            ]
        }
        with patch("urllib.request.urlopen") as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.read.return_value = json.dumps(mock_response).encode("utf-8")
            mock_resp.__enter__.return_value = mock_resp
            mock_urlopen.return_value = mock_resp

            results = search_player_uaid_by_name("Roger Federer")
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["name"], "Roger Federer")
            self.assertEqual(results[0]["uaid"], "111222333")

        # Empty name
        self.assertEqual(search_player_uaid_by_name(""), [])


@unittest.skipUnless(HAS_PLAYER_SCHEDULE, "player_schedule module only available on player-schedule branch")
class TestPlayerScheduleIntegration(unittest.TestCase):
    """Live API integration tests against active USTA endpoints."""

    def setUp(self):
        self.sample_uaid = "2019261504"
        self.sample_name = "Shlok Donga"

    def test_live_search_player_by_name(self):
        candidates = search_player_uaid_by_name(self.sample_name)
        self.assertGreaterEqual(len(candidates), 1)
        found = any(c["uaid"] == self.sample_uaid for c in candidates)
        self.assertTrue(found, f"Player {self.sample_name} ({self.sample_uaid}) not in results: {candidates}")

    def test_live_fetch_player_bio(self):
        bio = fetch_player_bio(self.sample_uaid)
        self.assertEqual(bio.get("name"), self.sample_name)
        self.assertEqual(bio.get("city"), "Royersford")
        self.assertEqual(bio.get("state"), "PA")

    def test_live_geocoding(self):
        lat, lon, addr = geocode_location("19468")
        self.assertAlmostEqual(lat, 40.20, delta=0.1)
        self.assertAlmostEqual(lon, -75.53, delta=0.1)
        self.assertIn("PA", addr)

    def test_live_scan_schedule(self):
        # Scan next 30 days within 50 miles for Level 6 junior tournaments
        data = scan_schedule(
            uaid=self.sample_uaid,
            radius=50,
            days=30,
            level="6",
            category="junior",
            max_workers=8,
        )
        self.assertEqual(data["player"], self.sample_name)
        self.assertEqual(data["uaid"], self.sample_uaid)
        self.assertEqual(data["hometown"], "Royersford, PA")
        self.assertGreaterEqual(len(data["matches"]), 1, "Expected at least 1 registered tournament")

        first_match = data["matches"][0]
        self.assertIn("name", first_match)
        self.assertIn("url", first_match)
        self.assertIn("dates", first_match)
        self.assertTrue(first_match["distance"] <= 50.0)


if __name__ == "__main__":
    unittest.main()
