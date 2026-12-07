"""
Unit & Regression Tests for MTA Snapshot & Tournament Planning Guide (mta_snapshot.py)
"""

import json
import os
import unittest
from datetime import date
from mta_snapshot import (
    calculate_snapshot,
    generate_snapshot_html,
    load_tracked_player_names,
    process_player,
    _infer_usta_level,
    _infer_usta_finish_and_points,
    parse_usta_playhistory_data,
)


class TestMTASnapshot(unittest.TestCase):
    def setUp(self):
        self.mock_official_noah = {
            "displayLabel": "Boys' 12 National Standings List (combined)",
            "points": 310,
            "record": {"win": 25, "loss": 17},
            "rank": {"national": 1590, "section": 57, "district": 16},
            "section": "Middle States",
            "district": "Philadelphia",
        }
        self.mock_official_liam = {
            "displayLabel": "Boys' 12 National Standings List (combined)",
            "points": 344,
            "record": {"win": 32, "loss": 18},
            "rank": {"national": 1414, "section": 49, "district": 14},
            "section": "Middle States",
            "district": "Philadelphia",
        }

    def test_calculate_snapshot_empty_tournaments(self):
        """When no tournaments are loaded, returns 0 floor and clean defaults without crashing."""
        snap = calculate_snapshot([], official_ranking=self.mock_official_liam, as_of_date=date(2026, 9, 16))
        self.assertEqual(snap["singles_points"], 0)
        self.assertEqual(snap["doubles_points"], 0)
        self.assertEqual(snap["total_points"], 0)
        self.assertEqual(snap["floor_score"], 0)
        self.assertIsNone(snap["floor_tournament"])
        self.assertEqual(len(snap["counting_singles"]), 0)
        self.assertTrue(snap["is_partial_history"])

    def test_calculate_snapshot_noah_real_results(self):
        """Test calculation using Noah Rao's real tournament history file."""
        res_file = "results_2018975354.json"
        if not os.path.exists(res_file):
            self.skipTest(f"{res_file} not found")

        with open(res_file, "r", encoding="utf-8") as f:
            tournaments = json.load(f)

        snap = calculate_snapshot(tournaments, official_ranking=self.mock_official_noah, as_of_date=date(2026, 9, 16))
        self.assertEqual(snap["singles_points"], 356)
        self.assertEqual(snap["total_points"], 356)
        self.assertEqual(snap["floor_score"], 40)
        self.assertEqual(len(snap["counting_singles"]), 6)
        self.assertFalse(snap["is_partial_history"])

        floor_t = snap["floor_tournament"]
        self.assertIsNotNone(floor_t)
        self.assertEqual(floor_t["total_points"], 40)

        # Noah played only 12U events in this window
        self.assertEqual(snap["age_groups"], ["12"])
        self.assertEqual(snap["divisions"]["12"]["total_points"], 356)

    def test_calculate_snapshot_partial_history(self):
        """When fewer than 6 tournaments loaded but player has 20+ matches, flags partial history."""
        sample_tourneys = [
            {"id": "t1", "name": "Event 1", "date": "2026-08-01", "level": "L6", "event_points": 60, "format": "SINGLES"},
            {"id": "t2", "name": "Event 2", "date": "2026-07-01", "level": "L6", "event_points": 50, "format": "SINGLES"},
        ]
        snap = calculate_snapshot(sample_tourneys, official_ranking=self.mock_official_noah, as_of_date=date(2026, 9, 16))
        self.assertEqual(len(snap["counting_singles"]), 2)
        self.assertEqual(snap["floor_score"], 0)
        self.assertTrue(snap["is_partial_history"])

    def test_calculate_snapshot_expiration(self):
        """Tournaments older than 52 weeks (364 days) are marked expired and excluded from Best 6."""
        tourneys = [
            {"id": "t_old", "name": "Old Event", "date": "2025-09-01", "level": "L6", "event_points": 100, "format": "SINGLES"},
            {"id": "t_new", "name": "New Event", "date": "2026-08-01", "level": "L6", "event_points": 50, "format": "SINGLES"},
        ]
        snap = calculate_snapshot(tourneys, as_of_date=date(2026, 9, 16))
        self.assertEqual(len(snap["counting_singles"]), 1)
        self.assertEqual(snap["counting_singles"][0]["name"], "New Event")
        self.assertEqual(len(snap["expired"]), 1)
        self.assertEqual(snap["expired"][0]["name"], "Old Event")

    def test_load_tracked_players(self):
        """Verify load_tracked_player_names loads all 5 tracked players."""
        names = load_tracked_player_names()
        self.assertIn("Noah Rao", names)
        self.assertIn("Liam Monagle", names)
        self.assertIn("Jingyi Lu", names)
        self.assertIn("Nolan Fugh", names)
        self.assertIn("Austin He", names)

    def test_generate_snapshot_html_content(self):
        """Ensure generated HTML contains Reset Cache button and localStorage protection."""
        player_info = {"name": "Test Player", "uaid": "999999", "city": "City", "state": "PA", "section": "Middle States", "district": "Philadelphia"}
        snap = calculate_snapshot([], as_of_date=date(2026, 9, 16))
        html = generate_snapshot_html(player_info, self.mock_official_liam, snap)

        self.assertIn("Reset Cache", html)
        self.assertIn("resetToOfficial()", html)
        self.assertIn("mta_tournaments_", html)
        self.assertIn('"uaid": "999999"', html)

    def test_infer_usta_level(self):
        """Verify level extraction from string codes and tournament titles."""
        self.assertEqual(_infer_usta_level("L7"), "L7")
        self.assertEqual(_infer_usta_level("", "Level 6 Open"), "L6")
        self.assertEqual(_infer_usta_level("Level 5", "Boys 12s Closed"), "L5")
        self.assertEqual(_infer_usta_level("L3", "Singles & Doubles"), "L3")
        self.assertEqual(_infer_usta_level("", "Unknown Name"), "L6")  # default

    def test_infer_usta_finish_and_points_l7(self):
        """Verify Level 7 finish and PPR points inference."""
        rounds_champ = [
            {"round": "Round 1", "outcome": "W"},
            {"round": "Round 2", "outcome": "W"},
            {"round": "PL-SF", "outcome": "W"},
            {"round": "PL-F", "outcome": "W"},
        ]
        label, pts = _infer_usta_finish_and_points("L7", rounds_champ)
        self.assertIn("Champion", label)
        # 4 main-draw wins x 12 = 48, capped at 4 matches, + 8 champion bonus = 56
        self.assertEqual(pts, 56)

        rounds_finalist = [
            {"round": "Round 1", "outcome": "W"},
            {"round": "PL-SF", "outcome": "W"},
            {"round": "PL-F", "outcome": "L"},
        ]
        label, pts = _infer_usta_finish_and_points("L7", rounds_finalist)
        self.assertIn("Finalist", label)
        # 2 main-draw wins x 12 = 24 + 6 finalist bonus = 30
        self.assertEqual(pts, 30)

    def test_infer_usta_finish_and_points_l6(self):
        """Verify Level 6 finish and PPR points inference (flighted vs open)."""
        rounds_champ = [
            {"round": "R32", "outcome": "W"},
            {"round": "R16", "outcome": "W"},
            {"round": "QF", "outcome": "W"},
            {"round": "SF", "outcome": "W"},
            {"round": "F", "outcome": "W"},
        ]
        label, pts = _infer_usta_finish_and_points("L6", rounds_champ, flight_name="Draw")
        # 5 main-draw wins, capped at 4 matches x 20 = 80 + 15 champion bonus = 95
        self.assertEqual(pts, 95)
        self.assertIn("Champion", label)

        label_flight, pts_flight = _infer_usta_finish_and_points("L6", rounds_champ, flight_name="Red Flight")
        # Flight champion still main-draw: 4 wins x 20 = 80 + 15 = 95
        self.assertEqual(pts_flight, 95)
        self.assertIn("Champion", label_flight)

        rounds_finalist = [
            {"round": "SF", "outcome": "W"},
            {"round": "F", "outcome": "L"},
        ]
        label_f, pts_f = _infer_usta_finish_and_points("L6", rounds_finalist)
        # 1 main-draw win x 20 = 20 + 10 finalist bonus = 30
        self.assertEqual(pts_f, 30)
        self.assertIn("Finalist", label_f)

    def test_parse_usta_playhistory_data_real_file(self):
        """Verify parsing of actual usta_results_2018940572.json file."""
        file_path = "usta_results_2018940572.json"
        if not os.path.exists(file_path):
            self.skipTest(f"{file_path} not found")

        with open(file_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)

        tournaments = parse_usta_playhistory_data(raw_data)
        self.assertEqual(len(tournaments), 15)

        singles = [t for t in tournaments if t["format"] == "SINGLES"]
        doubles = [t for t in tournaments if t["format"] == "DOUBLES"]
        self.assertEqual(len(singles), 13)
        self.assertEqual(len(doubles), 2)

        # Check Jersey34 champion
        jersey34 = next((t for t in tournaments if "Jersey34" in t["name"]), None)
        self.assertIsNotNone(jersey34)
        self.assertEqual(jersey34["level"], "L6")
        # Official L6 champion: 4 capped wins x 20 = 80 + 15 champion bonus = 95
        self.assertEqual(jersey34["event_points"], 95)

    def test_calculate_snapshot_jingyi_real_results(self):
        """Verify Best 6 calculation and floor score for Jingyi Lu."""
        res_file = "results_2018940572.json"
        if not os.path.exists(res_file):
            self.skipTest(f"{res_file} not found")

        with open(res_file, "r", encoding="utf-8") as f:
            tournaments = json.load(f)

        mock_ranking = {
            "displayLabel": "Boys' 12 National Standings List (combined)",
            "points": 440,
            "record": {"win": 31, "loss": 14},
            "rank": {"national": 1070, "section": 41, "district": 12},
        }
        snap = calculate_snapshot(tournaments, official_ranking=mock_ranking, as_of_date=date(2026, 9, 16))
        self.assertEqual(snap["singles_points"], 461)
        self.assertEqual(snap["doubles_points"], 5)
        self.assertEqual(snap["total_points"], 466)
        self.assertEqual(snap["floor_score"], 54)
        self.assertEqual(len(snap["counting_singles"]), 6)
        self.assertEqual(len(snap["counting_doubles"]), 2)
        self.assertEqual(snap["counting_doubles"][0]["total_points"], 30)
        self.assertEqual(snap["counting_doubles"][1]["total_points"], 0)

        # Cross-age credit: older results count fully toward 12U, while
        # younger results receive 25% credit toward 14U.
        self.assertEqual(snap["age_groups"], ["12", "14"])
        self.assertEqual(snap["divisions"]["12"]["total_points"], 466)
        self.assertEqual(snap["divisions"]["14"]["total_points"], 159)


if __name__ == "__main__":
    unittest.main()
