"""
Unit and Integration Tests for utr_api.py
Tests UTR candidate searching, response parsing, and profile lookup.
"""

import unittest
from unittest.mock import patch, MagicMock
import io
import json

from utr_api import (
    search_utr_player,
    search_utr_candidates,
    fetch_player_utr_details,
    get_player_utr,
    _normalize_location_text,
)


class TestUTRApi(unittest.TestCase):
    def test_normalize_location_text(self):
        norm = _normalize_location_text("Newtown", "PA")
        self.assertIn("newtown", norm)
        self.assertIn("pa", norm)
        self.assertIn("pennsylvania", norm)

    def test_fetch_player_utr_details_parsing_rated(self):
        mock_profile_json = {
            "id": 12345,
            "firstName": "John",
            "lastName": "Doe",
            "threeMonthRating": 6.85,
            "threeMonthRatingChangeDetails": {
                "rating": 6.85,
                "ratingDisplay": "6.85",
            },
            "singlesUtr": 6.0,
            "myUtrDoubles": 5.0,
            "doublesUtrDisplay": "5.xx",
            "ratingProgressSingles": 100.0,
            "ratingProgressDoubles": 60.0,
            "location": {"display": "Newtown, PA"},
            "age": 14,
        }

        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(mock_profile_json).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with patch("urllib.request.urlopen", return_value=mock_resp):
            details = fetch_player_utr_details("12345")
            self.assertEqual(details["utr_id"], "12345")
            self.assertEqual(details["singles_utr"], 6.85)
            self.assertEqual(details["singles_utr_display"], "6.85")
            self.assertEqual(details["doubles_utr"], 5.0)
            self.assertEqual(details["doubles_utr_display"], "5.00")
            self.assertEqual(details["singles_reliability"], 100.0)
            self.assertEqual(details["doubles_reliability"], 60.0)
            self.assertEqual(details["location"], "Newtown, PA")
            self.assertEqual(details["profile_url"], "https://app.utrsports.net/profiles/12345")

    def test_fetch_player_utr_details_parsing_unrated(self):
        mock_unrated_json = {
            "id": 99999,
            "firstName": "New",
            "lastName": "Player",
            "threeMonthRating": None,
            "threeMonthRatingChangeDetails": {
                "rating": 0.0,
                "ratingDisplay": None,
            },
            "singlesUtr": 0.0,
            "myUtrDoubles": 0.0,
            "ratingStatusSingles": "Unrated",
            "ratingStatusDoubles": "Unrated",
            "ratingProgressSingles": 0.0,
            "ratingProgressDoubles": 0.0,
            "location": {"display": "Philadelphia, PA"},
        }

        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps(mock_unrated_json).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp

        with patch("urllib.request.urlopen", return_value=mock_resp):
            details = fetch_player_utr_details("99999")
            self.assertIsNone(details["singles_utr"])
            self.assertEqual(details["singles_utr_display"], "Unrated")
            self.assertIsNone(details["doubles_utr"])
            self.assertEqual(details["doubles_utr_display"], "Unrated")

    def test_live_get_player_utr_noah_rao(self):
        res = get_player_utr("Noah Rao", city="Newtown", state="PA")
        self.assertTrue(res)
        self.assertIsNotNone(res.get("singles_utr"))
        self.assertGreater(res["singles_utr"], 3.0)
        self.assertIn("4.", res.get("singles_utr_display", ""))
        self.assertEqual(res.get("location"), "Newtown, PA")

    def test_live_get_player_utr_austin_he(self):
        # 1. With explicit location
        res = get_player_utr("Austin He", city="West Chester", state="PA")
        self.assertTrue(res)
        self.assertEqual(res.get("utr_id"), "4200967")
        self.assertEqual(res.get("location"), "West Chester, PA")
        self.assertIsNotNone(res.get("singles_utr"))
        self.assertGreater(res["singles_utr"], 5.0)
        self.assertIn("6.", res.get("singles_utr_display", ""))

        # 2. Without location specified (Middle States tie-breaker)
        res_default = get_player_utr("Austin He")
        self.assertTrue(res_default)
        self.assertEqual(res_default.get("utr_id"), "4200967")
        self.assertEqual(res_default.get("location"), "West Chester, PA")


if __name__ == "__main__":
    unittest.main()
