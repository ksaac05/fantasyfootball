import unicodedata
import re
import streamlit as st
import nflreadpy as nfl
import pandas as pd
import numpy as np
import requests
import plotly.graph_objects as go
import plotly.express as px
from espn_api.football import League as EspnLeague

# ---------------------------------------------------------
# Page Config
# ---------------------------------------------------------
st.set_page_config(
    page_title="2026 ESPN Fantasy Championship Hub",
    page_icon="🏆",
    layout="wide",
)

# ---------------------------------------------------------
# Name Normalization & Data Loading
# ---------------------------------------------------------
def normalize_name(name: str) -> str:
    """Normalize player names for matching between ESPN and nflverse."""
    if not isinstance(name, str):
        return ""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("utf-8")
    name = name.lower().strip()
    name = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", name)
    name = re.sub(r"[^a-z0-9\s]", "", name)
    return re.sub(r"\s+", " ", name).strip()


@st.cache_data(ttl=3600)
def get_nfl_state():
    """Fetch current NFL season and week."""
    try:
        resp = requests.get("https://api.sleeper.app/v1/state/nfl", timeout=10)
        resp.raise_for_status()
        data = resp.json()
        return int(data.get("season", 2026)), int(data.get("week", 15))
    except Exception:
        return 2026, 15


@st.cache_data(ttl=3600)
def load_nfl_data(season: int):
    """Safely load weekly player stats and schedules via nflreadpy."""
    try:
        stats_raw = nfl.load_player_stats(seasons=[season])
    except TypeError:
        stats_raw = nfl.load_player_stats([season])

    try:
        sched_raw = nfl.load_schedules(seasons=[season])
    except TypeError:
        sched_raw = nfl.load_schedules([season])

    stats_df = stats_raw.to_pandas() if hasattr(stats_raw, "to_pandas") else pd.DataFrame(stats_raw)
    sched_df = sched_raw.to_pandas() if hasattr(sched_raw, "to_pandas") else pd.DataFrame(sched_raw)

    # Standardize key column names across nflverse schema versions
    if "player_display_name" not in stats_df.columns:
        if "player_name" in stats_df.columns:
            stats_df["player_display_name"] = stats_df["player_name"]
        elif "full_name" in stats_df.columns:
            stats_df["player_display_name"] = stats_df["full_name"]

    if "recent_team" not in stats_df.columns:
        if "team" in stats_df.columns:
            stats_df["recent_team"] = stats_df["team"]
        else:
            stats_df["recent_team"] = "FA"

    # Keep regular season weeks (1-18) if season_type exists
    if "season_type" in stats_df.columns:
        stats_df = stats_df[stats_df["season_type"] == "REG"].copy()

    return stats_df, sched_df


@st.cache_data(ttl=600)
def load_espn_league(league_id: int, year: int, espn_s2: str = "", swid: str = "", week: int = 15):
    """Connect to a public or private ESPN Fantasy Football league safely."""
    try:
        if espn_s2.strip() and swid.strip():
            league = EspnLeague(league_id=league_id, year=year, espn_s2=espn_s2.strip(), swid=swid.strip())
        else:
            league = EspnLeague(league_id=league_id, year=year)

        teams_data = {}
        injury_lookup = {}

        for team in league.teams:
            # Handle espn-api variations in owner field
            owner_str = ""
            if getattr(team, "owner", None):
                owner_str = str(team.owner)
            elif getattr(team, "owners", None) and isinstance(team.owners, list) and len(team.owners) > 0:
                first_owner = team.owners[0]
                if isinstance(first_owner, dict):
                    owner_str = first_owner.get("displayName", "")
                else:
                    owner_str = str(first_owner)

            t_name = f"{team.team_name} ({owner_str})" if owner_str else str(team.team_name)
            roster_list = []
            for p in getattr(team, "roster", []):
                norm = normalize_name(getattr(p, "name", ""))
                inj = getattr(p, "injuryStatus", "ACTIVE") or "ACTIVE"
                injury_lookup[norm] = inj
                roster_list.append(
                    {
                        "name": getattr(p, "name", "Unknown"),
                        "norm_name": norm,
                        "pos": getattr(p, "position", ""),
                        "pro_team": getattr(p, "proTeam", ""),
                        "slot": getattr(p, "lineupSlot", ""),
                        "injury": inj,
                        "espn_proj": getattr(p, "projected_points", 0.0) or 0.0,
                    }
                )
            teams_data[t_name] = {
                "team_id": getattr(team, "team_id", 0),
                "team_name": getattr(team, "team_name", t_name),
                "wins": getattr(team, "wins", 0),
                "losses": getattr(team, "losses", 0),
                "roster": roster_list,
            }

        # Pull available ESPN Free Agents across skill positions
        free_agents = []
        for pos in ["QB", "RB", "WR", "TE"]:
            try:
                fas = league.free_agents(week=week, size=40, position=pos)
                for p in fas:
                    norm = normalize_name(getattr(p, "name", ""))
                    inj = getattr(p, "injuryStatus", "ACTIVE") or "ACTIVE"
                    injury_lookup[norm] = inj
                    free_agents.append(
                        {
                            "name": getattr(p, "name", "Unknown"),
                            "norm_name": norm,
                            "pos": pos,
                            "pro_team": getattr(p, "proTeam", ""),
                            "injury": inj,
                            "pct_owned": getattr(p, "percent_owned", 0.0) or 0.0,
                            "espn_proj": getattr(p, "projected_points", 0.0) or 0.0,
                        }
                    )
            except Exception:
                pass

        # Pull current week's box scores / head-to-head matchups
        matchups = []
        try:
            box_scores = league.box_scores(week)
            for b in box_scores:
                home_name = b.home_team.team_name if getattr(b, "home_team", None) else "BYE"
                away_name = b.away_team.team_name if getattr(b, "away_team", None) else "BYE"
                matchups.append(
                    {
                        "home_team": home_name,
                        "away_team": away_name,
                        "home_proj": getattr(b, "home_projected", 0.0),
                        "away_proj": getattr(b, "away_projected", 0.0),
                    }
                )
        except Exception:
            pass

        league_title = getattr(getattr(league, "settings", None), "name", f"League {league_id}")
        return {
            "ok": True,
            "league_name": league_title,
            "teams": teams_data,
            "free_agents": pd.DataFrame(free_agents),
            "injury_lookup": injury_lookup,
            "matchups": matchups,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------
# Scoring & Analytics Helpers
# ---------------------------------------------------------
def compute_fantasy_points(df: pd.DataFrame, ppr_weight: float = 1.0, pass_td_pts: float = 4.0) -> pd.Series:
    def col(name):
        return pd.to_numeric(df[name], errors="coerce").fillna(0) if name in df.columns else 0

    ints = col("passing_interceptions") if "passing_interceptions" in df.columns else col("interceptions")

    return (
        col("passing_yards") * 0.04
        + col("passing_tds") * pass_td_pts
        - ints * 2.0
        + col("rushing_yards") * 0.1
        + col("rushing_tds") * 6.0
        + col("receptions") * ppr_weight
        + col("receiving_yards") * 0.1
        + col("receiving_tds") * 6.0
        + col("fumbles_lost") * -2.0
        + col("sack_fumbles_lost") * -2.0
        + col("passing_2pt_conversions") * 2.0
        + col("rushing_2pt_conversions") * 2.0
        + col("receiving_2pt_conversions") * 2.0
    )


def get_game_environment(team: str, week: int, sched_df: pd.DataFrame) -> dict:
    default = {
        "opp": None,
        "matchup_label": "BYE",
        "implied_total": 22.0,
        "spread": 0.0,
        "game_total": 44.0,
        "environment_alert": "N/A",
        "env_multiplier": 1.0,
    }
    if sched_df.empty or not team or "week" not in sched_df.columns:
        return default

    wk_games = sched_df[sched_df["week"] == week]
    home_match = wk_games[wk_games["home_team"] == team]
    away_match = wk_games[wk_games["away_team"] == team]

    if not home_match.empty:
        row = home_match.iloc[0]
        opp = row["away_team"]
        label = f"vs {opp}"
        is_home = True
    elif not away_match.empty:
        row = away_match.iloc[0]
        opp = row["home_team"]
        label = f"@ {opp}"
        is_home = False
    else:
        return default

    total_line = float(row["total_line"]) if pd.notna(row.get("total_line")) else 44.0
    spread_line = float(row["spread_line"]) if pd.notna(row.get("spread_line")) else 0.0
    team_spread = -spread_line if is_home else spread_line
    implied_total = round((total_line / 2.0) - (team_spread / 2.0), 1)

    roof = str(row.get("roof", "")).lower()
    temp = row.get("temp")
    wind = row.get("wind")

    alerts = []
    env_mult = 1.0

    if roof in {"dome", "closed"}:
        alerts.append("🏟️ Dome")
        env_mult += 0.02
    else:
        if pd.notna(wind) and float(wind) >= 15:
            alerts.append(f"💨 Wind ({int(float(wind))} mph)")
            env_mult -= 0.06
        if pd.notna(temp) and float(temp) <= 25:
            alerts.append(f"🥶 Cold ({int(float(temp))}°F)")
            env_mult -= 0.03

    if implied_total >= 26.5:
        alerts.append(f"🔥 Shootout ({implied_total})")
        env_mult += 0.05
    elif implied_total <= 18.0:
        alerts.append(f"🧊 Low Total ({implied_total})")
        env_mult -= 0.05

    env_str = " | ".join(alerts) if alerts else f"Normal (Imp: {implied_total})"

    return {
        "opp": opp,
        "matchup_label": label,
        "implied_total": implied_total,
        "spread": team_spread,
        "game_total": total_line,
        "environment_alert": env_str,
        "env_multiplier": round(env_mult, 3),
    }


def compute_defense_vs_position(stats_df: pd.DataFrame) -> pd.DataFrame:
    if "opponent_team" not in stats_df.columns:
        return pd.DataFrame()

    pos_df = stats_df[stats_df["position"].isin(["QB", "RB", "WR", "TE"])].copy()
    game_allowed = (
        pos_df.groupby(["opponent_team", "position", "week"], as_index=False)["fantasy_pts"]
        .sum()
    )
    avg_allowed = (
        game_allowed.groupby(["opponent_team", "position"], as_index=False)["fantasy_pts"]
        .mean()
        .rename(columns={"fantasy_pts": "avg_pts_allowed"})
    )
    avg_allowed["def_rank"] = avg_allowed.groupby("position")["avg_pts_allowed"].rank(ascending=True)
    pos_means = avg_allowed.groupby("position")["avg_pts_allowed"].transform("mean")
    avg_allowed["matchup_multiplier"] = (avg_allowed["avg_pts_allowed"] / pos_means).clip(0.80, 1.25)
    return avg_allowed


def compute_playoff_sos(team: str, pos: str, sched_df: pd.DataFrame, dvp_df: pd.DataFrame, playoff_weeks=(15, 16, 17)):
    ranks = []
    matchups = []
    for wk in playoff_weeks:
        env = get_game_environment(team, wk, sched_df)
        opp = env["opp"]
        if not opp:
            matchups.append(f"W{wk}: BYE")
            continue
        if not dvp_df.empty:
            m_row = dvp_df[(dvp_df["opponent_team"] == opp) & (dvp_df["position"] == pos)]
            rank = int(round(m_row.iloc[0]["def_rank"])) if not m_row.empty else 16
        else:
            rank = 16
        ranks.append(rank)
        matchups.append(f"W{wk}: {env['matchup_label']} (#{rank})")

    avg_rank = round(float(np.mean(ranks)), 1) if ranks else 16.0
    if avg_rank >= 22:
        grade = "🟢 Smash Playoff Schedule"
    elif avg_rank >= 15:
        grade = "🟡 Neutral Playoff Schedule"
    else:
        grade = "🔴 Tough Playoff Schedule"

    return avg_rank, grade, " | ".join(matchups)


def evaluate_player(
    player_name: str,
    stats_df: pd.DataFrame,
    sched_df: pd.DataFrame,
    dvp_df: pd.DataFrame,
    espn_injury_map: dict,
    target_week: int,
):
    p_games = stats_df[stats_df["player_display_name"] == player_name].sort_values("week")
    if p_games.empty:
        return None

    latest_row = p_games.iloc[-1]
    pos = latest_row["position"]
    team = latest_row.get("recent_team", "FA")

    norm = normalize_name(player_name)
    raw_status = espn_injury_map.get(norm, "ACTIVE").upper()
    status_display = "Healthy" if raw_status in {"ACTIVE", "NORMAL"} else raw_status.title()

    season_avg = float(p_games["fantasy_pts"].mean())
    last4 = p_games.tail(4)
    recent_avg = float(last4["fantasy_pts"].mean())
    floor_pts = float(p_games["fantasy_pts"].quantile(0.25))
    ceiling_pts = float(p_games["fantasy_pts"].quantile(0.85))

    boom_thresh = {"QB": 24.0, "RB": 18.0, "WR": 18.0, "TE": 14.0}.get(pos, 18.0)
    bust_thresh = {"QB": 12.0, "RB": 8.0, "WR": 8.0, "TE": 5.0}.get(pos, 8.0)
    boom_pct = round((p_games["fantasy_pts"] >= boom_thresh).mean() * 100, 0)
    bust_pct = round((p_games["fantasy_pts"] <= bust_thresh).mean() * 100, 0)

    avg_targets = float(last4["targets"].mean()) if "targets" in last4.columns else 0.0
    avg_carries = float(last4["carries"].mean()) if "carries" in last4.columns else 0.0

    env = get_game_environment(team, target_week, sched_df)
    opp = env["opp"]
    dvp_mult = 1.0
    def_rank = 16
    if opp and not dvp_df.empty:
        m_row = dvp_df[(dvp_df["opponent_team"] == opp) & (dvp_df["position"] == pos)]
        if not m_row.empty:
            dvp_mult = float(m_row.iloc[0]["matchup_multiplier"])
            def_rank = int(round(m_row.iloc[0]["def_rank"]))

    base_proj = (0.55 * recent_avg) + (0.45 * season_avg)
    projected_pts = 0.0 if env["matchup_label"] == "BYE" else round(base_proj * dvp_mult * env["env_multiplier"], 2)

    if raw_status in {"OUT", "INJURY_RESERVE", "IR", "SUSPENSION", "SUSPENDED"} or env["matchup_label"] == "BYE":
        projected_pts = 0.0
    elif raw_status == "DOUBTFUL":
        projected_pts = round(projected_pts * 0.25, 2)
    elif raw_status == "QUESTIONABLE":
        projected_pts = round(projected_pts * 0.90, 2)

    sos_rank, sos_grade, sos_details = compute_playoff_sos(team, pos, sched_df, dvp_df)

    hist_cols = [c for c in ["week", "opponent_team", "fantasy_pts"] if c in p_games.columns]

    return {
        "Player": player_name,
        "Pos": pos,
        "Team": team,
        "Matchup": env["matchup_label"],
        "DvP Rank": f"#{def_rank} vs {pos}" if opp else "BYE",
        "Vegas & Weather": env["environment_alert"],
        "Status": status_display,
        "Projected Pts": projected_pts,
        "Floor (25%)": round(floor_pts, 2),
        "Ceiling (85%)": round(ceiling_pts, 2),
        "Boom %": f"{int(boom_pct)}%",
        "Bust %": f"{int(bust_pct)}%",
        "Last 4 Avg": round(recent_avg, 2),
        "Season Avg": round(season_avg, 2),
        "Targets (L4)": round(avg_targets, 1),
        "Carries (L4)": round(avg_carries, 1),
        "Playoff SOS": sos_grade,
        "Playoff Schedule (W15-17)": sos_details,
        "history": p_games[hist_cols],
    }


def optimize_espn_lineup(roster_evals: list, sort_metric: str = "Projected Pts"):
    """Select the optimal standard ESPN starting lineup (1 QB, 2 RB, 2 WR, 1 TE, 1 FLEX)."""
    df = pd.DataFrame(roster_evals).sort_values(sort_metric, ascending=False).copy()
    used = set()
    lineup = []

    slots = [
        ("QB", ["QB"]),
        ("RB1", ["RB"]),
        ("RB2", ["RB"]),
        ("WR1", ["WR"]),
        ("WR2", ["WR"]),
        ("TE", ["TE"]),
        ("FLEX (RB/WR/TE)", ["RB", "WR", "TE"]),
    ]

    for slot_label, eligible_pos in slots:
        candidates = df[(df["Pos"].isin(eligible_pos)) & (~df["Player"].isin(used))]
        if not candidates.empty:
            pick = candidates.iloc[0]
            used.add(pick["Player"])
            row_dict = pick.to_dict()
            row_dict["Recommended Slot"] = slot_label
            lineup.append(row_dict)

    bench = df[~df["Player"].isin(used)].copy()
    return pd.DataFrame(lineup), bench


# ---------------------------------------------------------
# Sidebar: ESPN League Sync & Scoring Settings
# ---------------------------------------------------------
current_season, current_week = get_nfl_state()

st.sidebar.header("🏆 ESPN Championship Settings")
season_input = st.sidebar.number_input("NFL Season", min_value=2020, max_value=2026, value=current_season)
target_week = st.sidebar.number_input("Target Lineup Week", min_value=1, max_value=18, value=current_week)

scoring_format = st.sidebar.selectbox(
    "ESPN Reception Scoring",
    options=["PPR (1.0)", "Half-PPR (0.5)", "Standard (0.0)"],
    index=0,
)
pass_td_format = st.sidebar.selectbox(
    "Passing TD Scoring",
    options=["4-Pt Pass TD", "6-Pt Pass TD"],
    index=0,
)

ppr_val = {"PPR (1.0)": 1.0, "Half-PPR (0.5)": 0.5, "Standard (0.0)": 0.0}[scoring_format]
pass_td_val = 6.0 if pass_td_format == "6-Pt Pass TD" else 4.0

st.sidebar.divider()
st.sidebar.subheader("🔗 ESPN League Sync")
espn_league_id = st.sidebar.text_input(
    "ESPN League ID",
    placeholder="Found in your ESPN league URL (leagueId=...)",
)

with st.sidebar.expander("🔒 Private League Cookies (Optional)"):
    st.caption(
        "If your ESPN league is private, open ESPN Fantasy in Chrome/Edge → DevTools (`F12`) → "
        "**Application → Cookies → fantasy.espn.com** and paste `espn_s2` and `SWID`."
    )
    espn_s2_cookie = st.text_input("espn_s2", type="password")
    swid_cookie = st.text_input("SWID (include curly braces { })", placeholder="{XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX}")

if st.sidebar.button("🔄 Refresh Live Data"):
    st.cache_data.clear()
    st.rerun()

# ---------------------------------------------------------
# Load NFL & ESPN Data
# ---------------------------------------------------------
st.title("🏆 ESPN Fantasy Football Championship Command Center")
st.caption(
    f"Live 2026 NFL Analytics (`nflreadpy` + `espn-api`) | "
    f"Season **{season_input}** | Evaluating **Week {target_week}** | {scoring_format} • {pass_td_format}"
)

try:
    with st.spinner("Loading 2026 player stats, Vegas lines, and weather alerts..."):
        raw_stats, schedules = load_nfl_data(int(season_input))
except Exception as e:
    st.error(f"Failed to load NFL stats via `nflreadpy`: {e}")
    st.stop()

if raw_stats.empty:
    st.error("No player statistics found for the selected season.")
    st.stop()

skill_stats = raw_stats[raw_stats["position"].isin(["QB", "RB", "WR", "TE"])].copy()
skill_stats["fantasy_pts"] = compute_fantasy_points(skill_stats, ppr_weight=ppr_val, pass_td_pts=pass_td_val)
skill_stats["norm_name"] = skill_stats["player_display_name"].apply(normalize_name)
dvp_table = compute_defense_vs_position(skill_stats)

norm_to_display = skill_stats.groupby("norm_name")["player_display_name"].first().to_dict()

player_totals = (
    skill_stats.groupby("player_display_name", as_index=False)["fantasy_pts"]
    .sum()
    .sort_values("fantasy_pts", ascending=False)
)
all_players = player_totals["player_display_name"].dropna().unique().tolist()

# Sync ESPN League if ID entered
espn_data = None
my_roster_display_names = []
my_team_obj = None
espn_injury_map = {}

if espn_league_id.strip().isdigit():
    espn_data = load_espn_league(
        league_id=int(espn_league_id.strip()),
        year=int(season_input),
        espn_s2=espn_s2_cookie,
        swid=swid_cookie,
        week=int(target_week),
    )
    if espn_data["ok"]:
        espn_injury_map = espn_data["injury_lookup"]
        team_names = list(espn_data["teams"].keys())
        if team_names:
            selected_espn_team = st.sidebar.selectbox("Select Your ESPN Team", team_names)
            my_team_obj = espn_data["teams"][selected_espn_team]

            for p in my_team_obj["roster"]:
                matched_display = norm_to_display.get(p["norm_name"])
                if matched_display and matched_display not in my_roster_display_names:
                    my_roster_display_names.append(matched_display)

            st.sidebar.success(
                f"Connected to **{espn_data['league_name']}** ({my_team_obj['wins']}-{my_team_obj['losses']})"
            )
    else:
        st.sidebar.error(f"ESPN Connection Error: {espn_data['error']}")

# ---------------------------------------------------------
# Navigation Tabs
# ---------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "📋 Auto-Lineup & Matchup",
        "⚔️ Head-to-Head Start/Sit",
        "📅 Playoff Schedule (Wks 15–17)",
        "💎 ESPN Waiver Wire Gems",
        "🛡️ Defense vs. Position (DvP)",
    ]
)

# =========================================================
# TAB 1: FULL ESPN ROSTER OPTIMIZER & OPPONENT MATCHUP
# =========================================================
with tab1:
    st.subheader("📋 Optimal Starting Lineup Generator")
    strategy_mode = st.radio(
        "Championship Strategy Mode:",
        options=[
            "Balanced (Highest Projected Pts)",
            "Favorite / Protect Lead (Highest Safe Floor)",
            "Underdog / Need Upside (Highest Boom Ceiling)",
        ],
        horizontal=True,
    )

    sort_col = "Projected Pts"
    if "Safe Floor" in strategy_mode:
        sort_col = "Floor (25%)"
    elif "Boom Ceiling" in strategy_mode:
        sort_col = "Ceiling (85%)"

    if my_roster_display_names:
        if espn_data and espn_data["matchups"] and my_team_obj:
            t_short = my_team_obj["team_name"]
            for m in espn_data["matchups"]:
                if m["home_team"] == t_short or m["away_team"] == t_short:
                    opp_name = m["away_team"] if m["home_team"] == t_short else m["home_team"]
                    my_espn_p = m["home_proj"] if m["home_team"] == t_short else m["away_proj"]
                    opp_espn_p = m["away_proj"] if m["home_team"] == t_short else m["home_proj"]
                    diff_proj = round(float(my_espn_p) - float(opp_espn_p), 1)
                    hint = (
                        "You're favored — consider **Safe Floor** mode!"
                        if diff_proj >= 8
                        else "You're an underdog — consider **Boom Ceiling** mode!"
                        if diff_proj <= -8
                        else "Tight matchup — **Balanced** mode recommended."
                    )
                    st.info(
                        f"**Week {target_week} ESPN Matchup:** `{t_short}` (ESPN Proj: **{my_espn_p}**) vs. "
                        f"`{opp_name}` (ESPN Proj: **{opp_espn_p}**) • {hint}"
                    )
                    break

        roster_evals = [
            evaluate_player(name, skill_stats, schedules, dvp_table, espn_injury_map, int(target_week))
            for name in my_roster_display_names
        ]
        roster_evals = [e for e in roster_evals if e is not None]

        if roster_evals:
            starters_df, bench_df = optimize_espn_lineup(roster_evals, sort_metric=sort_col)
            total_model_proj = round(starters_df["Projected Pts"].sum(), 2)
            st.success(f"### 🏆 Recommended Starting Lineup (Model Projected Total: **{total_model_proj} pts**)")

            starter_cols = [
                "Recommended Slot",
                "Player",
                "Pos",
                "Matchup",
                "DvP Rank",
                "Vegas & Weather",
                "Status",
                "Projected Pts",
                "Floor (25%)",
                "Ceiling (85%)",
                "Boom %",
            ]
            st.dataframe(starters_df[starter_cols], use_container_width=True, hide_index=True)

            if not bench_df.empty:
                st.markdown("#### 🪑 Recommended Bench")
                bench_cols = [
                    "Player",
                    "Pos",
                    "Matchup",
                    "DvP Rank",
                    "Vegas & Weather",
                    "Status",
                    "Projected Pts",
                    "Floor (25%)",
                    "Ceiling (85%)",
                ]
                st.dataframe(bench_df[bench_cols], use_container_width=True, hide_index=True)
    else:
        st.info(
            "👈 Enter your **ESPN League ID** in the left sidebar to auto-import your entire roster and generate "
            "an optimal starting lineup—or use the **Head-to-Head Start/Sit** tab to manually compare any players."
        )

# =========================================================
# TAB 2: HEAD-TO-HEAD START / SIT COMPARISON
# =========================================================
with tab2:
    st.subheader("⚔️ Compare Specific Start / Sit Decisions")
    default_compare = my_roster_display_names[:4] if len(my_roster_display_names) >= 2 else all_players[:3]

    selected_players = st.multiselect(
        "Select 2 to 6 players you are debating between:",
        options=all_players,
        default=default_compare,
        max_selections=6,
    )

    if len(selected_players) < 2:
        st.info("Select at least **2 players** above to compare.")
    else:
        evals = [
            evaluate_player(name, skill_stats, schedules, dvp_table, espn_injury_map, int(target_week))
            for name in selected_players
        ]
        evals = [e for e in evals if e is not None]
        eval_df = pd.DataFrame(evals).sort_values(sort_col, ascending=False).reset_index(drop=True)

        winner = eval_df.iloc[0]
        runner_up = eval_df.iloc[1]
        edge = round(winner[sort_col] - runner_up[sort_col], 2)

        st.success(
            f"### ✅ Start **{winner['Player']}** ({winner['Pos']} - {winner['Team']})\n"
            f"**{sort_col}:** `{winner[sort_col]} pts` (+{edge} over **{runner_up['Player']}**) | "
            f"**Matchup:** `{winner['Matchup']}` ({winner['DvP Rank']}) | "
            f"**Environment:** `{winner['Vegas & Weather']}`"
        )

        comp_cols = [
            "Player",
            "Pos",
            "Matchup",
            "DvP Rank",
            "Vegas & Weather",
            "Status",
            "Projected Pts",
            "Floor (25%)",
            "Ceiling (85%)",
            "Boom %",
            "Bust %",
            "Last 4 Avg",
            "Targets (L4)",
            "Carries (L4)",
        ]
        st.dataframe(eval_df[comp_cols], use_container_width=True, hide_index=True)

        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### Floor vs. Projection vs. Ceiling")
            fig_range = go.Figure()
            for _, r in eval_df.iterrows():
                fig_range.add_trace(
                    go.Scatter(
                        x=[r["Floor (25%)"], r["Projected Pts"], r["Ceiling (85%)"]],
                        y=[r["Player"], r["Player"], r["Player"]],
                        mode="lines+markers+text",
                        text=[f"{r['Floor (25%)']}", f"{r['Projected Pts']}", f"{r['Ceiling (85%)']}"],
                        textposition="top center",
                        marker=dict(size=[10, 14, 10]),
                        name=r["Player"],
                    )
                )
            fig_range.update_layout(xaxis_title="Fantasy Points", showlegend=False, height=340)
            st.plotly_chart(fig_range, use_container_width=True)

        with c2:
            st.markdown("#### Weekly Scoring Trajectory")
            fig_trend = go.Figure()
            for item in evals:
                hist = item["history"]
                fig_trend.add_trace(
                    go.Scatter(x=hist["week"], y=hist["fantasy_pts"], mode="lines+markers", name=item["Player"])
                )
            fig_trend.update_layout(xaxis_title="Week", yaxis_title="Points", hovermode="x unified", height=340)
            st.plotly_chart(fig_trend, use_container_width=True)

# =========================================================
# TAB 3: PLAYOFF SCHEDULE STRENGTH (WEEKS 15–17)
# =========================================================
with tab3:
    st.subheader("📅 Fantasy Playoff Matchup Roadmap (Weeks 15–17)")
    pool = my_roster_display_names if my_roster_display_names else all_players[:30]
    sos_rows = []
    for name in pool:
        p_info = skill_stats[skill_stats["player_display_name"] == name].iloc[-1]
        team = p_info.get("recent_team", "FA")
        pos = p_info["position"]
        avg_rk, grade, details = compute_playoff_sos(team, pos, schedules, dvp_table)
        sos_rows.append(
            {
                "Player": name,
                "Pos": pos,
                "Team": team,
                "Playoff Outlook": grade,
                "Avg Opp Def Rank (Higher = Easier)": avg_rk,
                "Weeks 15–17 Matchups": details,
            }
        )

    sos_df = pd.DataFrame(sos_rows).sort_values("Avg Opp Def Rank (Higher = Easier)", ascending=False)
    st.dataframe(sos_df, use_container_width=True, hide_index=True)

# =========================================================
# TAB 4: ESPN WAIVER WIRE & HANDCUFF FINDER
# =========================================================
with tab4:
    st.subheader("💎 ESPN Waiver Wire Breakouts & Playoff Stashes")
    pos_waiver = st.selectbox("Filter Position", ["ALL", "RB", "WR", "TE", "QB"], key="waiver_pos")

    max_wk = int(skill_stats["week"].max())
    recent_3 = skill_stats[skill_stats["week"] >= max_wk - 2].copy()
    if "targets" not in recent_3.columns:
        recent_3["targets"] = 0.0
    if "carries" not in recent_3.columns:
        recent_3["carries"] = 0.0

    surge_df = (
        recent_3.groupby(["player_display_name", "norm_name", "position", "recent_team"], as_index=False)
        .agg(
            games_l3=("week", "count"),
            avg_pts_l3=("fantasy_pts", "mean"),
            avg_targets_l3=("targets", "mean"),
            avg_carries_l3=("carries", "mean"),
        )
    )
    surge_df["opportunities_l3"] = surge_df["avg_targets_l3"].fillna(0) + surge_df["avg_carries_l3"].fillna(0)

    if espn_data and espn_data["ok"] and not espn_data["free_agents"].empty:
        fa_df = espn_data["free_agents"][["norm_name", "pct_owned", "espn_proj"]].drop_duplicates("norm_name")
        surge_df = surge_df.merge(fa_df, on="norm_name", how="inner")
        st.info("✅ Filtered exclusively to **Available Free Agents** in your connected ESPN League!")
    else:
        surge_df = surge_df[~surge_df["player_display_name"].isin(set(all_players[:40]))]
        surge_df["pct_owned"] = np.nan
        surge_df["espn_proj"] = np.nan

    if pos_waiver != "ALL":
        surge_df = surge_df[surge_df["position"] == pos_waiver]

    surge_df = surge_df.sort_values(["opportunities_l3", "avg_pts_l3"], ascending=False).head(25)
    surge_df["avg_pts_l3"] = surge_df["avg_pts_l3"].round(2)
    surge_df["opportunities_l3"] = surge_df["opportunities_l3"].round(1)
    surge_df["avg_targets_l3"] = surge_df["avg_targets_l3"].round(1)
    surge_df["avg_carries_l3"] = surge_df["avg_carries_l3"].round(1)

    display_waiver_cols = [
        "player_display_name",
        "position",
        "recent_team",
        "avg_pts_l3",
        "opportunities_l3",
        "avg_targets_l3",
        "avg_carries_l3",
    ]
    rename_map = {
        "player_display_name": "Player",
        "position": "Pos",
        "recent_team": "Team",
        "avg_pts_l3": "Avg Pts (L3)",
        "opportunities_l3": "Touches + Targets/Gm",
        "avg_targets_l3": "Targets/Gm",
        "avg_carries_l3": "Carries/Gm",
    }

    if espn_data and espn_data["ok"]:
        display_waiver_cols.extend(["espn_proj", "pct_owned"])
        rename_map["espn_proj"] = f"ESPN W{target_week} Proj"
        rename_map["pct_owned"] = "ESPN % Rostered"

    st.dataframe(
        surge_df[display_waiver_cols].rename(columns=rename_map),
        use_container_width=True,
        hide_index=True,
    )

# =========================================================
# TAB 5: DEFENSE VS POSITION HEATMAP
# =========================================================
with tab5:
    st.subheader("🛡️ Defense vs. Position (DvP) Matchup Matrix")
    if not dvp_table.empty:
        pivot_dvp = dvp_table.pivot(index="opponent_team", columns="position", values="avg_pts_allowed").round(1)
        valid_pos = [c for c in ["QB", "RB", "WR", "TE"] if c in pivot_dvp.columns]
        pivot_dvp = pivot_dvp[valid_pos]

        fig_heat = px.imshow(
            pivot_dvp,
            text_auto=True,
            aspect="auto",
            color_continuous_scale="RdYlGn",
            labels=dict(x="Position", y="Defense", color="Avg Pts Allowed"),
        )
        fig_heat.update_layout(height=750, margin=dict(l=20, r=20, t=30, b=20))
        st.plotly_chart(fig_heat, use_container_width=True)
