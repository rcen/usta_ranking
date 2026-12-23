#!/usr/bin/env python3
"""
USTA Tournament Standings & Rankings Generator (All-in-One Standalone Script)
No external dependencies required (uses only Python 3 standard library).

Usage:
    python usta_rankings.py
    python usta_rankings.py "https://playtennis.usta.com/.../players/<tournament-id>"
    python usta_rankings.py <tournament-id> --list-name "Boys' 12 National Standings List (combined)"
"""

import os
import sys
import re
import html as html_lib
import json
import urllib.request
import urllib.error
import hmac
import hashlib
import argparse
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional, List, Dict, Any, Callable, Set

def load_tracked_players(config_path: Optional[str] = None) -> Set[str]:
    """
    Loads tracked player names and USTA IDs from a text configuration file.
    Each row contains a player's name or numeric USTA ID.
    Ignores empty lines and comments starting with '#'.
    """
    path_to_try = config_path
    if not path_to_try:
        candidates = [
            "tracked_players.txt",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "tracked_players.txt"),
            "watchlist.txt",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "watchlist.txt"),
        ]
        for c in candidates:
            if os.path.isfile(c):
                path_to_try = c
                break

    if not path_to_try or not os.path.isfile(path_to_try):
        return set()

    tracked = set()
    try:
        with open(path_to_try, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                tracked.add(line.lower())
    except Exception as e:
        print(f"Warning: Could not read tracked players file '{path_to_try}': {e}", file=sys.stderr)

    return tracked


def is_player_tracked(player: Dict[str, Any], tracked_set: Set[str]) -> bool:
    """Checks if a player matches any tracked USTA ID or name."""
    if not tracked_set:
        return False

    uid = str(player.get("usta_id") or "").strip().lower()
    if uid and uid in tracked_set:
        return True

    name = (player.get("name") or "").strip().lower()
    if name and name in tracked_set:
        return True

    # Also match reversed name (e.g. "He, Austin" vs "Austin He")
    cleaned_name_parts = re.split(r"[\s,]+", name)
    cleaned_name_sorted = " ".join(sorted(filter(None, cleaned_name_parts)))
    for t in tracked_set:
        t_parts = re.split(r"[\s,]+", t)
        if " ".join(sorted(filter(None, t_parts))) == cleaned_name_sorted:
            return True

    return False

try:
    from utr_api import get_player_utr
except ImportError:
    # Embedded fallback for get_player_utr to keep script 100% standalone
    def get_player_utr(name: str, city: Optional[str] = None, state: Optional[str] = None, timeout: int = 8) -> Dict[str, Any]:
        import urllib.parse
        clean_name = name.strip()
        if not clean_name:
            return {}
        try:
            url = f"https://app.utrsports.net/api/v2/search/players?query={urllib.parse.quote(clean_name)}"
            headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Referer": "https://app.utrsports.net/"}
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            hits = data.get("hits") or []
            if not hits:
                return {}

            target_parts = [p.lower() for p in clean_name.split() if p]
            candidates = []
            for h in hits:
                s = h.get("source") or {}
                first = (s.get("firstName") or "").strip().lower()
                last = (s.get("lastName") or "").strip().lower()
                full = f"{first} {last}"
                if not all(p in full for p in target_parts):
                    if target_parts and target_parts[-1] != last:
                        continue
                loc = ((s.get("location") or {}).get("display") or "").strip()
                is_rated = s.get("ratingStatusSingles") == "Rated" or s.get("ratingStatusDoubles") == "Rated"
                has_rating = (s.get("singlesUtr") or 0) > 0 or s.get("threeMonthRating") is not None
                prog = max(s.get("ratingProgressSingles") or 0, s.get("ratingProgressDoubles") or 0)
                candidates.append({
                    "id": str(h.get("id") or "").strip(),
                    "loc": loc,
                    "is_rated": is_rated,
                    "has_rating": has_rating,
                    "prog": prog,
                })

            if not candidates:
                candidates = [{"id": str(hits[0].get("id") or "").strip(), "loc": "", "is_rated": False, "has_rating": False, "prog": 0}]

            def score_cand(c):
                sc = 0
                cloc = c["loc"].lower()
                if city and city.lower() in cloc:
                    sc += 10
                if state and state.lower() in cloc:
                    sc += 5
                if c["is_rated"]:
                    sc += 20
                elif c["has_rating"]:
                    sc += 15
                elif c["prog"] > 0:
                    sc += 10
                return sc

            candidates.sort(key=score_cand, reverse=True)

            res = {}
            for cand in candidates[:3]:
                pid = cand["id"]
                if not pid:
                    continue
                prof_url = f"https://api.utrsports.net/v1/player/{pid}/profile"
                req2 = urllib.request.Request(prof_url, headers=headers)
                with urllib.request.urlopen(req2, timeout=timeout) as r2:
                    d2 = json.loads(r2.read().decode("utf-8"))
                tm = d2.get("threeMonthRating")
                tm_disp = (d2.get("threeMonthRatingChangeDetails") or {}).get("ratingDisplay")
                raw_s = d2.get("singlesUtr")
                s_val = float(tm) if (tm is not None and float(tm) > 0) else (float(raw_s) if (raw_s is not None and float(raw_s) > 0) else None)
                s_disp = str(tm_disp) if (tm_disp and "xx" not in str(tm_disp).lower() and tm_disp != "0.00") else (f"{s_val:.2f}" if s_val else "Unrated")

                raw_d = d2.get("myUtrDoubles") or d2.get("doublesUtr")
                d_disp_raw = d2.get("doublesUtrDisplay") or d2.get("myUtrDoublesDisplay")
                d_val = float(raw_d) if (raw_d is not None and float(raw_d) > 0) else None
                d_disp = str(d_disp_raw) if (d_disp_raw and "xx" not in str(d_disp_raw).lower() and d_disp_raw != "0.00") else (f"{d_val:.2f}" if d_val else "Unrated")

                res = {
                    "utr_id": pid,
                    "singles_utr": s_val,
                    "singles_utr_display": s_disp,
                    "doubles_utr": d_val,
                    "doubles_utr_display": d_disp,
                    "singles_reliability": d2.get("ratingProgressSingles"),
                    "doubles_reliability": d2.get("ratingProgressDoubles"),
                    "profile_url": f"https://app.utrsports.net/profiles/{pid}",
                }
                if s_val is not None or d_val is not None:
                    return res

            return res
        except Exception:
            return {}

# Ensure safe UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


CLUBSPARK_GRAPHQL_URL = "https://prd-usta-kube-tournaments.clubspark.pro/graphql"
USTA_RANKINGS_API_URL = "https://www.usta.com/usta/api?type=playerRankings"
USTA_PUBLIC_SEARCH_URL = "https://services.usta.com/v1/dataexchange/profile/search/public"
USTA_API_HMAC_SECRET = b"89Wd0xPoep"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
DEFAULT_TARGET_LIST = "Boys' 12 National Standings List (combined)"
UUID_PATTERN = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


def resolve_target_list(user_arg: Optional[str], tournament_name: str = "") -> str:
    """
    Resolves the target ranking list from user argument or auto-detects from tournament name.
    Supports shortcuts like '10', '12', '14', '16', '18', 'b14', 'g14', 'boys 14', etc.
    """
    if user_arg:
        arg_clean = user_arg.strip().lower()
        shortcut_map = {
            "10": "Boys' 10 National Standings List (combined)",
            "b10": "Boys' 10 National Standings List (combined)",
            "b10s": "Boys' 10 National Standings List (combined)",
            "10u": "Boys' 10 National Standings List (combined)",
            "boys 10": "Boys' 10 National Standings List (combined)",
            "boys' 10": "Boys' 10 National Standings List (combined)",
            "g10": "Girls' 10 National Standings List (combined)",
            "g10s": "Girls' 10 National Standings List (combined)",
            "10g": "Girls' 10 National Standings List (combined)",
            "girls 10": "Girls' 10 National Standings List (combined)",
            "girls' 10": "Girls' 10 National Standings List (combined)",

            "12": "Boys' 12 National Standings List (combined)",
            "b12": "Boys' 12 National Standings List (combined)",
            "b12s": "Boys' 12 National Standings List (combined)",
            "12u": "Boys' 12 National Standings List (combined)",
            "boys 12": "Boys' 12 National Standings List (combined)",
            "boys' 12": "Boys' 12 National Standings List (combined)",
            "g12": "Girls' 12 National Standings List (combined)",
            "g12s": "Girls' 12 National Standings List (combined)",
            "12g": "Girls' 12 National Standings List (combined)",
            "girls 12": "Girls' 12 National Standings List (combined)",
            "girls' 12": "Girls' 12 National Standings List (combined)",

            "14": "Boys' 14 National Standings List (combined)",
            "b14": "Boys' 14 National Standings List (combined)",
            "b14s": "Boys' 14 National Standings List (combined)",
            "14u": "Boys' 14 National Standings List (combined)",
            "boys 14": "Boys' 14 National Standings List (combined)",
            "boys' 14": "Boys' 14 National Standings List (combined)",
            "g14": "Girls' 14 National Standings List (combined)",
            "g14s": "Girls' 14 National Standings List (combined)",
            "14g": "Girls' 14 National Standings List (combined)",
            "girls 14": "Girls' 14 National Standings List (combined)",
            "girls' 14": "Girls' 14 National Standings List (combined)",

            "16": "Boys' 16 National Standings List (combined)",
            "b16": "Boys' 16 National Standings List (combined)",
            "b16s": "Boys' 16 National Standings List (combined)",
            "16u": "Boys' 16 National Standings List (combined)",
            "boys 16": "Boys' 16 National Standings List (combined)",
            "boys' 16": "Boys' 16 National Standings List (combined)",
            "g16": "Girls' 16 National Standings List (combined)",
            "g16s": "Girls' 16 National Standings List (combined)",
            "16g": "Girls' 16 National Standings List (combined)",
            "girls 16": "Girls' 16 National Standings List (combined)",
            "girls' 16": "Girls' 16 National Standings List (combined)",

            "18": "Boys' 18 National Standings List (combined)",
            "b18": "Boys' 18 National Standings List (combined)",
            "b18s": "Boys' 18 National Standings List (combined)",
            "18u": "Boys' 18 National Standings List (combined)",
            "boys 18": "Boys' 18 National Standings List (combined)",
            "boys' 18": "Boys' 18 National Standings List (combined)",
            "g18": "Girls' 18 National Standings List (combined)",
            "g18s": "Girls' 18 National Standings List (combined)",
            "18g": "Girls' 18 National Standings List (combined)",
            "girls 18": "Girls' 18 National Standings List (combined)",
            "girls' 18": "Girls' 18 National Standings List (combined)",
        }
        if arg_clean in shortcut_map:
            return shortcut_map[arg_clean]
        return user_arg

    # Auto-detect age division from tournament name if not explicitly specified
    if tournament_name:
        m = re.search(r'\b(10|12|14|16|18)\s*(?:s|\'s|u|\s*&\s*under|\s*and\s*under)?\b', tournament_name, re.I)
        if m:
            age = m.group(1)
            is_girls_only = bool(
                re.search(r'\bgirls?\b|\bg(10|12|14|16|18)\b', tournament_name, re.I)
                and not re.search(r'\bboys?\b|\bb/g\b|\bg/b\b', tournament_name, re.I)
            )
            gender = "Girls'" if is_girls_only else "Boys'"
            return f"{gender} {age} National Standings List (combined)"

    return DEFAULT_TARGET_LIST


def get_event_target_list(event: Dict[str, Any]) -> str:
    """Derives the official National Standings target list from an event dictionary."""
    div = (event or {}).get("division") or {}
    gender_raw = (div.get("gender") or "BOYS").upper()
    gender = "Girls'" if "GIRL" in gender_raw else "Boys'"
    age_obj = div.get("ageCategory") or {}
    max_age = age_obj.get("maximumAge")
    if not max_age:
        disp = div.get("displayString") or ""
        m = re.search(r'\b(10|12|14|16|18)\b', disp)
        max_age = m.group(1) if m else "12"
    return f"{gender} {max_age} National Standings List (combined)"


def match_division_events(events: List[Dict[str, Any]], div_arg: str) -> List[Dict[str, Any]]:
    """Filters events matching a division/event argument (e.g. '12', '14', 'b14', 'g12', 'girls 14')."""
    arg = div_arg.strip().lower()
    m_age = re.search(r'(?:^|[^\d])(10|12|14|16|18)(?:[^\d]|$)', arg)
    target_age = int(m_age.group(1)) if m_age else None

    is_girls = bool(re.search(r'\bgirls?\b|(?:^|[^a-z])g(?:10|12|14|16|18|\b)', arg))
    is_boys = bool(re.search(r'\bboys?\b|(?:^|[^a-z])b(?:10|12|14|16|18|\b)', arg))

    matched = []
    for ev in events:
        div = ev.get("division") or {}
        ev_gender = (div.get("gender") or "").upper()
        ev_age = (div.get("ageCategory") or {}).get("maximumAge")
        disp = (div.get("displayString") or "").lower()

        if target_age and ev_age != target_age:
            if str(target_age) not in disp:
                continue

        if is_girls and "GIRL" not in ev_gender and "girl" not in disp:
            continue
        if is_boys and "BOY" not in ev_gender and "boy" not in disp:
            continue

        matched.append(ev)

    return matched


def extract_tournament_id(url_or_id: str) -> str:
    """
    Extracts a tournament UUID from a full URL, validates an existing UUID,
    or automatically resolves a USTA Sanction Tournament ID (e.g. '26-17452') via search.
    """
    clean_input = url_or_id.strip()
    match = UUID_PATTERN.search(clean_input)
    if match:
        return match.group(0).upper()

    # Search via USTA Unified Search API for sanction codes (e.g. 26-17452)
    try:
        import urllib.parse
        encoded = urllib.parse.quote(clean_input)
        search_url = f"https://prd-usta-kube.clubspark.pro/unified-search-api/api/Search/tournaments/TextQuery?indexSchema=tournament&text={encoded}"
        req = urllib.request.Request(
            search_url,
            headers={"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("items") or []
            if items and "id" in items[0]:
                return items[0]["id"].upper()
    except Exception:
        pass

    raise ValueError(f"Could not find tournament for input: '{url_or_id}'. Provide a tournament URL, UUID, or Sanction ID (e.g. 26-17452).")


def fetch_tournament_details(tournament_id: str, timeout: int = 15) -> Dict[str, Any]:
    """Fetches tournament details (name, venue, sanction status, identification code, and event selection config) via Clubspark GraphQL."""
    tournament_id = extract_tournament_id(tournament_id)
    query = """
    query GetTournament($id: UUID!, $previewMode: Boolean) {
      publishedTournament(id: $id, previewMode: $previewMode) {
        id
        identificationCode
        name
        sanctionStatus
        isPublished
        organisation {
          id
          name
          urlSegment
        }
        events {
          id
          division {
            gender
            eventType
            displayString
            ageCategory {
              maximumAge
              minimumAge
              type
            }
          }
          level {
            name
            category
          }
          formatConfiguration {
            entriesLimit
            selectionProcess
          }
          selectionsFinalised
          selectionsPublished
          registrations {
            id
            createdAt
            registrationDate
            selectionIndex
            selectionStatus
            status
            player {
              name
              ustaId
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"id": tournament_id, "previewMode": False}}).encode("utf-8")
    req = urllib.request.Request(
        CLUBSPARK_GRAPHQL_URL,
        data=payload,
        headers={"User-Agent": DEFAULT_USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("data", {}).get("publishedTournament") or {}
    except Exception as exc:
        return {"id": tournament_id, "name": f"Tournament {tournament_id}", "error": str(exc)}


def get_official_tournament_url(tournament: Dict[str, Any], source_url: Optional[str] = None) -> str:
    """
    Returns the official USTA tournament URL: prefers the exact URL passed by the user,
    otherwise builds the official playtennis.usta.com URL from organisation.urlSegment and tournament UUID.
    """
    raw_src = (source_url or (tournament or {}).get("source_url") or "").strip()
    if raw_src.lower().startswith(("http://", "https://")):
        return raw_src

    t_id = ((tournament or {}).get("id") or "").strip()
    if not t_id:
        return ""

    org = (tournament or {}).get("organisation") or {}
    slug = (org.get("urlSegment") or "").strip().strip("/")
    if slug:
        return f"https://playtennis.usta.com/Competitions/{slug}/Tournaments/players/{t_id}"
    return f"https://playtennis.usta.com/Tournaments/overview/{t_id}"


def is_fcfs_tournament(tournament: Dict[str, Any]) -> bool:
    """Returns True if any event in the tournament uses First Come, First Served selection."""
    if not tournament:
        return False
    for ev in tournament.get("events") or []:
        fmt = ev.get("formatConfiguration") or {}
        if fmt.get("selectionProcess") == "FIRST_COME_FIRST_SERVED":
            return True
    return False


def format_fcfs_timestamp(iso_str: Optional[str]) -> str:
    """Formats an ISO-8601 UTC registration timestamp into a concise readable string (YYYY-MM-DD HH:MM UTC)."""
    if not iso_str:
        return "-"
    s = str(iso_str).strip()
    if "T" in s:
        date_part, time_part = s.split("T", 1)
        hh_mm = time_part[:5]
        return f"{date_part} {hh_mm} UTC"
    return s


def enrich_fcfs_players(tournament: Dict[str, Any], players: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    For First Come, First Served (FIRST_COME_FIRST_SERVED) tournaments only:
    Computes each player's chronological registration order, timestamp, and selection/alternate status per event.
    """
    if not is_fcfs_tournament(tournament) or not players:
        return players

    # Build per-event lookup maps from event registrations
    fcfs_by_event_and_uaid: Dict[str, Dict[str, Dict[str, Any]]] = {}
    fcfs_by_event_and_name: Dict[str, Dict[str, Dict[str, Any]]] = {}

    for ev in tournament.get("events") or []:
        fmt = ev.get("formatConfiguration") or {}
        if fmt.get("selectionProcess") != "FIRST_COME_FIRST_SERVED":
            continue
        eid = ev.get("id")
        if not eid:
            continue

        entries_limit = fmt.get("entriesLimit")
        raw_regs = ev.get("registrations") or []
        active_regs = [
            r for r in raw_regs
            if isinstance(r, dict) and (r.get("status") or "REGISTERED") == "REGISTERED"
        ]
        active_regs.sort(key=lambda r: r.get("registrationDate") or r.get("createdAt") or "")

        uaid_map: Dict[str, Dict[str, Any]] = {}
        name_map: Dict[str, Dict[str, Any]] = {}

        for order_idx, reg in enumerate(active_regs, 1):
            reg_date = reg.get("registrationDate") or reg.get("createdAt") or ""
            sel_status = reg.get("selectionStatus")
            sel_index = reg.get("selectionIndex")

            if entries_limit:
                is_selected = bool(order_idx <= entries_limit or sel_status == "SELECTED")
                if is_selected:
                    alt_num = None
                    status_label = f"In (#{order_idx}/{entries_limit})"
                else:
                    alt_num = order_idx - entries_limit
                    status_label = f"Alt #{alt_num} (#{order_idx}/{entries_limit})"
            else:
                is_selected = bool(sel_status != "UNSELECTED")
                alt_num = None
                status_label = f"#{order_idx}"

            info = {
                "order": order_idx,
                "entries_limit": entries_limit,
                "registration_date": reg_date,
                "registration_display": format_fcfs_timestamp(reg_date),
                "selection_status": sel_status,
                "selection_index": sel_index,
                "is_selected": is_selected,
                "alternate_number": alt_num,
                "status_label": status_label,
            }

            p_obj = reg.get("player") or {}
            p_uaid = str(p_obj.get("ustaId") or "").strip()
            p_name = (p_obj.get("name") or "").strip().lower()
            if p_uaid:
                uaid_map[p_uaid] = info
            if p_name:
                name_map[p_name] = info

        fcfs_by_event_and_uaid[eid] = uaid_map
        fcfs_by_event_and_name[eid] = name_map

    fcfs_event_meta: Dict[str, Dict[str, Any]] = {}
    for ev in tournament.get("events") or []:
        fmt = ev.get("formatConfiguration") or {}
        if fmt.get("selectionProcess") == "FIRST_COME_FIRST_SERVED" and ev.get("id"):
            raw_regs = ev.get("registrations") or []
            active_cnt = sum(
                1 for r in raw_regs
                if isinstance(r, dict) and (r.get("status") or "REGISTERED") == "REGISTERED"
            )
            fcfs_event_meta[ev["id"]] = {
                "active_count": active_cnt,
                "entries_limit": fmt.get("entriesLimit"),
            }

    enriched = []
    for p in players:
        p_copy = dict(p)
        uid = str(p_copy.get("usta_id") or "").strip()
        pname = (p_copy.get("name") or "").strip().lower()
        p_eids = p_copy.get("event_ids") or [e.get("id") for e in (p_copy.get("events") or []) if e.get("id")]

        by_event: Dict[str, Dict[str, Any]] = dict(p_copy.get("fcfs_by_event") or {})
        for eid in p_eids:
            if eid in fcfs_by_event_and_uaid:
                matched_info = None
                if uid and uid in fcfs_by_event_and_uaid[eid]:
                    matched_info = fcfs_by_event_and_uaid[eid][uid]
                elif pname and pname in fcfs_by_event_and_name[eid]:
                    matched_info = fcfs_by_event_and_name[eid][pname]
                elif p_copy.get("is_what_if") and eid in fcfs_event_meta:
                    meta = fcfs_event_meta[eid]
                    hyp_order = meta["active_count"] + 1
                    lim = meta["entries_limit"]
                    if lim:
                        hyp_sel = hyp_order <= lim
                        hyp_alt = None if hyp_sel else (hyp_order - lim)
                        hyp_lbl = f"What-If: In (#{hyp_order}/{lim})" if hyp_sel else f"What-If: Alt #{hyp_alt} (#{hyp_order}/{lim})"
                    else:
                        hyp_sel = True
                        hyp_alt = None
                        hyp_lbl = f"What-If: #{hyp_order}"
                    matched_info = {
                        "order": hyp_order,
                        "entries_limit": lim,
                        "registration_date": "9999-12-31T23:59:59Z",
                        "registration_display": "Not Registered",
                        "selection_status": "WHAT_IF",
                        "selection_index": None,
                        "is_selected": hyp_sel,
                        "alternate_number": hyp_alt,
                        "status_label": hyp_lbl,
                    }
                if matched_info:
                    by_event[eid] = matched_info

        p_copy["fcfs_by_event"] = by_event
        if by_event:
            first_eid = next(iter(by_event))
            primary = by_event[first_eid]
            p_copy["fcfs_order"] = primary["order"]
            p_copy["fcfs_limit"] = primary["entries_limit"]
            p_copy["fcfs_registration_date"] = primary["registration_date"]
            p_copy["fcfs_registration_display"] = primary["registration_display"]
            p_copy["fcfs_selection_status"] = primary["selection_status"]
            p_copy["fcfs_is_selected"] = primary["is_selected"]
            p_copy["fcfs_alternate_number"] = primary["alternate_number"]
            p_copy["fcfs_status_label"] = primary["status_label"]

        enriched.append(p_copy)

    return enriched


def fetch_tournament_players(tournament_id: str, timeout: int = 15) -> List[Dict[str, Any]]:
    """Fetches all registered players for a tournament with pagination and event associations."""
    tournament_id = extract_tournament_id(tournament_id)
    query = """
    query GetPlayers($id: UUID!, $queryParameters: QueryParametersPaged!) {
      paginatedPublicTournamentRegistrations(tournamentId: $id, queryParameters: $queryParameters) {
        totalItems
        items {
          firstName: playerFirstName
          gender: playerGender
          lastName: playerLastName
          city: playerCity
          state: playerState
          playerName
          playerId {
            key
            value
          }
          playerCustomIds {
            key
            value
          }
          events {
            id
            division {
              displayString
              gender
              eventType
              ageCategory {
                maximumAge
              }
            }
          }
        }
      }
    }
    """
    all_players = []
    offset = 0
    limit = 100
    headers = {"User-Agent": DEFAULT_USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"}

    while True:
        payload = json.dumps({
            "query": query,
            "variables": {"id": tournament_id, "queryParameters": {"offset": offset, "limit": limit}}
        }).encode("utf-8")
        req = urllib.request.Request(CLUBSPARK_GRAPHQL_URL, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        result = data.get("data", {}).get("paginatedPublicTournamentRegistrations") or {}
        total = result.get("totalItems", 0)
        items = result.get("items") or []

        for item in items:
            custom_ids = {
                entry.get("key"): entry.get("value")
                for entry in item.get("playerCustomIds", [])
                if isinstance(entry, dict) and entry.get("key")
            }
            usta_id = custom_ids.get("ustaId")
            p_events = item.get("events") or []
            event_ids = [e.get("id") for e in p_events if e.get("id")]
            event_names = [e.get("division", {}).get("displayString") for e in p_events if e.get("division", {}).get("displayString")]
            all_players.append({
                "name": item.get("playerName") or f"{item.get('firstName', '')} {item.get('lastName', '')}".strip(),
                "city": item.get("city", ""),
                "state": item.get("state", ""),
                "gender": item.get("gender", ""),
                "usta_id": usta_id,
                "event_ids": event_ids,
                "event_names": event_names,
                "events": p_events,
            })

        offset += limit
        if offset >= total or not items:
            break

    return all_players


def fetch_player_rankings(uaid: str, timeout: int = 12) -> List[Dict[str, Any]]:
    """Fetches all official ranking lists for a player UAID using HMAC-SHA256 signature."""
    if not uaid:
        return []

    payload_str = json.dumps({"selection": {"uaid": str(uaid)}}, separators=(",", ":"))
    hash_sig = hmac.new(USTA_API_HMAC_SECRET, payload_str.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Hash": hash_sig,
        "Referer": f"https://www.usta.com/en/home/play/player-search/profile.html#uaid={uaid}&tab=rankings",
    }
    req = urllib.request.Request(USTA_RANKINGS_API_URL, data=payload_str.encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("player", {}).get("rankings") or []
    except Exception:
        return []


def lookup_usta_profile(query_or_uaid: str, timeout: int = 10) -> List[Dict[str, Any]]:
    """
    Searches USTA's public profile directory by numeric UAID or player name.
    Returns matching player profiles with name, uaid, city, state, section, and district.
    """
    clean = query_or_uaid.strip()
    if not clean:
        return []

    headers = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.usta.com",
        "Referer": "https://www.usta.com/en/home/play/player-search.html",
    }

    if clean.isdigit():
        payload: Dict[str, Any] = {"selection": {"uaid": clean}}
    else:
        if "," in clean:
            last_part, first_part = [p.strip() for p in clean.split(",", 1)]
            name_obj = {"fname": first_part, "lname": last_part} if first_part else {"lname": last_part}
        else:
            parts = clean.split()
            if len(parts) > 1:
                name_obj = {"fname": parts[0], "lname": " ".join(parts[1:])}
            else:
                name_obj = {"lname": parts[0]}
        payload = {
            "selection": {"name": name_obj},
            "pagination": {"pageSize": 20, "currentPage": 1},
        }

    req = urllib.request.Request(
        USTA_PUBLIC_SEARCH_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("data") or []
            results = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                sec_name = item.get("section", {}).get("name") if isinstance(item.get("section"), dict) else ""
                dist_name = item.get("district", {}).get("name") if isinstance(item.get("district"), dict) else ""
                results.append({
                    "name": (item.get("name") or "").strip(),
                    "uaid": str(item.get("uaid") or "").strip(),
                    "city": (item.get("city") or "").strip(),
                    "state": (item.get("state") or "").strip(),
                    "section": sec_name or "",
                    "district": dist_name or "",
                })
            return results
    except Exception:
        return []


def resolve_what_if_player(query_or_uaid: str, fetch_utr: bool = True) -> Optional[Dict[str, Any]]:
    """
    Resolves an unregistered ('What-If') player by name or USTA ID, fetching their
    official USTA rankings, hometown, inferred gender, and optional UTR rating.
    """
    clean = query_or_uaid.strip()
    if not clean:
        return None

    matches = lookup_usta_profile(clean)
    selected: Optional[Dict[str, Any]] = None
    rankings: List[Dict[str, Any]] = []

    if matches:
        if len(matches) == 1:
            selected = matches[0]
            rankings = fetch_player_rankings(selected["uaid"]) if selected.get("uaid") else []
        else:
            target_lower = clean.lower()

            def _prelim_score(c: Dict[str, Any]) -> int:
                sc = 0
                if (c.get("name") or "").strip().lower() == target_lower:
                    sc += 20
                dist = (c.get("district") or "").lower()
                sec = (c.get("section") or "").lower()
                st = (c.get("state") or "").upper()
                if "philadelphia" in dist:
                    sc += 8
                if "middle states" in sec or "eastern" in sec:
                    sc += 5
                if st in ("PA", "NJ", "DE", "NY"):
                    sc += 3
                return sc

            candidates = sorted(matches, key=_prelim_score, reverse=True)
            best_total = -1
            for cand in candidates[:4]:
                cid = cand.get("uaid") or ""
                c_ranks = fetch_player_rankings(cid) if cid else []
                total_sc = _prelim_score(cand)
                if any((r.get("playerType") or "").upper() == "JUNIOR" for r in c_ranks):
                    total_sc += 25
                elif c_ranks:
                    total_sc += 10
                if total_sc > best_total:
                    best_total = total_sc
                    selected = cand
                    rankings = c_ranks
    elif clean.isdigit():
        rankings = fetch_player_rankings(clean)
        if rankings:
            r0 = rankings[0]
            selected = {
                "name": f"Player {clean}",
                "uaid": clean,
                "city": "",
                "state": r0.get("state") or "",
                "section": r0.get("section") or "",
                "district": r0.get("district") or "",
            }

    if not selected:
        return None

    # Infer gender from ranking records
    f_count = sum(1 for r in rankings if (r.get("rankListGender") or "").upper() in ("F", "W", "G"))
    m_count = sum(1 for r in rankings if (r.get("rankListGender") or "").upper() in ("M", "B"))
    if f_count > m_count:
        gender = "FEMALE"
    elif m_count > 0:
        gender = "MALE"
    else:
        gender = ""

    pname = selected.get("name") or clean
    city = selected.get("city") or ""
    state = selected.get("state") or ""
    utr_data = get_player_utr(pname, city=city, state=state) if fetch_utr else {}

    if not gender and utr_data.get("gender"):
        ug = str(utr_data.get("gender")).upper()
        if ug.startswith("F"):
            gender = "FEMALE"
        elif ug.startswith("M"):
            gender = "MALE"

    return {
        "name": pname,
        "city": city,
        "state": state,
        "gender": gender,
        "usta_id": selected.get("uaid") or "",
        "event_ids": [],
        "event_names": [],
        "events": [],
        "rankings": rankings,
        "utr": utr_data,
        "is_what_if": True,
    }


DEFAULT_WHAT_IF_PLAYER = "Noah Rao"


def inject_what_if_players(
    tournament: Dict[str, Any],
    players: List[Dict[str, Any]],
    what_if_players: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Associates unregistered ('What-If') players with compatible tournament division(s)
    and appends them to the roster unless they are already registered.
    """
    if not what_if_players:
        return players

    existing_uaids = {
        str(p.get("usta_id") or "").strip()
        for p in players
        if p.get("usta_id") and not p.get("is_what_if")
    }
    existing_names = {
        " ".join(sorted(filter(None, re.split(r"[\s,]+", (p.get("name") or "").strip().lower()))))
        for p in players
        if p.get("name") and not p.get("is_what_if")
    }

    events_raw = (tournament or {}).get("events") or []
    combined = list(players)

    for wp in what_if_players:
        if not wp:
            continue
        w_uid = str(wp.get("usta_id") or "").strip()
        w_norm_name = " ".join(sorted(filter(None, re.split(r"[\s,]+", (wp.get("name") or "").strip().lower()))))

        if (w_uid and w_uid in existing_uaids) or (w_norm_name and w_norm_name in existing_names):
            print(f"ℹ️  '{wp.get('name')}' (ID: {w_uid or 'N/A'}) is already officially registered in this tournament.")
            continue

        p_copy = dict(wp)
        p_copy["is_what_if"] = True
        w_gender = (p_copy.get("gender") or "").upper()

        compat_events = []
        for ev in events_raw:
            div = ev.get("division") or {}
            ev_gen = (div.get("gender") or "").upper()
            if w_gender == "MALE" and ("GIRL" in ev_gen or ev_gen == "FEMALE" or ev_gen == "WOMEN"):
                continue
            if w_gender == "FEMALE" and ("BOY" in ev_gen or ev_gen == "MALE" or ev_gen == "MEN"):
                continue
            compat_events.append(ev)

        if not compat_events and events_raw:
            compat_events = list(events_raw)

        # Prefer SINGLES events when both singles and doubles exist
        singles_events = [
            ev for ev in compat_events
            if ((ev.get("division") or {}).get("eventType") or "").upper() == "SINGLES"
        ]
        chosen_events = singles_events if singles_events else compat_events

        p_copy["events"] = chosen_events
        p_copy["event_ids"] = [ev.get("id") for ev in chosen_events if ev.get("id")]
        p_copy["event_names"] = [
            (ev.get("division") or {}).get("displayString")
            for ev in chosen_events
            if (ev.get("division") or {}).get("displayString")
        ]
        combined.append(p_copy)

    return combined


def fetch_tournament_roster_with_rankings(
    tournament_id: str,
    max_workers: int = 8,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    fetch_utr: bool = True,
) -> Dict[str, Any]:
    """Fetches tournament details, all registered players, and concurrently fetches rankings and UTRs."""
    t_id = extract_tournament_id(tournament_id)
    details = fetch_tournament_details(t_id)
    players = fetch_tournament_players(t_id)

    total_players = len(players)
    completed_count = 0

    if total_players == 0:
        return {"tournament": details, "players": []}

    def _worker(player_dict: Dict[str, Any]) -> Dict[str, Any]:
        p = dict(player_dict)
        uid = p.get("usta_id")
        p["rankings"] = fetch_player_rankings(uid) if uid else []
        if fetch_utr:
            p["utr"] = get_player_utr(p.get("name", ""), city=p.get("city"), state=p.get("state"))
        else:
            p["utr"] = {}
        return p

    enriched_players = []
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_player = {executor.submit(_worker, p): p for p in players}
        for future in as_completed(future_to_player):
            p_res = future.result()
            enriched_players.append(p_res)
            completed_count += 1
            if on_progress:
                on_progress(completed_count, total_players, p_res.get("name", ""))

    if is_fcfs_tournament(details):
        enriched_players = enrich_fcfs_players(details, enriched_players)

    return {"tournament": details, "players": enriched_players}


def process_player_rankings(
    players: List[Dict[str, Any]],
    target_list_name: Optional[str] = None,
    tracked_players: Optional[Set[str]] = None,
) -> List[Dict[str, Any]]:
    """Filters player data specifically for the target standings list and sorts by rank."""
    processed = []
    global_target = target_list_name.strip().lower() if target_list_name else None

    for p in players:
        p_copy = dict(p)
        rankings = p.get("rankings") or []

        if global_target:
            p_target = target_list_name
            target_lower = global_target
        else:
            p_events = p.get("events") or []
            p_target = get_event_target_list(p_events[0]) if p_events else DEFAULT_TARGET_LIST
            target_lower = p_target.strip().lower()

        p_copy["target_list"] = p_target

        matched = None
        for r in rankings:
            label = (r.get("displayLabel") or "").strip().lower()
            if target_lower in label or label in target_lower:
                matched = r
                break

        if matched:
            rank_obj = matched.get("rank") or {}
            rec_obj = matched.get("record") or {}
            p_copy["has_target_rank"] = True
            p_copy["national_rank"] = rank_obj.get("national")
            p_copy["section_rank"] = rank_obj.get("section")
            p_copy["district_rank"] = rank_obj.get("district")
            p_copy["points"] = matched.get("points")
            p_copy["wins"] = rec_obj.get("win", 0)
            p_copy["losses"] = rec_obj.get("loss", 0)
            p_copy["section"] = matched.get("section") or ""
            p_copy["district"] = matched.get("district") or ""
            p_copy["trend"] = matched.get("trendDirection") or "no change"
        else:
            p_copy["has_target_rank"] = False
            p_copy["national_rank"] = None
            p_copy["section_rank"] = None
            p_copy["district_rank"] = None
            p_copy["points"] = None
            p_copy["wins"] = 0
            p_copy["losses"] = 0
            p_copy["section"] = ""
            p_copy["district"] = ""
            p_copy["trend"] = "none"

        # UTR data
        utr_info = p.get("utr") or {}
        p_copy["utr_singles"] = utr_info.get("singles_utr")
        p_copy["utr_doubles"] = utr_info.get("doubles_utr")
        p_copy["utr_singles_display"] = utr_info.get("singles_utr_display") or "-"
        p_copy["utr_doubles_display"] = utr_info.get("doubles_utr_display") or "-"
        p_copy["utr_singles_reliability"] = utr_info.get("singles_reliability")
        p_copy["utr_doubles_reliability"] = utr_info.get("doubles_reliability")
        p_copy["utr_profile_url"] = utr_info.get("profile_url")

        uaid = p.get("usta_id")
        p_copy["profile_url"] = (
            f"https://www.usta.com/en/home/play/player-search/profile.html#uaid={uaid}&tab=rankings" if uaid else None
        )
        p_copy["is_what_if"] = bool(p.get("is_what_if"))
        p_copy["is_tracked"] = is_player_tracked(p_copy, tracked_players or set())
        processed.append(p_copy)

    processed.sort(key=lambda x: (0 if (x["national_rank"] is not None) else 1, x["national_rank"] or 999999, x["name"].lower()))
    return processed


def generate_html(
    tournament: Dict[str, Any],
    players: List[Dict[str, Any]],
    target_list: Optional[str] = None,
    tracked_players: Optional[Set[str]] = None,
    source_url: Optional[str] = None,
) -> str:
    """Creates a standalone, interactive HTML dashboard with multi-division support."""
    is_fcfs = is_fcfs_tournament(tournament)
    if is_fcfs:
        players = enrich_fcfs_players(tournament, players)

    processed = process_player_rankings(players, target_list, tracked_players=tracked_players)
    total_players = len(processed)
    what_if_count = sum(1 for p in processed if p.get("is_what_if"))
    has_what_if = what_if_count > 0
    reg_players_count = total_players - what_if_count
    ranked = [p for p in processed if p["has_target_rank"]]
    best_rank = min((p["national_rank"] for p in ranked if p["national_rank"]), default="N/A")
    tracked_count = sum(1 for p in processed if p.get("is_tracked"))
    fcfs_in_count = sum(1 for p in processed if p.get("fcfs_is_selected") is True) if is_fcfs else 0
    fcfs_alt_count = sum(1 for p in processed if p.get("fcfs_is_selected") is False) if is_fcfs else 0
    t_name = tournament.get("name") or f"Tournament {tournament.get('id', '')}"
    t_org = tournament.get("organisation", {}).get("name") or "USTA Tournament"
    t_id = tournament.get("id", "")
    t_code = tournament.get("identificationCode") or ""
    official_url = get_official_tournament_url(tournament, source_url=source_url)
    official_url_esc = html_lib.escape(official_url, quote=True)

    events_raw = tournament.get("events") or []
    event_list = []
    fcfs_limits = []
    for ev in events_raw:
        eid = ev.get("id")
        edisp = (ev.get("division") or {}).get("displayString") or f"Event {eid[:8]}"
        ev_target = get_event_target_list(ev)
        ev_reg_count = sum(1 for p in processed if eid in p.get("event_ids", []) and not p.get("is_what_if"))
        ev_wi_count = sum(1 for p in processed if eid in p.get("event_ids", []) and p.get("is_what_if"))
        p_count = ev_reg_count + ev_wi_count
        fmt = ev.get("formatConfiguration") or {}
        sel_proc = fmt.get("selectionProcess") or ""
        ev_is_fcfs = sel_proc == "FIRST_COME_FIRST_SERVED"
        ev_limit = fmt.get("entriesLimit")
        if ev_is_fcfs and ev_limit:
            fcfs_limits.append(ev_limit)
        event_list.append({
            "id": eid,
            "name": edisp,
            "targetList": ev_target,
            "playerCount": p_count,
            "regCount": ev_reg_count,
            "whatIfCount": ev_wi_count,
            "selectionProcess": sel_proc,
            "isFcfs": ev_is_fcfs,
            "entriesLimit": ev_limit,
        })

    # Strip verbose raw event registrations from embedded tournament object to keep HTML lean
    tournament_clean = dict(tournament)
    if "events" in tournament_clean and isinstance(tournament_clean["events"], list):
        tournament_clean["events"] = [
            {k: v for k, v in ev.items() if k != "registrations"}
            for ev in tournament_clean["events"]
        ]

    client_json = json.dumps({
        "tournament": tournament_clean,
        "isFcfs": is_fcfs,
        "hasWhatIf": has_what_if,
        "targetList": target_list,
        "events": event_list,
        "players": processed
    }, indent=2)

    has_multi_events = len(event_list) > 1
    fcfs_cap_str = f" (First {fcfs_limits[0]} per division)" if fcfs_limits and len(set(fcfs_limits)) == 1 else ""
    fcfs_header_badge = (
        f' <span class="badge badge-fcfs-header" title="Selection Process: First Come, First Served">⚡ First Come, First Served{fcfs_cap_str}</span>'
        if is_fcfs else ""
    )
    what_if_header_badge = (
        f' <span class="badge badge-whatif-header" title="Includes hypothetical unregistered player(s)">🔮 +{what_if_count} What-If Simulated</span>'
        if has_what_if else ""
    )
    fcfs_stat_card = (
        f'<div class="stat" id="statFcfsBox"><div class="stat-lbl">FCFS Selection</div>'
        f'<div class="stat-val" id="statFcfs" style="color: #16a34a;">{fcfs_in_count} In / {fcfs_alt_count} Alt</div></div>'
        if is_fcfs else ""
    )
    fcfs_filter_options = (
        f'<option value="fcfs_in" id="optFcfsIn">✅ FCFS In ({fcfs_in_count})</option>'
        f'<option value="fcfs_alt" id="optFcfsAlt">⏳ FCFS Alternates ({fcfs_alt_count})</option>'
        if is_fcfs else ""
    )
    what_if_filter_option = (
        f'<option value="what_if" id="optWhatIf">🔮 What-If Only ({what_if_count})</option>'
        if has_what_if else ""
    )
    what_if_toggle_btn = (
        f'<button type="button" id="btnToggleWhatIf" class="btn-whatif active" onclick="toggleWhatIf()">🔮 What-If Included ({what_if_count})</button>'
        if has_what_if else ""
    )
    fcfs_table_headers = (
        '<th id="thFcfsStatus" onclick="sortT(\'fcfs_order\', this)">FCFS Status</th>'
        '<th id="thFcfsDate" onclick="sortT(\'fcfs_date\', this)">Registered (UTC)</th>'
        if is_fcfs else ""
    )
    init_total_html = (
        f'{reg_players_count} <span style="font-size:0.95rem;font-weight:600;color:#7c3aed;">(+{what_if_count} What-If)</span>'
        if has_what_if else str(total_players)
    )
    title_html = (
        f'<a href="{official_url_esc}" target="_blank" rel="noopener noreferrer" class="title-link" title="Open official USTA tournament page">{t_name} ↗</a>'
        if official_url else t_name
    )
    official_btn_html = (
        f'<a href="{official_url_esc}" target="_blank" rel="noopener noreferrer" class="btn-usta-link">🔗 Official USTA Page ↗</a>'
        if official_url else ""
    )
    official_sub_html = (
        f'<span>•</span> <span>🔗 <a href="{official_url_esc}" target="_blank" rel="noopener noreferrer" class="sub-link">{official_url_esc}</a></span>'
        if official_url else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{t_name} - Player Rankings</title>
    <style>
        :root {{ --primary: #0284c7; --primary-dark: #0369a1; --bg: #f8fafc; --card: #ffffff; --border: #e2e8f0; --text: #1e293b; --muted: #64748b; }}
        * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
        body {{ background: var(--bg); color: var(--text); padding: 24px; }}
        .container {{ max-width: 1250px; margin: 0 auto; }}
        header {{ background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%); color: white; padding: 30px; border-radius: 14px; margin-bottom: 20px; }}
        .header-top {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
        h1 {{ font-size: 1.8rem; margin: 8px 0; }}
        .title-link {{ color: white; text-decoration: none; }}
        .title-link:hover {{ color: #38bdf8; text-decoration: underline; }}
        .btn-usta-link {{ display: inline-flex; align-items: center; gap: 6px; padding: 7px 14px; border-radius: 8px; background: rgba(56, 189, 248, 0.16); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.45); font-size: 0.85rem; font-weight: 600; text-decoration: none; transition: all 0.15s ease; }}
        .btn-usta-link:hover {{ background: rgba(56, 189, 248, 0.28); color: #ffffff; border-color: #7dd3fc; }}
        .sub {{ color: #94a3b8; font-size: 0.95rem; display: flex; gap: 14px; flex-wrap: wrap; align-items: center; }}
        .sub-link {{ color: #7dd3fc; text-decoration: none; word-break: break-all; }}
        .sub-link:hover {{ color: #bae6fd; text-decoration: underline; }}
        .badge {{ display: inline-flex; padding: 3px 8px; border-radius: 9999px; font-size: 0.75rem; font-weight: 600; text-transform: uppercase; }}
        .badge-court {{ background: rgba(34,197,94,0.2); color: #4ade80; border: 1px solid rgba(34,197,94,0.4); }}
        .badge-fcfs-header {{ background: rgba(250,204,21,0.18); color: #fde047; border: 1px solid rgba(250,204,21,0.45); margin-left: 6px; }}
        .badge-whatif-header {{ background: rgba(192,132,252,0.22); color: #e9d5ff; border: 1px solid rgba(192,132,252,0.5); margin-left: 6px; }}
        .badge-fcfs-in {{ background: #dcfce7; color: #15803d; border: 1px solid #86efac; font-weight: 700; text-transform: none; }}
        .badge-fcfs-alt {{ background: #fef3c7; color: #b45309; border: 1px solid #fde68a; font-weight: 700; text-transform: none; }}
        .badge-what-if {{ background: #f3e8ff; color: #7e22ce; border: 1px solid #d8b4fe; font-weight: 700; text-transform: none; margin-left: 6px; }}
        .badge-section {{ background: #fef3c7; color: #92400e; border: 1px solid #fde68a; }}
        .badge-unranked {{ background: #f1f5f9; color: #64748b; }}
        .badge-utr {{ background: #e0f2fe; color: #0369a1; border: 1px solid #bae6fd; font-weight: 700; }}
        .badge-event {{ background: #ede9fe; color: #6d28d9; border: 1px solid #ddd6fe; font-size: 0.75rem; font-weight: 600; }}
        .tracked-star {{ display: inline-block; margin-right: 5px; font-size: 1.05rem; vertical-align: middle; }}
        tr.row-tracked {{ background-color: rgba(254, 243, 199, 0.28) !important; }}
        tr.row-tracked td {{ border-top: 2.5px solid #d97706 !important; border-bottom: 2.5px solid #d97706 !important; }}
        tr.row-tracked td:first-child {{ border-left: 2.5px solid #d97706 !important; }}
        tr.row-tracked td:last-child {{ border-right: 2.5px solid #d97706 !important; }}
        tr.row-tracked:hover td {{ background-color: rgba(254, 243, 199, 0.5) !important; }}
        tr.row-what-if {{ background-color: rgba(243, 232, 255, 0.45) !important; }}
        tr.row-what-if td {{ border-top: 2px dashed #7c3aed !important; border-bottom: 2px dashed #7c3aed !important; }}
        tr.row-what-if td:first-child {{ border-left: 3.5px solid #7c3aed !important; }}
        tr.row-what-if td:last-child {{ border-right: 2px dashed #7c3aed !important; }}
        tr.row-what-if:hover td {{ background-color: rgba(243, 232, 255, 0.72) !important; }}
        .what-if-banner {{ background: linear-gradient(135deg, #faf5ff 0%, #f3e8ff 100%); border: 1.5px solid #c084fc; border-left: 5px solid #7c3aed; border-radius: 10px; padding: 14px 18px; margin-bottom: 18px; color: #3b0764; font-size: 0.92rem; line-height: 1.6; }}
        .banner {{ margin-top: 14px; background: rgba(255,255,255,0.08); border-left: 4px solid #38bdf8; padding: 10px 14px; border-radius: 6px; font-size: 0.95rem; }}
        .tabs-container {{ margin-bottom: 18px; overflow-x: auto; }}
        .tabs {{ display: flex; gap: 8px; flex-wrap: wrap; }}
        .tab-btn {{ padding: 8px 16px; border-radius: 8px; border: 1.5px solid var(--border); background: var(--card); color: var(--text); font-weight: 600; font-size: 0.9rem; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; transition: all 0.15s ease; }}
        .tab-btn:hover {{ background: #f1f5f9; border-color: #cbd5e1; }}
        .tab-btn.active {{ background: var(--primary); color: white; border-color: var(--primary-dark); box-shadow: 0 2px 5px rgba(2, 132, 199, 0.3); }}
        .tab-badge {{ display: inline-block; padding: 2px 7px; font-size: 0.75rem; border-radius: 9999px; background: rgba(0,0,0,0.07); color: var(--muted); }}
        .tab-btn.active .tab-badge {{ background: rgba(255,255,255,0.25); color: white; }}
        .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px; margin-bottom: 20px; }}
        .stat {{ background: var(--card); padding: 18px; border-radius: 10px; border: 1px solid var(--border); }}
        .stat-lbl {{ font-size: 0.75rem; font-weight: 600; color: var(--muted); text-transform: uppercase; }}
        .stat-val {{ font-size: 1.6rem; font-weight: 800; margin-top: 4px; }}
        .controls {{ background: var(--card); padding: 14px 18px; border-radius: 10px; border: 1px solid var(--border); margin-bottom: 18px; display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }}
        .controls input {{ flex: 1; min-width: 220px; padding: 8px 14px; border: 1px solid var(--border); border-radius: 6px; font-size: 0.95rem; }}
        .controls select, .controls button {{ padding: 8px 14px; border: 1px solid var(--border); border-radius: 6px; background: white; cursor: pointer; font-weight: 500; font-size: 0.9rem; }}
        .controls button {{ background: var(--primary); color: white; border: none; }}
        .controls button:hover {{ background: var(--primary-dark); }}
        .controls button.btn-whatif {{ background: #faf5ff; color: #6b21a8; border: 1.5px solid #c084fc; font-weight: 600; }}
        .controls button.btn-whatif:hover {{ background: #f3e8ff; }}
        .controls button.btn-whatif.active {{ background: #7c3aed; color: white; border: 1.5px solid #6d28d9; }}
        .controls button.btn-whatif.active:hover {{ background: #6d28d9; }}
        .table-box {{ background: var(--card); border-radius: 10px; border: 1px solid var(--border); overflow-x: auto; }}
        table {{ width: 100%; border-collapse: collapse; text-align: left; }}
        th {{ background: #f1f5f9; color: var(--muted); font-size: 0.75rem; font-weight: 700; text-transform: uppercase; padding: 12px 14px; border-bottom: 2px solid var(--border); cursor: pointer; user-select: none; }}
        th:hover {{ background: #e2e8f0; }}
        th.sorted-asc::after {{ content: " ▲"; color: var(--primary); }}
        th.sorted-desc::after {{ content: " ▼"; color: var(--primary); }}
        td {{ padding: 12px 14px; border-bottom: 1px solid var(--border); font-size: 0.9rem; vertical-align: middle; }}
        tr:hover td {{ background: #f8fafc; }}
        .pname {{ font-weight: 700; color: #0f172a; text-decoration: none; }}
        .pname:hover {{ color: var(--primary); text-decoration: underline; }}
        .btn-view {{ padding: 3px 8px; font-size: 0.75rem; border-radius: 4px; border: 1px solid #cbd5e1; background: #f1f5f9; cursor: pointer; }}
        .btn-view:hover {{ background: #e2e8f0; }}
        .modal {{ position: fixed; inset: 0; background: rgba(15,23,42,0.6); display: none; align-items: center; justify-content: center; z-index: 99; }}
        .modal-box {{ background: white; border-radius: 12px; width: 90%; max-width: 600px; max-height: 80vh; overflow-y: auto; padding: 22px; }}
        .modal-item {{ border: 1px solid var(--border); border-radius: 6px; padding: 10px; margin-bottom: 8px; background: #f8fafc; font-size: 0.85rem; }}
    </style>
</head>
<body>
    <div class="container">
        <header>
            <div class="header-top">
                <div><span class="badge badge-court">USTA Standings</span>{fcfs_header_badge}{what_if_header_badge}</div>
                {official_btn_html}
            </div>
            <h1>{title_html}</h1>
            <div class="sub">
                <span>📍 {t_org}</span>
                <span>•</span>
                {f'<span><strong>Tournament ID:</strong> <code>{t_code}</code></span> <span>•</span>' if t_code else ''}
                <span>UUID: <code>{t_id}</code></span>
                {official_sub_html}
            </div>
            <div class="banner">
                <strong>Target List:</strong> <span style="color: #38bdf8;" id="targetLabel">{target_list or "Multi-Division (Auto-detected per division)"}</span>
            </div>
        </header>

        <div class="tabs-container" id="tabsContainer" style="{'' if has_multi_events else 'display:none;'}">
            <div class="tabs" id="tabsBox"></div>
        </div>

        <div id="whatIfBanner" class="what-if-banner" style="display:none;"></div>

        <div class="grid">
            <div class="stat"><div class="stat-lbl">Total Players</div><div class="stat-val" id="statTotal">{init_total_html}</div></div>
            <div class="stat"><div class="stat-lbl">Ranked Players</div><div class="stat-val" id="statRanked" style="color: var(--primary);">{len(ranked)}</div></div>
            <div class="stat"><div class="stat-lbl">Top National Rank</div><div class="stat-val" id="statBestRank" style="color: #16a34a;">#{best_rank}</div></div>
            <div class="stat"><div class="stat-lbl">Unranked</div><div class="stat-val" id="statUnranked" style="color: var(--muted);">{total_players - len(ranked)}</div></div>
            {fcfs_stat_card}
            <div class="stat" id="statTrackedBox" style="{'' if tracked_count > 0 else 'display:none;'}"><div class="stat-lbl">Tracked Players</div><div class="stat-val" id="statTracked" style="color: #d97706;">★ {tracked_count}</div></div>
        </div>

        <div class="controls">
            <input type="text" id="search" placeholder="Search name, city, or state...">
            <select id="statusFilter">
                <option value="all" id="optAll">All Players ({total_players})</option>
                <option value="ranked" id="optRanked">Ranked Only ({len(ranked)})</option>
                <option value="unranked" id="optUnranked">Unranked Only ({total_players - len(ranked)})</option>
                {fcfs_filter_options}
                {what_if_filter_option}
                {f'<option value="tracked" id="optTracked">⭐ Tracked Only ({tracked_count})</option>' if tracked_count > 0 else ''}
            </select>
            {what_if_toggle_btn}
            <button onclick="exportCSV()">Export CSV</button>
        </div>

        <div class="table-box">
            <table>
                <thead>
                    <tr>
                        <th onclick="sortT('pos', this)">#</th>
                        <th onclick="sortT('name', this)">Player Name</th>
                        {fcfs_table_headers}
                        <th onclick="sortT('utr', this)">UTR</th>
                        <th onclick="sortT('national_rank', this)" class="sorted-asc">Nat. Rank</th>
                        <th onclick="sortT('section_rank', this)">Sec. Rank</th>
                        <th onclick="sortT('points', this)">Points</th>
                        <th onclick="sortT('record', this)">Record (W-L)</th>
                        <th onclick="sortT('city', this)">Location</th>
                        <th id="thEvent" onclick="sortT('event', this)" style="{'' if has_multi_events else 'display:none;'}">Event</th>
                        <th>All Rankings</th>
                    </tr>
                </thead>
                <tbody id="tbody"></tbody>
            </table>
        </div>
    </div>

    <div id="modal" class="modal" onclick="closeM(event)">
        <div class="modal-box" onclick="event.stopPropagation()">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
                <h3 id="mName" style="font-weight:700;"></h3>
                <button onclick="closeM()" style="border:none; background:none; font-size:1.5rem; cursor:pointer;">&times;</button>
            </div>
            <div id="mList"></div>
        </div>
    </div>

    <script>
        const data = {client_json};
        let activeEventId = 'all';
        let sortCol = 'national_rank', sortAsc = true;
        let includeWhatIf = true;

        function toggleWhatIf() {{
            includeWhatIf = !includeWhatIf;
            const btn = document.getElementById('btnToggleWhatIf');
            const wiCount = (data.players || []).filter(p => p.is_what_if).length;
            if (btn) {{
                btn.classList.toggle('active', includeWhatIf);
                btn.innerText = includeWhatIf ? `🔮 What-If Included (${{wiCount}})` : `🔮 Show What-If (${{wiCount}})`;
            }}
            const sf = document.getElementById('statusFilter');
            if (!includeWhatIf && sf && sf.value === 'what_if') {{
                sf.value = 'all';
            }}
            renderTabs();
            render();
        }}

        function getPlayerEventRank(p, targetList) {{
            if (!targetList) return {{ hasRank: p.has_target_rank, rank: p.national_rank, secRank: p.section_rank, pts: p.points, wins: p.wins, losses: p.losses }};
            const tLower = targetList.toLowerCase();
            const matched = (p.rankings || []).find(r => {{
                const lbl = (r.displayLabel || '').toLowerCase();
                return lbl.includes(tLower) || tLower.includes(lbl);
            }});
            if (matched) {{
                return {{
                    hasRank: true,
                    rank: matched.rank?.national,
                    secRank: matched.rank?.section,
                    pts: matched.points,
                    wins: matched.record?.win || 0,
                    losses: matched.record?.loss || 0
                }};
            }}
            return {{ hasRank: false, rank: null, secRank: null, pts: null, wins: 0, losses: 0 }};
        }}

        function getPlayerFcfsInfo(p, eventId) {{
            if (!data.isFcfs) return null;
            if (eventId && eventId !== 'all' && p.fcfs_by_event && p.fcfs_by_event[eventId]) {{
                return p.fcfs_by_event[eventId];
            }}
            if (p.fcfs_order !== undefined && p.fcfs_order !== null) {{
                return {{
                    order: p.fcfs_order,
                    entries_limit: p.fcfs_limit,
                    registration_date: p.fcfs_registration_date,
                    registration_display: p.fcfs_registration_display,
                    selection_status: p.fcfs_selection_status,
                    is_selected: p.fcfs_is_selected,
                    alternate_number: p.fcfs_alternate_number,
                    status_label: p.fcfs_status_label,
                }};
            }}
            return null;
        }}

        function renderTabs() {{
            if (!data.events || data.events.length <= 1) return;
            const container = document.getElementById('tabsBox');
            const totalReg = data.players.filter(p => !p.is_what_if).length;
            const totalWi = data.players.filter(p => p.is_what_if).length;
            const allBadge = (includeWhatIf && totalWi > 0) ? `${{totalReg}} + ${{totalWi}}` : `${{totalReg}}`;
            let html = `<button class="tab-btn ${{activeEventId === 'all' ? 'active' : ''}}" onclick="switchEvent('all')">
                All Divisions <span class="tab-badge">${{allBadge}}</span>
            </button>`;
            for (const ev of data.events) {{
                const isActive = activeEventId === ev.id;
                const icon = ev.name.toLowerCase().includes('girl') ? '👧' : '👦';
                const evBadge = (includeWhatIf && ev.whatIfCount > 0) ? `${{ev.regCount}} + ${{ev.whatIfCount}}` : `${{ev.regCount}}`;
                html += `<button class="tab-btn ${{isActive ? 'active' : ''}}" onclick="switchEvent('${{ev.id}}')">
                    ${{icon}} ${{ev.name}} <span class="tab-badge">${{evBadge}}</span>
                </button>`;
            }}
            container.innerHTML = html;
        }}

        function switchEvent(id) {{
            activeEventId = id;
            renderTabs();
            render();
        }}

        function renderWhatIfBanner() {{
            const box = document.getElementById('whatIfBanner');
            if (!box) return;
            if (!data.hasWhatIf || !includeWhatIf) {{
                box.style.display = 'none';
                return;
            }}
            const wiPlayers = (data.players || []).filter(p => p.is_what_if);
            if (!wiPlayers.length) {{
                box.style.display = 'none';
                return;
            }}

            const lines = [];
            const eventsToCheck = activeEventId !== 'all'
                ? (data.events || []).filter(e => e.id === activeEventId)
                : (data.events && data.events.length ? data.events : [{{ id: null, name: 'Tournament Roster', targetList: data.targetList }}]);

            for (const wp of wiPlayers) {{
                for (const ev of eventsToCheck) {{
                    if (ev.id && !(wp.event_ids || []).includes(ev.id)) continue;
                    const pool = ev.id
                        ? data.players.filter(p => (p.event_ids || []).includes(ev.id))
                        : data.players;
                    const tList = ev.targetList || wp.target_list || data.targetList;
                    const rankedPool = pool.map(p => {{
                        const r = getPlayerEventRank(p, tList);
                        return {{ p, rank: r.rank ?? 999999, hasRank: r.hasRank, secRank: r.secRank, pts: r.pts }};
                    }}).sort((a, b) => (a.rank - b.rank) || a.p.name.localeCompare(b.p.name));

                    const idx = rankedPool.findIndex(item => item.p.usta_id ? item.p.usta_id === wp.usta_id : item.p.name === wp.name);
                    if (idx === -1) continue;
                    const pos = idx + 1;
                    const entry = rankedPool[idx];
                    const nRankStr = entry.hasRank ? `#${{entry.rank}}` : 'Unranked';
                    const sRankStr = entry.secRank ? ` • Sec. Rank #${{entry.secRank}}` : '';
                    const ptsStr = entry.pts !== null && entry.pts !== undefined ? ` • ${{entry.pts}} pts` : '';
                    const utrStr = wp.utr_singles ? ` • UTR ${{wp.utr_singles_display}}` : '';

                    let cutBadge = '';
                    if (ev.selectionProcess === 'TOP_DOWN_BY_RANKING' && ev.entriesLimit) {{
                        if (pos <= ev.entriesLimit) {{
                            cutBadge = ` <span class="badge badge-fcfs-in" style="margin-left:6px;">✓ Projected In (#${{pos}} of ${{ev.entriesLimit}} draw spots)</span>`;
                        }} else {{
                            cutBadge = ` <span class="badge badge-fcfs-alt" style="margin-left:6px;">⏳ Projected Alt #${{pos - ev.entriesLimit}} (Draw Limit ${{ev.entriesLimit}})</span>`;
                        }}
                    }}

                    lines.push(
                        `<div>🔮 <strong>What-If Standing Projection:</strong> If <strong>${{wp.name}}</strong> registered for <strong>${{ev.name}}</strong>, ` +
                        `their ranking position would be <strong>#${{pos}} of ${{rankedPool.length}}</strong> ` +
                        `(Nat. Rank ${{nRankStr}}${{sRankStr}}${{ptsStr}}${{utrStr}})${{cutBadge}}</div>`
                    );
                }}
            }}

            if (!lines.length) {{
                box.style.display = 'none';
                return;
            }}
            box.innerHTML = lines.join('');
            box.style.display = 'block';
        }}

        function render() {{
            const search = document.getElementById('search').value.toLowerCase().trim();
            const status = document.getElementById('statusFilter').value;
            const hasMultipleEvents = data.events && data.events.length > 1;

            const activeEvent = activeEventId !== 'all' ? data.events.find(e => e.id === activeEventId) : null;
            const activeTargetList = activeEvent ? activeEvent.targetList : (data.targetList || 'Multi-Division');

            renderWhatIfBanner();

            // Update banner
            const bannerLbl = document.getElementById('targetLabel');
            if (bannerLbl) {{
                if (activeEvent) {{
                    let capSuffix = '';
                    if (activeEvent.isFcfs && activeEvent.entriesLimit) {{
                        capSuffix = ` • FCFS Cap: ${{activeEvent.entriesLimit}}`;
                    }} else if (activeEvent.selectionProcess === 'TOP_DOWN_BY_RANKING' && activeEvent.entriesLimit) {{
                        capSuffix = ` • Top-Down Draw Limit: ${{activeEvent.entriesLimit}}`;
                    }}
                    bannerLbl.innerText = `${{activeEvent.name}} — ${{activeTargetList}}${{capSuffix}}`;
                }} else if (hasMultipleEvents) {{
                    bannerLbl.innerText = `All Divisions (Rankings evaluated by each player's division)`;
                }} else {{
                    bannerLbl.innerText = activeTargetList;
                }}
            }}

            // Filter roster by event and What-If toggle
            let eventPlayers = data.players;
            if (!includeWhatIf) {{
                eventPlayers = eventPlayers.filter(p => !p.is_what_if);
            }}
            if (activeEventId !== 'all') {{
                eventPlayers = eventPlayers.filter(p => (p.event_ids || []).includes(activeEventId));
            }}

            // Map each player with their active rank and FCFS status for this event view
            const evaluatedList = eventPlayers.map(p => {{
                const targetToUse = activeEvent ? activeTargetList : (p.target_list || activeTargetList);
                const rInfo = getPlayerEventRank(p, targetToUse);
                const fcfsInfo = getPlayerFcfsInfo(p, activeEventId);
                return {{
                    ...p,
                    eval_has_rank: rInfo.hasRank,
                    eval_national_rank: rInfo.rank,
                    eval_section_rank: rInfo.secRank,
                    eval_points: rInfo.pts,
                    eval_wins: rInfo.wins,
                    eval_losses: rInfo.losses,
                    eval_fcfs_order: fcfsInfo ? fcfsInfo.order : null,
                    eval_fcfs_limit: fcfsInfo ? fcfsInfo.entries_limit : null,
                    eval_fcfs_date: fcfsInfo ? fcfsInfo.registration_date : '',
                    eval_fcfs_display: fcfsInfo ? fcfsInfo.registration_display : '-',
                    eval_fcfs_selected: fcfsInfo ? fcfsInfo.is_selected : null,
                    eval_fcfs_label: fcfsInfo ? fcfsInfo.status_label : '-',
                }};
            }});

            // Update stats cards for current view
            const totalInEvent = evaluatedList.length;
            const wiInEvent = evaluatedList.filter(p => p.is_what_if).length;
            const regInEvent = totalInEvent - wiInEvent;
            const rankedInEvent = evaluatedList.filter(p => p.eval_has_rank);
            const validRanks = rankedInEvent.map(p => p.eval_national_rank).filter(r => r !== null && r !== undefined);
            const bestRankInEvent = validRanks.length ? Math.min(...validRanks) : 'N/A';
            const unrankedInEvent = totalInEvent - rankedInEvent.length;
            const trackedInEvent = evaluatedList.filter(p => p.is_tracked).length;
            const fcfsInCount = evaluatedList.filter(p => p.eval_fcfs_selected === true).length;
            const fcfsAltCount = evaluatedList.filter(p => p.eval_fcfs_selected === false).length;

            document.getElementById('statTotal').innerHTML = wiInEvent > 0
                ? `${{regInEvent}} <span style="font-size:0.95rem;font-weight:600;color:#7c3aed;">(+${{wiInEvent}} What-If)</span>`
                : `${{totalInEvent}}`;
            document.getElementById('statRanked').innerText = rankedInEvent.length;
            document.getElementById('statBestRank').innerText = bestRankInEvent !== 'N/A' ? '#' + bestRankInEvent : 'N/A';
            document.getElementById('statUnranked').innerText = unrankedInEvent;
            const statFcfs = document.getElementById('statFcfs');
            if (statFcfs) {{
                statFcfs.innerText = `${{fcfsInCount}} In / ${{fcfsAltCount}} Alt`;
            }}
            const statTrackedBox = document.getElementById('statTrackedBox');
            if (statTrackedBox) {{
                statTrackedBox.style.display = trackedInEvent > 0 ? '' : 'none';
                const stVal = document.getElementById('statTracked');
                if (stVal) stVal.innerText = `★ ${{trackedInEvent}}`;
            }}

            // Update status filter option labels
            const optAll = document.getElementById('optAll');
            if (optAll) optAll.innerText = `All Players (${{totalInEvent}})`;
            const optRanked = document.getElementById('optRanked');
            if (optRanked) optRanked.innerText = `Ranked Only (${{rankedInEvent.length}})`;
            const optUnranked = document.getElementById('optUnranked');
            if (optUnranked) optUnranked.innerText = `Unranked Only (${{unrankedInEvent}})`;
            const optFcfsIn = document.getElementById('optFcfsIn');
            if (optFcfsIn) optFcfsIn.innerText = `✅ FCFS In (${{fcfsInCount}})`;
            const optFcfsAlt = document.getElementById('optFcfsAlt');
            if (optFcfsAlt) optFcfsAlt.innerText = `⏳ FCFS Alternates (${{fcfsAltCount}})`;
            const optWhatIf = document.getElementById('optWhatIf');
            if (optWhatIf) {{
                optWhatIf.style.display = includeWhatIf ? '' : 'none';
                optWhatIf.innerText = `🔮 What-If Only (${{wiInEvent}})`;
            }}
            const optTracked = document.getElementById('optTracked');
            if (optTracked) optTracked.innerText = `⭐ Tracked Only (${{trackedInEvent}})`;

            // Filter by search and status
            let list = evaluatedList.filter(p => {{
                if (status === 'ranked' && !p.eval_has_rank) return false;
                if (status === 'unranked' && p.eval_has_rank) return false;
                if (status === 'fcfs_in' && p.eval_fcfs_selected !== true) return false;
                if (status === 'fcfs_alt' && p.eval_fcfs_selected !== false) return false;
                if (status === 'what_if' && !p.is_what_if) return false;
                if (status === 'tracked' && !p.is_tracked) return false;
                if (!search) return true;
                return (p.name||'').toLowerCase().includes(search) || 
                       (p.city||'').toLowerCase().includes(search) || 
                       (p.usta_id||'').includes(search) ||
                       (p.event_names||[]).some(e => e.toLowerCase().includes(search));
            }});

            // Sort
            list.sort((a, b) => {{
                let valA, valB;
                if (sortCol === 'national_rank') {{
                    valA = a.eval_national_rank ?? 999999;
                    valB = b.eval_national_rank ?? 999999;
                }} else if (sortCol === 'section_rank') {{
                    valA = a.eval_section_rank ?? 999999;
                    valB = b.eval_section_rank ?? 999999;
                }} else if (sortCol === 'points') {{
                    valA = a.eval_points ?? -1;
                    valB = b.eval_points ?? -1;
                }} else if (sortCol === 'utr') {{
                    valA = a.utr_singles ?? a.utr_doubles ?? -1;
                    valB = b.utr_singles ?? b.utr_doubles ?? -1;
                }} else if (sortCol === 'fcfs_order') {{
                    valA = a.eval_fcfs_order ?? 999999;
                    valB = b.eval_fcfs_order ?? 999999;
                }} else if (sortCol === 'fcfs_date') {{
                    valA = a.eval_fcfs_date || '9999';
                    valB = b.eval_fcfs_date || '9999';
                }} else if (sortCol === 'event') {{
                    valA = a.event_names?.[0] || '';
                    valB = b.event_names?.[0] || '';
                }} else {{
                    valA = a[sortCol] ?? '';
                    valB = b[sortCol] ?? '';
                }}
                if (typeof valA === 'string') valA = valA.toLowerCase();
                if (typeof valB === 'string') valB = valB.toLowerCase();
                return (valA < valB ? -1 : 1) * (sortAsc ? 1 : -1);
            }});

            // Render table body
            document.getElementById('tbody').innerHTML = list.map((p, idx) => {{
                const nRank = p.eval_national_rank ? `#${{p.eval_national_rank}}` : '<span class="badge badge-unranked">Unranked</span>';
                const sRank = p.eval_section_rank ? `#${{p.eval_section_rank}}` : '-';
                const pts = p.eval_points !== null && p.eval_points !== undefined ? p.eval_points : '-';

                let utrCell = '<span style="color:var(--muted);">-</span>';
                if (p.utr_singles || p.utr_doubles) {{
                    const badges = [];
                    if (p.utr_singles) {{
                        badges.push(`<span class="badge badge-utr" title="Singles UTR (Reliability: ${{p.utr_singles_reliability || 'N/A'}})">${{p.utr_singles_display}}</span>`);
                    }}
                    if (p.utr_doubles) {{
                        badges.push(`<span class="badge badge-utr" style="background:#f1f5f9;color:#475569;border-color:#cbd5e1;font-size:0.75rem;" title="Doubles UTR (Reliability: ${{p.utr_doubles_reliability || 'N/A'}})">D: ${{p.utr_doubles_display}}</span>`);
                    }}
                    const utrUrl = p.utr_profile_url || '#';
                    utrCell = `<a href="${{utrUrl}}" target="_blank" style="text-decoration:none; display:inline-flex; align-items:center; gap:4px;">${{badges.join('')}}</a>`;
                }}

                let fcfsCells = '';
                if (data.isFcfs) {{
                    let statusBadge = '<span style="color:var(--muted);">-</span>';
                    if (p.eval_fcfs_order !== null && p.eval_fcfs_order !== undefined) {{
                        const cls = p.eval_fcfs_selected ? 'badge-fcfs-in' : 'badge-fcfs-alt';
                        const icon = p.eval_fcfs_selected ? '✓ ' : '⏳ ';
                        statusBadge = `<span class="badge ${{cls}}" title="Registration order #${{p.eval_fcfs_order}}">${{icon}}${{p.eval_fcfs_label}}</span>`;
                    }}
                    const dateCell = `<span style="color:var(--muted); font-size:0.82rem; white-space:nowrap;" title="${{p.eval_fcfs_date || ''}}">${{p.eval_fcfs_display || '-'}}</span>`;
                    fcfsCells = `<td>${{statusBadge}}</td><td>${{dateCell}}</td>`;
                }}

                const rec = p.eval_has_rank ? `${{p.eval_wins}}W - ${{p.eval_losses}}L` : '-';
                const loc = [p.city, p.state].filter(Boolean).join(', ') || '-';
                const link = p.profile_url ? `<a class="pname" href="${{p.profile_url}}" target="_blank" title="USTA ID: ${{p.usta_id || 'N/A'}}">${{p.name}} ↗</a>` : p.name;
                const rCount = (p.rankings||[]).length;
                const btn = rCount > 0 ? `<button class="btn-view" onclick="openM('${{p.usta_id}}')">All (${{rCount}})</button>` : '-';
                const isTracked = p.is_tracked;
                const isWhatIf = p.is_what_if;
                const starIcon = isTracked ? '<span class="tracked-star" title="Tracked Player">&#11088;</span> ' : '';
                const whatIfBadge = isWhatIf ? ' <span class="badge badge-what-if" title="Hypothetical entry — player is not currently registered">🔮 What-If (Not Registered)</span>' : '';
                const rowClass = isWhatIf ? 'class="row-what-if"' : (isTracked ? 'class="row-tracked"' : '');

                const eventTd = hasMultipleEvents ? `<td><span class="badge badge-event">${{(p.event_names && p.event_names[0]) || '-'}}</span></td>` : '';

                return `<tr ${{rowClass}}>
                    <td style="color:${{isWhatIf ? '#7c3aed' : 'var(--muted)'}}; font-weight:700;">${{idx + 1}}</td>
                    <td>${{starIcon}}${{link}}${{whatIfBadge}}</td>
                    ${{fcfsCells}}
                    <td>${{utrCell}}</td>
                    <td>${{nRank}}</td>
                    <td>${{sRank}}</td>
                    <td>${{pts}}</td>
                    <td>${{rec}}</td>
                    <td>${{loc}}</td>
                    ${{eventTd}}
                    <td>${{btn}}</td>
                </tr>`;
            }}).join('');
        }}

        function sortT(col, elem) {{
            if (sortCol === col) {{
                sortAsc = !sortAsc;
            }} else {{
                sortCol = col;
                sortAsc = (col === 'utr' || col.startsWith('utr_') || col === 'points') ? false : true;
            }}
            document.querySelectorAll('th').forEach(t => t.classList.remove('sorted-asc', 'sorted-desc'));
            if (elem) {{
                elem.classList.add(sortAsc ? 'sorted-asc' : 'sorted-desc');
            }}
            render();
        }}

        function openM(id) {{
            const p = data.players.find(x => x.usta_id === id);
            if (!p) return;
            document.getElementById('mName').innerText = p.name + (p.usta_id ? ` (USTA ID: ${{p.usta_id}})` : '');
            document.getElementById('mList').innerHTML = (p.rankings || []).map(r => `
                <div class="modal-item">
                    <strong>${{r.displayLabel || 'Ranking'}}</strong><br>
                    National: #${{r.rank?.national || 'N/A'}} &bull; Section: #${{r.rank?.section || 'N/A'}} &bull; Points: ${{r.points ?? '-'}}
                </div>
            `).join('');
            document.getElementById('modal').style.display = 'flex';
        }}

        function closeM(e) {{
            if (!e || e.target.id === 'modal' || e.target.tagName === 'BUTTON') {{
                document.getElementById('modal').style.display = 'none';
            }}
        }}

        function exportCSV() {{
            const search = document.getElementById('search').value.toLowerCase().trim();
            const status = document.getElementById('statusFilter').value;
            const activeEvent = activeEventId !== 'all' ? data.events.find(e => e.id === activeEventId) : null;
            let eventPlayers = data.players;
            if (!includeWhatIf) {{
                eventPlayers = eventPlayers.filter(p => !p.is_what_if);
            }}
            if (activeEventId !== 'all') {{
                eventPlayers = eventPlayers.filter(p => (p.event_ids || []).includes(activeEventId));
            }}
            const activeTargetList = activeEvent ? activeEvent.targetList : (data.targetList || 'Multi-Division');
            const evaluatedList = eventPlayers.map(p => {{
                const targetToUse = activeEvent ? activeTargetList : (p.target_list || activeTargetList);
                const rInfo = getPlayerEventRank(p, targetToUse);
                const fcfsInfo = getPlayerFcfsInfo(p, activeEventId);
                return {{
                    ...p,
                    eval_has_rank: rInfo.hasRank,
                    eval_national_rank: rInfo.rank,
                    eval_section_rank: rInfo.secRank,
                    eval_points: rInfo.pts,
                    eval_fcfs_order: fcfsInfo ? fcfsInfo.order : '',
                    eval_fcfs_label: fcfsInfo ? fcfsInfo.status_label : '',
                    eval_fcfs_date: fcfsInfo ? fcfsInfo.registration_date : '',
                    eval_fcfs_selected: fcfsInfo ? fcfsInfo.is_selected : null,
                }};
            }});
            const list = evaluatedList.filter(p => {{
                if (status === 'ranked' && !p.eval_has_rank) return false;
                if (status === 'unranked' && p.eval_has_rank) return false;
                if (status === 'fcfs_in' && p.eval_fcfs_selected !== true) return false;
                if (status === 'fcfs_alt' && p.eval_fcfs_selected !== false) return false;
                if (status === 'what_if' && !p.is_what_if) return false;
                if (status === 'tracked' && !p.is_tracked) return false;
                if (!search) return true;
                return (p.name||'').toLowerCase().includes(search) || (p.city||'').toLowerCase().includes(search);
            }});
            const rows = list.map((p, i) => {{
                const base = [i+1, `"${{p.name}}"`];
                if (data.hasWhatIf) {{
                    base.push(p.is_what_if ? 'WHAT-IF' : 'REGISTERED');
                }}
                if (data.isFcfs) {{
                    base.push(p.eval_fcfs_order || '', `"${{p.eval_fcfs_label || ''}}"`, `"${{p.eval_fcfs_date || ''}}"`);
                }}
                base.push(
                    p.utr_singles||'',
                    p.utr_doubles||'',
                    p.eval_national_rank||'',
                    p.eval_section_rank||'',
                    p.eval_points||'',
                    `"${{p.city||''}}"`,
                    `"${{(p.event_names && p.event_names[0]) || ''}}"`,
                    p.usta_id||'',
                    p.is_tracked ? 'YES' : 'NO'
                );
                return base;
            }});
            const wiHeader = data.hasWhatIf ? "Entry Type," : "";
            const fcfsHeaders = data.isFcfs ? "FCFS Order,FCFS Status,Registered At (UTC)," : "";
            const csv = `Position,Name,${{wiHeader}}${{fcfsHeaders}}UTR Singles,UTR Doubles,National Rank,Section Rank,Points,City,Event,USTA ID,Tracked\\n` + rows.map(r => r.join(',')).join('\\n');
            const a = document.createElement('a');
            a.href = 'data:text/csv;charset=utf-8,' + encodeURI(csv);
            a.download = `${{activeEventId !== 'all' ? 'usta_standings_' + activeEventId : 'usta_standings'}}.csv`;
            a.click();
        }}

        document.getElementById('search').addEventListener('input', render);
        document.getElementById('statusFilter').addEventListener('change', render);
        renderTabs();
        render();
    </script>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="Fetch USTA tournament player rankings into an HTML dashboard.")
    parser.add_argument(
        "tournament",
        nargs="?",
        default="754482C7-13BA-4900-BE3B-FEE68EF50BE0",
        help="USTA Tournament URL or UUID (default: Princeton B/G 12s)",
    )
    parser.add_argument(
        "--list-name",
        "-l",
        default=None,
        help="Target ranking list or shortcut ('14', 'B14', 'G14', '12', '16', '18'; default: auto-detected from tournament title)",
    )
    parser.add_argument(
        "--division",
        "-d",
        default=None,
        help="Filter specific division/event (e.g. '12', '14', 'B14', 'G12', 'Boys 14')",
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Path for generated HTML file (default: usta_rankings_<id>.html)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open HTML file in default web browser",
    )
    parser.add_argument(
        "--no-utr",
        action="store_true",
        help="Skip fetching UTR (Universal Tennis Rating) scores for players",
    )
    parser.add_argument(
        "--tracked",
        "-t",
        dest="tracked_file",
        default=None,
        help="Path to config file of tracked player names or USTA IDs (default: tracked_players.txt if present)",
    )
    parser.add_argument(
        "--what-if",
        "-w",
        action="append",
        default=[],
        metavar="PLAYER",
        help=f"Simulate unregistered player(s) by name or USTA ID to see where they would rank (repeatable; default: '{DEFAULT_WHAT_IF_PLAYER}' if not registered)",
    )
    parser.add_argument(
        "--no-default-what-if",
        action="store_true",
        help=f"Do not automatically simulate '{DEFAULT_WHAT_IF_PLAYER}' when he is not registered",
    )

    args = parser.parse_args()

    try:
        t_id = extract_tournament_id(args.tournament)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"\n🎾 Fetching tournament roster & player rankings for ID: {t_id}")

    # Load tracked players config if available
    tracked_set = load_tracked_players(args.tracked_file)
    if tracked_set:
        src = args.tracked_file or "tracked_players.txt"
        print(f"⭐ Loaded {len(tracked_set)} tracked player pattern(s) from '{src}'")

    def progress(curr, tot, name):
        pct = int((curr / tot) * 100) if tot else 0
        sys.stdout.write(f"\r[{('#' * (pct // 5)).ljust(20, '-')}] {pct}% ({curr}/{tot}) - {name[:25]:<25}")
        sys.stdout.flush()

    data = fetch_tournament_roster_with_rankings(
        t_id, max_workers=8, on_progress=progress, fetch_utr=not args.no_utr
    )
    print("\n")

    t_details = data.get("tournament") or {}
    players = data.get("players") or []
    t_name = t_details.get("name", "Unknown Tournament")
    events_raw = t_details.get("events") or []

    # Handle division filter if requested
    if args.division:
        matched_events = match_division_events(events_raw, args.division)
        if not matched_events:
            print(f"⚠️  No events matched division filter '{args.division}'.", file=sys.stderr)
            if events_raw:
                avail = ", ".join(f"'{((e.get('division') or {}).get('displayString') or e.get('id', ''))}'" for e in events_raw)
                print(f"   Available events: {avail}", file=sys.stderr)
            sys.exit(1)
        matched_event_ids = {ev.get("id") for ev in matched_events}
        players = [p for p in players if any(eid in matched_event_ids for eid in p.get("event_ids", []))]
        t_details["events"] = matched_events
        events_raw = matched_events
        div_names = ", ".join(((e.get("division") or {}).get("displayString") or "") for e in matched_events)
        print(f"🎯 Filtered to division '{args.division}' ({div_names}) -> {len(players)} players")

    # What-If is on by default for Noah (skipped automatically if he is already registered)
    what_if_queries = args.what_if or ([] if args.no_default_what_if else [DEFAULT_WHAT_IF_PLAYER])

    # Resolve & inject What-If players if requested
    if what_if_queries:
        resolved_wi = []
        for w_query in what_if_queries:
            w_clean = w_query.strip()
            if not w_clean:
                continue
            print(f"🔮 Resolving What-If player: '{w_clean}'...")
            wp = resolve_what_if_player(w_clean, fetch_utr=not args.no_utr)
            if not wp:
                print(f"⚠️  Could not find USTA profile for What-If player '{w_clean}'.", file=sys.stderr)
            else:
                loc_str = f" ({wp['city']}, {wp['state']})" if (wp.get("city") or wp.get("state")) else ""
                print(f"   Found: {wp['name']} [ID: {wp['usta_id']}]{loc_str}")
                resolved_wi.append(wp)
        if resolved_wi:
            players = inject_what_if_players(t_details, players, resolved_wi)

    # Resolve target list
    if args.list_name:
        target_list = resolve_target_list(args.list_name, t_name)
    elif len(events_raw) == 1:
        target_list = get_event_target_list(events_raw[0])
    elif len(events_raw) > 1:
        target_list = None
    else:
        target_list = resolve_target_list(None, t_name)

    is_fcfs = is_fcfs_tournament(t_details)
    if is_fcfs:
        players = enrich_fcfs_players(t_details, players)

    raw_arg = str(args.tournament or "").strip()
    user_source_url = raw_arg if raw_arg.lower().startswith(("http://", "https://")) else None
    if user_source_url:
        t_details["source_url"] = user_source_url
    official_url = get_official_tournament_url(t_details, source_url=user_source_url)

    reg_count = sum(1 for p in players if not p.get("is_what_if"))
    wi_count = sum(1 for p in players if p.get("is_what_if"))
    count_summary = f"{reg_count} registered + {wi_count} What-If" if wi_count else f"{len(players)}"
    print(f"✅ Loaded '{t_name}' with {count_summary} players.")
    if official_url:
        print(f"🔗 Official USTA Page: {official_url}")
    if is_fcfs:
        limits = [
            (ev.get("formatConfiguration") or {}).get("entriesLimit")
            for ev in events_raw
            if (ev.get("formatConfiguration") or {}).get("selectionProcess") == "FIRST_COME_FIRST_SERVED"
        ]
        cap_info = f" (Draw Limit: {limits[0]} per division)" if limits and limits[0] else ""
        print(f"⚡ Selection Process: First Come, First Served{cap_info}")
    if target_list:
        print(f"🎯 Target List: '{target_list}'")
    else:
        print(f"🎯 Target List: Multi-Division ({len(events_raw)} events - each evaluated by division)")

    html_content = generate_html(
        t_details,
        players,
        target_list,
        tracked_players=tracked_set,
        source_url=user_source_url,
    )
    out_file = args.output or f"usta_rankings_{t_id}.html"
    abs_out = os.path.abspath(out_file)

    with open(abs_out, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"📄 Dashboard saved: {abs_out}")

    # Print summary
    processed = process_player_rankings(players, target_list, tracked_players=tracked_set)
    ranked = [p for p in processed if p["has_target_rank"]]

    if len(events_raw) > 1 and not args.division:
        print(f"\n🏆 Top Players by Division:")
        for ev in events_raw:
            eid = ev.get("id")
            ename = (ev.get("division") or {}).get("displayString") or f"Event {eid[:8]}"
            ev_target = get_event_target_list(ev)
            ev_players = [p for p in players if eid in p.get("event_ids", [])]
            ev_reg = sum(1 for p in ev_players if not p.get("is_what_if"))
            ev_wi = sum(1 for p in ev_players if p.get("is_what_if"))
            ev_proc = process_player_rankings(ev_players, ev_target, tracked_players=tracked_set)
            ev_ranked = [p for p in ev_proc if p["has_target_rank"]]
            cnt_lbl = f"{ev_reg} registered + {ev_wi} What-If" if ev_wi else f"{len(ev_players)} players"
            print(f"\n  📁 {ename} ({len(ev_ranked)} ranked / {cnt_lbl}) — {ev_target}:")
            if not ev_ranked:
                print("     (No ranked players found in this list)")
            for idx, p in enumerate(ev_ranked[:max(5, len(ev_ranked) if ev_wi else 5)], 1):
                if idx > 5 and not p.get("is_what_if"):
                    continue
                marker = "🔮 " if p.get("is_what_if") else ("⭐ " if p.get("is_tracked") else "   ")
                wi_tag = " [WHAT-IF]" if p.get("is_what_if") else ""
                name_disp = f"{p['name']}{wi_tag}"
                utr_str = f"UTR: {p['utr_singles_display']}" if p.get("utr_singles") else "UTR: -"
                fcfs_ev = (p.get("fcfs_by_event") or {}).get(eid)
                fcfs_col = f" | FCFS: {fcfs_ev['status_label']:<15}" if (is_fcfs and fcfs_ev) else ""
                print(f"    {marker}{idx}. {name_disp:<28} | Nat. Rank: #{p['national_rank']:<5} | {utr_str:<10} | Pts: {p['points'] or 0:<4}{fcfs_col}")
        print()
    else:
        print(f"\n🏆 Top Players:")
        for idx, p in enumerate(ranked, 1):
            if idx > 5 and not p.get("is_what_if"):
                continue
            marker = "🔮 " if p.get("is_what_if") else ("⭐ " if p.get("is_tracked") else "   ")
            wi_tag = " [WHAT-IF]" if p.get("is_what_if") else ""
            name_disp = f"{p['name']}{wi_tag}"
            utr_str = f"UTR: {p['utr_singles_display']}" if p.get("utr_singles") else "UTR: -"
            fcfs_col = f" | FCFS: {p.get('fcfs_status_label', '-'):<15}" if is_fcfs else ""
            print(f"  {marker}{idx}. {name_disp:<28} | Nat. Rank: #{p['national_rank']:<5} | {utr_str:<10} | Pts: {p['points'] or 0:<4}{fcfs_col}")
        print(f"Total: {len(ranked)} ranked / {count_summary} players.\n")

    # Print What-If Standing Projection summary if any What-If players are present
    what_if_matches = [p for p in processed if p.get("is_what_if")]
    if what_if_matches:
        print(f"🔮 What-If Standing Projection ({len(what_if_matches)}):")
        for wp in what_if_matches:
            wp_events = [ev for ev in events_raw if ev.get("id") in (wp.get("event_ids") or [])]
            if wp_events:
                for ev in wp_events:
                    eid = ev.get("id")
                    ename = (ev.get("division") or {}).get("displayString") or ""
                    ev_target = get_event_target_list(ev)
                    ev_pool = process_player_rankings(
                        [p for p in players if eid in p.get("event_ids", [])],
                        ev_target,
                        tracked_players=tracked_set,
                    )
                    pos = next((i + 1 for i, x in enumerate(ev_pool) if x.get("usta_id") == wp.get("usta_id") and x.get("name") == wp.get("name")), None)
                    wp_ev = ev_pool[pos - 1] if pos else wp
                    n_rank = f"#{wp_ev['national_rank']}" if wp_ev.get("national_rank") else "Unranked"
                    utr_str = f"UTR: {wp_ev['utr_singles_display']}" if wp_ev.get("utr_singles") else "UTR: -"
                    pts_str = f"{wp_ev['points']} pts" if wp_ev.get("points") is not None else "- pts"
                    fmt = ev.get("formatConfiguration") or {}
                    lim = fmt.get("entriesLimit")
                    sel_proc = fmt.get("selectionProcess") or ""
                    cut_str = ""
                    if sel_proc == "TOP_DOWN_BY_RANKING" and lim and pos:
                        cut_str = f" | Cut: Projected In (#{pos}/{lim})" if pos <= lim else f" | Cut: Projected Alt #{pos - lim} (#{pos}/{lim})"
                    print(f"   🔮 {wp['name']} in [{ename}] -> Position #{pos} of {len(ev_pool)} | Nat. Rank: {n_rank} | {utr_str} | {pts_str}{cut_str}")
            else:
                pos = next((i + 1 for i, x in enumerate(processed) if x.get("usta_id") == wp.get("usta_id") and x.get("name") == wp.get("name")), None)
                n_rank = f"#{wp['national_rank']}" if wp.get("national_rank") else "Unranked"
                utr_str = f"UTR: {wp['utr_singles_display']}" if wp.get("utr_singles") else "UTR: -"
                pts_str = f"{wp['points']} pts" if wp.get("points") is not None else "- pts"
                print(f"   🔮 {wp['name']} -> Position #{pos} of {len(processed)} | Nat. Rank: {n_rank} | {utr_str} | {pts_str}")
        print()

    # If officially registered tracked players found in tournament, display them specifically
    tracked_matches = [p for p in processed if p.get("is_tracked") and not p.get("is_what_if")]
    if tracked_matches:
        print(f"⭐ Tracked Players Registered in this Tournament ({len(tracked_matches)}):")
        for p in tracked_matches:
            ev_str = f" [{p['event_names'][0]}]" if p.get("event_names") else ""
            n_rank = f"#{p['national_rank']}" if p.get("national_rank") else "Unranked"
            utr_str = f"UTR: {p['utr_singles_display']}" if p.get("utr_singles") else "UTR: -"
            pts_str = f"{p['points']} pts" if p.get("points") is not None else "- pts"
            if is_fcfs and p.get("fcfs_status_label"):
                fcfs_str = f" | FCFS: {p['fcfs_status_label']} ({p.get('fcfs_registration_display', '-')})"
            else:
                fcfs_str = ""
            print(f"   ★ {p['name']:<20}{ev_str:<28} | Nat. Rank: {n_rank:<8} | {utr_str:<10} | {pts_str:<8}{fcfs_str} | ID: {p.get('usta_id') or 'N/A'}")
        print()

    if not args.no_browser:
        print(f"🌐 Opening dashboard in web browser...")
        webbrowser.open(f"file:///{abs_out}")


if __name__ == "__main__":
    main()
