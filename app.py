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
# Saved ESPN Credentials
# ---------------------------------------------------------
DEFAULT_ESPN_S2 = (
    "AEATylY9UAg%2Fdk3NLoeTr5jwkZp7Xtm1K9bUbSAiEX3qlMPBmHTfuJhhTAm9oQJmZBK3ku1kT1xf%2B"
    "rOiqJmqH0vDO6IQDncbeHXNWwXJKW7kudYc6dIfm3NXUEgF3uad%2B5SwaNa%2BtZQQnfMboMQGwpvMU1LG"
    "dVBozqQsCRfBOYQPqG3LV8oMuphsGkeSrY6tCkvRrn4xC6AR%2FedVwUenu2V31SF%2FxJf1VvnYw4P%2F"
    "PbFxqk%2FhIMz%2BVkiteEFcUSSE%2FIIwDsYkLnnMRhOubbkYbPQa3gEFw00Umk9PHEkBidcyZQ%3D%3D"
)
DEFAULT_SWID = "{0E10BCEA-27E9-461D-9EF1-65908943761F}"

# ---------------------------------------------------------
# Page Config & Custom ESPN-Style Scoreboard CSS
# ---------------------------------------------------------
st.set_page_config(
    page_title="2026 ESPN Fantasy Championship Hub",
    page_icon="🏆",
    layout="wide",
)

st.markdown(
    """
    <style>
    .espn-card {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 10px;
        padding: 16px 20px;
        margin-bottom: 16px;
        box-shadow: 0 4px 12px rgba(0,0,0,0.25);
    }
    .espn-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 0.80rem;
        color: #8b949e;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        margin-bottom: 10px;
        border-bottom: 1px solid #21262d;
        padding-bottom: 6px;
    }
    .espn-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin: 6px 0;
    }
    .team-title {
        font-size: 1.12rem;
        font-weight: 700;
        color: #f0f6fc;
    }
    .team-sub {
        font-size: 0.82rem;
        color: #8b949e;
    }
    .score-box {
        text-align: right;
    }
    .proj-score {
        font-size: 1.35rem;
        font-weight: 800;
        color: #ffffff;
    }
    .espn-ref {
        font-size: 0.78rem;
        color: #8b949e;
    }
    .prob-labels {
        display: flex;
        justify-content: space-between;
        font-weight: 700;
        font-size: 0.90rem;
        margin-top: 10px;
        margin-bottom: 4px;
    }
    .prob-bar-bg {
        width: 100%;
        height: 12px;
        background-color: #d93025;
        border-radius: 6px;
        overflow: hidden;
        display: flex;
    }
    .prob-bar-away {
        height: 100%;
        background: linear-gradient(90deg, #1a73e8, #4da3ff);
        transition: width 0.4s ease;
    }
    .prob-bar-home {
        height: 100%;
        background: linear-gradient(90deg, #ff5252, #d93025);
        transition: width 0.4s ease;
    }
    .badge-upset {
        background-color: rgba(255, 171, 0, 0.18);
        color: #ffab00;
        border: 1px solid #ffab00;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 0.75rem;
        font-weight: 700;
    }
    .badge-lock {
        background-color: rgba(46, 160, 67, 0.18);
        color: #3fb950;
        border: 1px solid #3fb950;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 0.75rem;
        font-weight: 700;
    }
    .champ-banner {
        background: linear-gradient(135deg, #1b2432 0%, #161b22 100%);
        border: 1px solid #d4af37;
        border-radius: 10px;
        padding: 16px 20px;
        margin-bottom: 16px;
    }
    </style>
    """,
    unsafe_allow_html=True,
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

    if "season_type" in stats_df.columns:
        stats_df = stats_df[stats_df["season_type"] == "REG"].copy()

    return stats_df, sched_df


@st.cache_data(ttl=600)
def load_espn_league(league_id: int, year: int, espn_s2: str = "", swid: str = "", week: int = 15):
    """Connect to ESPN Fantasy Football league and extract teams, standings, rosters, box scores, and free agents."""
    try:
        if espn_s2.strip() and swid.strip():
            league = EspnLeague(league_id=league_id, year=year, espn_s2=espn_s2.strip(), swid=swid.strip())
        else:
            league = EspnLeague(league_id=league_id, year=year)

        teams_data = {}
        espn_player_meta = {}

        for team in league.teams:
            owner_str = ""
            if getattr(team, "owner", None):
                owner_str = str(team.owner)
            elif getattr(team, "owners", None) and isinstance(team.owners, list) and len(team.owners) > 0:
                first_owner = team.owners[0]
                owner_str = first_owner.get("displayName", "") if isinstance(first_owner, dict) else str(first_owner)

            t_name = f"{team.team_name} ({owner_str})" if owner_str else str(team.team_name)
            roster_list = []
            for p in getattr(team, "roster", []):
                norm = normalize_name(getattr(p, "name", ""))
                inj = getattr(p, "injuryStatus", "ACTIVE") or "ACTIVE"
                espn_proj = float(getattr(p, "projected_points", 0.0) or 0.0)
                espn_player_meta[norm] = {
                    "injury": inj,
                    "espn_proj": espn_proj,
                    "pct_owned": float(getattr(p, "percent_owned", 0.0) or 0.0),
                    "pct_started": float(getattr(p, "percent_started", 0.0) or 0.0),
                }
                roster_list.append(
                    {
                        "name": getattr(p, "name", "Unknown"),
                        "norm_name": norm,
                        "pos": getattr(p, "position", ""),
                        "pro_team": getattr(p, "proTeam", ""),
                        "slot": getattr(p, "lineupSlot", ""),
                        "injury": inj,
                        "espn_proj": espn_proj,
                    }
                )
            teams_data[t_name] = {
                "team_id": getattr(team, "team_id", 0),
                "team_name": getattr(team, "team_name", t_name),
                "owner": owner_str,
                "wins": int(getattr(team, "wins", 0) or 0),
                "losses": int(getattr(team, "losses", 0) or 0),
                "ties": int(getattr(team, "ties", 0) or 0),
                "points_for": float(getattr(team, "points_for", 0.0) or 0.0),
                "standing": int(getattr(team, "standing", 99) or 99),
                "playoff_pct": float(getattr(team, "playoff_pct", 0.0) or 0.0),
                "schedule": [
                    getattr(opp, "team_name", None) if opp else None
                    for opp in getattr(team, "schedule", [])
                ],
                "roster": roster_list,
            }

        free_agents = []
        for pos in ["QB", "RB", "WR", "TE"]:
            try:
                fas = league.free_agents(week=week, size=40, position=pos)
                for p in fas:
                    norm = normalize_name(getattr(p, "name", ""))
                    inj = getattr(p, "injuryStatus", "ACTIVE") or "ACTIVE"
                    espn_proj = float(getattr(p, "projected_points", 0.0) or 0.0)
                    espn_player_meta[norm] = {
                        "injury": inj,
                        "espn_proj": espn_proj,
                        "pct_owned": float(getattr(p, "percent_owned", 0.0) or 0.0),
                        "pct_started": float(getattr(p, "percent_started", 0.0) or 0.0),
                    }
                    free_agents.append(
                        {
                            "name": getattr(p, "name", "Unknown"),
                            "norm_name": norm,
                            "pos": pos,
                            "pro_team": getattr(p, "proTeam", ""),
                            "injury": inj,
                            "pct_owned": float(getattr(p, "percent_owned", 0.0) or 0.0),
                            "espn_proj": espn_proj,
                        }
                    )
            except Exception:
                pass

        matchups = []
        try:
            box_scores = league.box_scores(week)
            for b in box_scores:
                def parse_lineup(lineup_objs):
                    parsed = []
                    for lp in lineup_objs or []:
                        slot = str(getattr(lp, "slot_position", getattr(lp, "lineupSlot", "")))
                        if slot in {"BE", "IR"}:
                            continue
                        parsed.append(
                            {
                                "name": getattr(lp, "name", "Unknown"),
                                "norm_name": normalize_name(getattr(lp, "name", "")),
                                "pos": getattr(lp, "position", ""),
                                "slot": slot,
                                "points": float(getattr(lp, "points", 0.0) or 0.0),
                                "projected_points": float(getattr(lp, "projected_points", 0.0) or 0.0),
                                "injury": getattr(lp, "injuryStatus", "ACTIVE") or "ACTIVE",
                            }
                        )
                    return parsed

                home_t = getattr(b, "home_team", None)
                away_t = getattr(b, "away_team", None)

                matchups.append(
                    {
                        "home_team": home_t.team_name if home_t else "BYE",
                        "home_record": f"{home_t.wins}-{home_t.losses}" if home_t else "",
                        "home_score": float(getattr(b, "home_score", 0.0) or 0.0),
                        "home_proj": float(getattr(b, "home_projected", 0.0) or 0.0),
                        "home_lineup": parse_lineup(getattr(b, "home_lineup", [])),
                        "away_team": away_t.team_name if away_t else "BYE",
                        "away_record": f"{away_t.wins}-{away_t.losses}" if away_t else "",
                        "away_score": float(getattr(b, "away_score", 0.0) or 0.0),
                        "away_proj": float(getattr(b, "away_projected", 0.0) or 0.0),
                        "away_lineup": parse_lineup(getattr(b, "away_lineup", [])),
                        "is_playoff": bool(getattr(b, "is_playoff", False)),
                        "matchup_type": str(getattr(b, "matchup_type", "")),
                    }
                )
        except Exception:
            pass

        settings = getattr(league, "settings", None)
        league_title = getattr(settings, "name", f"League {league_id}")
        reg_season_weeks = int(getattr(settings, "reg_season_count", 14) or 14)
        playoff_team_count = int(getattr(settings, "playoff_team_count", 6) or 6)

        return {
            "ok": True,
            "league_name": league_title,
            "reg_season_weeks": reg_season_weeks,
            "playoff_team_count": playoff_team_count,
            "teams": teams_data,
            "free_agents": pd.DataFrame(free_agents),
            "player_meta": espn_player_meta,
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
    espn_meta_map: dict,
    target_week: int,
    max_season_week: int,
):
    p_games = stats_df[stats_df["player_display_name"] == player_name].sort_values("week")
    if p_games.empty:
        return None

    latest_row = p_games.iloc[-1]
    pos = latest_row["position"]
    team = latest_row.get("recent_team", "FA")

    norm = normalize_name(player_name)
    meta = espn_meta_map.get(norm, {})
    raw_status = str(meta.get("injury", "ACTIVE")).upper()
    espn_live_proj = float(meta.get("espn_proj", 0.0))
    pct_started = float(meta.get("pct_started", 0.0))

    status_display = "Healthy" if raw_status in {"ACTIVE", "NORMAL"} else raw_status.title()

    games_played = len(p_games)
    expected_games = max(1, min(max_season_week, target_week - 1))
    participation_rate = min(1.0, games_played / expected_games)

    recent_window_weeks = list(range(max(1, max_season_week - 3), max_season_week + 1))
    recent_pts_list = []
    for wk in recent_window_weeks:
        wk_row = p_games[p_games["week"] == wk]
        recent_pts_list.append(float(wk_row.iloc[0]["fantasy_pts"]) if not wk_row.empty else 0.0)

    recent_avg = float(np.mean(recent_pts_list))
    season_avg = float(p_games["fantasy_pts"].mean())
    std_dev = float(p_games["fantasy_pts"].std()) if len(p_games) > 1 else 4.5
    floor_pts = float(p_games["fantasy_pts"].quantile(0.25)) * participation_rate
    ceiling_pts = float(p_games["fantasy_pts"].quantile(0.85))

    boom_thresh = {"QB": 24.0, "RB": 18.0, "WR": 18.0, "TE": 14.0}.get(pos, 18.0)
    bust_thresh = {"QB": 12.0, "RB": 8.0, "WR": 8.0, "TE": 5.0}.get(pos, 8.0)
    boom_pct = round((p_games["fantasy_pts"] >= boom_thresh).mean() * 100, 0)
    bust_pct = round((p_games["fantasy_pts"] <= bust_thresh).mean() * 100, 0)

    last4_played = p_games.tail(4)
    avg_targets = float(last4_played["targets"].mean()) if "targets" in last4_played.columns else 0.0
    avg_carries = float(last4_played["carries"].mean()) if "carries" in last4_played.columns else 0.0

    env = get_game_environment(team, target_week, sched_df)
    opp = env["opp"]
    dvp_mult = 1.0
    def_rank = 16
    if opp and not dvp_df.empty:
        m_row = dvp_df[(dvp_df["opponent_team"] == opp) & (dvp_df["position"] == pos)]
        if not m_row.empty:
            dvp_mult = float(m_row.iloc[0]["matchup_multiplier"])
            def_rank = int(round(m_row.iloc[0]["def_rank"]))

    form_proj = ((0.55 * recent_avg) + (0.45 * season_avg * participation_rate)) * dvp_mult * env["env_multiplier"]

    if espn_live_proj > 0:
        projected_pts = round((0.55 * espn_live_proj) + (0.45 * form_proj), 2)
        if espn_live_proj < 6.0:
            floor_pts = round(min(floor_pts, espn_live_proj * 0.45), 2)
            ceiling_pts = round(min(ceiling_pts, espn_live_proj * 1.85), 2)
    else:
        projected_pts = round(form_proj, 2)

    if raw_status in {"OUT", "INJURY_RESERVE", "IR", "SUSPENSION", "SUSPENDED"} or env["matchup_label"] == "BYE":
        projected_pts = 0.0
    elif raw_status == "DOUBTFUL":
        projected_pts = round(projected_pts * 0.25, 2)
    elif raw_status == "QUESTIONABLE":
        projected_pts = round(projected_pts * 0.90, 2)

    role_tag = "Starter"
    if espn_live_proj > 0 and espn_live_proj < 6.5 and pos in {"RB", "WR", "TE"}:
        role_tag = "🔗 Handcuff / Backup"
    elif pct_started >= 65:
        role_tag = "🔒 Every-Week Starter"

    sos_rank, sos_grade, sos_details = compute_playoff_sos(team, pos, sched_df, dvp_df)
    hist_cols = [c for c in ["week", "opponent_team", "fantasy_pts"] if c in p_games.columns]

    return {
        "Player": player_name,
        "Pos": pos,
        "Team": team,
        "Role": role_tag,
        "Matchup": env["matchup_label"],
        "DvP Rank": f"#{def_rank} vs {pos}" if opp else "BYE",
        "Vegas & Weather": env["environment_alert"],
        "Status": status_display,
        "ESPN Proj": round(espn_live_proj, 1),
        "Projected Pts": projected_pts,
        "Floor (25%)": round(floor_pts, 2),
        "Ceiling (85%)": round(ceiling_pts, 2),
        "Volatility (SD)": round(std_dev, 2),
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


def simulate_matchup_win_prob(
    home_lineup: list,
    away_lineup: list,
    home_espn_proj: float,
    away_espn_proj: float,
    home_live_score: float,
    away_live_score: float,
    skill_stats: pd.DataFrame,
    schedules: pd.DataFrame,
    dvp_table: pd.DataFrame,
    espn_meta_map: dict,
    norm_to_display: dict,
    target_week: int,
    max_season_week: int,
    n_sims: int = 10000,
):
    """Run a 10,000-iteration Monte Carlo simulation for a head-to-head matchup."""
    rng = np.random.default_rng(seed=42 + target_week)

    def simulate_side(lineup_players, fallback_espn_proj, live_score):
        if not lineup_players:
            mean_val = max(live_score, fallback_espn_proj)
            samples = rng.normal(loc=mean_val, scale=18.0, size=n_sims)
            return np.clip(samples, 0, None), round(mean_val, 2), []

        total_samples = np.zeros(n_sims)
        expected_total = 0.0
        starter_breakdown = []

        for p in lineup_players:
            actual_pts = float(p.get("points", 0.0))
            espn_p_proj = float(p.get("projected_points", 0.0))
            disp_name = norm_to_display.get(p["norm_name"])

            if actual_pts > 0 and espn_p_proj <= actual_pts * 1.05:
                total_samples += actual_pts
                expected_total += actual_pts
                starter_breakdown.append(
                    {
                        "Slot": p["slot"],
                        "Player": p["name"],
                        "Matchup": "Final / Live",
                        "Model Proj": round(actual_pts, 2),
                        "ESPN Proj": round(espn_p_proj, 2),
                    }
                )
                continue

            ev = (
                evaluate_player(
                    disp_name,
                    skill_stats,
                    schedules,
                    dvp_table,
                    espn_meta_map,
                    target_week,
                    max_season_week,
                )
                if disp_name
                else None
            )

            if ev:
                mu = float(ev["Projected Pts"])
                sigma = max(2.5, float(ev["Volatility (SD)"]))
                matchup_str = f"{ev['Matchup']} ({ev['DvP Rank']})"
            else:
                mu = espn_p_proj
                sigma = 4.5 if p.get("pos") in {"D/ST", "DST", "K"} else 5.5
                matchup_str = p.get("pos", "")

            if mu <= 0.1:
                player_sims = np.zeros(n_sims)
            else:
                variance = sigma**2
                shape = (mu**2) / variance
                scale = variance / mu
                player_sims = rng.gamma(shape=shape, scale=scale, size=n_sims)

            total_samples += player_sims
            expected_total += mu
            starter_breakdown.append(
                {
                    "Slot": p["slot"],
                    "Player": p["name"],
                    "Matchup": matchup_str,
                    "Model Proj": round(mu, 2),
                    "ESPN Proj": round(espn_p_proj, 2),
                }
            )

        return total_samples, round(expected_total, 2), starter_breakdown

    home_sims, home_model_proj, home_details = simulate_side(home_lineup, home_espn_proj, home_live_score)
    away_sims, away_model_proj, away_details = simulate_side(away_lineup, away_espn_proj, away_live_score)

    home_wins = np.sum(home_sims > away_sims)
    ties = np.sum(np.isclose(home_sims, away_sims))
    home_win_pct = round(((home_wins + 0.5 * ties) / n_sims) * 100, 1)
    away_win_pct = round(100.0 - home_win_pct, 1)

    return {
        "home_win_pct": home_win_pct,
        "away_win_pct": away_win_pct,
        "home_model_proj": home_model_proj,
        "away_model_proj": away_model_proj,
        "home_floor": round(float(np.percentile(home_sims, 10)), 1),
        "home_ceiling": round(float(np.percentile(home_sims, 90)), 1),
        "away_floor": round(float(np.percentile(away_sims, 10)), 1),
        "away_ceiling": round(float(np.percentile(away_sims, 90)), 1),
        "home_details": pd.DataFrame(home_details),
        "away_details": pd.DataFrame(away_details),
        "home_sims": home_sims,
        "away_sims": away_sims,
    }


def simulate_championship_odds(
    espn_data: dict,
    skill_stats: pd.DataFrame,
    schedules: pd.DataFrame,
    dvp_table: pd.DataFrame,
    espn_meta_map: dict,
    norm_to_display: dict,
    target_week: int,
    max_season_week: int,
    n_sims: int = 5000,
) -> pd.DataFrame:
    """
    Simulate the remaining regular season + full fantasy playoff bracket 5,000 times
    to calculate every manager's weekly updating Championship Win Probability.
    """
    rng = np.random.default_rng(seed=2026 + target_week)
    teams_dict = espn_data["teams"]
    reg_weeks = espn_data.get("reg_season_weeks", 14)
    playoff_spots = espn_data.get("playoff_team_count", 6)

    # 1. Compute every team's true weekly power rating (mean & SD) from their current optimal roster + K/DST baseline
    team_profiles = {}
    for _, t_obj in teams_dict.items():
        short_name = t_obj["team_name"]
        r_evals = []
        for p in t_obj["roster"]:
            disp = norm_to_display.get(p["norm_name"])
            if disp:
                ev = evaluate_player(
                    disp, skill_stats, schedules, dvp_table, espn_meta_map, target_week, max_season_week
                )
                if ev:
                    r_evals.append(ev)

        if r_evals:
            starters, _ = optimize_espn_lineup(r_evals, sort_metric="Projected Pts")
            # Add ~15.5 pts for D/ST + K combined baseline
            mean_pts = float(starters["Projected Pts"].sum()) + 15.5
            var_sum = float((starters["Volatility (SD)"] ** 2).sum()) + (6.5**2)
            sd_pts = max(12.0, float(np.sqrt(var_sum)))
        else:
            mean_pts = 110.0
            sd_pts = 18.0

        team_profiles[short_name] = {
            "team_name": short_name,
            "owner": t_obj.get("owner", ""),
            "record": f"{t_obj['wins']}-{t_obj['losses']}",
            "wins": t_obj["wins"],
            "points_for": t_obj["points_for"],
            "standing": t_obj["standing"],
            "schedule": t_obj.get("schedule", []),
            "power_mean": round(mean_pts, 1),
            "power_sd": round(sd_pts, 1),
        }

    all_team_names = list(team_profiles.keys())
    n_teams = len(all_team_names)
    if n_teams < 2:
        return pd.DataFrame()

    # Check if we are currently in the playoffs (either target_week > reg_weeks OR box_scores marked playoff)
    matchups = espn_data.get("matchups", [])
    in_playoffs = (target_week > reg_weeks) or any(m.get("is_playoff", False) for m in matchups)

    # Pre-compute current week's exact matchup distribution if available
    current_wk_win_probs = {}
    current_wk_sims = {}
    for m in matchups:
        h_name, a_name = m["home_team"], m["away_team"]
        if h_name != "BYE" and a_name != "BYE":
            sim = simulate_matchup_win_prob(
                home_lineup=m["home_lineup"],
                away_lineup=m["away_lineup"],
                home_espn_proj=m["home_proj"],
                away_espn_proj=m["away_proj"],
                home_live_score=m["home_score"],
                away_live_score=m["away_score"],
                skill_stats=skill_stats,
                schedules=schedules,
                dvp_table=dvp_table,
                espn_meta_map=espn_meta_map,
                norm_to_display=norm_to_display,
                target_week=target_week,
                max_season_week=max_season_week,
                n_sims=n_sims,
            )
            current_wk_win_probs[(h_name, a_name)] = sim["home_win_pct"] / 100.0
            current_wk_sims[h_name] = sim["home_sims"]
            current_wk_sims[a_name] = sim["away_sims"]

    playoff_counts = {t: 0 for t in all_team_names}
    semis_counts = {t: 0 for t in all_team_names}
    finals_counts = {t: 0 for t in all_team_names}
    champ_counts = {t: 0 for t in all_team_names}

    def draw_game_winner(team_a, team_b, use_current_week=False):
        if team_a is None or team_a == "BYE":
            return team_b
        if team_b is None or team_b == "BYE":
            return team_a

        if use_current_week and team_a in current_wk_sims and team_b in current_wk_sims:
            idx = rng.integers(0, n_sims)
            return team_a if current_wk_sims[team_a][idx] >= current_wk_sims[team_b][idx] else team_b

        pa = team_profiles[team_a]
        pb = team_profiles[team_b]
        score_a = rng.normal(pa["power_mean"], pa["power_sd"])
        score_b = rng.normal(pb["power_mean"], pb["power_sd"])
        return team_a if score_a >= score_b else team_b

    # -----------------------------------------------------
    # Run 5,000 Season / Playoff Simulations
    # -----------------------------------------------------
    for _ in range(n_sims):
        if not in_playoffs:
            # Simulate remaining regular season weeks (target_week .. reg_weeks)
            sim_wins = {t: team_profiles[t]["wins"] for t in all_team_names}
            sim_pf = {t: team_profiles[t]["points_for"] for t in all_team_names}

            for wk in range(target_week, reg_weeks + 1):
                visited = set()
                for t in all_team_names:
                    if t in visited:
                        continue
                    sched = team_profiles[t]["schedule"]
                    opp = sched[wk - 1] if len(sched) >= wk else None
                    if not opp or opp not in team_profiles:
                        continue
                    visited.add(t)
                    visited.add(opp)

                    if wk == target_week and t in current_wk_sims and opp in current_wk_sims:
                        idx = rng.integers(0, n_sims)
                        sa = current_wk_sims[t][idx]
                        sb = current_wk_sims[opp][idx]
                    else:
                        sa = max(0.0, rng.normal(team_profiles[t]["power_mean"], team_profiles[t]["power_sd"]))
                        sb = max(0.0, rng.normal(team_profiles[opp]["power_mean"], team_profiles[opp]["power_sd"]))

                    sim_pf[t] += sa
                    sim_pf[opp] += sb
                    if sa >= sb:
                        sim_wins[t] += 1
                    else:
                        sim_wins[opp] += 1

            # Seed top N teams into playoffs
            seeded = sorted(all_team_names, key=lambda x: (sim_wins[x], sim_pf[x]), reverse=True)
            playoff_field = seeded[: min(playoff_spots, len(seeded))]
            for t in playoff_field:
                playoff_counts[t] += 1

            # Playoff bracket from seeded field
            if len(playoff_field) >= 6:
                # 6-team bracket: #1 & #2 get BYE; #3 vs #6, #4 vs #5
                s1, s2, s3, s4, s5, s6 = playoff_field[:6]
                semis_counts[s1] += 1
                semis_counts[s2] += 1
                w_3_6 = draw_game_winner(s3, s6)
                w_4_5 = draw_game_winner(s4, s5)
                semis_counts[w_3_6] += 1
                semis_counts[w_4_5] += 1
                f1 = draw_game_winner(s1, w_4_5)
                f2 = draw_game_winner(s2, w_3_6)
                finals_counts[f1] += 1
                finals_counts[f2] += 1
                champ = draw_game_winner(f1, f2)
                champ_counts[champ] += 1
            elif len(playoff_field) >= 4:
                s1, s2, s3, s4 = playoff_field[:4]
                for s in [s1, s2, s3, s4]:
                    semis_counts[s] += 1
                f1 = draw_game_winner(s1, s4)
                f2 = draw_game_winner(s2, s3)
                finals_counts[f1] += 1
                finals_counts[f2] += 1
                champ = draw_game_winner(f1, f2)
                champ_counts[champ] += 1
            else:
                f1, f2 = playoff_field[0], playoff_field[1]
                finals_counts[f1] += 1
                finals_counts[f2] += 1
                champ = draw_game_winner(f1, f2)
                champ_counts[champ] += 1

        else:
            # Already in Playoffs: read active bracket matchups & byes directly from current week's box_scores
            active_games = []
            bye_teams = []
            for m in matchups:
                # Filter out consolation ladder if matchup_type indicates consolation
                m_type = m.get("matchup_type", "").upper()
                if "CONSOLATION" in m_type or "LOSER" in m_type:
                    continue
                h_t, a_t = m["home_team"], m["away_team"]
                if h_t == "BYE" and a_t != "BYE":
                    bye_teams.append(a_t)
                elif a_t == "BYE" and h_t != "BYE":
                    bye_teams.append(h_t)
                elif h_t != "BYE" and a_t != "BYE":
                    active_games.append((h_t, a_t))

            # Fallback if box_scores didn't separate winners/losers bracket cleanly
            if not active_games:
                seeded = sorted(all_team_names, key=lambda x: team_profiles[x]["standing"])
                active_field = seeded[: min(playoff_spots, len(seeded))]
                if len(active_field) >= 4:
                    active_games = [(active_field[0], active_field[3]), (active_field[1], active_field[2])]

            for bt in bye_teams:
                if bt in playoff_counts:
                    playoff_counts[bt] += 1
            for h_t, a_t in active_games:
                if h_t in playoff_counts:
                    playoff_counts[h_t] += 1
                if a_t in playoff_counts:
                    playoff_counts[a_t] += 1

            # Determine remaining rounds based on how many active playoff teams remain
            total_alive = len(bye_teams) + (2 * len(active_games))

            if total_alive >= 5:
                # Quarterfinal Round (e.g., 6-team bracket: 2 BYEs + 2 QF games)
                for bt in bye_teams:
                    if bt in semis_counts:
                        semis_counts[bt] += 1
                qf_winners = []
                for h_t, a_t in active_games:
                    w = draw_game_winner(h_t, a_t, use_current_week=True)
                    if w in semis_counts:
                        semis_counts[w] += 1
                    qf_winners.append(w)

                # Pair BYE teams vs QF winners in Semifinals
                semi_field = bye_teams + qf_winners
                if len(semi_field) >= 4:
                    f1 = draw_game_winner(semi_field[0], semi_field[-1])
                    f2 = draw_game_winner(semi_field[1], semi_field[-2])
                    if f1 in finals_counts:
                        finals_counts[f1] += 1
                    if f2 in finals_counts:
                        finals_counts[f2] += 1
                    champ = draw_game_winner(f1, f2)
                    if champ in champ_counts:
                        champ_counts[champ] += 1

            elif total_alive in {3, 4}:
                # Semifinal Round (Final 4)
                for bt in bye_teams:
                    if bt in semis_counts:
                        semis_counts[bt] += 1
                for h_t, a_t in active_games:
                    if h_t in semis_counts:
                        semis_counts[h_t] += 1
                    if a_t in semis_counts:
                        semis_counts[a_t] += 1

                finalists = list(bye_teams)
                for h_t, a_t in active_games:
                    w = draw_game_winner(h_t, a_t, use_current_week=True)
                    finalists.append(w)

                for f in finalists:
                    if f in finals_counts:
                        finals_counts[f] += 1
                if len(finalists) >= 2:
                    champ = draw_game_winner(finalists[0], finalists[1])
                    if champ in champ_counts:
                        champ_counts[champ] += 1

            elif total_alive == 2:
                # Championship Game!
                h_t, a_t = active_games[0]
                for t in [h_t, a_t]:
                    if t in semis_counts:
                        semis_counts[t] += 1
                    if t in finals_counts:
                        finals_counts[t] += 1
                champ = draw_game_winner(h_t, a_t, use_current_week=True)
                if champ in champ_counts:
                    champ_counts[champ] += 1

    rows = []
    for t_name, prof in team_profiles.items():
        champ_pct = round((champ_counts[t_name] / n_sims) * 100, 1)
        finals_pct = round((finals_counts[t_name] / n_sims) * 100, 1)
        semis_pct = round((semis_counts[t_name] / n_sims) * 100, 1)
        playoff_pct = round((playoff_counts[t_name] / n_sims) * 100, 1)

        if champ_pct >= 25.0:
            tier = "👑 Title Favorite"
        elif champ_pct >= 12.0:
            tier = "🔥 Top Contender"
        elif champ_pct >= 4.0:
            tier = "🎯 Dark Horse"
        elif playoff_pct > 0:
            tier = "🎲 Longshot"
        else:
            tier = "❌ Eliminated"

        rows.append(
            {
                "Team": t_name,
                "Manager": prof["owner"],
                "Record": prof["record"],
                "Tier": tier,
                "Weekly Power (Proj)": prof["power_mean"],
                "Make Playoffs %": playoff_pct,
                "Make Semis %": semis_pct,
                "Make Finals %": finals_pct,
                "Win Championship %": champ_pct,
            }
        )

    out_df = pd.DataFrame(rows).sort_values(
        ["Win Championship %", "Make Finals %", "Make Semis %", "Weekly Power (Proj)"],
        ascending=False,
    ).reset_index(drop=True)
    out_df.insert(0, "Rank", range(1, len(out_df) + 1))
    return out_df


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

with st.sidebar.expander("🔒 Saved Private League Cookies", expanded=False):
    espn_s2_cookie = st.text_input("espn_s2", value=DEFAULT_ESPN_S2, type="password")
    swid_cookie = st.text_input("SWID", value=DEFAULT_SWID)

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
max_season_week = int(skill_stats["week"].max())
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
espn_meta_map = {}

if espn_league_id.strip().isdigit():
    espn_data = load_espn_league(
        league_id=int(espn_league_id.strip()),
        year=int(season_input),
        espn_s2=espn_s2_cookie,
        swid=swid_cookie,
        week=int(target_week),
    )
    if espn_data["ok"]:
        espn_meta_map = espn_data["player_meta"]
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
tab_scoreboard, tab_champ, tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "🏟️ League Scoreboard & Win Odds",
        "🏆 Championship Odds",
        "📋 Auto-Lineup Optimizer",
        "⚔️ Head-to-Head Start/Sit",
        "📅 Playoff Schedule (Wks 15–17)",
        "💎 ESPN Waiver Wire Gems",
        "🛡️ Defense vs. Position (DvP)",
    ]
)

# =========================================================
# TAB 0: ESPN-STYLE LEAGUE SCOREBOARD & MONTE CARLO WIN ODDS
# =========================================================
with tab_scoreboard:
    st.subheader(f"🏟️ Week {target_week} League Scoreboard & 10,000-Sim Win Probability")
    st.caption(
        "Simulates **10,000 games per matchup** using each starter's historical volatility (right-skewed Gamma variance), "
        "Defense vs. Position (DvP) multipliers, Vegas implied totals, weather penalties, and ESPN depth-chart anchors."
    )

    if espn_data and espn_data["ok"] and espn_data["matchups"]:
        matchups_list = espn_data["matchups"]
        cols = st.columns(2)

        for idx, m in enumerate(matchups_list):
            if m["away_team"] == "BYE" or m["home_team"] == "BYE":
                bye_team = m["home_team"] if m["away_team"] == "BYE" else m["away_team"]
                with cols[idx % 2]:
                    st.markdown(
                        f"""
                        <div class="espn-card">
                            <div class="espn-header"><span>PLAYOFF BYE WEEK</span><span>100.0% ADVANCE</span></div>
                            <div class="espn-row">
                                <div><div class="team-title">{bye_team}</div><div class="team-sub">First-Round Bye</div></div>
                                <div class="score-box"><div class="proj-score">BYE</div></div>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                continue

            sim = simulate_matchup_win_prob(
                home_lineup=m["home_lineup"],
                away_lineup=m["away_lineup"],
                home_espn_proj=m["home_proj"],
                away_espn_proj=m["away_proj"],
                home_live_score=m["home_score"],
                away_live_score=m["away_score"],
                skill_stats=skill_stats,
                schedules=schedules,
                dvp_table=dvp_table,
                espn_meta_map=espn_meta_map,
                norm_to_display=norm_to_display,
                target_week=int(target_week),
                max_season_week=max_season_week,
            )

            away_pct = sim["away_win_pct"]
            home_pct = sim["home_win_pct"]
            underdog_pct = min(away_pct, home_pct)

            if underdog_pct >= 38.0:
                status_badge = '<span class="badge-upset">🔥 TOSS-UP / UPSET ALERT</span>'
            elif max(away_pct, home_pct) >= 80.0:
                status_badge = '<span class="badge-lock">🔒 HEAVY FAVORITE</span>'
            else:
                status_badge = "<span>WEEK " + str(target_week) + " MATCHUP</span>"

            with cols[idx % 2]:
                st.markdown(
                    f"""
                    <div class="espn-card">
                        <div class="espn-header">
                            <span>ESPN FANTASYCAST • 10K MONTE CARLO</span>
                            {status_badge}
                        </div>
                        <div class="espn-row">
                            <div>
                                <div class="team-title">🔵 {m['away_team']} <span class="team-sub">({m['away_record']})</span></div>
                                <div class="team-sub">10%–90% Range: {sim['away_floor']} – {sim['away_ceiling']} pts</div>
                            </div>
                            <div class="score-box">
                                <div class="proj-score">{sim['away_model_proj']}</div>
                                <div class="espn-ref">ESPN Proj: {round(m['away_proj'], 1)} | Live: {round(m['away_score'], 1)}</div>
                            </div>
                        </div>
                        <div class="espn-row" style="margin-top: 10px;">
                            <div>
                                <div class="team-title">🔴 {m['home_team']} <span class="team-sub">({m['home_record']})</span></div>
                                <div class="team-sub">10%–90% Range: {sim['home_floor']} – {sim['home_ceiling']} pts</div>
                            </div>
                            <div class="score-box">
                                <div class="proj-score">{sim['home_model_proj']}</div>
                                <div class="espn-ref">ESPN Proj: {round(m['home_proj'], 1)} | Live: {round(m['home_score'], 1)}</div>
                            </div>
                        </div>
                        <div class="prob-labels">
                            <span style="color:#4da3ff;">{m['away_team']}: {away_pct}%</span>
                            <span style="color:#ff5252;">{m['home_team']}: {home_pct}%</span>
                        </div>
                        <div class="prob-bar-bg">
                            <div class="prob-bar-away" style="width: {away_pct}%;"></div>
                            <div class="prob-bar-home" style="width: {home_pct}%;"></div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                with st.expander(f"📊 Inspect Lineups & Score Distribution: {m['away_team']} vs. {m['home_team']}"):
                    sub_c1, sub_c2 = st.columns(2)
                    with sub_c1:
                        st.markdown(f"**🔵 {m['away_team']} Starters**")
                        if not sim["away_details"].empty:
                            st.dataframe(sim["away_details"], use_container_width=True, hide_index=True)
                    with sub_c2:
                        st.markdown(f"**🔴 {m['home_team']} Starters**")
                        if not sim["home_details"].empty:
                            st.dataframe(sim["home_details"], use_container_width=True, hide_index=True)

                    dist_df = pd.DataFrame(
                        {
                            "Projected Total": np.concatenate([sim["away_sims"], sim["home_sims"]]),
                            "Team": [m["away_team"]] * len(sim["away_sims"]) + [m["home_team"]] * len(sim["home_sims"]),
                        }
                    )
                    fig_dist = px.histogram(
                        dist_df,
                        x="Projected Total",
                        color="Team",
                        barmode="overlay",
                        nbins=45,
                        opacity=0.65,
                        color_discrete_map={m["away_team"]: "#4da3ff", m["home_team"]: "#ff5252"},
                    )
                    fig_dist.update_layout(
                        height=250,
                        margin=dict(l=10, r=10, t=20, b=10),
                        yaxis_title="Simulated Outcomes",
                        xaxis_title="Simulated Team Score",
                    )
                    st.plotly_chart(fig_dist, use_container_width=True)
    else:
        st.info(
            "👈 Enter your **ESPN League ID** in the left sidebar to load every Week "
            f"{target_week} matchup around your league with ESPN-style win probability bars!"
        )

# =========================================================
# TAB 1: WEEKLY UPDATING CHAMPIONSHIP ODDS (5,000 BRACKET SIMS)
# =========================================================
with tab_champ:
    st.subheader(f"🏆 Live Championship Win Probability (Updated for Week {target_week})")
    st.caption(
        "Simulates the **entire remaining regular season and full playoff bracket 5,000 times** using live standings, "
        "remaining schedules, first-round playoff byes, and each roster's true weekly power rating."
    )

    if espn_data and espn_data["ok"]:
        with st.spinner("Simulating 5,000 full playoff brackets..."):
            champ_df = simulate_championship_odds(
                espn_data=espn_data,
                skill_stats=skill_stats,
                schedules=schedules,
                dvp_table=dvp_table,
                espn_meta_map=espn_meta_map,
                norm_to_display=norm_to_display,
                target_week=int(target_week),
                max_season_week=max_season_week,
                n_sims=5000,
            )

        if not champ_df.empty:
            top_fav = champ_df.iloc[0]
            my_champ_str = ""
            if my_team_obj:
                my_row = champ_df[champ_df["Team"] == my_team_obj["team_name"]]
                if not my_row.empty:
                    r = my_row.iloc[0]
                    my_champ_str = (
                        f" | **Your Team (`{r['Team']}`):** `{r['Win Championship %']}%` to win the title "
                        f"(`{r['Make Finals %']}%` Finals)"
                    )

            st.markdown(
                f"""
                <div class="champ-banner">
                    <span style="color:#d4af37; font-weight:800; letter-spacing:0.05em;">🏆 CHAMPIONSHIP FAVORITE (WEEK {target_week})</span><br>
                    <span style="font-size:1.35rem; font-weight:800; color:#ffffff;">{top_fav['Team']}</span>
                    <span style="color:#8b949e;">({top_fav['Record']})</span> —
                    <span style="color:#3fb950; font-size:1.25rem; font-weight:800;">{top_fav['Win Championship %']}%</span> Title Odds
                    {my_champ_str}
                </div>
                """,
                unsafe_allow_html=True,
            )

            # Championship Odds Horizontal Bar Chart
            fig_champ = px.bar(
                champ_df.sort_values("Win Championship %", ascending=True),
                x="Win Championship %",
                y="Team",
                orientation="h",
                text="Win Championship %",
                color="Win Championship %",
                color_continuous_scale="YlOrRd",
            )
            fig_champ.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig_champ.update_layout(
                height=max(360, len(champ_df) * 38),
                xaxis_title="Championship Win Probability (%)",
                yaxis_title="",
                coloraxis_showscale=False,
                margin=dict(l=10, r=40, t=10, b=20),
            )
            st.plotly_chart(fig_champ, use_container_width=True)

            # Full Round-by-Round Advancement Table
            st.markdown("#### 📊 Round-by-Round Advancement Odds")
            st.dataframe(
                champ_df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Make Playoffs %": st.column_config.ProgressColumn(
                        "Make Playoffs %", min_value=0, max_value=100, format="%.1f%%"
                    ),
                    "Make Semis %": st.column_config.ProgressColumn(
                        "Make Semis %", min_value=0, max_value=100, format="%.1f%%"
                    ),
                    "Make Finals %": st.column_config.ProgressColumn(
                        "Make Finals %", min_value=0, max_value=100, format="%.1f%%"
                    ),
                    "Win Championship %": st.column_config.ProgressColumn(
                        "Win Championship %", min_value=0, max_value=100, format="%.1f%%"
                    ),
                },
            )
    else:
        st.info("👈 Enter your **ESPN League ID** in the left sidebar to compute weekly updating Championship Odds!")

# =========================================================
# TAB 2: FULL ESPN ROSTER OPTIMIZER & OPPONENT MATCHUP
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
        roster_evals = [
            evaluate_player(
                name, skill_stats, schedules, dvp_table, espn_meta_map, int(target_week), max_season_week
            )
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
                "Role",
                "Matchup",
                "DvP Rank",
                "Vegas & Weather",
                "Status",
                "ESPN Proj",
                "Projected Pts",
                "Floor (25%)",
                "Ceiling (85%)",
            ]
            st.dataframe(starters_df[starter_cols], use_container_width=True, hide_index=True)

            if not bench_df.empty:
                st.markdown("#### 🪑 Recommended Bench")
                bench_cols = [
                    "Player",
                    "Pos",
                    "Role",
                    "Matchup",
                    "DvP Rank",
                    "Vegas & Weather",
                    "Status",
                    "ESPN Proj",
                    "Projected Pts",
                    "Floor (25%)",
                    "Ceiling (85%)",
                ]
                st.dataframe(bench_df[bench_cols], use_container_width=True, hide_index=True)
    else:
        st.info(
            "👈 Enter your **ESPN League ID** in the left sidebar to auto-import your roster and generate "
            "your optimal starting lineup."
        )

# =========================================================
# TAB 3: HEAD-TO-HEAD START / SIT COMPARISON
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
            evaluate_player(
                name, skill_stats, schedules, dvp_table, espn_meta_map, int(target_week), max_season_week
            )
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
            f"**Role:** `{winner['Role']}` | **Matchup:** `{winner['Matchup']}` ({winner['DvP Rank']}) | "
            f"**Environment:** `{winner['Vegas & Weather']}`"
        )

        comp_cols = [
            "Player",
            "Pos",
            "Role",
            "Matchup",
            "DvP Rank",
            "Vegas & Weather",
            "Status",
            "ESPN Proj",
            "Projected Pts",
            "Floor (25%)",
            "Ceiling (85%)",
            "Boom %",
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
# TAB 4: PLAYOFF SCHEDULE STRENGTH (WEEKS 15–17)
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
# TAB 5: ESPN WAIVER WIRE & HANDCUFF FINDER
# =========================================================
with tab4:
    st.subheader("💎 ESPN Waiver Wire Breakouts & Playoff Stashes")
    pos_waiver = st.selectbox("Filter Position", ["ALL", "RB", "WR", "TE", "QB"], key="waiver_pos")

    recent_3 = skill_stats[skill_stats["week"] >= max_season_week - 2].copy()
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
# TAB 6: DEFENSE VS POSITION HEATMAP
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
