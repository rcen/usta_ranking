"""
Comprehensive Regression Tests for usta_rankings.py
Tests tournament ID resolution, division parsing & matching, target list shortcuts,
tracked players matching, rankings processing, HTML dashboard generation, and live USTA endpoints.
"""

import os
import tempfile
import unittest
from unittest.mock import patch

import usta_rankings
from usta_rankings import (
    DEFAULT_TARGET_LIST,
    DEFAULT_WHAT_IF_PLAYER,
    enrich_fcfs_players,
    extract_tournament_id,
    fetch_player_rankings,
    fetch_tournament_details,
    fetch_tournament_players,
    format_fcfs_timestamp,
    generate_html,
    get_event_target_list,
    get_official_tournament_url,
    inject_what_if_players,
    is_fcfs_tournament,
    is_player_tracked,
    load_tracked_players,
    match_division_events,
    process_player_rankings,
    resolve_target_list,
    resolve_what_if_player,
)


class TestUSTARankingsRegression(unittest.TestCase):
    def setUp(self):
        self.sample_uuid = "754482C7-13BA-4900-BE3B-FEE68EF50BE0"
        self.sample_url = (
            "https://playtennis.usta.com/Competitions/princetontennisprogram/Tournaments/"
            "players/754482C7-13BA-4900-BE3B-FEE68EF50BE0"
        )
        self.sample_uaid = "2019261504"

    # --- 1. Tournament ID Extraction & Sanction Code Resolution ---
    def test_extract_tournament_id_uuid(self):
        self.assertEqual(extract_tournament_id(self.sample_uuid), self.sample_uuid)
        self.assertEqual(extract_tournament_id(self.sample_uuid.lower()), self.sample_uuid)

    def test_extract_tournament_id_url(self):
        self.assertEqual(extract_tournament_id(self.sample_url), self.sample_uuid)

    def test_extract_tournament_id_sanction_code(self):
        # Dynamically fetch an active upcoming tournament from USTA search so the sanction code never expires
        import json
        import urllib.request
        req = urllib.request.Request(
            "https://prd-usta-kube.clubspark.pro/unified-search-api/api/Search/tournaments/TextQuery?indexSchema=tournament&text=Level+6",
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            items = json.loads(resp.read().decode("utf-8")).get("items") or []
        self.assertGreater(len(items), 0)
        expected_uuid = items[0]["id"].upper()
        sanction_code = fetch_tournament_details(expected_uuid).get("identificationCode")
        self.assertTrue(sanction_code)
        self.assertEqual(extract_tournament_id(sanction_code), expected_uuid)

    def test_extract_tournament_id_invalid(self):
        with self.assertRaises(ValueError):
            extract_tournament_id("invalid-tournament-xyz-000")

    # --- 2. Target List Resolution & Shortcuts ---
    def test_resolve_target_list_shortcuts(self):
        self.assertEqual(resolve_target_list("12"), "Boys' 12 National Standings List (combined)")
        self.assertEqual(resolve_target_list("b12"), "Boys' 12 National Standings List (combined)")
        self.assertEqual(resolve_target_list("g12"), "Girls' 12 National Standings List (combined)")
        self.assertEqual(resolve_target_list("14"), "Boys' 14 National Standings List (combined)")
        self.assertEqual(resolve_target_list("b14"), "Boys' 14 National Standings List (combined)")
        self.assertEqual(resolve_target_list("g14"), "Girls' 14 National Standings List (combined)")
        self.assertEqual(resolve_target_list("16"), "Boys' 16 National Standings List (combined)")
        self.assertEqual(resolve_target_list("18"), "Boys' 18 National Standings List (combined)")

    def test_resolve_target_list_auto_detection(self):
        t_name_14 = "Level 6: B/G 14s Team Shark Level 6 Sept. 19th/20th @ Pennsbury RC"
        self.assertEqual(resolve_target_list(None, t_name_14), "Boys' 14 National Standings List (combined)")

        t_name_girls = "Girls 14 & Under Section Championship"
        self.assertEqual(resolve_target_list(None, t_name_girls), "Girls' 14 National Standings List (combined)")

        t_name_fallback = "Annual Invitational Open"
        self.assertEqual(resolve_target_list(None, t_name_fallback), DEFAULT_TARGET_LIST)

    # --- 3. Event Target List Mapping ---
    def test_get_event_target_list(self):
        ev_b14 = {
            "division": {
                "displayString": "Boys' Singles 14 & under",
                "gender": "BOYS",
                "ageCategory": {"maximumAge": 14},
            }
        }
        self.assertEqual(get_event_target_list(ev_b14), "Boys' 14 National Standings List (combined)")

        ev_g12 = {
            "division": {
                "displayString": "Girls' Singles 12 & under",
                "gender": "GIRLS",
                "ageCategory": {"maximumAge": 12},
            }
        }
        self.assertEqual(get_event_target_list(ev_g12), "Girls' 12 National Standings List (combined)")

    # --- 4. Division Matching ---
    def test_match_division_events(self):
        events = [
            {"id": "ev1", "division": {"displayString": "Boys' Singles 12 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 12}}},
            {"id": "ev2", "division": {"displayString": "Boys' Singles 14 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 14}}},
            {"id": "ev3", "division": {"displayString": "Girls' Singles 12 & under", "gender": "GIRLS", "ageCategory": {"maximumAge": 12}}},
            {"id": "ev4", "division": {"displayString": "Girls' Singles 14 & under", "gender": "GIRLS", "ageCategory": {"maximumAge": 14}}},
        ]

        # Match 14 (should match both Boys 14 and Girls 14)
        m14 = match_division_events(events, "14")
        self.assertEqual([e["id"] for e in m14], ["ev2", "ev4"])

        # Match b14 (should match only Boys 14)
        mb14 = match_division_events(events, "b14")
        self.assertEqual([e["id"] for e in mb14], ["ev2"])

        # Match g12 (should match only Girls 12)
        mg12 = match_division_events(events, "g12")
        self.assertEqual([e["id"] for e in mg12], ["ev3"])

        # Non-matching
        m18 = match_division_events(events, "18")
        self.assertEqual(m18, [])

    # --- 5. Tracked Players Matching ---
    def test_tracked_players(self):
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8") as f:
            f.write("# Sample tracked players\n")
            f.write("2019261504\n")
            f.write("Austin He\n")
            f.write("\n")
            temp_path = f.name

        try:
            tracked_set = load_tracked_players(temp_path)
            self.assertIn("2019261504", tracked_set)
            self.assertIn("austin he", tracked_set)

            p_by_id = {"name": "Random Player", "usta_id": "2019261504"}
            self.assertTrue(is_player_tracked(p_by_id, tracked_set))

            p_by_name = {"name": "Austin He", "usta_id": "999999"}
            self.assertTrue(is_player_tracked(p_by_name, tracked_set))

            p_untracked = {"name": "John Doe", "usta_id": "888888"}
            self.assertFalse(is_player_tracked(p_untracked, tracked_set))
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    # --- 6. Rankings Processing ---
    def test_process_player_rankings_sorting_and_multi_division(self):
        mock_players = [
            {
                "name": "B14 Player Low",
                "usta_id": "001",
                "events": [{"division": {"displayString": "Boys' Singles 14 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 14}}}],
                "rankings": [
                    {
                        "displayLabel": "Boys' 14 National Standings List (combined)",
                        "rank": {"national": 2500, "section": 80},
                        "points": 120,
                    }
                ],
            },
            {
                "name": "B14 Player Top",
                "usta_id": "002",
                "events": [{"division": {"displayString": "Boys' Singles 14 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 14}}}],
                "rankings": [
                    {
                        "displayLabel": "Boys' 14 National Standings List (combined)",
                        "rank": {"national": 450, "section": 15},
                        "points": 550,
                    }
                ],
            },
            {
                "name": "Unranked Player",
                "usta_id": "003",
                "events": [],
                "rankings": [],
            },
        ]

        # Multi-division mode (target_list_name=None) evaluates per player's event
        processed = process_player_rankings(mock_players, target_list_name=None)
        self.assertEqual(processed[0]["name"], "B14 Player Top")
        self.assertEqual(processed[0]["national_rank"], 450)
        self.assertEqual(processed[1]["name"], "B14 Player Low")
        self.assertEqual(processed[1]["national_rank"], 2500)
        self.assertEqual(processed[2]["name"], "Unranked Player")
        self.assertIsNone(processed[2]["national_rank"])

    # --- 7. HTML Dashboard Generation ---
    def test_generate_html(self):
        mock_tournament = {
            "id": self.sample_uuid,
            "name": "Test Regional Open",
            "events": [
                {"id": "ev1", "division": {"displayString": "Boys' Singles 12 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 12}}},
                {"id": "ev2", "division": {"displayString": "Boys' Singles 14 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 14}}},
            ],
        }
        mock_players = [
            {
                "name": "Test Player One",
                "usta_id": "111",
                "event_ids": ["ev1"],
                "rankings": [
                    {"displayLabel": "Boys' 12 National Standings List (combined)", "rank": {"national": 100}, "points": 500}
                ],
            }
        ]

        html = generate_html(mock_tournament, mock_players, target_list=None)
        self.assertIn("Test Regional Open", html)
        self.assertIn("Test Player One", html)
        self.assertIn("tabsContainer", html)
        self.assertIn("switchEvent", html)
        self.assertIn("exportCSV", html)

    def test_official_tournament_url_link_in_html(self):
        user_url = "https://playtennis.usta.com/Competitions/sawmillclub/Tournaments/players/48CC5C37-78EA-4E81-9DD7-093C3E1035FE"
        mock_t = {
            "id": "48CC5C37-78EA-4E81-9DD7-093C3E1035FE",
            "name": "L4 Open Boys 12u Singles and Doubles",
            "organisation": {"name": "Saw Mill Club", "urlSegment": "sawmillclub"},
            "events": [],
        }
        # 1. Exact URL preserved when provided
        self.assertEqual(get_official_tournament_url(mock_t, source_url=user_url), user_url)
        html_with_url = generate_html(mock_t, [], target_list=DEFAULT_TARGET_LIST, source_url=user_url)
        self.assertIn(f'href="{user_url}"', html_with_url)
        self.assertIn("Official USTA Page", html_with_url)

        # 2. Constructed automatically from urlSegment + UUID when only UUID/code was given
        self.assertEqual(get_official_tournament_url(mock_t, source_url=None), user_url)

    # --- 8. Draws URL & What-If Simulation ---
    def test_extract_tournament_id_from_draws_url(self):
        draws_url = (
            "https://playtennis.usta.com/Competitions/teamsharkattacktennis/Tournaments/"
            "draws/3CE06C92-190C-43D2-BD3F-7A25342D1225"
        )
        self.assertEqual(extract_tournament_id(draws_url), "3CE06C92-190C-43D2-BD3F-7A25342D1225")

    def test_default_what_if_and_injection(self):
        self.assertEqual(DEFAULT_WHAT_IF_PLAYER, "Noah Rao")
        mock_tournament = {
            "id": self.sample_uuid,
            "name": "Test Regional Open",
            "events": [
                {"id": "ev_b12", "division": {"displayString": "Boys' Singles 12 & under", "gender": "BOYS", "eventType": "SINGLES", "ageCategory": {"maximumAge": 12}}},
                {"id": "ev_g12", "division": {"displayString": "Girls' Singles 12 & under", "gender": "GIRLS", "eventType": "SINGLES", "ageCategory": {"maximumAge": 12}}},
            ],
        }
        registered = [{"name": "Existing Player", "usta_id": "100", "event_ids": ["ev_b12"]}]
        noah_wi = {"name": "Noah Rao", "usta_id": "2018975354", "gender": "MALE", "rankings": []}

        # Injects when not registered
        combined = inject_what_if_players(mock_tournament, registered, [noah_wi])
        self.assertEqual(len(combined), 2)
        self.assertTrue(combined[1]["is_what_if"])
        self.assertEqual(combined[1]["event_ids"], ["ev_b12"])

        # Skips when already registered
        already_reg = registered + [{"name": "Noah Rao", "usta_id": "2018975354", "event_ids": ["ev_b12"]}]
        combined_skip = inject_what_if_players(mock_tournament, already_reg, [noah_wi])
        self.assertEqual(len(combined_skip), 2)

    def test_what_if_name_formats_and_singles_preference(self):
        mock_tournament = {
            "id": self.sample_uuid,
            "name": "Multi-Format Open",
            "events": [
                {"id": "ev_bd12", "division": {"displayString": "Boys' Doubles 12 & under", "gender": "BOYS", "eventType": "DOUBLES", "ageCategory": {"maximumAge": 12}}},
                {"id": "ev_bs12", "division": {"displayString": "Boys' Singles 12 & under", "gender": "BOYS", "eventType": "SINGLES", "ageCategory": {"maximumAge": 12}}},
                {"id": "ev_gs12", "division": {"displayString": "Girls' Singles 12 & under", "gender": "GIRLS", "eventType": "SINGLES", "ageCategory": {"maximumAge": 12}}},
            ],
        }
        noah_wi = {"name": "Noah Rao", "usta_id": "", "gender": "MALE", "rankings": []}

        # 1. Prefers SINGLES over DOUBLES and excludes GIRLS
        injected = inject_what_if_players(mock_tournament, [], [noah_wi])
        self.assertEqual(len(injected), 1)
        self.assertEqual(injected[0]["event_ids"], ["ev_bs12"])
        self.assertEqual(injected[0]["event_names"], ["Boys' Singles 12 & under"])

        # 2. Recognizes 'Last, First' registration format so no duplicate What-If row is injected
        reversed_reg = [{"name": "Rao, Noah", "usta_id": "9999999999", "event_ids": ["ev_bs12"]}]
        deduped = inject_what_if_players(mock_tournament, reversed_reg, [noah_wi])
        self.assertEqual(len(deduped), 1)
        self.assertFalse(deduped[0].get("is_what_if", False))

    def test_resolve_what_if_player_disambiguation_and_gender(self):
        mock_matches = [
            {"name": "Noah Rao", "uaid": "111", "city": "Dallas", "state": "TX", "section": "Texas", "district": "Dallas"},
            {"name": "Noah Rao", "uaid": "2018975354", "city": "Newtown", "state": "PA", "section": "Middle States", "district": "Philadelphia"},
        ]
        ranks_by_id = {
            "111": [{"playerType": "ADULT", "rankListGender": "M"}],
            "2018975354": [
                {"playerType": "JUNIOR", "rankListGender": "B", "displayLabel": "Boys' 12 National Standings List (combined)", "rank": {"national": 1500}, "points": 320}
            ],
        }
        with patch.object(usta_rankings, "lookup_usta_profile", return_value=mock_matches), \
             patch.object(usta_rankings, "fetch_player_rankings", side_effect=lambda cid: ranks_by_id.get(cid, [])), \
             patch.object(usta_rankings, "get_player_utr", return_value={"singles_utr": 4.8, "singles_utr_display": "4.80"}):
            resolved = resolve_what_if_player("Noah Rao", fetch_utr=True)

        self.assertIsNotNone(resolved)
        self.assertEqual(resolved["usta_id"], "2018975354")
        self.assertEqual(resolved["city"], "Newtown")
        self.assertEqual(resolved["state"], "PA")
        self.assertEqual(resolved["gender"], "MALE")
        self.assertTrue(resolved["is_what_if"])

        # Fallback gender inference from UTR when ranking records have no gender
        with patch.object(usta_rankings, "lookup_usta_profile", return_value=[{"name": "Jane Doe", "uaid": "333", "city": "Wayne", "state": "PA"}]), \
             patch.object(usta_rankings, "fetch_player_rankings", return_value=[]), \
             patch.object(usta_rankings, "get_player_utr", return_value={"gender": "Female"}):
            resolved_f = resolve_what_if_player("Jane Doe", fetch_utr=True)
        self.assertEqual(resolved_f["gender"], "FEMALE")

    def test_cli_default_what_if_flags(self):
        mock_data = {
            "tournament": {
                "id": self.sample_uuid,
                "name": "Mock Level 6 Boys 12",
                "events": [
                    {"id": "ev1", "division": {"displayString": "Boys' Singles 12 & under", "gender": "BOYS", "eventType": "SINGLES", "ageCategory": {"maximumAge": 12}}}
                ],
            },
            "players": [
                {
                    "name": "Top Seed",
                    "usta_id": "101",
                    "event_ids": ["ev1"],
                    "events": [{"id": "ev1", "division": {"displayString": "Boys' Singles 12 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 12}}}],
                    "rankings": [{"displayLabel": "Boys' 12 National Standings List (combined)", "rank": {"national": 500}, "points": 700}],
                    "utr": {},
                }
            ],
        }
        mock_noah = {
            "name": "Noah Rao",
            "city": "Newtown",
            "state": "PA",
            "gender": "MALE",
            "usta_id": "2018975354",
            "event_ids": [],
            "event_names": [],
            "events": [],
            "rankings": [{"displayLabel": "Boys' 12 National Standings List (combined)", "rank": {"national": 1400}, "points": 350}],
            "utr": {},
            "is_what_if": True,
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            out_html = os.path.join(tmpdir, "out.html")

            # 1. Default CLI invocation resolves 'Noah Rao' automatically
            with patch("sys.argv", ["usta_rankings.py", self.sample_uuid, "--no-browser", "--no-utr", "-o", out_html]), \
                 patch.object(usta_rankings, "fetch_tournament_roster_with_rankings", return_value=mock_data), \
                 patch.object(usta_rankings, "resolve_what_if_player", return_value=mock_noah) as mock_res:
                usta_rankings.main()
            mock_res.assert_called_once_with("Noah Rao", fetch_utr=False)
            with open(out_html, "r", encoding="utf-8") as f:
                html_text = f.read()
            self.assertIn("Noah Rao", html_text)
            self.assertIn("What-If Simulated", html_text)

            # 2. --no-default-what-if disables automatic simulation
            out_html2 = os.path.join(tmpdir, "out2.html")
            with patch("sys.argv", ["usta_rankings.py", self.sample_uuid, "--no-browser", "--no-utr", "--no-default-what-if", "-o", out_html2]), \
                 patch.object(usta_rankings, "fetch_tournament_roster_with_rankings", return_value=mock_data), \
                 patch.object(usta_rankings, "resolve_what_if_player", return_value=mock_noah) as mock_res2:
                usta_rankings.main()
            mock_res2.assert_not_called()

            # 3. Explicit -w overrides default player
            out_html3 = os.path.join(tmpdir, "out3.html")
            with patch("sys.argv", ["usta_rankings.py", self.sample_uuid, "--no-browser", "--no-utr", "-w", "Liam Monagle", "-o", out_html3]), \
                 patch.object(usta_rankings, "fetch_tournament_roster_with_rankings", return_value=mock_data), \
                 patch.object(usta_rankings, "resolve_what_if_player", return_value=None) as mock_res3:
                usta_rankings.main()
            mock_res3.assert_called_once_with("Liam Monagle", fetch_utr=False)

    # --- 9. First-Come, First-Served (FCFS) Selection Logic ---
    def test_fcfs_detection_and_timestamp_formatting(self):
        self.assertFalse(is_fcfs_tournament({}))
        self.assertFalse(is_fcfs_tournament({"events": [{"formatConfiguration": {"selectionProcess": "TOP_DOWN_BY_RANKING"}}]}))
        self.assertTrue(is_fcfs_tournament({"events": [{"formatConfiguration": {"selectionProcess": "FIRST_COME_FIRST_SERVED"}}]}))

        self.assertEqual(format_fcfs_timestamp(None), "-")
        self.assertEqual(format_fcfs_timestamp(""), "-")
        self.assertEqual(format_fcfs_timestamp("2026-11-15T14:32:09.123Z"), "2026-11-15 14:32 UTC")
        self.assertEqual(format_fcfs_timestamp("2026-11-15"), "2026-11-15")

    def test_enrich_fcfs_players_order_cutoff_and_what_if(self):
        fcfs_tournament = {
            "id": self.sample_uuid,
            "name": "FCFS Level 7 Shootout",
            "events": [
                {
                    "id": "ev_fcfs",
                    "division": {"displayString": "Boys' Singles 12 & under", "gender": "BOYS", "ageCategory": {"maximumAge": 12}},
                    "formatConfiguration": {"selectionProcess": "FIRST_COME_FIRST_SERVED", "entriesLimit": 2},
                    "registrations": [
                        # Deliberately out of chronological order + 1 withdrawn entry
                        {"status": "REGISTERED", "registrationDate": "2026-11-01T12:05:00Z", "player": {"ustaId": "P3", "name": "Third Reg"}},
                        {"status": "WITHDRAWN", "registrationDate": "2026-11-01T11:00:00Z", "player": {"ustaId": "PW", "name": "Withdrawn Reg"}},
                        {"status": "REGISTERED", "registrationDate": "2026-11-01T12:00:00Z", "player": {"ustaId": "P1", "name": "First Reg"}},
                        {"status": "REGISTERED", "registrationDate": "2026-11-01T12:02:00Z", "player": {"ustaId": "P2", "name": "Second Reg"}},
                    ],
                }
            ],
        }
        roster = [
            {"name": "Third Reg", "usta_id": "P3", "event_ids": ["ev_fcfs"]},
            {"name": "First Reg", "usta_id": "P1", "event_ids": ["ev_fcfs"]},
            {"name": "Second Reg", "usta_id": "P2", "event_ids": ["ev_fcfs"]},
            {"name": "Noah Rao", "usta_id": "2018975354", "event_ids": ["ev_fcfs"], "is_what_if": True},
        ]

        enriched = {p["usta_id"]: p for p in enrich_fcfs_players(fcfs_tournament, roster)}

        # Chronological #1 and #2 make the 2-player cut
        self.assertEqual(enriched["P1"]["fcfs_order"], 1)
        self.assertTrue(enriched["P1"]["fcfs_is_selected"])
        self.assertEqual(enriched["P1"]["fcfs_status_label"], "In (#1/2)")
        self.assertEqual(enriched["P1"]["fcfs_registration_display"], "2026-11-01 12:00 UTC")

        self.assertEqual(enriched["P2"]["fcfs_order"], 2)
        self.assertTrue(enriched["P2"]["fcfs_is_selected"])
        self.assertEqual(enriched["P2"]["fcfs_status_label"], "In (#2/2)")

        # Chronological #3 becomes Alternate #1 (withdrawn entry ignored)
        self.assertEqual(enriched["P3"]["fcfs_order"], 3)
        self.assertFalse(enriched["P3"]["fcfs_is_selected"])
        self.assertEqual(enriched["P3"]["fcfs_alternate_number"], 1)
        self.assertEqual(enriched["P3"]["fcfs_status_label"], "Alt #1 (#3/2)")

        # Unregistered What-If player becomes hypothetical #4 -> Alt #2
        noah_fcfs = enriched["2018975354"]
        self.assertEqual(noah_fcfs["fcfs_order"], 4)
        self.assertFalse(noah_fcfs["fcfs_is_selected"])
        self.assertEqual(noah_fcfs["fcfs_alternate_number"], 2)
        self.assertEqual(noah_fcfs["fcfs_status_label"], "What-If: Alt #2 (#4/2)")
        self.assertEqual(noah_fcfs["fcfs_registration_display"], "Not Registered")

    # --- 10. Live APIs Integration ---
    def test_live_tournament_and_rankings_api(self):
        details = fetch_tournament_details(self.sample_uuid)
        self.assertIn("name", details)

        players = fetch_tournament_players(self.sample_uuid)
        self.assertGreaterEqual(len(players), 10)

        rankings = fetch_player_rankings(self.sample_uaid)
        self.assertGreater(len(rankings), 0)
        labels = [r.get("displayLabel") for r in rankings]
        self.assertTrue(any("Boys' 12" in l for l in labels))


if __name__ == "__main__":
    unittest.main()
