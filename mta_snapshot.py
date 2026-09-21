#!/usr/bin/env python3
"""
Match Tennis App (MTA) Style Rankings Snapshot & Tournament Planning Guide
===========================================================================
Tracks a player's official USTA "Best 6" counting tournaments, monitors
rolling 52-week point expirations, identifies the 6th-tournament "Floor" score,
and provides an actionable Tournament Planning & Threshold Guide and Points
Defense Roadmap to strategically optimize tournament selection and scheduling.

Pure Python standard library (no external pip dependencies).
"""

import sys
import os
import json
import re
import argparse
import webbrowser
from datetime import datetime, date, timedelta
from typing import Dict, List, Any, Optional, Tuple

# Ensure safe UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from usta_api import fetch_player_rankings, search_usta_player_by_name, DEFAULT_USER_AGENT

# Official USTA Junior Points Matrix (Source: junior-tournaments-ranking-system.pdf,
# "Modified Feed In, Compass Draw, First Match Consolation, Voluntary Consolation,
# and Single Elimination" table. Values are Points Per Round (PPR) for L1-L5 and
# Points Per Win (PPW) for L6-L7, plus Champion/Finalist bonus points for L6-L7.)
USTA_PPR_TABLE = {
    "L7": {
        "name": "Level 7 (Intermediate / Local)",
        "format": "PPW",
        "main_win": 12,
        "consol_win": 6,
        "champion_bonus": 8,
        "finalist_bonus": 6,
        "match_cap": 4,
        "finishes": [
            {"label": "Champion (4 Wins + Champion Bonus)", "points": 56},
            {"label": "Finalist (3 Wins + Finalist Bonus)", "points": 42},
            {"label": "3 Match Wins", "points": 36},
            {"label": "2 Match Wins", "points": 24},
            {"label": "1 Match Win", "points": 12},
            {"label": "0 Match Wins", "points": 0},
        ],
    },
    "L6": {
        "name": "Level 6 (Sectional / Open)",
        "format": "PPW",
        "main_win": 20,
        "consol_win": 10,
        "champion_bonus": 15,
        "finalist_bonus": 10,
        "match_cap": 4,
        "finishes": [
            {"label": "Champion (4 Wins + Champion Bonus)", "points": 95},
            {"label": "Finalist (3 Wins + Finalist Bonus)", "points": 70},
            {"label": "3 Match Wins", "points": 60},
            {"label": "2 Match Wins", "points": 40},
            {"label": "1 Match Win", "points": 20},
            {"label": "0 Match Wins", "points": 0},
        ],
    },
    "L5": {
        "name": "Level 5 (Sectional Championship / Closed)",
        "format": "PPR",
        "match_cap": 5,
        "finishes": [
            {"label": "Champion", "points": 300},
            {"label": "Finalist", "points": 225},
            {"label": "3rd Place", "points": 180},
            {"label": "4th Place / Semifinalist", "points": 150},
            {"label": "Reached Quarterfinals", "points": 105},
            {"label": "Reached Round of 16", "points": 54},
            {"label": "Reached Round of 32", "points": 30},
            {"label": "Reached Round of 64", "points": 18},
            {"label": "Reached Round of 128", "points": 12},
            {"label": "Points Earned for Each Consolation Round", "points": 11},
        ],
    },
    "L4": {
        "name": "Level 4 (Super Sectional / Open)",
        "format": "PPR",
        "match_cap": 5,
        "finishes": [
            {"label": "Champion", "points": 540},
            {"label": "Finalist", "points": 405},
            {"label": "3rd Place", "points": 324},
            {"label": "4th Place / Semifinalist", "points": 270},
            {"label": "Reached Quarterfinals", "points": 189},
            {"label": "Reached Round of 16", "points": 97},
            {"label": "Reached Round of 32", "points": 54},
            {"label": "Reached Round of 64", "points": 32},
            {"label": "Reached Round of 128", "points": 22},
            {"label": "Points Earned for Each Consolation Round", "points": 19},
        ],
    },
    "L3": {
        "name": "Level 3 (National Level 3)",
        "format": "PPR",
        "match_cap": 5,
        "finishes": [
            {"label": "Champion", "points": 900},
            {"label": "Finalist", "points": 675},
            {"label": "3rd Place", "points": 540},
            {"label": "4th Place / Semifinalist", "points": 450},
            {"label": "Reached Quarterfinals", "points": 315},
            {"label": "Reached Round of 16", "points": 162},
            {"label": "Reached Round of 32", "points": 90},
            {"label": "Reached Round of 64", "points": 54},
            {"label": "Reached Round of 128", "points": 36},
            {"label": "Points Earned for Each Consolation Round", "points": 32},
        ],
    },
}

DEFAULT_SAMPLE_TOURNAMENTS = [
    {
        "id": "t1",
        "name": "USTA Middle States Level 6 Open",
        "date": "2026-06-14",
        "level": "L6",
        "format": "SINGLES",
        "finish": "Finalist (3 Wins)",
        "event_points": 124,
        "bonus_points": 0,
    },
    {
        "id": "t2",
        "name": "Mid-Atlantic Level 6 Summer Classic",
        "date": "2026-05-10",
        "level": "L6",
        "format": "SINGLES",
        "finish": "3rd Place Playoff",
        "event_points": 99,
        "bonus_points": 0,
    },
    {
        "id": "t3",
        "name": "Princeton Tennis Program Level 7 Series",
        "date": "2026-04-18",
        "level": "L7",
        "format": "SINGLES",
        "finish": "Champion (4 Wins)",
        "event_points": 44,
        "bonus_points": 0,
    },
    {
        "id": "t4",
        "name": "Delaware Valley Level 7 Circuit",
        "date": "2026-03-21",
        "level": "L7",
        "format": "SINGLES",
        "finish": "Finalist (3 Wins)",
        "event_points": 33,
        "bonus_points": 0,
    },
    {
        "id": "t5",
        "name": "Philadelphia Fall Level 7 Classic",
        "date": "2025-11-16",
        "level": "L7",
        "format": "SINGLES",
        "finish": "1 Match Win",
        "event_points": 10,
        "bonus_points": 0,
    },
]


# --------------------------------------------------------------------------
# USTA Points Inference Logic (Python backend)
# - L3–L5 use Points Per Round (PPR): fixed points based on finish placement
# - L6–L7 use Points Per Win (PPW): points per match win, capped at 4 matches
#   L6: 20 pts/main win, 10 pts/consolation win
#   L7: 12 pts/main win, 6 pts/consolation win
# NOTE: This logic is mirrored in JavaScript inside the HTML dashboard template
# (see inferLevel / inferFinishAndPoints in the parsePastedResults JS block).
# Any changes to points tables or round-name mapping MUST be applied in both places.
# --------------------------------------------------------------------------

def _infer_usta_level(lvl_str: str, name: str = "") -> str:
    """Extracts the USTA level code (L3–L7) from the raw level string or tournament name."""
    combined = f"{lvl_str or ''} {name or ''}".upper()
    m = re.search(r'\b(L[1-7]|LEVEL\s*([1-7]))\b', combined)
    if m:
        if m.group(1).startswith('L') and len(m.group(1)) == 2:
            return m.group(1)
        if m.group(2):
            return f"L{m.group(2)}"
    return "L6"


# Age divisions used by USTA junior standings. Results can contribute to more
# than one list: the same/older division receives full credit, while a result
# from a younger division receives the reduced cross-age credit.
_AGE_DIVISIONS = ("10", "12", "14", "16", "18")


def _age_division_credit(source_age: str, target_age: str) -> float:
    """Return the credit applied when building a target age standings list."""
    try:
        return 1.0 if int(source_age) >= int(target_age) else 0.25
    except (TypeError, ValueError):
        return 1.0


def _infer_age_group(*sources: str) -> str:
    """Infer the age division (e.g. "12", "14") from tournament name,
    division, or matchFormat strings. Returns "" when unknown.

    Handles forms like "Boys 12s", "B12", "12U", "14 & under", "G14".
    When multiple ages appear (e.g. "Girls 12s & Boys 14s" or "12U 14U 16U"),
    the smallest age is used, since that is the division the player competed in.
    """
    combined = " ".join(str(s or "") for s in sources).upper()
    found: List[int] = []
    # "12U", "14 & UNDER", "18S"
    for m in re.finditer(r'\b(\d{2})\s*(?:U\b|&\s*UNDER|S\b|\b)', combined):
        age = int(m.group(1))
        if age in (10, 12, 14, 16, 18):
            found.append(age)
    if not found:
        return ""
    return str(min(found))


# Compass draw bracket prefixes. In a compass, a player who loses in the
# main (east) bracket drops into a secondary bracket (west/north/south).
# "E-" = East (main) bracket; "W-"/"N-"/"S-" = compass secondary brackets;
# "C-" = consolation. "PL-" = playoff (main-draw placement).
_MAIN_DRAW_PREFIXES = ("E-", "PL-")
_CONSOLATION_PREFIXES = ("C-", "W-", "N-", "S-", "B-")


def _is_consolation_round(round_name: str) -> bool:
    """Returns True if the round name indicates a consolation/compass-secondary bracket.

    USTA compass draws use directional prefixes (E- main; W-/N-/S- secondary),
    consolation uses C-, and B- is used for back-draw rounds.
    """
    r = round_name.strip().upper()
    return r.startswith(_CONSOLATION_PREFIXES)


def _calc_ppw(
    rounds: List[Dict[str, Any]],
    main_ppw: int,
    consol_ppw: int,
    match_cap: int = 4,
    champion_bonus: int = 0,
    finalist_bonus: int = 0,
) -> Tuple[str, int]:
    """Compute Points Per Win for L6/L7 with a match cap.

    Official USTA rules (junior-tournaments-ranking-system.pdf):
      - L6: 20 pts/main-draw win, 10 pts/consolation win, 4-match cap,
            +15 Champion Points, +10 Finalist Points
      - L7: 12 pts/main-draw win,  6 pts/consolation win, 4-match cap,
            +8 Champion Points, +6 Finalist Points

    Champion/Finalist bonuses only apply when the player wins/loses the final
    (or equivalent placement match) of the main draw.

    Returns (finish_label, total_points).
    """
    win_details: List[Tuple[str, int]] = []
    for r in (rounds or []):
        if not isinstance(r, dict) or r.get("outcome") != "W":
            continue
        rname = (r.get("round") or r.get("roundName") or "").strip().upper()
        ppw = consol_ppw if _is_consolation_round(rname) else main_ppw
        win_details.append((rname, ppw))

    total_wins = len(win_details)
    capped = win_details[:match_cap]
    pts = sum(p for _, p in capped)

    # Build a descriptive finish label
    if total_wins == 0:
        # Find the first round for a label
        for r in (rounds or []):
            if isinstance(r, dict):
                lbl = (r.get("round") or r.get("roundName") or "").strip()
                if lbl:
                    return f"{lbl} (0 Wins)", 0
        return "Main Draw (0 Wins)", 0

    # Champion / Finalist bonus points (main-draw final only)
    round_map: Dict[str, str] = {}
    for r in (rounds or []):
        if not isinstance(r, dict):
            continue
        key = (r.get("round") or r.get("roundName") or "").strip().upper()
        if key:
            round_map[key] = r.get("outcome", "")
    final_keys = ("F", "FINAL", "E-F", "E-FINAL", "PL-F", "PL-FINAL")
    won_final = any(round_map.get(k) == "W" for k in final_keys)
    lost_final = any(round_map.get(k) == "L" for k in final_keys)

    bonus = 0
    bonus_label = ""
    if won_final and champion_bonus:
        bonus = champion_bonus
        bonus_label = f" + {champion_bonus} Champion"
    elif lost_final and finalist_bonus:
        bonus = finalist_bonus
        bonus_label = f" + {finalist_bonus} Finalist"

    counted = min(total_wins, match_cap)
    cap_note = f", {match_cap}-match cap" if total_wins > match_cap else ""
    return f"{total_wins}W ({counted} counted{cap_note}){bonus_label}", pts + bonus


def _infer_usta_finish_and_points(
    level: str,
    rounds: List[Dict[str, Any]],
    draw_type: str = "",
    flight_name: str = "",
) -> Tuple[str, int]:
    """
    Evaluates round-by-round results from USTA play-history to determine
    the tournament finish label and corresponding ranking points.

    - L6/L7 use Points Per Win (PPW) with a 4-match cap.
    - L3–L5 use Points Per Round (PPR) based on finish placement.
    """
    # ── L7: PPW (12 pts/main win, 6 pts/consolation win, 4-match cap,
    #         +8 Champion / +6 Finalist bonus) ──
    if level == "L7":
        return _calc_ppw(
            rounds, main_ppw=12, consol_ppw=6,
            champion_bonus=8, finalist_bonus=6,
        )

    # ── L6: PPW (20 pts/main win, 10 pts/consolation win, 4-match cap,
    #         +15 Champion / +10 Finalist bonus) ──
    if level == "L6":
        return _calc_ppw(
            rounds, main_ppw=20, consol_ppw=10,
            champion_bonus=15, finalist_bonus=10,
        )

    # ── L3–L5: PPR (Points Per Round) ──
    # Official table values (junior-tournaments-ranking-system.pdf, p.3,
    # "Modified Feed In, Compass Draw, First Match Consolation, Voluntary
    # Consolation, and Single Elimination"). Index = level code.
    PPR_BY_FINISH = {
        # finish key:        L3,  L4,  L5
        "champion":       (900, 540, 300),
        "finalist":       (675, 405, 225),
        "third":          (540, 324, 180),
        "fourth_sf":      (450, 270, 150),
        "quarterfinal":   (315, 189, 105),
        "r16":            (162,  97,  54),
        "r32":            ( 90,  54,  30),
        "r64":            ( 54,  32,  18),
        "r128":           ( 36,  22,  12),
        "r256":           ( 18,  11,   6),
        "consolation_rd": ( 32,  19,  11),
    }
    _idx = {"L3": 0, "L4": 1, "L5": 2}.get(level)
    if _idx is None:
        return "Unknown Level", 0

    def _ppr(key: str) -> int:
        return PPR_BY_FINISH[key][_idx]

    valid_rounds = [r for r in (rounds or []) if isinstance(r, dict) and r.get("outcome") in ("W", "L")]
    wins = sum(1 for r in valid_rounds if r.get("outcome") == "W")

    def _first_round_label() -> str:
        if valid_rounds:
            return (valid_rounds[0].get("round") or valid_rounds[0].get("roundName") or "Main Draw").strip()
        return "Main Draw"

    # Core USTA ranking rule: A player must win a round to receive any Ranking Points.
    if wins == 0:
        return f"{_first_round_label()} (0 Wins)", 0

    main_wins = sum(
        1 for r in valid_rounds
        if r.get("outcome") == "W" and not _is_consolation_round(r.get("round") or r.get("roundName") or "")
    )
    consol_wins = sum(
        1 for r in valid_rounds
        if r.get("outcome") == "W" and _is_consolation_round(r.get("round") or r.get("roundName") or "")
    )

    round_map: Dict[str, str] = {}
    for r in valid_rounds:
        key = (r.get("round") or r.get("roundName") or "").strip().upper()
        if key:
            round_map[key] = r.get("outcome", "")

    has_final_win = any(round_map.get(k) == "W" for k in ("F", "FINAL", "E-F", "E-FINAL", "PL-F", "PL-FINAL"))
    has_final_loss = any(round_map.get(k) == "L" for k in ("F", "FINAL", "E-F", "E-FINAL", "PL-F", "PL-FINAL"))
    has_sf_loss = any(round_map.get(k) == "L" for k in ("SF", "SEMIFINALS", "E-SF", "E-SEMIFINALS", "PL-SF"))
    has_qf_loss = any(round_map.get(k) == "L" for k in ("QF", "QUARTERFINALS", "E-QF", "E-QUARTERFINALS", "PL-QF"))
    has_r16_loss = any(round_map.get(k) == "L" for k in ("R16", "E-R16", "PL-R16"))
    has_r32_loss = any(round_map.get(k) == "L" for k in ("R32", "E-R32", "PL-R32"))
    has_csf_loss = any(round_map.get(k) == "L" for k in ("C-SF", "C-SEMIFINALS"))

    # Main-draw finish hierarchy (only if the player won main-draw matches).
    if main_wins > 0:
        if has_final_win:
            return "Champion (1st Place)", _ppr("champion")
        if has_final_loss:
            return "Finalist (2nd Place)", _ppr("finalist")
        if has_sf_loss:
            return "Semifinalist (4th Place)", _ppr("fourth_sf")
        if has_qf_loss:
            return "Quarterfinalist", _ppr("quarterfinal")
        if has_r16_loss:
            return "Reached Round of 16", _ppr("r16")
        if has_r32_loss:
            return "Reached Round of 32", _ppr("r32")

    # Consolation play only (e.g. lost 1st main match, won in consolation)
    if consol_wins > 0:
        if level == "L5" and has_csf_loss:
            return f"Consolation Semifinalist ({wins} Wins)", 66
        consol_pts = _ppr("consolation_rd") * min(consol_wins, 5)
        return f"Consolation ({consol_wins} Win(s))", consol_pts

    return f"{_first_round_label()} (0 Wins)", 0


def parse_usta_playhistory_data(data: Any) -> List[Dict[str, Any]]:
    """
    Converts raw USTA play-history JSON (as downloaded via the 1-Click Sync
    console snippet) into the normalized tournament list used by the MTA
    Snapshot calculator.

    Accepts:
      - { "events": [ ... ] }   (official play-history envelope)
      - [ { "id": ..., "event_points": ... } ]  (already-normalized array)
      - { "results": [...] } / { "history": [...] }  (other known wrappers)

    For each USTA event that contains ``rounds`` with per-match outcomes,
    the function infers the tournament level, finish label, and PPR points
    automatically from the round results.
    """
    # Unwrap the events list from common envelopes
    if isinstance(data, dict):
        events = (
            data.get("events")
            or data.get("playHistory")
            or data.get("history")
            or data.get("tournaments")
            or data.get("results")
            or []
        )
    elif isinstance(data, list):
        events = data
    else:
        return []

    tournaments: List[Dict[str, Any]] = []
    for idx, ev in enumerate(events):
        if not isinstance(ev, dict):
            continue

        # If already in normalized format (has event_points + finish, no rounds), keep as-is
        if "event_points" in ev and "finish" in ev and "rounds" not in ev:
            tournaments.append(ev)
            continue

        lvl = _infer_usta_level(ev.get("level", ""), ev.get("name", ""))

        # Determine singles vs doubles
        if ev.get("matchFormat"):
            is_doubles = "DOUBLES" in ev["matchFormat"].upper()
        elif ev.get("division"):
            is_doubles = "DOUBLES" in ev["division"].upper()
        else:
            is_doubles = "DOUBLES" in ev.get("name", "").upper()
        fmt = "DOUBLES" if is_doubles else "SINGLES"

        finish = ev.get("finish") or ev.get("result") or ""
        pts = int(ev.get("eventPoints") or ev.get("listPoints") or ev.get("event_points") or 0)
        rounds = ev.get("rounds") or []

        if rounds and isinstance(rounds, list):
            inferred_finish, inferred_pts = _infer_usta_finish_and_points(
                lvl, rounds, ev.get("drawType", ""), ev.get("flightName", "")
            )
            if not finish:
                finish = inferred_finish
            if pts <= 0:
                pts = inferred_pts
        elif not finish:
            finish = "Completed" if pts > 0 else "Main Draw"

        date_str = (ev.get("endDate") or ev.get("startDate") or ev.get("date") or "")[:10]
        if not date_str:
            date_str = datetime.today().strftime("%Y-%m-%d")

        t_id = ev.get("eventId") or ev.get("id") or ev.get("tournamentId") or f"t_import_{idx}"

        # The API division is authoritative for multi-age event titles.
        # Fall back to the title only when the payload omits it.
        age_group = _infer_age_group(ev.get("division", "")) or _infer_age_group(
            ev.get("name", ""),
            ev.get("matchFormat", ""),
        )

        tournaments.append({
            "id": t_id,
            "name": (ev.get("name") or ev.get("displayName") or f"Tournament {idx + 1}").strip(),
            "date": date_str,
            "level": lvl,
            "format": fmt,
            "age_group": age_group,
            "finish": finish,
            "event_points": pts,
            "bonus_points": int(ev.get("bonusPoints") or ev.get("bonus_points") or 0),
            "url": ev.get("tournamentUrl") or ev.get("url") or "",
        })

    return tournaments


def _bucket_best6(
    processed: List[Dict[str, Any]],
    weight: float = 1.0,
) -> Dict[str, Any]:
    """Given processed (scored) tournaments of one format, return the
    Best-6 counting set, dropped set, weighted sum, floor score, and floor
    tournament. Mirrors the USTA 100%-singles / 15%-doubles rule.
    """
    active = [t for t in processed if not t["is_expired"]]
    active.sort(key=lambda x: x["total_points"], reverse=True)

    counting = active[:6]
    for idx, t in enumerate(counting, start=1):
        t["counting_rank"] = idx
        t["is_counting"] = True
        t["effective_points"] = round(t["total_points"] * weight, 1)

    dropped = active[6:]
    for t in dropped:
        t["counting_rank"] = None
        t["is_counting"] = False
        t["effective_points"] = 0

    raw_sum = sum(t["total_points"] for t in counting)
    weighted_sum = int(raw_sum * weight + 0.5)

    if len(counting) >= 6:
        floor_score = counting[5]["total_points"]
        floor_tournament = counting[5]
    else:
        floor_score = 0
        floor_tournament = None

    return {
        "counting": counting,
        "dropped": dropped,
        "weighted_sum": weighted_sum,
        "floor_score": floor_score,
        "floor_tournament": floor_tournament,
    }


def calculate_snapshot(
    tournaments: List[Dict[str, Any]],
    as_of_date: Optional[date] = None,
    official_ranking: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Evaluates tournament results according to USTA Junior Ranking PPR Rules:
    - 52-week rolling window calculation (364 days).
    - Best 6 singles results count at 100%.
    - Best 6 doubles results count at 15%.
    - Computes days remaining until expiration with alert statuses.
    - Identifies the 6th tournament "Floor".
    - Buckets results per age division (12U / 14U / ...) since USTA keeps a
      separate standings list for each age group.
    """
    if as_of_date is None:
        as_of_date = date.today()

    processed_singles: List[Dict[str, Any]] = []
    processed_doubles: List[Dict[str, Any]] = []

    for t in tournaments:
        t_copy = dict(t)
        t_date_str = t_copy.get("date", "")
        try:
            t_date = datetime.strptime(t_date_str[:10], "%Y-%m-%d").date()
        except Exception:
            t_date = as_of_date

        exp_date = t_date + timedelta(days=364)  # 52 weeks = 364 days
        days_left = (exp_date - as_of_date).days

        is_expired = days_left < 0
        total_pts = int(t_copy.get("event_points", 0)) + int(t_copy.get("bonus_points", 0))

        # Alert level: red (< 30 days), yellow (< 60 days), green (>= 60 days)
        if is_expired:
            alert = "expired"
        elif days_left <= 30:
            alert = "urgent"  # Red
        elif days_left <= 60:
            alert = "warning"  # Yellow
        else:
            alert = "safe"  # Green

        t_copy["parsed_date"] = t_date.strftime("%b %d, %Y")
        t_copy["exp_date"] = exp_date.strftime("%b %d, %Y")
        t_copy["days_left"] = days_left
        t_copy["is_expired"] = is_expired
        t_copy["total_points"] = total_pts
        t_copy["alert"] = alert

        fmt = str(t_copy.get("format", "SINGLES")).upper()
        if fmt == "DOUBLES":
            processed_doubles.append(t_copy)
        else:
            processed_singles.append(t_copy)

    # Best 6 singles (100%) and doubles (15%)
    singles_bucket = _bucket_best6(processed_singles, weight=1.0)
    doubles_bucket = _bucket_best6(processed_doubles, weight=0.15)

    counting_singles = singles_bucket["counting"]
    dropped_singles = singles_bucket["dropped"]
    counting_doubles = doubles_bucket["counting"]
    dropped_doubles = doubles_bucket["dropped"]

    # Calculate Totals
    singles_sum = singles_bucket["weighted_sum"]
    doubles_weighted_sum = doubles_bucket["weighted_sum"]
    total_calculated_points = singles_sum + doubles_weighted_sum

    floor_score = singles_bucket["floor_score"]
    floor_tournament = singles_bucket["floor_tournament"]

    # ── Per-age-division buckets ──
    # Build each target list from all age-tagged results. Same/older-age
    # results count fully; younger-age results receive 25% cross-age credit.
    age_groups = sorted(
        {str(t.get("age_group") or "") for t in tournaments} - {""},
        key=lambda a: int(a),
    )
    divisions: Dict[str, Any] = {}
    for ag in age_groups:
        ag_singles = []
        for t in processed_singles:
            source_age = str(t.get("age_group") or "")
            if not source_age:
                continue
            credited = dict(t)
            credited["source_age_group"] = source_age
            credited["age_credit"] = _age_division_credit(source_age, ag)
            credited["total_points"] = round(t["total_points"] * credited["age_credit"])
            ag_singles.append(credited)
        ag_doubles = []
        for t in processed_doubles:
            source_age = str(t.get("age_group") or "")
            if not source_age:
                continue
            credited = dict(t)
            credited["source_age_group"] = source_age
            credited["age_credit"] = _age_division_credit(source_age, ag)
            credited["total_points"] = round(t["total_points"] * credited["age_credit"])
            ag_doubles.append(credited)
        s_bucket = _bucket_best6(ag_singles, weight=1.0)
        d_bucket = _bucket_best6(ag_doubles, weight=0.15)
        divisions[ag] = {
            "age_group": ag,
            "label": f"{ag}U",
            "singles_points": s_bucket["weighted_sum"],
            "doubles_points": d_bucket["weighted_sum"],
            "total_points": s_bucket["weighted_sum"] + d_bucket["weighted_sum"],
            "floor_score": s_bucket["floor_score"],
            "floor_tournament": s_bucket["floor_tournament"],
            "counting_singles": s_bucket["counting"],
            "counting_doubles": d_bucket["counting"],
            "credit_rule": "100% for same/older division; 25% for younger division",
        }

    # Monthly drop-off timeline (next 12 consecutive calendar months)
    timeline: Dict[str, int] = {}
    for i in range(12):
        total_m = as_of_date.month - 1 + i
        y = as_of_date.year + (total_m // 12)
        m = (total_m % 12) + 1
        m_key = date(y, m, 1).strftime("%b %Y")
        timeline[m_key] = 0

    for t in counting_singles:
        t_exp = datetime.strptime(t["exp_date"], "%b %d, %Y").date()
        m_key = t_exp.strftime("%b %Y")
        if m_key in timeline:
            timeline[m_key] += t["total_points"]

    for t in counting_doubles:
        t_exp = datetime.strptime(t["exp_date"], "%b %d, %Y").date()
        m_key = t_exp.strftime("%b %Y")
        if m_key in timeline:
            timeline[m_key] += int(t["total_points"] * 0.15 + 0.5)

    official_rec = official_ranking.get("record", {}) if official_ranking else {}
    official_matches = (official_rec.get("win", 0) if official_rec else 0) + (official_rec.get("loss", 0) if official_rec else 0)
    official_pts = official_ranking.get("points", 0) if official_ranking else 0
    is_partial_history = (len(counting_singles) < 6) and (official_matches >= 15 or official_pts > 150)

    return {
        "as_of_date": as_of_date.strftime("%b %d, %Y"),
        "counting_singles": counting_singles,
        "dropped_singles": dropped_singles,
        "counting_doubles": counting_doubles,
        "dropped_doubles": dropped_doubles,
        "expired": [t for t in processed_singles + processed_doubles if t["is_expired"]],
        "singles_points": singles_sum,
        "doubles_points": doubles_weighted_sum,
        "total_points": total_calculated_points,
        "floor_score": floor_score,
        "floor_tournament": floor_tournament,
        "is_partial_history": is_partial_history,
        "timeline": timeline,
        "all_tournaments": processed_singles + processed_doubles,
        "age_groups": age_groups,
        "divisions": divisions,
    }


def generate_snapshot_html(
    player_info: Dict[str, Any],
    ranking_record: Dict[str, Any],
    snapshot_data: Dict[str, Any],
) -> str:
    """Generates a self-contained interactive MTA-style HTML Dashboard."""
    p_name = player_info.get("name", "Player")
    uaid = player_info.get("uaid", "N/A")
    nat_rank = ranking_record.get("rank", {}).get("national", "N/A")
    sec_rank = ranking_record.get("rank", {}).get("section", "N/A")
    dist_rank = ranking_record.get("rank", {}).get("district", "N/A")
    list_label = ranking_record.get("displayLabel", "Boys' 12 National Standings List (combined)")
    official_pts = ranking_record.get("points", snapshot_data["total_points"])
    record = ranking_record.get("record", {})
    record_str = f"{record.get('win', 0)}W - {record.get('loss', 0)}L" if record else "N/A"

    client_json = json.dumps({
        "player": player_info,
        "ranking": ranking_record,
        "snapshot": snapshot_data,
        "ppr_matrix": USTA_PPR_TABLE,
    }, default=str)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MTA Rankings Snapshot & Forecaster | {p_name}</title>
    <style>
        :root {{
            --bg: #090d16;
            --surface: #111827;
            --surface-hover: #1f2937;
            --border: #374151;
            --primary: #38bdf8;
            --primary-dark: #0284c7;
            --accent: #f59e0b;
            --success: #10b981;
            --danger: #ef4444;
            --warning: #f59e0b;
            --text: #f9fafb;
            --text-muted: #9ca3af;
            --radius: 12px;
        }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
        body {{ background-color: var(--bg); color: var(--text); padding: 24px 16px; min-height: 100vh; }}
        .container {{ max-width: 1200px; margin: 0 auto; }}

        /* Top Bar */
        .top-bar {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px; flex-wrap: wrap; gap: 12px; }}
        .brand {{ display: flex; align-items: center; gap: 10px; }}
        .brand span.icon {{ font-size: 1.8rem; }}
        .brand h1 {{ font-size: 1.4rem; font-weight: 800; letter-spacing: -0.5px; }}
        .brand p {{ font-size: 0.85rem; color: var(--text-muted); }}

        /* Player Hero Card */
        .player-hero {{
            background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
            border: 1px solid rgba(56, 189, 248, 0.25);
            border-radius: var(--radius);
            padding: 24px;
            margin-bottom: 24px;
            box-shadow: 0 10px 30px -10px rgba(0,0,0,0.5);
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 20px;
        }}
        .player-meta h2 {{ font-size: 1.8rem; font-weight: 800; color: #fff; display: flex; align-items: center; gap: 8px; }}
        .player-meta .sub {{ font-size: 0.9rem; color: var(--primary); margin-top: 4px; font-weight: 600; }}
        .player-stats {{ display: flex; gap: 20px; flex-wrap: wrap; }}
        .stat-box {{ background: rgba(0, 0, 0, 0.35); padding: 12px 18px; border-radius: 8px; border: 1px solid var(--border); text-align: center; min-width: 95px; }}
        .stat-box .val {{ font-size: 1.5rem; font-weight: 800; color: #fff; }}
        .stat-box .lbl {{ font-size: 0.72rem; text-transform: uppercase; color: var(--text-muted); margin-top: 2px; font-weight: 600; }}
        .stat-box.highlight .val {{ color: var(--primary); }}
        .stat-box.pts .val {{ color: var(--accent); }}

        /* Dashboard Grid */
        .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-bottom: 24px; }}
        @media (max-width: 900px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}

        /* Card container */
        .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 22px; }}
        .card-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 18px; }}
        .card-header h3 {{ font-size: 1.15rem; font-weight: 700; display: flex; align-items: center; gap: 8px; }}
        .badge {{ padding: 3px 8px; border-radius: 6px; font-size: 0.75rem; font-weight: 700; text-transform: uppercase; }}
        .badge-counting {{ background: rgba(56, 189, 248, 0.2); color: var(--primary); border: 1px solid var(--primary); }}
        .badge-floor {{ background: rgba(245, 158, 11, 0.2); color: var(--accent); border: 1px solid var(--accent); }}
        .badge-urgent {{ background: rgba(239, 68, 68, 0.2); color: var(--danger); border: 1px solid var(--danger); }}
        .badge-warning {{ background: rgba(245, 158, 11, 0.2); color: var(--warning); border: 1px solid var(--warning); }}
        .badge-safe {{ background: rgba(16, 185, 129, 0.2); color: var(--success); border: 1px solid var(--success); }}
        .badge-dropped {{ background: rgba(156, 163, 175, 0.2); color: var(--text-muted); border: 1px solid var(--border); }}

        /* Floor Callout */
        .floor-banner {{
            background: linear-gradient(90deg, rgba(245, 158, 11, 0.15) 0%, rgba(15, 23, 42, 0.8) 100%);
            border-left: 4px solid var(--accent);
            border-radius: 8px;
            padding: 16px;
            margin-bottom: 20px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
        }}
        .floor-banner h4 {{ font-size: 1.05rem; font-weight: 700; color: #fff; }}
        .floor-banner p {{ font-size: 0.85rem; color: #cbd5e1; margin-top: 4px; }}
        .floor-num {{ font-size: 2.2rem; font-weight: 900; color: var(--accent); text-align: right; min-width: 80px; }}

        /* Age-Division Breakdown */
        .division-list {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }}
        .division-item {{
            background: linear-gradient(135deg, rgba(56, 189, 248, 0.10) 0%, rgba(30, 41, 59, 0.85) 100%);
            border: 1px solid var(--border);
            border-radius: 10px;
            padding: 14px 16px;
        }}
        .division-header {{ display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 10px; }}
        .division-label {{ font-size: 1.3rem; font-weight: 900; color: var(--primary); }}
        .division-total {{ font-size: 1.05rem; font-weight: 700; color: #fff; }}
        .division-stats {{ display: flex; flex-direction: column; gap: 6px; }}
        .division-stats > div {{ display: flex; justify-content: space-between; align-items: center; font-size: 0.82rem; }}
        .division-stat-label {{ color: var(--text-muted); }}
        .division-stat-val {{ color: var(--text); font-weight: 600; }}

        /* Top 6 Cards List */
        .top6-list {{ display: flex; flex-direction: column; gap: 10px; }}
        .top6-item {{
            background: #1e293b;
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 12px 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            transition: border-color 0.2s;
        }}
        .top6-item:hover {{ border-color: var(--primary); }}
        .top6-rank {{ font-size: 1.1rem; font-weight: 800; color: var(--text-muted); width: 30px; }}
        .top6-rank.gold {{ color: var(--accent); }}
        .top6-info {{ flex: 1; margin: 0 12px; }}
        .top6-name {{ font-weight: 700; font-size: 0.95rem; color: #fff; }}
        .top6-sub {{ font-size: 0.78rem; color: var(--text-muted); margin-top: 2px; }}
        .top6-pts {{ text-align: right; }}
        .top6-pts-val {{ font-size: 1.2rem; font-weight: 800; color: var(--primary); }}
        .top6-exp {{ font-size: 0.72rem; font-weight: 600; margin-top: 2px; }}

        /* Strategy & Planning Guide */
        .strategy-banner {{
            background: rgba(56, 189, 248, 0.08);
            border: 1px solid rgba(56, 189, 248, 0.25);
            border-radius: 8px;
            padding: 14px 16px;
            font-size: 0.88rem;
            color: #cbd5e1;
            line-height: 1.5;
            margin-bottom: 16px;
        }}
        .level-list {{ display: flex; flex-direction: column; gap: 10px; margin-bottom: 20px; }}
        .level-card {{
            background: #1e293b;
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 12px 16px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            transition: border-color 0.2s;
        }}
        .level-card.high-value {{ border-left: 4px solid var(--success); }}
        .level-card.medium-value {{ border-left: 4px solid var(--accent); }}
        .level-card.worthless {{ border-left: 4px solid var(--danger); opacity: 0.75; }}
        .level-card:hover {{ border-color: var(--primary); }}
        .level-title {{ font-weight: 700; font-size: 0.95rem; color: #fff; display: flex; align-items: center; gap: 8px; }}
        .level-desc {{ font-size: 0.78rem; color: var(--text-muted); margin-top: 3px; line-height: 1.4; }}
        .level-target {{ text-align: right; min-width: 150px; }}
        .level-target-val {{ font-size: 0.95rem; font-weight: 800; color: #fff; }}
        .level-target-sub {{ font-size: 0.72rem; color: var(--text-muted); margin-top: 2px; }}

        /* Defense Roadmap */
        .defense-list {{ display: flex; flex-direction: column; gap: 8px; margin-bottom: 20px; }}
        .defense-item {{
            background: #0f172a;
            border: 1px solid var(--border);
            border-radius: 6px;
            padding: 10px 14px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            font-size: 0.85rem;
            gap: 10px;
        }}
        .defense-item.urgent {{ border-left: 3px solid var(--danger); }}
        .defense-item.warning {{ border-left: 3px solid var(--warning); }}
        .defense-item.safe {{ border-left: 3px solid var(--success); }}
        .defense-left {{ flex: 1; }}
        .defense-title {{ font-weight: 600; color: #fff; font-size: 0.88rem; }}
        .defense-sub {{ font-size: 0.75rem; color: var(--text-muted); margin-top: 2px; }}
        .defense-right {{ text-align: right; min-width: 140px; }}
        .defense-action {{ font-weight: 700; font-size: 0.82rem; color: var(--primary); }}
        .defense-pts {{ font-size: 0.75rem; color: var(--danger); margin-top: 2px; }}

        /* Drop-off Timeline */
        .timeline-container {{ display: flex; gap: 8px; overflow-x: auto; padding: 12px 0 6px; }}
        .timeline-month {{
            background: #1e293b;
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 10px;
            text-align: center;
            min-width: 82px;
            flex-shrink: 0;
        }}
        .timeline-month.has-drop {{ border-color: var(--danger); background: rgba(239, 68, 68, 0.1); }}
        .timeline-mname {{ font-size: 0.75rem; color: var(--text-muted); font-weight: 700; }}
        .timeline-pts {{ font-size: 1.1rem; font-weight: 800; color: #fff; margin-top: 4px; }}
        .timeline-pts.dropped {{ color: var(--danger); }}

        /* Table */
        .table-wrap {{ overflow-x: auto; margin-top: 16px; }}
        table {{ width: 100%; border-collapse: collapse; text-align: left; font-size: 0.9rem; }}
        th {{ background: #1e293b; padding: 12px 14px; font-weight: 700; color: var(--text-muted); text-transform: uppercase; font-size: 0.75rem; border-bottom: 2px solid var(--border); }}
        td {{ padding: 12px 14px; border-bottom: 1px solid var(--border); vertical-align: middle; }}
        tr:hover td {{ background: var(--surface-hover); }}

        /* Actions & Modals */
        .btn {{
            background: var(--primary);
            color: #090d16;
            font-weight: 700;
            padding: 8px 14px;
            border-radius: 6px;
            border: none;
            cursor: pointer;
            font-size: 0.85rem;
            transition: opacity 0.2s;
            display: inline-flex;
            align-items: center;
            gap: 6px;
        }}
        .btn:hover {{ opacity: 0.9; }}
        .btn-outline {{ background: transparent; color: var(--primary); border: 1px solid var(--primary); }}
        .btn-outline:hover {{ background: rgba(56, 189, 248, 0.1); }}
        .btn-sm {{ padding: 4px 8px; font-size: 0.78rem; }}
        .btn-danger {{ background: var(--danger); color: #fff; }}

        /* Sync snippet box */
        .sync-box {{
            background: #0f172a;
            border: 1px solid var(--border);
            border-radius: 8px;
            padding: 14px;
            margin-top: 14px;
            font-family: monospace;
            font-size: 0.8rem;
            color: #38bdf8;
            word-break: break-all;
            user-select: all;
        }}
    </style>
</head>
<body>
    <div class="container">
        <!-- Top Bar -->
        <div class="top-bar">
            <div class="brand">
                <span class="icon">🎾</span>
                <div>
                    <h1>Rankings Snapshot & Forecaster</h1>
                    <p>Match Tennis App (MTA) Style Top 6 & 52-Week Expiration Tracker</p>
                </div>
            </div>
            <div style="display: flex; gap: 8px; flex-wrap: wrap;">
                <button class="btn btn-outline" onclick="openPasteModal()">📋 Paste Results</button>
                <button class="btn btn-outline" onclick="openSyncModal()">⚡ 1-Click Sync</button>
                <button class="btn btn-outline" onclick="resetToOfficial()" style="border-color:rgba(239,68,68,0.4); color:#fca5a5;" title="Clear local edits and restore official saved tournament history">🔄 Reset to Official</button>
                <button class="btn" onclick="openAddModal()">+ Add Tournament</button>
                <button class="btn btn-outline" onclick="saveToDisk()">💾 Save JSON</button>
            </div>
        </div>

        <!-- Player Hero Card -->
        <div class="player-hero">
            <div class="player-meta">
                <h2>{p_name} <span class="badge badge-counting">B12 Under</span></h2>
                <div class="sub">USTA ID: <code>{uaid}</code> &bull; Middle States / Philadelphia</div>
                <div style="font-size: 0.82rem; color: var(--text-muted); margin-top: 4px;">Target List: {list_label}</div>
            </div>
            <div class="player-stats">
                <div class="stat-box highlight">
                    <div class="val">#{nat_rank}</div>
                    <div class="lbl">National</div>
                </div>
                <div class="stat-box">
                    <div class="val">#{sec_rank}</div>
                    <div class="lbl">Section</div>
                </div>
                <div class="stat-box">
                    <div class="val">#{dist_rank}</div>
                    <div class="lbl">District</div>
                </div>
                <div class="stat-box pts" title="Official published standings from USTA API">
                    <div class="val" id="heroOfficialPts">{official_pts}</div>
                    <div class="lbl">Official USTA Pts</div>
                </div>
                <div class="stat-box" style="border-color: rgba(56, 189, 248, 0.45); background: rgba(56, 189, 248, 0.08);" title="Modeled Best 6 from all loaded tournaments including recent events">
                    <div class="val" id="heroTotalPts" style="color: var(--primary);">{snapshot_data['total_points']}</div>
                    <div class="lbl">Modeled Best 6</div>
                </div>
                <div class="stat-box">
                    <div class="val">{record_str}</div>
                    <div class="lbl">Match Record</div>
                </div>
            </div>
        </div>

        <!-- Age-Division Breakdown (only when player has >1 age group) -->
        <div class="card" id="divisionCard" style="display: {'block' if len(snapshot_data.get('age_groups', [])) > 1 else 'none'}; margin-bottom: 24px;">
            <div class="card-header">
                <h3>🎂 Age-Division Breakdown</h3>
                <span class="badge badge-counting">USTA keeps separate standings per age group</span>
            </div>
            <p style="font-size: 0.82rem; color: var(--text-muted); margin-bottom: 14px; line-height: 1.45;">
                USTA cross-age credit is applied to each target list: results from the same or an older division count at 100%,
                while results from a younger division count at 25%. A 14U win fully helps the 12U ranking; a 12U result receives reduced credit in 14U.
            </p>
            <div id="divisionList" class="division-list"></div>
        </div>

        <!-- First-Time Import Banner (Visible only when 0 tournaments loaded) -->
        <div class="card" id="emptyNoticeBanner" style="display: {'none' if snapshot_data['all_tournaments'] else 'block'}; background: linear-gradient(135deg, rgba(56, 189, 248, 0.12) 0%, rgba(30, 41, 59, 0.7) 100%); border: 1px solid var(--primary); margin-bottom: 24px; padding: 18px 24px;">
            <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 16px;">
                <div>
                    <h3 style="color: var(--primary); font-size: 1.1rem; font-weight: 700; display: flex; align-items: center; gap: 8px;">
                        <span>📥</span> Tournament History Import Needed for {p_name}
                    </h3>
                    <p style="font-size: 0.88rem; color: #cbd5e1; margin-top: 6px; line-height: 1.5;">
                        Official USTA Standings loaded: <strong>{official_pts} pts</strong> ({record_str}). Because detailed match-by-match results require USTA account authentication, click below to paste tournament results or sync:
                    </p>
                </div>
                <div style="display: flex; gap: 10px;">
                    <button class="btn" onclick="openPasteModal()">📋 Paste Results</button>
                    <button class="btn btn-outline" onclick="openSyncModal()">⚡ 1-Click Sync</button>
                </div>
            </div>
        </div>

        <!-- Two Column Section: Top 6 on Left, Forecaster on Right -->
        <div class="grid-2">
            <!-- Left: Top 6 Counting Tournaments & Floor -->
            <div class="card">
                <div class="card-header">
                    <h3>🏆 Best 6 Counting Tournaments</h3>
                    <span class="badge badge-counting" id="countingBadge">{len(snapshot_data['counting_singles'])} of 6 Active</span>
                </div>

                <!-- The Floor Callout -->
                <div class="floor-banner">
                    <div>
                        <h4>CURRENT 6th TOURNAMENT "FLOOR"</h4>
                        <p id="floorDesc">A new tournament must score higher than this to increase national ranking.</p>
                    </div>
                    <div class="floor-num" id="floorVal">{snapshot_data['floor_score']} <span style="font-size: 0.9rem; font-weight: normal; color: var(--text-muted);">pts</span></div>
                </div>

                <!-- Top 6 List Items -->
                <div class="top6-list" id="top6List">
                    <!-- Populated by JavaScript -->
                </div>
            </div>

            <!-- Right: Tournament Strategy & Strategic Roadmap -->
            <div class="card">
                <div class="card-header">
                    <h3>🎯 Tournament Planning & Threshold Guide</h3>
                    <span class="badge badge-counting" id="strategyBadge">Strategy Guide</span>
                </div>

                <!-- 1. Top: 52-Week Expiration Timeline -->
                <div style="margin-bottom: 22px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 8px;">
                        <h4 style="font-size: 0.85rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted); display: flex; align-items: center; gap: 6px;">
                            <span>📅</span> 52-Week Expiration Timeline
                        </h4>
                        <span style="font-size: 0.75rem; color: var(--text-muted);">Rolling 12 Months</span>
                    </div>
                    <div class="timeline-container" id="timelineContainer">
                        <!-- Populated by JS -->
                    </div>
                </div>

                <!-- 2. Mid: Points Defense Roadmap (Upcoming Expirations) -->
                <div style="margin-bottom: 22px;">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 10px;">
                        <h4 style="font-size: 0.85rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted); display: flex; align-items: center; gap: 6px;">
                            <span>🛡️</span> Points Defense Roadmap (Upcoming Expirations)
                        </h4>
                        <span style="font-size: 0.75rem; color: var(--text-muted);">Action Deadlines</span>
                    </div>
                    <div id="defenseRoadmap" class="defense-list">
                        <!-- Populated by JS -->
                    </div>
                </div>

                <!-- 3. Bottom: Minimum Finish Needed to Gain Points (By Level) -->
                <div>
                    <h4 style="font-size: 0.85rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted); margin-bottom: 10px; display: flex; align-items: center; gap: 6px;">
                        <span>📊</span> Minimum Finish Needed to Gain Points (By Level)
                    </h4>

                    <!-- Strategic Overview Callout -->
                    <div id="strategyBanner" class="strategy-banner">
                        <!-- Populated by JS -->
                    </div>

                    <!-- Level Threshold Cards -->
                    <div id="levelThresholdsList" class="level-list">
                        <!-- Populated by JS -->
                    </div>
                </div>
            </div>
        </div>

        <!-- Full Tournament History Table -->
        <div class="card">
            <div class="card-header">
                <h3>📜 All Tournament Results (52-Week History)</h3>
                <div style="display: flex; gap: 8px; align-items: center;">
                    <select id="tableFilter" style="width: auto; padding: 6px 10px; font-size: 0.85rem;" onchange="renderTable()">
                        <option value="all">All Tournaments</option>
                        <option value="counting" selected>Counting Only (Top 6)</option>
                        <option value="expiring">Expiring Soon (&le; 60 days)</option>
                        <option value="dropped">Dropped Below Floor</option>
                    </select>
                    <button class="btn btn-outline btn-sm" onclick="exportJSON()">📥 Export JSON</button>
                    <button class="btn btn-outline btn-sm" onclick="resetToOfficial()" title="Clear browser cache and reset to official USTA standings" style="border-color: rgba(239, 68, 68, 0.4); color: #f87171;">🗑️ Reset Cache</button>
                </div>
            </div>

            <div class="table-wrap">
                <table id="resultsTable">
                    <thead>
                        <tr>
                            <th>Status</th>
                            <th>Tournament Name</th>
                            <th>Date Played</th>
                            <th>Level</th>
                            <th>Finish</th>
                            <th>Event Pts</th>
                            <th>Bonus</th>
                            <th>Total Pts</th>
                            <th>52-Wk Expiration</th>
                            <th>Days Left</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody id="tableBody">
                        <!-- Populated by JS -->
                    </tbody>
                </table>
            </div>
        </div>
    </div>

    <!-- 1-Click Browser Sync Modal -->
    <div id="syncModal" style="display:none; position:fixed; inset:0; background:rgba(0,0,0,0.75); z-index:999; justify-content:center; align-items:center; padding:20px;">
        <div style="background:var(--surface); border:1px solid var(--border); border-radius:var(--radius); max-width:650px; width:100%; padding:24px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                <h3 style="font-size:1.2rem; font-weight:800; color:#fff;">⚡ 1-Click USTA Browser Sync</h3>
                <button onclick="closeSyncModal()" style="background:none; border:none; color:#fff; font-size:1.5rem; cursor:pointer;">&times;</button>
            </div>
            <p style="font-size:0.9rem; color:#cbd5e1; line-height:1.5; margin-bottom:12px;">
                To import your exact live tournament history with zero typing:
            </p>
            <ol style="font-size:0.85rem; color:var(--text-muted); margin-left:20px; line-height:1.6; margin-bottom:16px;">
                <li>Open your logged-in USTA page: <a href="https://www.usta.com/en/home/myaccount/family/player.html#uaid={uaid}&tab1=results" target="_blank" style="color:var(--primary);">USTA Family Results Page</a></li>
                <li>Press <kbd>F12</kbd> (or right click &rarr; <em>Inspect</em> &rarr; <em>Console</em> tab).</li>
                <li>Paste the script below and press <kbd>Enter</kbd>:</li>
            </ol>
            <div class="sync-box" id="codeSnippet">
fetch("https://services.usta.com/v1/dataexchange/playhistory", {{
  method: "POST",
  headers: {{ ...window.usta.authToken.getAccessHeaders().headers, "Content-Type": "application/json" }},
  body: JSON.stringify({{ selection: {{ uaid: "{uaid}", eventType: "TOURNAMENT" }} }})
}}).then(r => r.json()).then(d => {{
  const b = new Blob([JSON.stringify(d, null, 2)], {{type: 'application/json'}});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(b);
  a.download = 'usta_results_{uaid}.json';
  a.click();
  alert("Downloaded usta_results_{uaid}.json! You can now load it here.");
}});
            </div>
            <div style="margin-top:16px; display:flex; justify-content:flex-end; gap:10px;">
                <button class="btn btn-outline" onclick="copySnippet()">📋 Copy Snippet</button>
                <button class="btn" onclick="closeSyncModal()">Done</button>
            </div>
        </div>
    </div>

    <!-- Paste Results Modal -->
    <div id="pasteModal" style="display:none; position:fixed; inset:0; background:rgba(0,0,0,0.75); z-index:999; justify-content:center; align-items:center; padding:20px;">
        <div style="background:var(--surface); border:1px solid var(--border); border-radius:var(--radius); max-width:650px; width:100%; padding:24px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                <h3 style="font-size:1.2rem; font-weight:800; color:#fff;">📋 Paste USTA Results</h3>
                <button onclick="closePasteModal()" style="background:none; border:none; color:#fff; font-size:1.5rem; cursor:pointer;">&times;</button>
            </div>
            <p style="font-size:0.85rem; color:#cbd5e1; line-height:1.5; margin-bottom:12px;">
                Copy the tournament rows from your USTA player results tab, paste JSON, or load a downloaded <code>usta_results_*.json</code> file:
            </p>
            <textarea id="pasteInput" rows="10" style="width:100%; background:#1e293b; border:1px solid var(--border); border-radius:8px; padding:12px; color:#fff; font-family:monospace; font-size:0.85rem; resize:vertical;" placeholder="Paste copied table rows or JSON here..."></textarea>
            <input type="file" id="pasteFileInput" accept=".json,.txt" style="display:none;" onchange="handlePasteFileUpload(event)">
            <div style="margin-top:14px; display:flex; justify-content:flex-end; gap:8px; flex-wrap:wrap;">
                <button class="btn btn-outline" onclick="document.getElementById('pasteFileInput').click()" style="margin-right:auto;">📁 Choose JSON File</button>
                <button class="btn btn-outline" onclick="closePasteModal()">Cancel</button>
                <button class="btn" onclick="parsePastedResults()">Import &amp; Recalculate</button>
            </div>
        </div>
    </div>

    <!-- Add Tournament Modal -->
    <div id="addModal" style="display:none; position:fixed; inset:0; background:rgba(0,0,0,0.75); z-index:999; justify-content:center; align-items:center; padding:20px;">
        <div style="background:var(--surface); border:1px solid var(--border); border-radius:var(--radius); max-width:500px; width:100%; padding:24px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                <h3 style="font-size:1.2rem; font-weight:800; color:#fff;">+ Add Tournament Result</h3>
                <button onclick="closeAddModal()" style="background:none; border:none; color:#fff; font-size:1.5rem; cursor:pointer;">&times;</button>
            </div>
            <div style="display:flex; flex-direction:column; gap:12px;">
                <div>
                    <label>Tournament Name</label>
                    <input type="text" id="newTName" placeholder="e.g. USTA Level 6 Open">
                </div>
                <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
                    <div>
                        <label>Date Played</label>
                        <input type="date" id="newTDate" value="{datetime.today().strftime('%Y-%m-%d')}">
                    </div>
                    <div>
                        <label>Level</label>
                        <select id="newTLevel">
                            <option value="L6">Level 6</option>
                            <option value="L7">Level 7</option>
                            <option value="L5">Level 5</option>
                            <option value="L4">Level 4</option>
                            <option value="L3">Level 3</option>
                        </select>
                    </div>
                </div>
                <div style="display:grid; grid-template-columns:1fr 1fr; gap:10px;">
                    <div>
                        <label>Finish / Result</label>
                        <input type="text" id="newTFinish" placeholder="e.g. Finalist (3 Wins)">
                    </div>
                    <div>
                        <label>Points Earned</label>
                        <input type="number" id="newTPts" value="124" min="0">
                    </div>
                </div>
                <div style="margin-top:10px; display:flex; justify-content:flex-end; gap:8px;">
                    <button class="btn btn-outline" onclick="closeAddModal()">Cancel</button>
                    <button class="btn" onclick="saveNewTournament()">Save Result</button>
                </div>
            </div>
        </div>
    </div>

    <script>
        const state = {client_json};
        let tournaments = state.snapshot.all_tournaments || [];

        // Player-specific local storage fallback with corruption detection
        const localKey = 'mta_tournaments_' + (state.player?.uaid || '');
        const cached = localStorage.getItem(localKey);
        if (cached) {{
            try {{
                const parsed = JSON.parse(cached);
                const isCorrupt = Array.isArray(parsed) && parsed.some(t =>
                    Number(t.event_points || 0) > 2000 ||
                    (t.id && (String(t.id).startsWith('lm_') || String(t.id).startsWith('jl_') || String(t.id).startsWith('mock_'))) ||
                    (t.name && (t.name.includes(state.player?.uaid || '___') || t.name.includes('©') || t.name.includes('RESERVED') || t.name.includes('Pennsbury Tennis Club, 375')))
                );
                if (isCorrupt) {{
                    console.warn("Detected corrupted/mock tournament cache in localStorage. Resetting to official data.");
                    localStorage.removeItem(localKey);
                    tournaments = JSON.parse(JSON.stringify(state.snapshot.all_tournaments || []));
                }} else if (Array.isArray(parsed) && parsed.length > 0 && (!tournaments || tournaments.length === 0)) {{
                    tournaments = parsed;
                }}
            }} catch(e) {{}}
        }}

        function resetToOfficial() {{
            if (!confirm("Reset all tournament results back to official file data? This clears any local edits or pasted data.")) return;
            localStorage.removeItem(localKey);
            tournaments = JSON.parse(JSON.stringify(state.snapshot.all_tournaments || []));
            recalculate();
            alert("Reset successfully to official tournament history!");
        }}

        function recalculate() {{
            const today = new Date();
            const singles = [];
            const doubles = [];

            tournaments.forEach(t => {{
                const tDate = new Date(t.date || t.parsed_date || today);
                const expDate = new Date(tDate.getTime() + (364 * 24 * 60 * 60 * 1000));
                const daysLeft = Math.round((expDate - today) / (1000 * 60 * 60 * 24));
                const totalPts = Number(t.event_points || 0) + Number(t.bonus_points || 0);

                let alert = 'safe';
                if (daysLeft < 0) alert = 'expired';
                else if (daysLeft <= 30) alert = 'urgent';
                else if (daysLeft <= 60) alert = 'warning';

                t.total_points = totalPts;
                t.days_left = daysLeft;
                t.is_expired = daysLeft < 0;
                t.alert = alert;
                t.exp_date = expDate.toLocaleDateString('en-US', {{ month: 'short', day: 'numeric', year: 'numeric' }});

                if ((t.format || 'SINGLES').toUpperCase() === 'DOUBLES') doubles.push(t);
                else singles.push(t);
            }});

            const activeSingles = singles.filter(t => !t.is_expired).sort((a, b) => b.total_points - a.total_points);
            activeSingles.forEach((t, i) => {{
                if (i < 6) {{ t.counting_rank = i + 1; t.is_counting = true; }}
                else {{ t.counting_rank = null; t.is_counting = false; }}
            }});

            const countingSingles = activeSingles.filter(t => t.is_counting);
            const totalSinglesPts = countingSingles.reduce((acc, x) => acc + x.total_points, 0);

            const activeDoubles = doubles.filter(t => !t.is_expired).sort((a, b) => b.total_points - a.total_points);
            activeDoubles.forEach((t, i) => {{
                if (i < 6) {{
                    t.counting_rank = i + 1;
                    t.is_counting = true;
                    t.effective_points = Math.round(t.total_points * 0.15);
                }} else {{
                    t.counting_rank = null;
                    t.is_counting = false;
                    t.effective_points = 0;
                }}
            }});

            const countingDoubles = activeDoubles.filter(t => t.is_counting);
            const totalDoublesPts = countingDoubles.reduce((acc, x) => acc + (x.effective_points || Math.round(x.total_points * 0.15)), 0);

            const floor = countingSingles.length >= 6 ? countingSingles[5].total_points : 0;
            const floorTourn = countingSingles.length >= 6 ? countingSingles[5] : null;

            // Per-target-age buckets with USTA cross-age credit.
            const ageGroups = [...new Set(tournaments.map(t => String(t.age_group || '')).filter(a => a !== ''))]
                .sort((a, b) => Number(a) - Number(b));
            const divisions = {{}};
            ageGroups.forEach(ag => {{
                const bucket = (arr, weight) => {{
                    const active = arr.filter(t => !t.is_expired)
                        .sort((a, b) => b.total_points - a.total_points);
                    const counting = active.slice(0, 6);
                    const rawSum = counting.reduce((acc, x) => acc + x.total_points, 0);
                    const weighted = Math.round(rawSum * weight);
                    const fl = counting.length >= 6 ? counting[5].total_points : 0;
                    return {{ counting, weighted, fl }};
                }};
                const credit = (sourceAge, targetAge) => {{
                    const source = Number(sourceAge);
                    const target = Number(targetAge);
                    return Number.isFinite(source) && Number.isFinite(target) && source < target ? 0.25 : 1.0;
                }};
                const agT = tournaments.filter(t => String(t.age_group || '') !== '')
                    .map(t => ({{ ...t, total_points: Math.round(Number(t.total_points || 0) * credit(t.age_group, ag)) }}));
                const sb = bucket(agT.filter(t => (t.format || 'SINGLES').toUpperCase() !== 'DOUBLES'), 1.0);
                const db = bucket(agT.filter(t => (t.format || 'SINGLES').toUpperCase() === 'DOUBLES'), 0.15);
                divisions[ag] = {{
                    age_group: ag,
                    label: ag + 'U',
                    singles_points: sb.weighted,
                    doubles_points: db.weighted,
                    total_points: sb.weighted + db.weighted,
                    floor_score: sb.fl,
                    counting_singles: sb.counting,
                    counting_doubles: db.counting,
                    credit_rule: '100% for same/older division; 25% for younger division',
                }};
            }});
            state.snapshot.divisions = divisions;
            state.snapshot.age_groups = ageGroups;

            state.snapshot.counting_singles = countingSingles;
            state.snapshot.counting_doubles = countingDoubles;
            state.snapshot.singles_points = totalSinglesPts;
            state.snapshot.doubles_points = totalDoublesPts;

            if (tournaments.length > 0) {{
                state.snapshot.total_points = totalSinglesPts + totalDoublesPts;
            }} else {{
                state.snapshot.total_points = Number(state.ranking?.points || 0);
            }}

            state.snapshot.floor_score = floor;
            state.snapshot.floor_tournament = floorTourn;

            renderAll();
        }}

        function renderAll() {{
            renderHero();
            renderDivisions();
            renderTop6();
            renderTimeline();
            renderTable();
            renderThresholdGuide();
            renderDefenseRoadmap();
        }}

        function renderDivisions() {{
            const cardEl = document.getElementById('divisionCard');
            const listEl = document.getElementById('divisionList');
            if (!cardEl || !listEl) return;

            // Recompute target-list buckets from the current (possibly edited) tournaments
            const groups = [...new Set(tournaments.map(t => String(t.age_group || '')).filter(a => a !== ''))]
                .sort((a, b) => Number(a) - Number(b));

            if (groups.length <= 1) {{
                cardEl.style.display = 'none';
                return;
            }}
            cardEl.style.display = 'block';

            const bucket = (arr) => {{
                const active = arr.filter(t => !t.is_expired)
                    .sort((a, b) => Number(b.total_points || 0) - Number(a.total_points || 0));
                const counting = active.slice(0, 6);
                const sum = counting.reduce((acc, x) => acc + Number(x.total_points || 0), 0);
                const floor = counting.length >= 6 ? Number(counting[5].total_points || 0) : 0;
                const floorName = counting.length >= 6 ? counting[5].name : null;
                return {{ counting, sum, floor, floorName }};
            }};

            listEl.innerHTML = groups.map(ag => {{
                const credit = (sourceAge, targetAge) => Number(sourceAge) < Number(targetAge) ? 0.25 : 1.0;
                const credited = tournaments.filter(t => String(t.age_group || '') !== '')
                    .map(t => ({{ ...t, total_points: Math.round(Number(t.total_points || 0) * credit(t.age_group, ag)) }}));
                const s = bucket(credited.filter(t => (t.format || 'SINGLES').toUpperCase() !== 'DOUBLES'));
                const d = bucket(credited.filter(t => (t.format || 'SINGLES').toUpperCase() === 'DOUBLES'));
                const dblWeighted = Math.round(d.sum * 0.15);
                const total = s.sum + dblWeighted;
                const floorText = s.counting.length >= 6
                    ? `${{s.floor}} pts (lowest of best 6)`
                    : `0 pts (only ${{s.counting.length}} of 6 loaded)`;
                return `
                <div class="division-item">
                    <div class="division-header">
                        <span class="division-label">${{ag}}U</span>
                        <span class="division-total">${{total}} pts</span>
                    </div>
                    <div class="division-stats">
                        <div><span class="division-stat-label">Singles (best 6)</span><span class="division-stat-val">${{s.sum}} pts</span></div>
                        <div><span class="division-stat-label">Doubles (15%)</span><span class="division-stat-val">${{dblWeighted}} pts</span></div>
                        <div><span class="division-stat-label">6th-event Floor</span><span class="division-stat-val">${{floorText}}</span></div>
                    </div>
                </div>`;
            }}).join('');
        }}

        function renderHero() {{
            const hasTournaments = tournaments && tournaments.length > 0;
            const bannerEl = document.getElementById('emptyNoticeBanner');
            if (bannerEl) {{
                bannerEl.style.display = hasTournaments ? 'none' : 'block';
            }}

            document.getElementById('heroTotalPts').innerText = state.snapshot.total_points;
            const officialEl = document.getElementById('heroOfficialPts');
            if (officialEl) {{
                officialEl.innerText = state.ranking?.points !== undefined ? state.ranking.points : state.snapshot.total_points;
            }}
            const singlesCount = (state.snapshot.counting_singles || []).length;
            const doublesCount = (state.snapshot.counting_doubles || []).length;
            let badgeText = `${{singlesCount}} of 6 Singles`;
            if (doublesCount > 0) badgeText += ` + ${{doublesCount}} Doubles`;
            document.getElementById('countingBadge').innerText = badgeText;
            document.getElementById('floorVal').innerHTML = `${{state.snapshot.floor_score}} <span style="font-size:0.9rem; color:var(--text-muted);">pts</span>`;
            const officialMatches = (state.ranking?.record?.win || 0) + (state.ranking?.record?.loss || 0);
            const isLikelyFull = officialMatches >= 15 || (state.ranking?.points || 0) > 150;

            if (!hasTournaments) {{
                document.getElementById('floorDesc').innerText = `Official Standings: ${{state.ranking?.points || 0}} pts (${{state.ranking?.record?.win || 0}}W - ${{state.ranking?.record?.loss || 0}}L). Import tournaments to establish 6th event floor.`;
            }} else if (singlesCount < 6) {{
                if (isLikelyFull) {{
                    document.getElementById('floorDesc').innerText = `⚠️ Incomplete History: Only ${{singlesCount}} of 6 tournaments loaded (official USTA record: ${{state.ranking?.record?.win}}W - ${{state.ranking?.record?.loss}}L). Import full tournament results to establish true 6th-event floor.`;
                }} else {{
                    document.getElementById('floorDesc').innerText = `You have ${{singlesCount}} of 6 counting tournaments. Any new tournament counts 100%!`;
                }}
            }} else {{
                document.getElementById('floorDesc').innerText = `Lowest counting event: ${{state.snapshot.floor_tournament?.name || 'Tournament'}} (${{state.snapshot.floor_score}} pts). New scores must beat this!`;
            }}
        }}

        function renderTop6() {{
            const listEl = document.getElementById('top6List');
            const items = state.snapshot.counting_singles || [];
            const doublesItems = state.snapshot.counting_doubles || [];

            if (!items.length && !doublesItems.length) {{
                listEl.innerHTML = `
                <div style="color:var(--text-muted); text-align:center; padding:30px 20px;">
                    <div style="font-size:2rem; margin-bottom:8px;">📋</div>
                    <div style="font-weight:700; color:#fff; font-size:1rem; margin-bottom:4px;">No tournament results loaded yet</div>
                    <p style="font-size:0.85rem; margin-bottom:14px; color:#9ca3af;">Import results to view Best 6 events, expiration countdowns, and floor score.</p>
                    <div style="display:flex; justify-content:center; gap:8px;">
                        <button class="btn btn-sm" onclick="openPasteModal()">📋 Paste Results</button>
                        <button class="btn btn-outline btn-sm" onclick="openAddModal()">+ Add Event</button>
                    </div>
                </div>`;
                return;
            }}

            const diff = state.snapshot.total_points - (state.ranking?.points || 0);
            let noticeHtml = '';
            if (state.ranking?.points && Math.abs(diff) > 0) {{
                noticeHtml = `
                <div style="background: rgba(56, 189, 248, 0.08); border: 1px dashed rgba(56, 189, 248, 0.35); border-radius: 8px; padding: 10px 14px; margin-bottom: 12px; font-size: 0.8rem; color: #cbd5e1; line-height: 1.4;">
                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom: 2px;">
                        <span style="font-weight:700; color:var(--primary);">ℹ️ Official USTA Comparison</span>
                        <span class="badge badge-counting">Sep 09 Official: ${{state.ranking.points}} pts</span>
                    </div>
                    Official list has <strong>${{state.ranking.points}} pts</strong>. Modeled Best 6 is <strong>${{state.snapshot.total_points}} pts</strong> (${{diff > 0 ? '+' : ''}}${{diff}} pts). Differences may reflect: bonus points for beating ranked opponents (not available via API), recent events played after the last published list, or draw-format estimation.
                </div>`;
            }}

            let html = noticeHtml + items.map(t => {{
                const alertBadge = t.alert === 'urgent'
                    ? '<span class="badge badge-urgent">🔴 ' + t.days_left + 'd left</span>'
                    : (t.alert === 'warning'
                        ? '<span class="badge badge-warning">🟡 ' + t.days_left + 'd left</span>'
                        : '<span class="badge badge-safe">🟢 ' + t.days_left + 'd left</span>');

                return `
                <div class="top6-item">
                    <div class="top6-rank ${{t.counting_rank <= 3 ? 'gold' : ''}}">#${{t.counting_rank}}</div>
                    <div class="top6-info">
                        <div class="top6-name">${{t.name}}</div>
                        <div class="top6-sub">${{t.level || 'L6'}} &bull; ${{t.finish || 'Main Draw'}} &bull; ${{t.parsed_date || t.date}}</div>
                    </div>
                    <div class="top6-pts">
                        <div class="top6-pts-val">${{t.total_points}} <span style="font-size:0.8rem; font-weight:normal; color:var(--text-muted);">pts</span></div>
                        <div class="top6-exp">${{alertBadge}}</div>
                    </div>
                </div>`;
            }}).join('');

            if (doublesItems.length > 0) {{
                html += '<div style="margin: 14px 0 6px; font-size: 0.8rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted); letter-spacing: 0.5px;">Counting Doubles (15% Weight)</div>';
                html += doublesItems.map(t => {{
                    const effPts = t.effective_points || Math.round(t.total_points * 0.15);
                    return `
                    <div class="top6-item" style="border-left: 3px solid #a855f7;">
                        <div class="top6-rank">#${{t.counting_rank}}</div>
                        <div class="top6-info">
                            <div class="top6-name">${{t.name}} <span class="badge" style="background:rgba(168,85,247,0.2); color:#c084fc; font-size:0.65rem;">DOUBLES</span></div>
                            <div class="top6-sub">${{t.level || 'L6'}} &bull; ${{t.finish || 'Main Draw'}} &bull; ${{t.parsed_date || t.date}}</div>
                        </div>
                        <div class="top6-pts">
                            <div class="top6-pts-val" style="color:#c084fc;">+${{effPts}} <span style="font-size:0.75rem; font-weight:normal; color:var(--text-muted);">(${{t.total_points}} raw)</span></div>
                            <div class="top6-exp"><span class="badge badge-safe">🟢 ${{t.days_left}}d left</span></div>
                        </div>
                    </div>`;
                }}).join('');
            }}

            listEl.innerHTML = html;
        }}

        function renderTimeline() {{
            const container = document.getElementById('timelineContainer');
            const today = new Date();
            const months = [];
            for (let i = 0; i < 12; i++) {{
                const d = new Date(today.getFullYear(), today.getMonth() + i, 1);
                months.push({{
                    key: d.toLocaleDateString('en-US', {{ month: 'short', year: 'numeric' }}),
                    mName: d.toLocaleDateString('en-US', {{ month: 'short' }}),
                    pts: 0,
                    tournaments: []
                }});
            }}

            (state.snapshot.counting_singles || []).forEach(t => {{
                const exp = new Date(t.exp_date);
                const k = exp.toLocaleDateString('en-US', {{ month: 'short', year: 'numeric' }});
                const m = months.find(x => x.key === k);
                if (m) {{
                    m.pts += t.total_points;
                    m.tournaments.push(`${{t.name}} (-${{t.total_points}} pts)`);
                }}
            }});

            (state.snapshot.counting_doubles || []).forEach(t => {{
                const exp = new Date(t.exp_date);
                const k = exp.toLocaleDateString('en-US', {{ month: 'short', year: 'numeric' }});
                const m = months.find(x => x.key === k);
                if (m) {{
                    const eff = t.effective_points || Math.round(t.total_points * 0.15);
                    m.pts += eff;
                    m.tournaments.push(`${{t.name}} [Doubles] (-${{eff}} pts)`);
                }}
            }});

            container.innerHTML = months.map(m => `
                <div class="timeline-month ${{m.pts > 0 ? 'has-drop' : ''}}" title="${{m.tournaments.join(' | ') || 'No points expiring'}}">
                    <div class="timeline-mname">${{m.mName}}</div>
                    <div class="timeline-pts ${{m.pts > 0 ? 'dropped' : ''}}">${{m.pts > 0 ? '-' + m.pts : '0'}}</div>
                    <div style="font-size:0.65rem; color:var(--text-muted);">${{m.pts > 0 ? 'expires' : 'safe'}}</div>
                </div>
            `).join('');
        }}

        function renderTable() {{
            const filter = document.getElementById('tableFilter').value;
            let list = [...tournaments];

            if (filter === 'counting') list = list.filter(t => t.is_counting);
            else if (filter === 'expiring') list = list.filter(t => !t.is_expired && t.days_left <= 60);
            else if (filter === 'dropped') list = list.filter(t => !t.is_expired && !t.is_counting);

            const tbody = document.getElementById('tableBody');
            if (!list.length) {{
                tbody.innerHTML = '<tr><td colspan="11" style="text-align:center; color:var(--text-muted); padding:20px;">No tournaments matching filter.</td></tr>';
                return;
            }}

            tbody.innerHTML = list.map((t, idx) => {{
                const isDoubles = ((t.format || 'SINGLES') + '').toUpperCase() === 'DOUBLES';
                let statusBadge = '<span class="badge badge-dropped">Dropped</span>';
                if (t.is_expired) statusBadge = '<span class="badge badge-urgent">Expired</span>';
                else if (t.is_counting) {{
                    statusBadge = isDoubles
                        ? `<span class="badge" style="background:rgba(168,85,247,0.25); color:#c084fc; border:1px solid rgba(168,85,247,0.4);">Doubles #${{t.counting_rank}} (15%)</span>`
                        : `<span class="badge badge-counting">Counting #${{t.counting_rank}}</span>`;
                }}

                let daysBadge = `<span class="badge badge-${{t.alert}}">${{t.days_left >= 0 ? t.days_left + 'd' : 'Expired'}}</span>`;
                const nameBadge = isDoubles
                    ? ` <span class="badge" style="background:rgba(168,85,247,0.18); color:#c084fc; font-size:0.65rem; border:1px solid rgba(168,85,247,0.3);">DOUBLES</span>`
                    : '';

                const ptsCell = (isDoubles && t.is_counting)
                    ? `<strong style="color:#c084fc;">+${{t.effective_points || Math.round(t.total_points * 0.15)}}</strong> <span style="font-size:0.75rem; color:var(--text-muted);">(${{t.total_points}} raw)</span>`
                    : `<strong style="color:var(--primary);">${{t.total_points}}</strong>`;

                return `
                <tr>
                    <td>${{statusBadge}}</td>
                    <td><strong>${{t.name}}</strong>${{nameBadge}}</td>
                    <td>${{t.parsed_date || t.date}}</td>
                    <td><span class="badge badge-counting">${{t.level || 'L6'}}</span></td>
                    <td>${{t.finish || '-'}}</td>
                    <td><strong>${{t.event_points || t.total_points}}</strong></td>
                    <td>${{t.bonus_points || 0}}</td>
                    <td>${{ptsCell}}</td>
                    <td>${{t.exp_date}}</td>
                    <td>${{daysBadge}}</td>
                    <td>
                        <button class="btn btn-danger btn-sm" onclick="removeTournament('${{t.id || idx}}')">&times; Delete</button>
                    </td>
                </tr>`;
            }}).join('');
        }}

        function renderThresholdGuide() {{
            const bannerEl = document.getElementById('strategyBanner');
            const badgeEl = document.getElementById('strategyBadge');
            const listEl = document.getElementById('levelThresholdsList');

            const countingSingles = state.snapshot.counting_singles || [];
            const countingDoubles = state.snapshot.counting_doubles || [];
            const floor = Number(state.snapshot.floor_score || 0);
            const floorTourn = state.snapshot.floor_tournament;

            if (!tournaments || tournaments.length === 0) {{
                bannerEl.innerHTML = '📋 <strong>No tournaments loaded.</strong> Import tournament history to calculate your 6th-event floor and recommended levels.';
                listEl.innerHTML = '';
                return;
            }}

            // 1. Strategy Overview Banner
            const officialMatches = (state.ranking?.record?.win || 0) + (state.ranking?.record?.loss || 0);
            const isLikelyFull = (countingSingles.length < 6) && (officialMatches >= 15 || (state.ranking?.points || 0) > 150);

            if (isLikelyFull) {{
                badgeEl.innerText = `${{countingSingles.length}} of 6 Loaded`;
                badgeEl.className = 'badge badge-warning';
                bannerEl.innerHTML = `
                    <strong>⚠️ Incomplete Tournament History:</strong> You currently have only <strong>${{countingSingles.length}} tournaments loaded</strong> in this dashboard, but official USTA standings record <strong>${{state.ranking?.record?.win || 0}}W - ${{state.ranking?.record?.loss || 0}}L</strong> (${{state.ranking?.points || 0}} pts).
                    <br>Because you have played ${{officialMatches}} official matches, your 6th slot is almost certainly filled in real life. Paste or sync your complete tournament results to accurately determine your true floor.
                `;
            }} else if (countingSingles.length < 6) {{
                const openSlots = 6 - countingSingles.length;
                badgeEl.innerText = `${{openSlots}} Open Slot${{openSlots > 1 ? 's' : ''}}`;
                badgeEl.className = 'badge badge-safe';
                bannerEl.innerHTML = `
                    <strong>🎯 Prime Opportunity:</strong> You currently have only <strong>${{countingSingles.length}} of 6 counting singles tournaments</strong> (${{openSlots}} open slot${{openSlots > 1 ? 's' : ''}}).
                    <br>Every tournament you play right now will add <strong>100% of points directly</strong> to your national ranking without dropping any existing scores!
                `;
            }} else {{
                badgeEl.innerText = `Floor: ${{floor}} pts`;
                badgeEl.className = floor >= 44 ? 'badge badge-warning' : 'badge badge-counting';
                bannerEl.innerHTML = `
                    <strong>🛡️ Current 6th Tournament Floor: <span style="color:#fff; font-weight:800;">${{floor}} pts</span></strong>
                    (from <em>${{floorTourn?.name || '6th Counting Event'}}</em>).
                    <br>To increase your national ranking, your next tournament finish must score <strong>strictly more than ${{floor}} points</strong>.
                `;
            }}

            // 2. Build Cards for Levels
            const cards = [];

            // Level 7 Card
            if (countingSingles.length < 6 && !isLikelyFull) {{
                cards.push(`
                <div class="level-card medium-value">
                    <div>
                        <div class="level-title">🟢 Level 7 (Intermediate / Local)</div>
                        <div class="level-desc">Open counting slot available. Even 1 match win (+11 pts) adds directly to your ranking.</div>
                    </div>
                    <div class="level-target">
                        <span class="badge badge-safe">Any Finish Adds Pts</span>
                        <div style="font-size:0.75rem; color:var(--text-muted); margin-top:3px;">Max +44 pts</div>
                    </div>
                </div>`);
            }} else if (floor >= 44) {{
                cards.push(`
                <div class="level-card worthless">
                    <div>
                        <div class="level-title">🚫 Level 7 (Intermediate / Local)</div>
                        <div class="level-desc"><strong>Not Recommended for Singles Ranking.</strong> L7 max score is 44 pts (Champion). With your floor at ${{floor}} pts, even winning 1st place nets <strong>+0 ranking points</strong>.</div>
                    </div>
                    <div class="level-target">
                        <div class="level-target-val" style="color:var(--danger);">0 Net Points</div>
                        <div class="level-target-sub">Max L7 (44) &le; Floor (${{floor}})</div>
                    </div>
                </div>`);
            }} else {{
                const netL7 = 44 - floor;
                cards.push(`
                <div class="level-card medium-value">
                    <div>
                        <div class="level-title">🟡 Level 7 (Intermediate / Local)</div>
                        <div class="level-desc">Only a <strong>Champion finish (44 pts)</strong> beats your ${{floor}} pt floor. Semis (22) or Finalist (33) will not count.</div>
                    </div>
                    <div class="level-target">
                        <div class="level-target-val" style="color:var(--accent);">Champion Needed</div>
                        <div class="level-target-sub">Net Gain: +${{netL7}} pts</div>
                    </div>
                </div>`);
            }}

            // Level 6 Card
            const l6Finishes = [
                {{ label: 'Champion', pts: 165 }},
                {{ label: 'Finalist', pts: 124 }},
                {{ label: '3rd Place', pts: 99 }},
                {{ label: 'Semifinals / 4th', pts: 83 }},
                {{ label: 'Consolation / FIC Win', pts: 66 }},
                {{ label: 'Quarterfinals (2 Wins)', pts: 41 }},
                {{ label: '1 Match Win', pts: 25 }},
            ];

            if (countingSingles.length < 6) {{
                cards.push(`
                <div class="level-card high-value">
                    <div>
                        <div class="level-title">⭐ Level 6 (Sectional / Open)</div>
                        <div class="level-desc">Every round adds directly to ranking. QF adds +41 pts, Finalist adds +124 pts, Champion adds +165 pts.</div>
                    </div>
                    <div class="level-target">
                        <div class="level-target-val" style="color:var(--success);">Any Win: +25 to +165 pts</div>
                        <div class="level-target-sub">Net Gain: 100% Counted</div>
                    </div>
                </div>`);
            }} else {{
                const qualifying = l6Finishes.filter(f => f.pts > floor);
                if (qualifying.length > 0) {{
                    const minFinish = qualifying[qualifying.length - 1];
                    const netMin = minFinish.pts - floor;
                    const netMax = 165 - floor;
                    cards.push(`
                    <div class="level-card high-value">
                        <div>
                            <div class="level-title">⭐ Level 6 (Sectional / Open)</div>
                            <div class="level-desc">Minimum finish required: <strong>${{minFinish.label}} (${{minFinish.pts}} pts)</strong>. Finalist nets <strong>+${{124 - floor}} pts</strong>; Champion nets <strong>+${{netMax}} pts</strong>.</div>
                        </div>
                        <div class="level-target">
                            <div class="level-target-val" style="color:var(--primary);">${{minFinish.label}}</div>
                            <div class="level-target-sub">Net Gain: +${{netMin}} to +${{netMax}} pts</div>
                        </div>
                    </div>`);
                }} else {{
                    cards.push(`
                    <div class="level-card medium-value">
                        <div>
                            <div class="level-title">Level 6 (Sectional / Open)</div>
                            <div class="level-desc">Your floor (${{floor}} pts) exceeds standard L6 champion points. Target Level 5 or higher events.</div>
                        </div>
                        <div class="level-target">
                            <div class="level-target-val" style="color:var(--text-muted);">&gt; 165 pts Needed</div>
                            <div class="level-target-sub">Target L5/L4 Tournaments</div>
                        </div>
                    </div>`);
                }}
            }}

            // Level 5 Card
            if (countingSingles.length < 6) {{
                cards.push(`
                <div class="level-card high-value">
                    <div>
                        <div class="level-title">🚀 Level 5 (Sectional Championship / Closed)</div>
                        <div class="level-desc">Maximum ranking acceleration! Round of 16 gives +132 pts, QF gives +198 pts, Champion gives +660 pts.</div>
                    </div>
                    <div class="level-target">
                        <div class="level-target-val" style="color:var(--success);">+66 to +660 pts</div>
                        <div class="level-target-sub">High Point Ceiling</div>
                    </div>
                </div>`);
            }} else {{
                const netR16 = Math.max(0, 132 - floor);
                const netQF = Math.max(0, 198 - floor);
                const netChamp = 660 - floor;
                cards.push(`
                <div class="level-card high-value">
                    <div>
                        <div class="level-title">🚀 Level 5 (Sectional Championship / Closed)</div>
                        <div class="level-desc">High point ceiling. <strong>Round of 16 (132 pts)</strong> yields +${{netR16}} net pts; <strong>Quarterfinals (198 pts)</strong> yields +${{netQF}} net pts; <strong>Champion</strong> yields +${{netChamp}} net pts.</div>
                    </div>
                    <div class="level-target">
                        <div class="level-target-val" style="color:var(--success);">R16: +${{netR16}} &bull; QF: +${{netQF}}</div>
                        <div class="level-target-sub">Up to +${{netChamp}} pts</div>
                    </div>
                </div>`);
            }}

            // Doubles Strategy Card
            if (countingDoubles.length < 6) {{
                const dOpen = 6 - countingDoubles.length;
                cards.push(`
                <div class="level-card medium-value">
                    <div>
                        <div class="level-title">🎾 Doubles Events (15% Bonus Value)</div>
                        <div class="level-desc"><strong>${{dOpen}} open doubles slot${{dOpen > 1 ? 's' : ''}}!</strong> Doubles points count at 15% without any singles floor penalty. An L6 Doubles Finalist (124 pts) adds <strong>+19 net pts</strong> directly.</div>
                    </div>
                    <div class="level-target">
                        <div class="level-target-val" style="color:#c084fc;">${{dOpen}} Slots Open</div>
                        <div class="level-target-sub">Zero Floor Penalty</div>
                    </div>
                </div>`);
            }} else {{
                const lowestD = countingDoubles[countingDoubles.length - 1];
                const effD = lowestD.effective_points || Math.round(lowestD.total_points * 0.15);
                cards.push(`
                <div class="level-card medium-value">
                    <div>
                        <div class="level-title">🎾 Doubles Events (15% Bonus Value)</div>
                        <div class="level-desc">6 counting doubles active. Lowest counting doubles is <strong>${{lowestD.name}} (${{effD}} pts)</strong>. An L6 Doubles Finalist (19 pts) or Champ (25 pts) can replace it.</div>
                    </div>
                    <div class="level-target">
                        <div class="level-target-val" style="color:#c084fc;">Floor: ${{effD}} pts</div>
                        <div class="level-target-sub">15% Combined Scoring</div>
                    </div>
                </div>`);
            }}

            listEl.innerHTML = cards.join('');
        }}

        function renderDefenseRoadmap() {{
            const roadmapEl = document.getElementById('defenseRoadmap');
            const singles = state.snapshot.counting_singles || [];
            const doubles = state.snapshot.counting_doubles || [];

            const allCounting = [
                ...singles.map(t => ({{ ...t, kind: 'SINGLES', eff: t.total_points }})),
                ...doubles.map(t => ({{ ...t, kind: 'DOUBLES', eff: t.effective_points || Math.round(t.total_points * 0.15) }}))
            ];

            if (!allCounting.length) {{
                roadmapEl.innerHTML = '<div style="color:var(--text-muted); font-size:0.85rem; padding:10px 0;">No counting tournaments to defend.</div>';
                return;
            }}

            allCounting.sort((a, b) => a.days_left - b.days_left);

            const upcoming = allCounting.slice(0, 4);

            roadmapEl.innerHTML = upcoming.map(t => {{
                let urgencyClass = 'safe';
                let badgeColor = 'var(--success)';
                let urgencyText = `${{t.days_left}}d left`;

                if (t.days_left <= 35) {{
                    urgencyClass = 'urgent';
                    badgeColor = 'var(--danger)';
                    urgencyText = `Drops in ${{t.days_left}}d`;
                }} else if (t.days_left <= 75) {{
                    urgencyClass = 'warning';
                    badgeColor = 'var(--warning)';
                    urgencyText = `Drops in ${{t.days_left}}d`;
                }}

                let actionText = '';
                if (t.kind === 'DOUBLES') {{
                    actionText = `Play L6 Doubles before ${{t.exp_date}}`;
                }} else if (t.eff >= 120) {{
                    actionText = `Schedule L6 (Finalist+) or L5 before ${{t.exp_date}}`;
                }} else if (t.eff >= 60) {{
                    actionText = `Target L6 (SF or FIC Win) before ${{t.exp_date}}`;
                }} else {{
                    actionText = `Replace with any L6 event before ${{t.exp_date}}`;
                }}

                return `
                <div class="defense-item ${{urgencyClass}}">
                    <div class="defense-left">
                        <div class="defense-title">${{t.name}} <span class="badge" style="font-size:0.65rem; background:rgba(255,255,255,0.1);">${{t.kind}}</span></div>
                        <div class="defense-sub">Exp: <strong>${{t.exp_date}}</strong> &bull; <span style="color:${{badgeColor}}; font-weight:700;">${{urgencyText}}</span></div>
                    </div>
                    <div class="defense-right">
                        <div class="defense-action">${{actionText}}</div>
                        <div class="defense-pts">Defending: -${{t.eff}} pts</div>
                    </div>
                </div>`;
            }}).join('');
        }}

        function openSyncModal() {{ document.getElementById('syncModal').style.display = 'flex'; }}
        function closeSyncModal() {{ document.getElementById('syncModal').style.display = 'none'; }}
        function openPasteModal() {{ document.getElementById('pasteModal').style.display = 'flex'; }}
        function closePasteModal() {{ document.getElementById('pasteModal').style.display = 'none'; }}
        function openAddModal() {{ document.getElementById('addModal').style.display = 'flex'; }}
        function closeAddModal() {{ document.getElementById('addModal').style.display = 'none'; }}

        function copySnippet() {{
            const code = document.getElementById('codeSnippet').innerText;
            navigator.clipboard.writeText(code).then(() => alert("Snippet copied to clipboard!"));
        }}

        function saveToDisk() {{
            exportJSON();
        }}

        function exportJSON() {{
            const dataStr = "data:text/json;charset=utf-8," + encodeURIComponent(JSON.stringify(tournaments, null, 2));
            const a = document.createElement('a');
            a.href = dataStr;
            a.download = `results_${{state.player.uaid}}.json`;
            a.click();
        }}

        function persistStorage() {{
            try {{
                localStorage.setItem('mta_tournaments_' + state.player.uaid, JSON.stringify(tournaments));
            }} catch(e) {{
                console.warn("Could not persist to localStorage:", e);
            }}
        }}

        function saveNewTournament() {{
            const name = document.getElementById('newTName').value.trim() || 'New Tournament';
            const date = document.getElementById('newTDate').value;
            const level = document.getElementById('newTLevel').value;
            const finish = document.getElementById('newTFinish').value.trim() || 'Main Draw';
            const pts = Number(document.getElementById('newTPts').value || 0);

            tournaments.push({{
                id: 't_' + Date.now(),
                name: name,
                date: date,
                level: level,
                finish: finish,
                event_points: pts,
                bonus_points: 0,
                format: 'SINGLES'
            }});

            persistStorage();
            closeAddModal();
            recalculate();
        }}

        function removeTournament(id) {{
            if (!confirm("Are you sure you want to delete this tournament result?")) return;
            tournaments = tournaments.filter((t, idx) => (t.id || idx) != id);
            persistStorage();
            recalculate();
        }}

        function parsePastedResults() {{
            const raw = (document.getElementById('pasteInput').value || '').trim();
            if (!raw) {{
                alert("Please paste tournament rows or JSON data into the text box.");
                return;
            }}

            let parsedList = [];

            // Case 1: JSON (only if valid JSON syntax)
            let isJson = false;
            if (raw.startsWith('[') || raw.startsWith('{{')) {{
                try {{
                    const obj = JSON.parse(raw);

                    // -----------------------------------------------------------------
                    // USTA Points Inference Logic (JS frontend mirror)
                    // - L3-L5: PPR (Points Per Round)
                    // - L6-L7: PPW (Points Per Win, 4-match cap)
                    //   L6: 20 pts/main win, 10 pts/consolation win
                    //   L7: 12 pts/main win, 6 pts/consolation win
                    // NOTE: This mirrors the Python functions _infer_usta_level(),
                    // _calc_ppw(), and _infer_usta_finish_and_points() at the top.
                    // -----------------------------------------------------------------

                    // Helper: infer level code from raw string
                    function inferLevel(lvlStr, name) {{
                        const s = ((lvlStr || '') + ' ' + (name || '')).toUpperCase();
                        const m = s.match(/\\b(L[1-7]|LEVEL\\s*([1-7]))\\b/);
                        if (m) {{
                            if (m[1].startsWith('L') && m[1].length === 2) return m[1];
                            if (m[2]) return 'L' + m[2];
                        }}
                        return 'L6';
                    }}

                    // Consolation / compass bracket prefixes.
                    // E- = East (main) compass bracket; C-/W-/N-/S-/B- = secondary/consolation.
                    const CONSOL_PREFIXES = ['C-', 'W-', 'N-', 'S-', 'B-'];

                    // Helper: check if round name is consolation bracket
                    function isConsolationRound(rname) {{
                        const r = (rname || '').trim().toUpperCase();
                        return CONSOL_PREFIXES.some(p => r.startsWith(p));
                    }}

                    // Helper: PPW calculation for L6/L7 with match cap + champ/finalist bonus
                    function calcPPW(rounds, mainPPW, consolPPW, matchCap, champBonus, finalBonus) {{
                        matchCap = matchCap || 4;
                        champBonus = champBonus || 0;
                        finalBonus = finalBonus || 0;
                        const winDetails = [];
                        (rounds || []).forEach(r => {{
                            if (!r || r.outcome !== 'W') return;
                            const rname = (r.round || r.roundName || '').trim().toUpperCase();
                            const ppw = isConsolationRound(rname) ? consolPPW : mainPPW;
                            winDetails.push({{ rname, ppw }});
                        }});
                        const totalWins = winDetails.length;
                        const capped = winDetails.slice(0, matchCap);
                        let pts = capped.reduce((s, w) => s + w.ppw, 0);
                        if (totalWins === 0) {{
                            // Find first round label
                            for (const r of (rounds || [])) {{
                                if (r) {{
                                    const lbl = (r.round || r.roundName || '').trim();
                                    if (lbl) return [lbl + ' (0 Wins)', 0];
                                }}
                            }}
                            return ['Main Draw (0 Wins)', 0];
                        }}
                        // Champion / Finalist bonus (main-draw final only)
                        const rm = {{}};
                        (rounds || []).forEach(r => {{
                            if (!r) return;
                            const k = (r.round || r.roundName || '').trim().toUpperCase();
                            if (k) rm[k] = r.outcome;
                        }});
                        const fKeys = ['F','FINAL','E-F','E-FINAL','PL-F','PL-FINAL'];
                        const wonFinal = fKeys.some(k => rm[k] === 'W');
                        const lostFinal = fKeys.some(k => rm[k] === 'L');
                        let bonusLabel = '';
                        if (wonFinal && champBonus) {{ pts += champBonus; bonusLabel = ` + ${{champBonus}} Champion`; }}
                        else if (lostFinal && finalBonus) {{ pts += finalBonus; bonusLabel = ` + ${{finalBonus}} Finalist`; }}

                        const counted = Math.min(totalWins, matchCap);
                        const capNote = totalWins > matchCap ? `, ${{matchCap}}-match cap` : '';
                        return [`${{totalWins}}W (${{counted}} counted${{capNote}})${{bonusLabel}}`, pts];
                    }}

                    // Helper: infer finish & points from round results
                    function inferFinishAndPoints(level, rounds, drawType, flightName) {{
                        // L7: PPW (12/main win, 6/consol win, 4-match cap, +8 Champion, +6 Finalist)
                        if (level === 'L7') return calcPPW(rounds, 12, 6, 4, 8, 6);
                        // L6: PPW (20/main win, 10/consol win, 4-match cap, +15 Champion, +10 Finalist)
                        if (level === 'L6') return calcPPW(rounds, 20, 10, 4, 15, 10);

                        // L3-L5: PPR (Points Per Round). Official table values
                        // (junior-tournaments-ranking-system.pdf, p.3).
                        const PPR = {{
                            champion:       {{L3: 900, L4: 540, L5: 300}},
                            finalist:       {{L3: 675, L4: 405, L5: 225}},
                            third:          {{L3: 540, L4: 324, L5: 180}},
                            fourth_sf:      {{L3: 450, L4: 270, L5: 150}},
                            quarterfinal:   {{L3: 315, L4: 189, L5: 105}},
                            r16:            {{L3: 162, L4:  97, L5:  54}},
                            r32:            {{L3:  90, L4:  54, L5:  30}},
                            r64:            {{L3:  54, L4:  32, L5:  18}},
                            r128:           {{L3:  36, L4:  22, L5:  12}},
                            consolation_rd: {{L3:  32, L4:  19, L5:  11}}
                        }};
                        if (!(level in PPR.champion)) return ['Unknown Level', 0];
                        const ppr = (k) => PPR[k][level];

                        const valid = (rounds || []).filter(r => r && (r.outcome === 'W' || r.outcome === 'L'));
                        const wins = valid.filter(r => r.outcome === 'W').length;
                        if (wins === 0) return ['0 Wins', 0];

                        const mainWins = valid.filter(r => r.outcome === 'W' && !isConsolationRound(r.round || r.roundName || '')).length;
                        const consolWins = valid.filter(r => r.outcome === 'W' && isConsolationRound(r.round || r.roundName || '')).length;

                        const rm = {{}};
                        valid.forEach(r => {{ const k = (r.round || r.roundName || '').trim().toUpperCase(); if (k) rm[k] = r.outcome; }});

                        const chk = (keys, val) => keys.some(k => rm[k] === val);
                        const hasFW = chk(['F','FINAL','E-F','E-FINAL','PL-F','PL-FINAL'], 'W');
                        const hasFL = chk(['F','FINAL','E-F','E-FINAL','PL-F','PL-FINAL'], 'L');
                        const hasSFL = chk(['SF','SEMIFINALS','E-SF','E-SEMIFINALS','PL-SF'], 'L');
                        const hasQFL = chk(['QF','QUARTERFINALS','E-QF','E-QUARTERFINALS','PL-QF'], 'L');
                        const hasR16L = chk(['R16','E-R16','PL-R16'], 'L');
                        const hasR32L = chk(['R32','E-R32','PL-R32'], 'L');
                        const hasCSFL = chk(['C-SF','C-SEMIFINALS'], 'L');

                        // Main-draw finish hierarchy (only if player won in main draw).
                        if (mainWins > 0) {{
                            if (hasFW) return ['Champion (1st Place)', ppr('champion')];
                            if (hasFL) return ['Finalist (2nd Place)', ppr('finalist')];
                            if (hasSFL) return ['Semifinalist (4th Place)', ppr('fourth_sf')];
                            if (hasQFL) return ['Quarterfinalist', ppr('quarterfinal')];
                            if (hasR16L) return ['Reached Round of 16', ppr('r16')];
                            if (hasR32L) return ['Reached Round of 32', ppr('r32')];
                        }}

                        // Consolation play only
                        if (consolWins > 0) {{
                            if (level === 'L5' && hasCSFL) return [`Consolation Semifinalist (${{wins}} Wins)`, 66];
                            return [`Consolation (${{consolWins}} Win(s))`, ppr('consolation_rd') * Math.min(consolWins, 5)];
                        }}

                        return ['0 Wins', 0];
                    }}

                    // Helper: convert raw USTA event objects to normalized tournament dicts
                    function convertUstaEvents(events) {{
                        return events.map((ev, idx) => {{
                            // Already normalized?
                            if (ev.event_points !== undefined && ev.finish && !ev.rounds) {{
                                return ev;
                            }}
                            const lvl = inferLevel(ev.level || '', ev.name || '');
                            const fmtStr = ((ev.matchFormat || '') + ' ' + (ev.division || '') + ' ' + (ev.name || '')).toUpperCase();
                            const fmt = fmtStr.includes('DOUBLES') ? 'DOUBLES' : 'SINGLES';
                            let finish = ev.finish || ev.result || '';
                            let pts = Number(ev.eventPoints || ev.listPoints || ev.event_points || 0);
                            const rounds = ev.rounds || [];
                            if (rounds.length > 0) {{
                                const [infFinish, infPts] = inferFinishAndPoints(lvl, rounds, ev.drawType || '', ev.flightName || '');
                                if (!finish) finish = infFinish;
                                if (pts <= 0) pts = infPts;
                            }}
                            if (!finish) finish = pts > 0 ? 'Completed' : 'Main Draw';
                            let dateStr = (ev.endDate || ev.startDate || ev.date || '').slice(0, 10);
                            if (!dateStr) dateStr = new Date().toISOString().slice(0, 10);
                            return {{
                                id: ev.eventId || ev.id || ev.tournamentId || ('pasted_' + Date.now() + '_' + idx),
                                name: (ev.name || ev.displayName || ('Tournament ' + (idx + 1))).trim(),
                                date: dateStr,
                                level: lvl,
                                format: fmt,
                                finish: finish,
                                event_points: pts,
                                bonus_points: Number(ev.bonusPoints || ev.bonus_points || 0),
                                url: ev.tournamentUrl || ev.url || ''
                            }};
                        }});
                    }}

                    // Check for USTA play-history envelope (has 'events' with round data)
                    if (typeof obj === 'object' && obj !== null && !Array.isArray(obj) && obj.events && Array.isArray(obj.events)) {{
                        parsedList = convertUstaEvents(obj.events);
                        isJson = true;
                    }}
                    // Check for array of USTA events (with rounds)
                    else if (Array.isArray(obj) && obj.length > 0 && obj[0].rounds) {{
                        parsedList = convertUstaEvents(obj);
                        isJson = true;
                    }}
                    // Existing handlers: normalized array or known wrappers
                    else if (Array.isArray(obj) || (typeof obj === 'object' && obj !== null && (obj.history || obj.tournaments || obj.results || obj.playHistory))) {{
                        const items = Array.isArray(obj) ? obj : (obj.history || obj.tournaments || obj.results || obj.playHistory || []);
                        parsedList = items.map((item, idx) => ({{
                            id: item.id || ('pasted_' + Date.now() + '_' + idx),
                            name: item.name || item.tournamentName || item.eventTitle || 'Tournament ' + (idx + 1),
                            date: item.date || item.startDate || item.endDate || new Date().toISOString().slice(0, 10),
                            level: item.level || 'L6',
                            format: (item.format || (item.name && item.name.toLowerCase().includes('doubles') ? 'DOUBLES' : 'SINGLES')).toUpperCase(),
                            finish: item.finish || item.result || 'Main Draw',
                            event_points: Number(item.event_points || item.points || item.earnedPoints || 0),
                            bonus_points: Number(item.bonus_points || item.bonusPoints || 0)
                        }}));
                        isJson = true;
                    }}
                }} catch (e) {{
                    isJson = false;
                }}
            }}

            if (!isJson) {{
                // Case 2: USTA Player Results Web Format
                // Check if markdown-style links exist: [Tournament Name](https://playtennis.usta.com/...)
                const pattern = /\\[([^\\]]+)\\]\\((https?:\\/\\/playtennis\\.usta\\.com\\/[^\\)]+)\\)/g;
                let match;
                const blocks = [];
                let lastIndex = 0;
                let lastMatch = null;

                while ((match = pattern.exec(raw)) !== null) {{
                    if (lastMatch) {{
                        blocks.push({{
                            name: lastMatch[1],
                            url: lastMatch[2],
                            content: raw.slice(lastIndex, match.index)
                        }});
                    }}
                    lastIndex = pattern.lastIndex;
                    lastMatch = match;
                }}
                if (lastMatch) {{
                    blocks.push({{
                        name: lastMatch[1],
                        url: lastMatch[2],
                        content: raw.slice(lastIndex)
                    }});
                }}

                if (blocks.length > 0) {{
                    for (let b of blocks) {{
                        const content = b.content;
                        // Skip non-tournament footer links
                        if (content.includes('Download the USTA App') || content.includes('CAREERS') || /©|ALL RIGHTS RESERVED/i.test(b.name)) continue;

                        const lvlMatch = content.match(/Level\\s*([1-7])/i);
                        const lvl = lvlMatch ? 'L' + lvlMatch[1] : 'L6';

                        // Extract date range
                        const dateMatch = content.match(/((?:January|February|March|April|May|June|July|August|September|October|November|December)\\s+\\d{{1,2}})\\s*-\\s*((?:January|February|March|April|May|June|July|August|September|October|November|December)?\\s*\\d{{1,2}},?\\s*(\\d{{4}}))/i);
                        let dateStr = new Date().toISOString().slice(0, 10);
                        if (dateMatch) {{
                            const year = dateMatch[3];
                            let endPart = dateMatch[2];
                            if (!/[A-Za-z]/.test(endPart)) {{
                                const month = dateMatch[1].split(/\\s+/)[0];
                                const day = endPart.match(/\\d+/)[0];
                                endPart = month + ' ' + day + ', ' + year;
                            }}
                            const d = new Date(endPart);
                            if (!isNaN(d.getTime())) dateStr = d.toISOString().slice(0, 10);
                        }}

                        const cLower = content.toLowerCase();
                        let finish = 'Main Draw';
                        let pts = 0;

                        if (lvl === 'L6') {{
                            if (cLower.includes('e-f\\n') || cLower.includes('e-f\\r\\n') || cLower.includes('e-f ')) {{
                                const lines = content.split(/\\r?\\n/).map(l => l.trim()).filter(Boolean);
                                const idx = lines.findIndex(l => l.toUpperCase() === 'E-F');
                                const outcome = lines.slice(idx, idx + 4).join(' ');
                                if (outcome.includes('W')) {{
                                    finish = 'Champion (1st Place)';
                                    pts = 165;
                                }} else {{
                                    finish = 'Finalist (2nd Place)';
                                    pts = 124;
                                }}
                            }} else if (cLower.includes('e-sf')) {{
                                finish = 'Semifinalist (Top 4)';
                                pts = 83;
                            }} else if (cLower.includes('pl-qf')) {{
                                finish = 'Playoff QF (2 Wins)';
                                pts = 41;
                            }} else if (cLower.includes('qf') || cLower.includes('e-qf')) {{
                                finish = 'Quarterfinalist';
                                pts = 41;
                            }} else if (cLower.includes('w-sf') || cLower.includes('w-f')) {{
                                finish = 'West Consolation Finalist';
                                pts = 33;
                            }} else if (cLower.includes('w-qf')) {{
                                finish = 'West Consolation (1 Win)';
                                pts = 25;
                            }} else if (cLower.includes('r32') && content.includes('W')) {{
                                finish = 'Round of 32 (1 Win)';
                                pts = 25;
                            }}
                        }} else if (lvl === 'L5') {{
                            if (cLower.includes('c-sf')) {{
                                finish = 'Consolation Semifinalist (2 Wins)';
                                pts = 66;
                            }} else if (cLower.includes('r16')) {{
                                finish = 'Round of 16';
                                pts = 0;
                            }} else if (cLower.includes('r32')) {{
                                finish = 'Round of 32';
                                pts = 0;
                            }}
                        }}

                        parsedList.push({{
                            id: 'pasted_' + Date.now() + '_' + parsedList.length,
                            name: b.name.trim(),
                            date: dateStr,
                            level: lvl,
                            format: 'SINGLES',
                            finish: finish,
                            event_points: pts,
                            bonus_points: 0,
                            url: b.url
                        }});
                    }}
                }} else {{
                    // Fallback line parser with strict validation
                    const lines = raw.split(/\\r?\\n/).map(l => l.trim()).filter(Boolean);
                    for (let line of lines) {{
                        if (/©|ALL RIGHTS RESERVED|USTA Number|Competition Category|Nationality|CAREERS|TERMS OF USE|Pennsbury Tennis Club|Skip to main content/i.test(line)) continue;

                        const parts = line.split(/\\t+|\\s{{2,}}/).map(p => p.trim()).filter(Boolean);
                        const dateMatch = line.match(/\\b(\\d{{4}}-\\d{{2}}-\\d{{2}}|\\d{{1,2}}\\/\\d{{1,2}}\\/\\d{{2,4}}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\\s+\\d{{1,2}},?\\s+\\d{{4}})\\b/i);
                        const ptsMatch = line.match(/\\b(\\d{{1,4}})\\s*(?:pts|points)\\b/i);
                        const lvlMatch = line.match(/\\b(L[1-7]|Level\\s*[1-7])\\b/i);
                        const isDoubles = /doubles/i.test(line);

                        if (ptsMatch && Number(ptsMatch[1]) <= 2000) {{
                            const name = parts[0] || 'Tournament Event';
                            const pts = Number(ptsMatch[1]);
                            const lvl = lvlMatch ? lvlMatch[0].toUpperCase().replace(/EVEL\\s*/, '') : 'L6';
                            let finish = parts.length >= 3 ? parts[parts.length - 2] : 'Main Draw';

                            parsedList.push({{
                                id: 'pasted_' + Date.now() + '_' + parsedList.length,
                                name: name,
                                date: dateMatch ? formatDateStr(dateMatch[0]) : new Date().toISOString().slice(0, 10),
                                level: lvl,
                                format: isDoubles ? 'DOUBLES' : 'SINGLES',
                                finish: finish,
                                event_points: pts,
                                bonus_points: 0
                            }});
                        }}
                    }}
                }}

                if (parsedList.length === 0) {{
                    alert("Could not automatically detect tournament rows. Please paste table rows copied from USTA or paste valid JSON.");
                    return;
                }}
            }}

            if (parsedList.length > 0) {{
                tournaments = parsedList;
                persistStorage();
                closePasteModal();
                recalculate();
                alert(`Successfully imported ${{parsedList.length}} tournaments for ${{state.player.name}}!`);
            }}
        }}

        function handlePasteFileUpload(event) {{
            const file = event.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = function(e) {{
                document.getElementById('pasteInput').value = e.target.result;
                // Auto-import immediately
                parsePastedResults();
            }};
            reader.readAsText(file);
            // Reset so the same file can be re-selected
            event.target.value = '';
        }}

        function formatDateStr(dStr) {{
            try {{
                const d = new Date(dStr);
                if (!isNaN(d.getTime())) return d.toISOString().slice(0, 10);
            }} catch(e) {{}}
            return new Date().toISOString().slice(0, 10);
        }}

        // Initialize
        recalculate();
    </script>
</body>
</html>
"""
    return html


def load_tracked_player_names(path: str = "tracked_players.txt") -> List[str]:
    """Loads player names or UAIDs from tracked_players.txt."""
    names = []
    candidates = [
        path,
        os.path.join(os.path.dirname(os.path.abspath(__file__)), path),
        "tracked_players.example.txt",
    ]
    for c in candidates:
        if os.path.isfile(c):
            try:
                with open(c, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#"):
                            names.append(line)
                if names:
                    break
            except Exception:
                pass
    if not names:
        names = ["Noah Rao", "Liam Monagle", "Jingyi Lu", "Nolan Fugh", "Austin He"]
    return names


def _load_and_normalize_results(source_path: str, cache_path: str) -> List[Dict[str, Any]]:
    """Load tournament results from *source_path*, auto-converting raw USTA
    play-history format if needed, and cache the normalized output to *cache_path*.

    Returns the normalized tournament list, or an empty list on failure.
    """
    try:
        with open(source_path, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
    except Exception as e:
        print(f"Warning: Could not load {source_path}: {e}")
        return []

    if isinstance(raw_data, list):
        # Already a normalized list — no conversion needed, no re-save
        return raw_data

    # Dict envelope — run through the normalizer
    if isinstance(raw_data, dict) and "events" in raw_data:
        print(f"   Detected official USTA play-history format. Converting {len(raw_data['events'])} events...")
    tournaments = parse_usta_playhistory_data(raw_data)
    print(f"   ✅ Converted {len(tournaments)} tournaments from USTA play-history.")

    # Cache normalized results for future fast loading
    try:
        with open(cache_path, "w", encoding="utf-8") as wf:
            json.dump(tournaments, wf, indent=2, ensure_ascii=False)
        print(f"   💾 Saved normalized results to: {cache_path}")
    except Exception as save_err:
        print(f"   Warning: Could not save {cache_path}: {save_err}")

    return tournaments


def process_player(
    player_input: str,
    load_path: Optional[str] = None,
    output_path: Optional[str] = None,
    no_browser: bool = False,
    clear_cache: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Processes a single player: fetches official USTA rankings, loads or clears
    tournament cache, computes MTA snapshot, prints summary, and generates HTML dashboard.
    """
    player_name = player_input.strip()
    uaid = ""
    city = ""
    state = ""
    section = ""
    district = ""

    # Check if input is digits (UAID) or Name
    if player_name.isdigit():
        uaid = player_name
        player_name = "Noah Rao" if uaid == "2018975354" else f"Player {uaid}"
    else:
        print(f"\n🔍 Searching USTA directory for player: '{player_name}'...")
        matches = search_usta_player_by_name(player_name)
        if not matches:
            print(f"❌ Error: No player found with name '{player_name}'. Please check spelling or provide UAID directly.", file=sys.stderr)
            return None

        # Disambiguate if multiple matches
        selected = matches[0]
        if len(matches) > 1:
            print(f"ℹ️ Found {len(matches)} matching players for '{player_name}':")
            # If any is Middle States / PA, prefer it
            preferred = next((m for m in matches if "middle states" in m.get("section", "").lower() or "pa" in m.get("state", "").lower()), None)
            if preferred:
                selected = preferred

            for idx, m in enumerate(matches, 1):
                star = "⭐ " if m == selected else "   "
                print(f"  {star}{idx}. {m.get('name')} (UAID: {m.get('uaid')}) - {m.get('city')}, {m.get('state')} [{m.get('section')}]")

            print(f"👉 Selected: {selected.get('name')} (UAID: {selected.get('uaid')}) from {selected.get('city')}, {selected.get('state')}")

        uaid = selected.get("uaid", "")
        player_name = selected.get("name", player_name)
        city = selected.get("city", "")
        state = selected.get("state", "")
        section = selected.get("section", "")
        district = selected.get("district", "")

    print(f"\n🎾 Fetching live USTA Rankings for {player_name} (UAID: {uaid})...")
    rankings_list = fetch_player_rankings(uaid)

    # Find the primary junior ranking list (e.g. Boys' 12 or 14 National Standings List)
    target_rec = None
    for r in rankings_list:
        if "STANDING" in str(r.get("listType", "")).upper() and "Y12" in str(r.get("ageRestriction", "")):
            target_rec = r
            break
    if not target_rec:
        for r in rankings_list:
            if "STANDING" in str(r.get("listType", "")).upper():
                target_rec = r
                break
    if not target_rec and rankings_list:
        target_rec = rankings_list[0]

    player_info = {
        "name": player_name,
        "uaid": uaid,
        "city": city,
        "state": state,
        "section": section or (target_rec.get("section", "Middle States") if target_rec else "Middle States"),
        "district": district or (target_rec.get("district", "Philadelphia") if target_rec else "Philadelphia"),
    }

    local_file = f"results_{uaid}.json"
    if clear_cache and os.path.exists(local_file):
        try:
            os.remove(local_file)
            print(f"🗑️ Cleared local cache file: {local_file}")
        except Exception as e:
            print(f"Warning: Could not remove {local_file}: {e}")

    # Load tournament history
    tournaments = []
    if load_path:
        if os.path.exists(load_path):
            print(f"📂 Loading tournament results from: {load_path}")
            tournaments = _load_and_normalize_results(load_path, local_file)
        else:
            print(f"⚠️  --load path not found: {load_path}")

    if not tournaments:
        # Check if local results_<uaid>.json exists
        if os.path.exists(local_file):
            print(f"📂 Loading existing tournament cache: {local_file}")
            tournaments = _load_and_normalize_results(local_file, local_file)
        else:
            # Check if usta_results_<uaid>.json exists (downloaded from 1-Click Sync)
            usta_file = f"usta_results_{uaid}.json"
            if os.path.exists(usta_file):
                print(f"📂 Found USTA play-history file: {usta_file}")
                tournaments = _load_and_normalize_results(usta_file, local_file)
            else:
                print(f"ℹ️ No saved tournament cache '{local_file}' found for {player_name}.")
                print(f"   Official USTA Standings: {target_rec.get('points', 0)} pts ({target_rec.get('record', {}).get('win', 0)}W - {target_rec.get('record', {}).get('loss', 0)}L)")
                print(f"   Starting with 0 tournaments loaded. Use 'Paste Results' or '1-Click Sync' in the dashboard to import results.")
                tournaments = []

    # Calculate snapshot
    snapshot = calculate_snapshot(tournaments, official_ranking=target_rec)

    # Print Terminal Summary
    print("\n" + "=" * 75)
    print(f"📊 MTA RANKINGS SNAPSHOT: {player_info['name']} (UAID: {uaid})")
    print("=" * 75)
    if target_rec:
        rank = target_rec.get("rank", {})
        print(f"List:          {target_rec.get('displayLabel', 'National Standings')}")
        print(f"National Rank: #{rank.get('national', '-')}  |  Section: #{rank.get('section', '-')}  |  District: #{rank.get('district', '-')}")
        print(f"Official Pts:  {target_rec.get('points', snapshot['total_points'])} pts  |  Record: {target_rec.get('record', {}).get('win', 0)}W - {target_rec.get('record', {}).get('loss', 0)}L")
    print("-" * 75)
    print(f"🏆 BEST 6 COUNTING TOURNAMENTS (Singles Total: {snapshot['singles_points']} pts):")
    for t in snapshot["counting_singles"]:
        alert_flag = "🔴 URGENT" if t["alert"] == "urgent" else ("🟡 EXPIRING" if t["alert"] == "warning" else "🟢 SAFE")
        print(f"  #{t['counting_rank']} | {t['name'][:30]:<30} | {t['total_points']:>3} pts | Exp: {t['exp_date']} ({t['days_left']:>3}d left) [{alert_flag}]")

    print("-" * 75)
    print(f"🎯 6th TOURNAMENT 'FLOOR': {snapshot['floor_score']} pts")
    if snapshot['floor_score'] == 0:
        if snapshot.get("is_partial_history"):
            official_rec = target_rec.get("record", {}) if target_rec else {}
            if len(snapshot['counting_singles']) == 0:
                print(f"   -> ℹ️ No tournaments loaded in cache.")
                print(f"      Official USTA record shows {official_rec.get('win', 0)}W - {official_rec.get('loss', 0)}L ({target_rec.get('points', 0)} pts).")
                print(f"      Import tournament results via dashboard to calculate 6th-tournament floor and defense roadmap.")
            else:
                print(f"   -> ⚠️ Incomplete History: Only {len(snapshot['counting_singles'])} tournaments loaded in cache.")
                print(f"      Official USTA record shows {official_rec.get('win', 0)}W - {official_rec.get('loss', 0)}L ({target_rec.get('points', 0)} pts).")
                print(f"      Import remaining tournaments to reveal actual 6th-tournament floor.")
        else:
            print("   -> Player has fewer than 6 counting tournaments. Any new tournament counts 100%!")
    else:
        print(f"   -> Any new tournament must score higher than {snapshot['floor_score']} pts to gain ranking points.")
        print(f"   -> Net Gain = New Score - {snapshot['floor_score']} pts.")
    print("=" * 75 + "\n")

    # Generate HTML
    out_file = output_path or f"mta_snapshot_{uaid}.html"
    abs_out = os.path.abspath(out_file)
    html_content = generate_snapshot_html(player_info, target_rec or {}, snapshot)

    with open(abs_out, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"📄 MTA Rankings Snapshot Dashboard generated: {abs_out}")

    if not no_browser:
        print("🌐 Opening dashboard in web browser...")
        webbrowser.open(f"file:///{abs_out}")

    return {
        "player_info": player_info,
        "ranking": target_rec or {},
        "snapshot": snapshot,
        "output_file": abs_out,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Match Tennis App (MTA) Style Rankings Snapshot & Tournament Planning Guide for USTA Junior Tournaments."
    )
    parser.add_argument(
        "player",
        nargs="?",
        default=None,
        help="Player Name (e.g. 'Noah Rao', 'Liam Monagle', 'Austin He') or USTA UAID (e.g. 2018975354)",
    )
    parser.add_argument(
        "--all",
        "-a",
        action="store_true",
        help="Update snapshots for all tracked players listed in tracked_players.txt",
    )
    parser.add_argument(
        "--clear-cache",
        "-c",
        action="store_true",
        help="Clear local tournament cache file (results_<uaid>.json) before generating snapshot",
    )
    parser.add_argument(
        "--load",
        "-l",
        default=None,
        help="Path to saved tournament results JSON file (e.g. results_2018975354.json)",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Path to generated HTML file (default: mta_snapshot_<player>.html)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open generated dashboard in web browser",
    )

    args = parser.parse_args()

    if args.all:
        tracked_list = load_tracked_player_names()
        print("\n" + "=" * 75)
        print(f"🎾 BATCH UPDATING {len(tracked_list)} TRACKED PLAYERS FROM USTA")
        print("=" * 75)
        summaries = []
        for p_name in tracked_list:
            res = process_player(
                p_name,
                output_path=None,
                no_browser=True,
                clear_cache=args.clear_cache,
            )
            if res:
                summaries.append(res)

        print("\n" + "=" * 80)
        print("📋 USTA TRACKED PLAYERS LIVE SUMMARY")
        print("=" * 80)
        print(f"{'Player Name':<16} | {'UAID':<10} | {'Nat. Rank':<10} | {'Sec.':<6} | {'Official':<8} | {'Modeled':<8} | {'Floor':<6} | {'Events'}")
        print("-" * 80)
        for s in summaries:
            p = s["player_info"]
            r = s["ranking"]
            sn = s["snapshot"]
            rank = r.get("rank", {})
            nat = f"#{rank.get('national', '-')}" if rank.get('national') else "-"
            sec = f"#{rank.get('section', '-')}" if rank.get('section') else "-"
            off_pts = f"{r.get('points', 0)} pts"
            mod_pts = f"{sn.get('total_points', 0)} pts"
            fl = f"{sn.get('floor_score', 0)} pts"
            cnt = len(sn.get("all_tournaments", []))
            print(f"{p['name'][:16]:<16} | {p['uaid']:<10} | {nat:<10} | {sec:<6} | {off_pts:<8} | {mod_pts:<8} | {fl:<6} | {cnt} loaded")
        print("=" * 80 + "\n")
        return

    player_input = str(args.player or "Noah Rao").strip()
    process_player(
        player_input,
        load_path=args.load,
        output_path=args.output,
        no_browser=args.no_browser,
        clear_cache=args.clear_cache,
    )


if __name__ == "__main__":
    main()
