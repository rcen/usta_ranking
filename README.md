# USTA Tournament Standings & Rankings Generator

A standalone Python utility that extracts tournament player rosters from USTA (`playtennis.usta.com`), automatically retrieves each player's official USTA National Standings & Rankings (e.g., **"Boys' 12 National Standings List (combined)"**), and queries live **UTR (Universal Tennis Rating)** singles and doubles scores directly from UTR Sports.

---

## Features

- **Zero Dependencies**: Uses only standard Python 3 (`urllib`, `json`, `hmac`, `hashlib`, `webbrowser`). No `pip install` or external packages required.
- **Direct API Integration**: Reverse-engineers USTA's Clubspark GraphQL endpoint and player ranking APIs (with HMAC-SHA256 authentication) to pull rosters and standings in seconds.
- **Live UTR Rating Integration**: Concurrently queries Universal Tennis Rating (UTR singles and doubles, two-decimal accuracy) with geographic location disambiguation.
- **Tracked Players Config & Highlighted Border**: Provide a `tracked_players.txt` file (one player name or UAID per line); matching players are highlighted with a prominent gold border and badge in the interactive dashboard, included in a "Tracked Only" filter, and marked in console output.
- **Multi-Division & Multi-Event Tournament Support**:
  - Automatically recognizes tournaments with multiple events (e.g., 12U and 14U Boys and Girls across 4 events).
  - Players are automatically evaluated against the official standings list corresponding to their specific registered division, preventing players in different divisions from showing as false "Unranked".
  - Terminal summary groups top players and tracked players by division.
  - Interactive Division Tab Bar in the HTML dashboard lets you switch seamlessly between "All Divisions" and individual events (e.g., `👦 Boys' 14s`, `👧 Girls' 12s`), updating player rankings, statistics, and CSV exports dynamically.
- **Multiple Input Formats Supported**:
  - Full Tournament URL (e.g. `https://playtennis.usta.com/.../players/<id>`)
  - Public USTA Sanction Tournament ID (e.g. `26-17452`, `26-72314`, automatically resolved via search API)
  - Tournament database UUID (e.g. `754482C7-13BA-4900-BE3B-FEE68EF50BE0`)
- **Self-Contained Interactive HTML Dashboard**:
  - **Division Switcher Tabs**: Dedicated tabs with live player counts for each division/event in the tournament.
  - **Live Search & Tracked Filter**: Instant filtering by player name, city, state, or filter to "Tracked Only".
  - **Highlighted Player Row**: Tracked players feature a prominent glowing amber border encircling the whole row and a ⭐ icon next to their name.
  - **Two-Way Column Sorting**: Sort by UTR, National Rank, Section Rank, Points, Match Record (W/L), Name, Event, etc.
  - **All-Rankings Modal**: Click on any player to see all ranking lists they hold (Quota, Seeding, other age divisions).
  - **Direct Profile Links**: One-click links directly to each player's official USTA profile page and UTR profile.
  - **CSV Export**: Export the ranked tournament roster (including UTR ratings, Event, and Tracked status) to CSV with a single click.
  - **Automatic Browser Launch**: Automatically opens the generated dashboard in your default browser.

---

## Quick Start

### 1. Run the default sample tournament (fetches USTA rankings + UTR scores):
```bash
python usta_rankings.py
```

### 2. Track specific players via config file:
Create `tracked_players.txt` in the folder (or use `--tracked <file>`) with one name or UAID per line:
```text
# tracked_players.txt
2019333897
Austin He
Shlok Donga
```
Run as normal:
```bash
python usta_rankings.py 26-17452
```
Matching players will have a prominent highlighted border in the HTML dashboard and be marked with `⭐` in the terminal.

### 3. Run with any tournament URL:
```bash
python usta_rankings.py "https://playtennis.usta.com/Competitions/princetontennisprogram/Tournaments/players/754482C7-13BA-4900-BE3B-FEE68EF50BE0"
```

### 4. Run with a USTA Sanction Tournament ID directly:
```bash
python usta_rankings.py 26-17452
```

### 5. Multi-Division Tournaments (e.g. 12U & 14U Boys and Girls):
For tournaments hosting multiple divisions (like `26-72314`):
```bash
python usta_rankings.py 26-72314
```
- The terminal summary groups top players and tracked players by division.
- The generated HTML dashboard provides interactive tabs to switch between all divisions and individual events.

### 6. Filter by Division (`-d` / `--division`):
You can filter to a specific division or age group directly:
```bash
# Filter to all 14U events (Boys 14 and Girls 14):
python usta_rankings.py 26-72314 -d 14

# Filter to Boys 14 only:
python usta_rankings.py 26-72314 -d b14

# Filter to Girls 12 only:
python usta_rankings.py 26-72314 -d g12
```

### 7. Check a different age division (Auto-detected or via Shortcuts):
For single-division tournaments, the script automatically detects the division from the tournament title (e.g. `14s`, `12s`, `16s`). You can also use convenient shortcuts with `-l`:
```bash
# Auto-detects 14U from tournament title:
python usta_rankings.py "https://playtennis.usta.com/Competitions/teamsharkattacktennis/Tournaments/players/C7A7F321-7188-4EA0-9936-A76B3BE18854"

# Use shortcuts: 14, B14, G14, 12, B12, G12, 16, B16, G16, 18, B18, G18
python usta_rankings.py <tournament> -l 14
python usta_rankings.py <tournament> -l G14
```

### 8. Skip UTR lookup to speed up execution:
```bash
python usta_rankings.py 26-17452 --no-utr
```

---

## CLI Options

| Argument / Flag | Description | Default |
|-----------------|-------------|---------|
| `tournament` | Tournament URL, UUID, or Sanction ID (e.g. `26-17452`, `26-72314`) | Default tournament |
| `--division`, `-d` | Filter specific division/event (e.g. `12`, `14`, `B14`, `G12`, `Boys 14`) | All divisions |
| `--list-name`, `-l` | Target ranking list name or shortcut (`14`, `B14`, `G14`, etc.) | Auto-detected per division or from title |
| `--output`, `-o` | Custom output HTML filename | `usta_rankings_<id>.html` |
| `--tracked`, `-t` | Path to text config file of tracked players | `tracked_players.txt` (if present) |
| `--what-if`, `-w` | Simulate unregistered player(s) by name or USTA ID to see where they would rank (repeatable) | `'Noah Rao'` (if not registered) |
| `--no-default-what-if` | Disable automatic What-If simulation of `'Noah Rao'` when not registered | `False` |
| `--no-browser` | Generate HTML file without auto-opening in browser | `False` |
| `--no-utr` | Skip fetching UTR scores for players | `False` |

---

## Standalone UTR API Client (`utr_api.py`)

You can also use the included `utr_api.py` module independently to look up any player's UTR score directly from the command line:

```bash
python utr_api.py "Austin He"
```

Output:
```json
{
  "utr_id": "3167191",
  "singles_utr": 6.3,
  "singles_utr_display": "6.30",
  "doubles_utr": 6.44,
  "doubles_utr_display": "6.44",
  "singles_reliability": 100,
  "doubles_reliability": 100,
  "profile_url": "https://app.utrsports.net/profiles/3167191",
  "location": "West Chester, PA",
  "age": 13
}
```

---

## Match Tennis App (MTA) Style Rankings Snapshot & Planning Guide (`mta_snapshot.py`)

Replicates Match Tennis App's **Rankings Snapshot** and adds an actionable **Tournament Planning & Threshold Guide**:
- **Best 6 Tracking**: Evaluates the rolling 52-week window to identify the top 6 singles tournaments (100%) and top 6 doubles tournaments (15%) counting toward national rankings.
- **The "Floor" Indicator**: Highlights the 6th counting tournament's score—the exact point threshold a new tournament must beat to increase total ranking points.
- **🎯 Tournament Planning & Threshold Guide**: Automatically computes the minimum finish needed across Level 7, Level 6, Level 5, and Doubles based on the player's floor:
  - **Level 7 ROI Analysis**: Instantly flags whether an L7 is worth playing (e.g. if floor &ge; 44, flags as "🚫 Not Recommended / 0 Net Points"; if floor &lt; 44, shows Champion requirement and net gain).
  - **Level 6 Minimum Finish Threshold**: Calculates the exact round needed to gain ranking points (Quarterfinalist, Consolation Winner, Semifinalist, Finalist, or Champion) and net point gains (+pts).
  - **Level 5 High-Impact Upside**: Outlines points gained from Round of 16 (132 pts), QF (198 pts), and Champion (660 pts).
  - **Doubles Strategy**: Highlights open doubles slots with 15% combined ranking points and zero floor penalty against singles scores.
- **🛡️ Points Defense Roadmap**: Proactively identifies upcoming expiring tournaments (drops in &le; 35d urgent, &le; 75d warning) with specific recommended defense actions (e.g., "Target L6 Finalist before May 2027 to defend 99 pts").
- **52-Week Expiration Timeline**: Month-by-month drop-off timeline (rolling 12 months) and countdown badges for all counting events.
- **Player-Isolated Data & Local Caching**: Tournament histories and timelines are kept strictly separate per player (`results_<uaid>.json` on disk and `mta_tournaments_<uaid>` in browser storage).
- **📋 Paste Results**: Instantly paste copied table rows or JSON directly from the USTA player results tab into the dashboard.
- **⚡ 1-Click Browser Sync**: Zero-typing console snippet to export live tournament history directly from your logged-in USTA page.

### Run by Player Name:
```bash
python mta_snapshot.py "Noah Rao"
python mta_snapshot.py "Jingyi Lu"
python mta_snapshot.py "Liam Monagle"
```

### Run by USTA UAID:
```bash
python mta_snapshot.py 2018975354
```

### Batch Update All Tracked Players:
```bash
# Updates Noah Rao, Liam Monagle, Jingyi Lu, Nolan Fugh, Austin He live from USTA
python mta_snapshot.py --all --no-browser
```

### Clear Cache & Refresh Clean from USTA:
```bash
# Clear local tournament cache and fetch clean official USTA data
python mta_snapshot.py "Liam Monagle" --clear-cache
python mta_snapshot.py --all --clear-cache --no-browser
```

### Load saved tournament results:
```bash
python mta_snapshot.py "Noah Rao" --load results_2018975354.json
```

---

## License
MIT License
