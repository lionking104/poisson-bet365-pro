import re
import streamlit as st
import pandas as pd
import numpy as np
import requests
import difflib
from scipy.stats import poisson
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

st.set_page_config(page_title="Calcolatore Quote Teoriche Poisson v6 PRO", page_icon="⚽", layout="wide")

ITALY_TZ = ZoneInfo("Europe/Rome")

def utc_to_italy(iso_str):
    try:
        dt_utc = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        dt_it = dt_utc.astimezone(ITALY_TZ)
        return dt_it.strftime("%Y-%m-%d"), dt_it.strftime("%H:%M")
    except Exception:
        return iso_str[:10], iso_str[11:16]

# ==============================================================================
# STILE CSS (TABELLE PULITE CON RIGHE ALTERNATE COLORATE)
# ==============================================================================
st.markdown("""<style>
.zebra-table {
    width: 100%;
    border-collapse: collapse;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 14px;
    margin-bottom: 14px;
    border-radius: 8px;
    overflow: hidden;
    box-shadow: 0 1px 3px rgba(0,0,0,0.08);
}
.zebra-table thead tr {
    background-color: #1e293b;
    color: #ffffff;
    text-align: left;
    font-weight: 600;
}
.zebra-table th, .zebra-table td {
    padding: 10px 14px;
    border-bottom: 1px solid #e2e8f0;
}
.zebra-table tbody tr:nth-of-type(odd) {
    background-color: #ffffff;
    color: #0f172a;
}
.zebra-table tbody tr:nth-of-type(even) {
    background-color: #f1f5f9;
    color: #0f172a;
}
.zebra-table tbody tr:hover {
    background-color: #e0f2fe;
}
.num-col {
    text-align: right;
    font-variant-numeric: tabular-nums;
    font-weight: 500;
}
.badge-ev {
    background-color: #fef3c7;
    color: #92400e;
    padding: 3px 8px;
    border-radius: 12px;
    font-weight: 600;
    font-size: 12px;
}
.badge-match {
    background-color: #dcfce7;
    color: #166534;
    padding: 3px 8px;
    border-radius: 12px;
    font-weight: 600;
    font-size: 12px;
}
.badge-bad {
    background-color: #fee2e2;
    color: #991b1b;
    padding: 3px 8px;
    border-radius: 12px;
    font-size: 12px;
}
.badge-none {
    background-color: #e2e8f0;
    color: #475569;
    padding: 3px 8px;
    border-radius: 12px;
    font-size: 12px;
}
.stats-pill {
    background-color: #f8fafc;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 12px;
    font-size: 14px;
    color: #0f172a;
}
</style>""", unsafe_allow_html=True)

# ==============================================================================
# 1. MAPPATURE MULTI-FONTE (ESPN + THESPORTSDB + FOOTBALL-DATA)
# ==============================================================================
ESPN_TO_FD = {
    "ita.1": "I1", "ita.2": "I2",
    "eng.1": "E0", "eng.2": "E1", "eng.3": "E2", "eng.4": "E3", "eng.5": "EC",
    "esp.1": "SP1", "esp.2": "SP2",
    "ger.1": "D1", "ger.2": "D2",
    "fra.1": "F1", "fra.2": "F2",
    "ned.1": "N1", "por.1": "P1", "bel.1": "B1",
    "tur.1": "T1", "gre.1": "G1",
    "sco.1": "SC0", "sco.2": "SC1", "sco.3": "SC2", "sco.4": "SC3",
}

SLUG_ALIASES = {
    "south-african-premiership": "rsa.1",
    "saudi-pro-league": "sau.1",
    "italian-serie-a": "ita.1",
    "italian-serie-b": "ita.2",
    "english-premier-league": "eng.1",
    "english-league-championship": "eng.2",
    "english-league-one": "eng.3",
    "english-league-two": "eng.4",
    "spanish-laliga": "esp.1",
    "spanish-laliga-2": "esp.2",
    "german-bundesliga": "ger.1",
    "german-2-bundesliga": "ger.2",
    "french-ligue-1": "fra.1",
    "french-ligue-2": "fra.2",
    "dutch-eredivisie": "ned.1",
    "portuguese-liga": "por.1",
    "belgian-pro-league": "bel.1",
    "turkish-super-lig": "tur.1",
    "greek-super-league": "gre.1",
    "scottish-premiership": "sco.1",
    "brazilian-serie-a": "bra.1",
    "argentine-liga-profesional-de-futbol": "arg.1",
    "mexican-liga-bbva-mx": "mex.1",
    "japanese-j1-league": "jpn.1",
    "australian-a-league-men": "aus.1",
}

SLUG_TO_TSDB = {
    "rsa.1": "4809",
    "sau.1": "4668",
    "ita.1": "4332",
    "ita.2": "4394",
    "eng.1": "4328",
    "eng.2": "4329",
    "eng.3": "4396",
    "eng.4": "4397",
    "esp.1": "4335",
    "esp.2": "4400",
    "ger.1": "4331",
    "ger.2": "4399",
    "fra.1": "4334",
    "fra.2": "4401",
    "ned.1": "4337",
    "por.1": "4344",
    "bel.1": "4338",
    "tur.1": "4339",
    "gre.1": "4336",
    "sco.1": "4330",
    "bra.1": "4351",
    "arg.1": "4406",
    "mex.1": "4350",
    "jpn.1": "4633",
    "aus.1": "4356",
    "usa.1": "4346",
    "chn.1": "4359",
    "kor.1": "4689",
    "nor.1": "4358",
    "swe.1": "4347",
    "den.1": "4340",
    "sui.1": "4675",
    "aut.1": "4621",
    "pol.1": "4422",
    "cze.1": "4631",
    "rou.1": "4691",
    "cro.1": "4629",
    "col.1": "4630",
    "chi.1": "4628",
}

def normalize_espn_slug(raw_slug):
    if not raw_slug or raw_slug == "unknown":
        return None
    clean = re.sub(r"^\d{4}-\d{2}-", "", raw_slug.lower()).strip()
    return SLUG_ALIASES.get(clean, clean)

def clean_team_str(name):
    s = name.lower().strip()
    s = re.sub(r"\b(fc|cf|sc|ac|as|afc|ssc|us|cd|ud|rcd|ca|cs|fk|sk|bk|if|ik|sv|vfl|vfb|tsg|fsv|club|deportivo|atletico|sporting)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()

def match_team_name(target, pool):
    if not pool:
        return None
    if target in pool:
        return target
    lower_map = {p.lower(): p for p in pool}
    if target.lower() in lower_map:
        return lower_map[target.lower()]
    clean_map = {clean_team_str(p): p for p in pool}
    ct = clean_team_str(target)
    if ct in clean_map:
        return clean_map[ct]
    matches = difflib.get_close_matches(ct, list(clean_map.keys()), n=1, cutoff=0.45)
    return clean_map[matches[0]] if matches else None

# ==============================================================================
# 2. PALINSESTO MONDIALE ODIERNO AUTOMATICO (ORA ITALIANA EUROPE/ROME)
# ==============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def get_daily_global_slate_v11(date_str):
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/scoreboard?dates={date_str}&limit=500"
    leagues_map = {}
    try:
        r = requests.get(url, timeout=15).json()
        id_to_league = {}
        for lg in r.get("leagues", []):
            lid = str(lg.get("id", ""))
            if lid:
                id_to_league[lid] = {
                    "slug": lg.get("slug", "unknown"),
                    "name": lg.get("name", lg.get("abbreviation", "Campionato")),
                }

        for ev in r.get("events", []):
            if ev.get("status", {}).get("type", {}).get("state", "") != "pre":
                continue

            comp = ev["competitions"][0]
            lid = ""
            for candidate in [ev.get("leagueId"), comp.get("leagueId")]:
                if candidate:
                    lid = str(candidate)
                    break
            if not lid:
                uid_blob = f"{ev.get('uid', '')} {comp.get('uid', '')}"
                m_lid = re.search(r"l:(\d+)", uid_blob)
                if m_lid:
                    lid = m_lid.group(1)

            if lid in id_to_league:
                slug = id_to_league[lid]["slug"]
                league_name = id_to_league[lid]["name"]
            else:
                ev_lg = (ev.get("leagues") or [{}])[0] if isinstance(ev.get("leagues"), list) else ev.get("league", {})
                slug = ev_lg.get("slug", "unknown")
                league_name = ev_lg.get("name", "") or ev.get("season", {}).get("slug", "") or "Altri Campionati"

            norm_slug = normalize_espn_slug(slug) or slug
            label = f"{league_name} ({norm_slug})" if norm_slug and norm_slug != "unknown" else league_name

            h_comp = next(c for c in comp["competitors"] if c["homeAway"] == "home")
            a_comp = next(c for c in comp["competitors"] if c["homeAway"] == "away")
            it_date, it_time = utc_to_italy(ev["date"])

            if label not in leagues_map:
                leagues_map[label] = {"slug": norm_slug, "league_name": league_name, "matches": []}
            leagues_map[label]["matches"].append({
                "date": it_date,
                "time": it_time,
                "home": h_comp["team"]["displayName"],
                "home_id": str(h_comp["team"].get("id", "")),
                "away": a_comp["team"]["displayName"],
                "away_id": str(a_comp["team"].get("id", ""))
            })
    except Exception:
        pass
    return dict(sorted(leagues_map.items()))

# ==============================================================================
# 3. ESTRAZIONE AUTOMATICA G, GF, GS SEPARATI CASA vs TRASFERTA
# ==============================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def get_fd_home_away_table(fd_code):
    if not fd_code:
        return {}
    for season in ["2627", "2526"]:
        url = f"https://www.football-data.co.uk/mmz4281/{season}/{fd_code}.csv"
        try:
            df = pd.read_csv(url, on_bad_lines="skip")
            if {"HomeTeam", "AwayTeam", "FTHG", "FTAG"}.issubset(df.columns):
                df = df.dropna(subset=["HomeTeam", "AwayTeam", "FTHG", "FTAG"])
                if len(df) >= 10:
                    has_ht = {"HTHG", "HTAG"}.issubset(df.columns)
                    if has_ht:
                        df = df.dropna(subset=["HTHG", "HTAG"])
                        df["2HG"] = df["FTHG"] - df["HTHG"]
                        df["2AG"] = df["FTAG"] - df["HTAG"]

                    out = {}
                    teams = set(df["HomeTeam"]).union(set(df["AwayTeam"]))
                    for t in teams:
                        h = df[df["HomeTeam"] == t]
                        a = df[df["AwayTeam"] == t]
                        out[t] = {
                            "home": {
                                "gp": len(h),
                                "gf": int(h["FTHG"].sum()),
                                "ga": int(h["FTAG"].sum()),
                                "gf_ht": int(h["HTHG"].sum()) if has_ht else None,
                                "ga_ht": int(h["HTAG"].sum()) if has_ht else None,
                                "gf_2h": int(h["2HG"].sum()) if has_ht else None,
                                "ga_2h": int(h["2AG"].sum()) if has_ht else None,
                            },
                            "away": {
                                "gp": len(a),
                                "gf": int(a["FTAG"].sum()),
                                "ga": int(a["FTHG"].sum()),
                                "gf_ht": int(a["HTAG"].sum()) if has_ht else None,
                                "ga_ht": int(a["HTHG"].sum()) if has_ht else None,
                                "gf_2h": int(a["2AG"].sum()) if has_ht else None,
                                "ga_2h": int(a["2HG"].sum()) if has_ht else None,
                            },
                            "source": "CSV Reale Casa/Trasferta"
                        }
                    return out
        except Exception:
            continue
    return {}

@st.cache_data(ttl=21600, show_spinner=False)
def get_espn_team_home_away_stats(espn_slug, team_id):
    if not espn_slug or not team_id:
        return None
    for url in [
        f"https://site.api.espn.com/apis/site/v2/sports/soccer/{espn_slug}/teams/{team_id}/schedule",
        f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/teams/{team_id}/schedule"
    ]:
        try:
            r = requests.get(url, timeout=10).json()
            h_gp, h_gf, h_ga = 0, 0, 0
            a_gp, a_gf, a_ga = 0, 0, 0

            for ev in r.get("events", []):
                ev_slug = ev.get("league", {}).get("slug", "")
                if ev_slug and espn_slug != "unknown" and normalize_espn_slug(ev_slug) != espn_slug:
                    continue

                comp = ev.get("competitions", [{}])[0]
                state = comp.get("status", {}).get("type", {}).get("state", "")
                if state != "post":
                    continue

                competitors = comp.get("competitors", [])
                if len(competitors) != 2:
                    continue

                me = next((c for c in competitors if str(c.get("team", {}).get("id", "")) == str(team_id)), None)
                opp = next((c for c in competitors if str(c.get("team", {}).get("id", "")) != str(team_id)), None)
                if not me or not opp:
                    continue

                sc_me = me.get("score", {}).get("value") if isinstance(me.get("score"), dict) else me.get("score")
                sc_opp = opp.get("score", {}).get("value") if isinstance(opp.get("score"), dict) else opp.get("score")
                if sc_me is None or sc_opp is None:
                    continue

                g_for = int(float(sc_me))
                g_ag = int(float(sc_opp))
                if me.get("homeAway") == "home":
                    h_gp += 1
                    h_gf += g_for
                    h_ga += g_ag
                elif me.get("homeAway") == "away":
                    a_gp += 1
                    a_gf += g_for
                    a_ga += g_ag

            if h_gp > 0 or a_gp > 0:
                return {
                    "home": {"gp": h_gp, "gf": h_gf, "ga": h_ga},
                    "away": {"gp": a_gp, "gf": a_gf, "ga": a_ga},
                    "source": "Storico Match Reali Casa/Trasferta"
                }
        except Exception:
            continue
    return None

def _parse_espn_standings_home_away(node, by_id, by_name):
    if isinstance(node, dict):
        if "entries" in node and isinstance(node["entries"], list):
            for entry in node["entries"]:
                team = entry.get("team", {})
                tid = str(team.get("id", ""))
                tname = team.get("displayName", "")
                s = {st_item["name"]: st_item["value"] for st_item in entry.get("stats", [])}

                h_gp = int(s.get("homeGamesPlayed") or 0)
                h_gf = int(s.get("homePointsFor") or 0)
                h_ga = int(s.get("homePointsAgainst") or 0)

                a_gp = int(s.get("awayGamesPlayed") or 0)
                a_gf = int(s.get("awayPointsFor") or 0)
                a_ga = int(s.get("awayPointsAgainst") or 0)

                if h_gp > 0 and a_gp > 0:
                    rec = {
                        "home": {"gp": h_gp, "gf": h_gf, "ga": h_ga},
                        "away": {"gp": a_gp, "gf": a_gf, "ga": a_ga},
                        "source": "Classifica Reale ESPN Casa/Trasferta"
                    }
                    if tid:
                        by_id[tid] = rec
                    if tname:
                        by_name[tname] = rec
        for v in node.values():
            _parse_espn_standings_home_away(v, by_id, by_name)
    elif isinstance(node, list):
        for item in node:
            _parse_espn_standings_home_away(item, by_id, by_name)

@st.cache_data(ttl=21600, show_spinner=False)
def get_espn_standings_ha(espn_slug):
    by_id, by_name = {}, {}
    if not espn_slug or espn_slug == "unknown":
        return by_id, by_name
    for endpoint in [
        f"https://site.api.espn.com/apis/v2/sports/soccer/{espn_slug}/standings",
        f"https://site.web.api.espn.com/apis/v2/sports/soccer/{espn_slug}/standings"
    ]:
        try:
            r = requests.get(endpoint, timeout=10).json()
            _parse_espn_standings_home_away(r, by_id, by_name)
            if by_id or by_name:
                return by_id, by_name
        except Exception:
            continue
    return by_id, by_name

@st.cache_data(ttl=21600, show_spinner=False)
def get_tsdb_league_events_ha(espn_slug):
    tsdb_id = SLUG_TO_TSDB.get(espn_slug)
    if not tsdb_id:
        return {}
    out = {}
    for season in ["2026-2027", "2025-2026", "2026"]:
        url = f"https://www.thesportsdb.com/api/v1/json/3/eventsseason.php?id={tsdb_id}&s={season}"
        try:
            r = requests.get(url, timeout=12).json()
            events = r.get("events") or []
            for ev in events:
                hs = ev.get("intHomeScore")
                aws = ev.get("intAwayScore")
                ht = ev.get("strHomeTeam")
                at = ev.get("strAwayTeam")
                if hs is None or aws is None or hs == "" or aws == "" or not ht or not at:
                    continue
                hg, ag = int(hs), int(aws)
                if ht not in out:
                    out[ht] = {"home": {"gp": 0, "gf": 0, "ga": 0}, "away": {"gp": 0, "gf": 0, "ga": 0}, "source": f"Match Reali Casa/Trasferta ({season})"}
                if at not in out:
                    out[at] = {"home": {"gp": 0, "gf": 0, "ga": 0}, "away": {"gp": 0, "gf": 0, "ga": 0}, "source": f"Match Reali Casa/Trasferta ({season})"}
                out[ht]["home"]["gp"] += 1
                out[ht]["home"]["gf"] += hg
                out[ht]["home"]["ga"] += ag
                out[at]["away"]["gp"] += 1
                out[at]["away"]["gf"] += ag
                out[at]["away"]["ga"] += hg
            if out:
                return out
        except Exception:
            continue
    return out

# ==============================================================================
# 4. ODDSPAPI BET365 (TORNEI, PARTECIPANTI, MERCATI & MULTIGOL/COMBO/FT/HT/2H)
# ==============================================================================
@st.cache_data(ttl=86400, show_spinner=False)
def get_oddspapi_tournaments(api_key):
    if not api_key:
        return {}
    try:
        r = requests.get("https://api.oddspapi.io/v4/tournaments", params={"apiKey": api_key.strip(), "sportId": 10}, timeout=15)
        if r.status_code == 200:
            t_map = {}
            for t in r.json():
                cat = t.get("categoryName", "")
                name = t.get("tournamentName", "")
                tid = t.get("tournamentId")
                if tid:
                    t_map[f"{cat} - {name}".strip(" -")] = tid
            return dict(sorted(t_map.items()))
    except Exception:
        pass
    return {}

@st.cache_data(ttl=86400, show_spinner=False)
def get_oddspapi_participants(api_key):
    if not api_key:
        return {}
    try:
        r = requests.get("https://api.oddspapi.io/v4/participants", params={"apiKey": api_key.strip(), "sportId": 10}, timeout=15)
        if r.status_code == 200:
            return {p["participantId"]: p["participantName"] for p in r.json() if "participantId" in p}
    except Exception:
        pass
    return {}

@st.cache_data(ttl=86400, show_spinner=False)
def get_oddspapi_markets_meta(api_key):
    if not api_key:
        return {}
    try:
        r = requests.get("https://api.oddspapi.io/v4/markets", params={"apiKey": api_key.strip()}, timeout=15)
        if r.status_code == 200:
            m_meta = {}
            for m in r.json():
                mid = str(m.get("marketId"))
                outcomes = {str(o.get("outcomeId")): o for o in m.get("outcomes", [])}
                m_meta[mid] = {
                    "name": m.get("marketName", ""),
                    "handicap": m.get("handicap"),
                    "period": m.get("period", ""),
                    "outcomes": outcomes
                }
            return m_meta
    except Exception:
        pass
    return {}

@st.cache_data(ttl=43200, show_spinner=False)
def fetch_oddspapi_bet365(api_key, tournament_id):
    url = "https://api.oddspapi.io/v4/odds-by-tournaments"
    params = {
        "apiKey": api_key.strip(),
        "tournamentIds": str(tournament_id),
        "bookmaker": "bet365",
        "oddsFormat": "decimal"
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code == 200:
            return resp.json(), None
        return None, f"Errore HTTP {resp.status_code}: {resp.text[:250]}"
    except Exception as e:
        return None, str(e)

def extract_bet365_fixture_odds(fixture_obj, markets_meta):
    extracted = {}
    b365 = fixture_obj.get("bookmakerOdds", {}).get("bet365", {})
    markets = b365.get("markets", {})

    exclude_words = ["corner", "card", "booking", "shot", "foul", "offside", "throw", "penalty", "goalscorer", "player", "exact", "correct", "handicap", "asian", "double chance", "draw no bet"]

    for mid, mdata in markets.items():
        if not mdata.get("marketActive", True):
            continue
        meta = markets_meta.get(str(mid), {})
        mname = meta.get("name", "").lower().strip()
        hcap = str(meta.get("handicap") or "")
        period = str(meta.get("period") or "").lower()

        is_excluded = any(w in mname for w in exclude_words)

        for oid, odata in mdata.get("outcomes", {}).items():
            players = odata.get("players", {})
            p0 = players.get("0") or (next(iter(players.values())) if players else None)
            if not p0 or not p0.get("active", True):
                continue
            price = p0.get("price")
            if not price:
                continue

            val = round(float(price), 2)
            ometa = meta.get("outcomes", {}).get(str(oid), {})
            oname = ometa.get("outcomeName", "").lower().strip()
            ohcap = str(ometa.get("handicap") or hcap)

            raw_key = f"{meta.get('name', mid)} [{ometa.get('outcomeName', oid)} {ohcap}]".strip()
            extracted[raw_key] = val

            if is_excluded:
                continue

            if "first half" in mname or "1st half" in mname or "first half" in period:
                prefix = "HT_"
            elif "second half" in mname or "2nd half" in mname or "second half" in period:
                prefix = "2H_"
            elif "full time" in mname or "regular time" in mname or period in ["", "fulltime", "full time", "regular time"]:
                prefix = ""
            else:
                continue

            # 1X2
            if mname.startswith("1x2") or mname in ["match result full time", "full time result"]:
                if oname in ["1", "home"] or oname.startswith("1 "):
                    extracted[f"{prefix}1"] = val
                elif oname in ["x", "draw"] or oname.startswith("x "):
                    extracted[f"{prefix}X"] = val
                elif oname in ["2", "away"] or oname.startswith("2 "):
                    extracted[f"{prefix}2"] = val

            # Goal / No Goal (BTTS)
            elif ("both teams to score" in mname or "btts" in mname) and "over" not in mname and "under" not in mname and "total" not in mname:
                if "yes" in oname:
                    extracted[f"{prefix}GG"] = val
                elif "no" in oname:
                    extracted[f"{prefix}NG"] = val

            # Combo Over/Under 2.5 + Goal/No Goal
            elif ("both teams to score" in mname or "btts" in mname) and ("2.5" in mname or "2.5" in oname or "2.5" in ohcap):
                combo = f"{mname} {oname}"
                if "over" in combo and "yes" in combo:
                    extracted[f"{prefix}O2.5+GG"] = val
                elif "over" in combo and "no" in combo:
                    extracted[f"{prefix}O2.5+NG"] = val
                elif "under" in combo and "yes" in combo:
                    extracted[f"{prefix}U2.5+GG"] = val
                elif "under" in combo and "no" in combo:
                    extracted[f"{prefix}U2.5+NG"] = val

            # Multigol Casa / Trasferta / Partita
            elif any(w in mname for w in ["multi", "band", "range", "number of goals", "goal range", "total goals"]):
                rng_match = re.search(r"\b([1-3])\s*[-–to]+\s*([2-5])\b", f"{mname} {oname} {ohcap}")
                if rng_match and "no" not in oname:
                    rng = f"{rng_match.group(1)}-{rng_match.group(2)}"
                    if "home" in mname or "team 1" in mname:
                        extracted[f"{prefix}MG Casa {rng}"] = val
                    elif "away" in mname or "team 2" in mname:
                        extracted[f"{prefix}MG Ospite {rng}"] = val
                    else:
                        extracted[f"{prefix}MG {rng}"] = val

            # Segna Squadra Casa (Over/Under 0.5 Team 1)
            if ("home team" in mname or "team 1" in mname) and ("over under" in mname or "over/under" in mname or "total" in mname):
                if "0.5" in oname or "0.5" in ohcap:
                    if "over" in oname: extracted[f"{prefix}SEGNA_H_SI"] = val
                    elif "under" in oname: extracted[f"{prefix}SEGNA_H_NO"] = val

            # Segna Squadra Trasferta (Over/Under 0.5 Team 2)
            elif ("away team" in mname or "team 2" in mname) and ("over under" in mname or "over/under" in mname or "total" in mname):
                if "0.5" in oname or "0.5" in ohcap:
                    if "over" in oname: extracted[f"{prefix}SEGNA_A_SI"] = val
                    elif "under" in oname: extracted[f"{prefix}SEGNA_A_NO"] = val

            # Over / Under Partita
            elif ("over under" in mname or "over/under" in mname or mname.startswith("total goals")) and "team" not in mname:
                combo_text = f"{oname} {ohcap}"
                for line in ["0.5", "1.5", "2.5", "3.5"]:
                    if line in combo_text:
                        if "over" in oname:
                            extracted[f"{prefix}O{line}"] = val
                        elif "under" in oname:
                            extracted[f"{prefix}U{line}"] = val

    return extracted

# ==============================================================================
# 5. MOTORE POISSON IDENTICO AL CENTESIMO AL FILE EXCEL v6 (MATRICE 0-5 GOL)
# ==============================================================================
def calc_excel_v6_poisson(lam_h, lam_a):
    p_h = [poisson.pmf(i, lam_h) for i in range(6)]
    p_a = [poisson.pmf(j, lam_a) for j in range(6)]
    mat = np.outer(p_h, p_a)
    h21 = float(np.sum(mat))
    if h21 <= 0:
        h21 = 1.0

    p1 = (mat[1,0] + mat[2,0]+mat[2,1] + mat[3,0]+mat[3,1]+mat[3,2] +
          mat[4,0]+mat[4,1]+mat[4,2]+mat[4,3] + mat[5,0]+mat[5,1]+mat[5,2]+mat[5,3]+mat[5,4]) / h21
    px = (mat[0,0] + mat[1,1] + mat[2,2] + mat[3,3] + mat[4,4] + mat[5,5]) / h21
    p2 = (sum(mat[0, 1:6]) + sum(mat[1, 2:6]) + sum(mat[2, 3:6]) + sum(mat[3, 4:6]) + mat[4, 5]) / h21

    u05 = mat[0, 0] / h21
    o05 = 1.0 - u05
    u15 = (mat[0,0] + mat[0,1] + mat[1,0]) / h21
    o15 = 1.0 - u15
    u25 = (mat[0,0] + mat[0,1] + mat[0,2] + mat[1,0] + mat[1,1] + mat[2,0]) / h21
    o25 = 1.0 - u25
    u35 = (sum(mat[0, 0:4]) + sum(mat[1, 0:3]) + sum(mat[2, 0:2]) + mat[3, 0]) / h21
    o35 = 1.0 - u35

    p_gg = float(np.sum(mat[1:6, 1:6])) / h21
    p_ng = 1.0 - p_gg

    row_sums = [float(np.sum(mat[i, :])) for i in range(6)]
    col_sums = [float(np.sum(mat[:, j])) for j in range(6)]
    p_segna_h_si = sum(row_sums[1:6]) / h21
    p_segna_h_no = row_sums[0] / h21
    p_segna_a_si = sum(col_sums[1:6]) / h21
    p_segna_a_no = col_sums[0] / h21

    mg_1_2 = (mat[0,1] + mat[0,2] + mat[1,0] + mat[1,1] + mat[2,0]) / h21
    mg_1_3 = (sum(mat[0,1:4]) + sum(mat[1,0:3]) + sum(mat[2,0:2]) + mat[3,0]) / h21
    mg_1_4 = (sum(mat[0,1:5]) + sum(mat[1,0:4]) + sum(mat[2,0:3]) + sum(mat[3,0:2]) + mat[4,0]) / h21
    mg_2_3 = (mat[0,2] + mat[0,3] + mat[1,1] + mat[1,2] + mat[2,0] + mat[2,1] + mat[3,0]) / h21
    mg_2_4 = (sum(mat[0,2:5]) + sum(mat[1,1:4]) + sum(mat[2,0:3]) + sum(mat[3,0:2]) + mat[4,0]) / h21
    mg_2_5 = (sum(mat[0,2:6]) + sum(mat[1,1:5]) + sum(mat[2,0:4]) + sum(mat[3,0:3]) + sum(mat[4,0:2]) + mat[5,0]) / h21
    mg_3_5 = (sum(mat[0,3:6]) + sum(mat[1,2:5]) + sum(mat[2,1:4]) + sum(mat[3,0:3]) + sum(mat[4,0:2]) + mat[5,0]) / h21

    mg_h_1_2 = (row_sums[1] + row_sums[2]) / h21
    mg_h_1_3 = (row_sums[1] + row_sums[2] + row_sums[3]) / h21
    mg_h_2_3 = (row_sums[2] + row_sums[3]) / h21
    mg_h_2_4 = (row_sums[2] + row_sums[3] + row_sums[4]) / h21

    mg_a_1_2 = (col_sums[1] + col_sums[2]) / h21
    mg_a_1_3 = (col_sums[1] + col_sums[2] + col_sums[3]) / h21
    mg_a_2_3 = (col_sums[2] + col_sums[3]) / h21
    mg_a_2_4 = (col_sums[2] + col_sums[3] + col_sums[4]) / h21

    p_o25_gg = (float(np.sum(mat[1:6, 1:6])) - mat[1, 1]) / h21
    p_o25_ng = (sum(mat[0, 3:6]) + sum(mat[3:6, 0])) / h21
    p_u25_gg = mat[1, 1] / h21
    p_u25_ng = (mat[0,0] + mat[0,1] + mat[0,2] + mat[1,0] + mat[2,0]) / h21

    def pack(p):
        p_clamped = max(float(p), 1e-6)
        return (round(p_clamped * 100.0, 2), round(1.0 / p_clamped, 2))

    return {
        "lam_h": round(lam_h, 3),
        "lam_a": round(lam_a, 3),
        "lam_tot": round(lam_h + lam_a, 3),
        "cov": round(h21 * 100.0, 2),
        "1": pack(p1), "X": pack(px), "2": pack(p2),
        "O0.5": pack(o05), "U0.5": pack(u05),
        "O1.5": pack(o15), "U1.5": pack(u15),
        "O2.5": pack(o25), "U2.5": pack(u25),
        "O3.5": pack(o35), "U3.5": pack(u35),
        "GG": pack(p_gg), "NG": pack(p_ng),
        "SEGNA_H_SI": pack(p_segna_h_si), "SEGNA_H_NO": pack(p_segna_h_no),
        "SEGNA_A_SI": pack(p_segna_a_si), "SEGNA_A_NO": pack(p_segna_a_no),
        "MG 1-2": pack(mg_1_2), "MG 1-3": pack(mg_1_3), "MG 1-4": pack(mg_1_4),
        "MG 2-3": pack(mg_2_3), "MG 2-4": pack(mg_2_4), "MG 2-5": pack(mg_2_5), "MG 3-5": pack(mg_3_5),
        "MG Casa 1-2": pack(mg_h_1_2), "MG Casa 1-3": pack(mg_h_1_3),
        "MG Casa 2-3": pack(mg_h_2_3), "MG Casa 2-4": pack(mg_h_2_4),
        "MG Ospite 1-2": pack(mg_a_1_2), "MG Ospite 1-3": pack(mg_a_1_3),
        "MG Ospite 2-3": pack(mg_a_2_3), "MG Ospite 2-4": pack(mg_a_2_4),
        "O2.5+GG": pack(p_o25_gg), "O2.5+NG": pack(p_o25_ng),
        "U2.5+GG": pack(p_u25_gg), "U2.5+NG": pack(p_u25_ng),
    }

def render_excel_table(markets_dict, keys_labels, b365_odds, b365_prefix="", tol_pct=5.0):
    rows_html = []
    for key, label in keys_labels:
        prob_pct, fair_q = markets_dict[key]
        prob_dec = prob_pct / 100.0
        b365_q = b365_odds.get(f"{b365_prefix}{key}") if b365_odds else None

        if b365_q:
            ev = (prob_dec * b365_q) - 1.0
            ev_pct = round(ev * 100.0, 1)
            b365_str = f"<strong>{b365_q:.2f}</strong>"
            ev_str = f"{ev_pct:+.1f}%"
            if ev > 0.02:
                badge = '<span class="badge-ev">🔥 Valore Teorico (+EV)</span>'
            elif ev >= -(tol_pct / 100.0):
                badge = '<span class="badge-match">✅ In linea con aggio</span>'
            else:
                badge = '<span class="badge-bad">📉 Sottoquotata (Svantaggio)</span>'
        else:
            b365_str = "—"
            ev_str = "—"
            badge = '<span class="badge-none">—</span>'

        rows_html.append(
            f'<tr><td><strong>{label}</strong></td>'
            f'<td class="num-col">{prob_pct:.2f}%</td>'
            f'<td class="num-col"><strong>{fair_q:.2f}</strong></td>'
            f'<td class="num-col">{b365_str}</td>'
            f'<td class="num-col">{ev_str}</td>'
            f'<td class="num-col">{badge}</td></tr>'
        )

    table_html = (
        '<table class="zebra-table">'
        '<thead><tr>'
        '<th>Mercato / Esito</th>'
        '<th class="num-col">Prob. Reale (%)</th>'
        '<th class="num-col">Quota Teorica (Fair)</th>'
        '<th class="num-col">Quota Bet365</th>'
        '<th class="num-col">Margine / EV (%)</th>'
        '<th class="num-col">Lettura Matematica</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody>'
        '</table>'
    )
    st.markdown(table_html, unsafe_allow_html=True)

# ==============================================================================
# 6. INTERFACCIA UTENTE (100% CASA vs TRASFERTA + ORA ITALIANA + MULTIGOL)
# ==============================================================================
st.title("⚽ Calcolatore Quote Teoriche (Poisson v6) — Casa vs Trasferta Reali")

with st.sidebar:
    st.header("⚙️ Impostazioni & Palinsesto")
    default_key = st.secrets.get("ODDSPAPI_KEY", "") if hasattr(st, "secrets") else ""
    api_key = st.text_input("Chiave API OddsPapi", value=default_key, type="password")

    sel_date = st.date_input("📅 Data Palinsesto (Ora Italiana)", value=datetime.now(ITALY_TZ).date())
    date_str = sel_date.strftime("%Y%m%d")

    slate = get_daily_global_slate_v11(date_str)
    if slate:
        selected_league = st.selectbox(f"Campionati in programma ({len(slate)})", list(slate.keys()))
    else:
        selected_league = None

    st.markdown("---")
    op_tournaments = get_oddspapi_tournaments(api_key) if api_key else {}
    selected_op_tid = None
    if op_tournaments and selected_league:
        clean_name = slate[selected_league]["league_name"]
        auto_match = match_team_name(clean_name, op_tournaments.keys())
        op_keys = list(op_tournaments.keys())
        default_idx = op_keys.index(auto_match) if auto_match in op_keys else 0
        chosen_op_label = st.selectbox("🎯 Torneo Bet365 (OddsPapi)", op_keys, index=default_idx)
        selected_op_tid = op_tournaments[chosen_op_label]

    fetch_b365 = st.button("📥 Scarica Quote Reali Bet365 (1 Credito)", type="primary", use_container_width=True)
    st.markdown("---")

    st.subheader("🎯 Filtro Partite Allineate / +EV")
    filter_similar = st.toggle("Mostra solo partite con mercati in linea o +EV", value=False)
    tol_pct = st.slider("Soglia massima aggio accettato (%)", 1.0, 15.0, 5.0, 0.5)

    with st.expander("🧮 Calcolatore Rapido No-Vig (Foglio 2 Excel)"):
        q1_nv = st.number_input("Quota 1 / Over", 1.01, 50.0, 1.66, 0.01)
        qx_nv = st.number_input("Quota X (0 se 2 esiti)", 0.0, 50.0, 0.0, 0.01)
        q2_nv = st.number_input("Quota 2 / Under", 1.01, 50.0, 2.20, 0.01)
        imps = [1/q1_nv, 1/q2_nv] + ([1/qx_nv] if qx_nv > 1.0 else [])
        lav = sum(imps)
        st.write(f"**Lavagna:** {lav*100:.2f}% (Aggio: {(lav-1)*100:.2f}%)")
        st.write(f"**Fair 1/Over:** `{lav*q1_nv:.2f}`" + (f" | **Fair X:** `{lav*qx_nv:.2f}`" if qx_nv > 1.0 else "") + f" | **Fair 2/Under:** `{lav*q2_nv:.2f}`")

if not slate or not selected_league:
    st.warning("Nessuna partita trovata per la data selezionata. Prova a selezionare un'altra data.")
else:
    league_data = slate[selected_league]
    slug = league_data["slug"]
    fixtures = league_data["matches"]
    fd_code = ESPN_TO_FD.get(slug)

    fd_ha_table = get_fd_home_away_table(fd_code)
    espn_ha_by_id, espn_ha_by_name = get_espn_standings_ha(slug)
    tsdb_ha_table = get_tsdb_league_events_ha(slug)

    bet365_fixtures = []
    markets_meta = {}
    participants_map = {}

    if fetch_b365 or filter_similar:
        if api_key and selected_op_tid:
            raw_b365, err = fetch_oddspapi_bet365(api_key, selected_op_tid)
            if err:
                st.error(f"Errore OddsPapi: {err}")
            else:
                markets_meta = get_oddspapi_markets_meta(api_key)
                participants_map = get_oddspapi_participants(api_key)
                bet365_fixtures = raw_b365 or []
                if fetch_b365:
                    st.sidebar.success(f"✅ Quote Bet365 integrate ({len(bet365_fixtures)} match)!")
        elif fetch_b365:
            st.sidebar.error("Inserisci prima la Chiave API OddsPapi!")

    st.subheader(f"🏆 {selected_league} ({len(fixtures)} partite) — Solo Rendimento Casa vs Trasferta")

    def resolve_ha_record(team_name, team_id):
        if fd_ha_table:
            m = match_team_name(team_name, fd_ha_table.keys())
            if m:
                return fd_ha_table[m]
        if team_id and team_id in espn_ha_by_id:
            return espn_ha_by_id[team_id]
        if espn_ha_by_name:
            m = match_team_name(team_name, espn_ha_by_name.keys())
            if m:
                return espn_ha_by_name[m]
        sched = get_espn_team_home_away_stats(slug, team_id)
        if sched:
            return sched
        if tsdb_ha_table:
            m = match_team_name(team_name, tsdb_ha_table.keys())
            if m:
                return tsdb_ha_table[m]
        return None

    shown_count = 0
    for fx in fixtures:
        h_name, a_name = fx["home"], fx["away"]
        h_rec = resolve_ha_record(h_name, fx.get("home_id"))
        a_rec = resolve_ha_record(a_name, fx.get("away_id"))

        matched_b365_odds = {}
        if bet365_fixtures:
            for bfx in bet365_fixtures:
                st_time = bfx.get("startTime", "")
                b_date, b_time = utc_to_italy(st_time)
                p1_name = participants_map.get(bfx.get("participant1Id"), "")
                p2_name = participants_map.get(bfx.get("participant2Id"), "")
                same_time = (b_date == sel_date.strftime("%Y-%m-%d") and b_time == fx["time"])
                same_teams = (
                    (p1_name and match_team_name(h_name, [p1_name])) or
                    (p2_name and match_team_name(a_name, [p2_name]))
                )
                if same_time and (same_teams or not p1_name):
                    matched_b365_odds = extract_bet365_fixture_odds(bfx, markets_meta)
                    break

        if not h_rec or not a_rec:
            st.warning(f"⚠️ **{h_name} vs {a_name}**: statistiche Casa/Trasferta non disponibili per questo torneo.")
            continue

        h_home = h_rec["home"]
        a_away = a_rec["away"]

        if h_home["gp"] == 0 or a_away["gp"] == 0:
            st.warning(f"⚠️ **{h_name} vs {a_name}**: partite giocate in casa ({h_home['gp']}) o trasferta ({a_away['gp']}) pari a 0.")
            continue

        h_gp, h_gf, h_ga = h_home["gp"], h_home["gf"], h_home["ga"]
        a_gp, a_gf, a_ga = a_away["gp"], a_away["gf"], a_away["ga"]

        lam_h_ft = ((h_gf / h_gp) + (a_ga / a_gp)) / 2.0
        lam_a_ft = ((a_gf / a_gp) + (h_ga / h_gp)) / 2.0

        if h_home.get("gf_ht") is not None and a_away.get("gf_ht") is not None:
            lam_h_ht = ((h_home["gf_ht"] / h_gp) + (a_away["ga_ht"] / a_gp)) / 2.0
            lam_a_ht = ((a_away["gf_ht"] / a_gp) + (h_home["ga_ht"] / h_gp)) / 2.0
            lam_h_2h = ((h_home["gf_2h"] / h_gp) + (a_away["ga_2h"] / a_gp)) / 2.0
            lam_a_2h = ((a_away["gf_2h"] / a_gp) + (h_home["ga_2h"] / h_gp)) / 2.0
        else:
            lam_h_ht, lam_a_ht = lam_h_ft * 0.44, lam_a_ft * 0.44
            lam_h_2h, lam_a_2h = lam_h_ft * 0.56, lam_a_ft * 0.56

        m_ft = calc_excel_v6_poisson(lam_h_ft, lam_a_ft)
        m_ht = calc_excel_v6_poisson(lam_h_ht, lam_a_ht)
        m_2h = calc_excel_v6_poisson(lam_h_2h, lam_a_2h)

        aligned_list = []
        if matched_b365_odds:
            check_keys = [
                ("1", "1"), ("X", "X"), ("2", "2"),
                ("O1.5", "Over 1.5"), ("U1.5", "Under 1.5"),
                ("O2.5", "Over 2.5"), ("U2.5", "Under 2.5"),
                ("GG", "Goal"), ("NG", "No Goal"),
                ("MG 1-2", "MG 1-2"), ("MG 1-3", "MG 1-3"), ("MG 2-4", "MG 2-4")
            ]
            for k, lbl in check_keys:
                b_q = matched_b365_odds.get(k)
                if b_q:
                    prob_pct, fair_q = m_ft[k]
                    ev = ((prob_pct / 100.0) * b_q) - 1.0
                    if ev >= -(tol_pct / 100.0):
                        aligned_list.append(f"{lbl} (Fair {fair_q:.2f} vs B365 {b_q:.2f})")

        if filter_similar and not aligned_list:
            continue

        shown_count += 1
        badge_hdr = f" | ✅ {len(aligned_list)} mercati in linea/+EV" if aligned_list else (" | 🟢 Bet365 Attivo" if matched_b365_odds else "")

        with st.expander(f"🕒 {fx['time']} | **{h_name} vs {a_name}** — Lambda: {m_ft['lam_h']} vs {m_ft['lam_a']}{badge_hdr}", expanded=True):
            st.markdown(
                f'<div class="stats-pill">'
                f'📊 <strong>Dati Reali Estratti ({h_rec["source"]}):</strong><br>'
                f'🏠 <strong>{h_name} (SOLO CASA):</strong> {h_gp} G • {h_gf} GF ({h_gf/h_gp:.2f}/p) • {h_ga} GS ({h_ga/h_gp:.2f}/p)<br>'
                f'✈️ <strong>{a_name} (SOLO TRASFERTA):</strong> {a_gp} G • {a_gf} GF ({a_gf/a_gp:.2f}/p) • {a_ga} GS ({a_ga/a_gp:.2f}/p)<br>'
                f'📐 <strong>Lambda Casa:</strong> <code>{m_ft["lam_h"]}</code> • '
                f'<strong>Lambda Trasferta:</strong> <code>{m_ft["lam_a"]}</code> • '
                f'<strong>Lambda Totale:</strong> <code>{m_ft["lam_tot"]}</code> • '
                f'<strong>Copertura Modello (0-5 gol):</strong> <code>{m_ft["cov"]}%</code>'
                f'</div>',
                unsafe_allow_html=True
            )

            if aligned_list:
                st.success("🎯 **Mercati in linea con aggio o +EV:** " + " • ".join(aligned_list))

            t1, t2, t3, t4, t5 = st.tabs([
                "⏱️ 90 Minuti (FT)",
                "1️⃣ 1° Tempo (HT)",
                "2️⃣ 2° Tempo (2H)",
                "🎯 Multigol, Segna Squadra & Combo",
                "📋 Tutti i Mercati Bet365 Scaricati"
            ])

            with t1:
                ft_items = [
                    ("1", "1 (Casa)"), ("X", "X (Pareggio)"), ("2", "2 (Trasferta)"),
                    ("U1.5", "Under 1.5"), ("O1.5", "Over 1.5"),
                    ("U2.5", "Under 2.5"), ("O2.5", "Over 2.5"),
                    ("U3.5", "Under 3.5"), ("O3.5", "Over 3.5"),
                    ("GG", "Goal (BTTS Sì)"), ("NG", "No Goal (BTTS No)"),
                    ("SEGNA_H_SI", "Segna Casa (Sì)"), ("SEGNA_H_NO", "Non Segna Casa (No)"),
                    ("SEGNA_A_SI", "Segna Trasferta (Sì)"), ("SEGNA_A_NO", "Non Segna Trasferta (No)")
                ]
                render_excel_table(m_ft, ft_items, matched_b365_odds, "", tol_pct)

            with t2:
                st.caption(f"Lambda 1° Tempo: **{m_ht['lam_h']}** vs **{m_ht['lam_a']}**")
                ht_items = [
                    ("1", "1 HT"), ("X", "X HT"), ("2", "2 HT"),
                    ("U0.5", "Under 0.5 HT"), ("O0.5", "Over 0.5 HT"),
                    ("U1.5", "Under 1.5 HT"), ("O1.5", "Over 1.5 HT"),
                    ("GG", "Goal (BTTS Sì) HT"), ("NG", "No Goal (BTTS No) HT"),
                    ("SEGNA_H_SI", "Segna Casa 1°T (Sì)"), ("SEGNA_H_NO", "Non Segna Casa 1°T (No)"),
                    ("SEGNA_A_SI", "Segna Trasferta 1°T (Sì)"), ("SEGNA_A_NO", "Non Segna Trasferta 1°T (No)")
                ]
                render_excel_table(m_ht, ht_items, matched_b365_odds, "HT_", tol_pct)

            with t3:
                st.caption(f"Lambda 2° Tempo: **{m_2h['lam_h']}** vs **{m_2h['lam_a']}**")
                h2_items = [
                    ("1", "1 2H"), ("X", "X 2H"), ("2", "2 2H"),
                    ("U0.5", "Under 0.5 2H"), ("O0.5", "Over 0.5 2H"),
                    ("U1.5", "Under 1.5 2H"), ("O1.5", "Over 1.5 2H"),
                    ("GG", "Goal (BTTS Sì) 2H"), ("NG", "No Goal (BTTS No) 2H"),
                    ("SEGNA_H_SI", "Segna Casa 2°T (Sì)"), ("SEGNA_H_NO", "Non Segna Casa 2°T (No)"),
                    ("SEGNA_A_SI", "Segna Trasferta 2°T (Sì)"), ("SEGNA_A_NO", "Non Segna Trasferta 2°T (No)")
                ]
                render_excel_table(m_2h, h2_items, matched_b365_odds, "2H_", tol_pct)

            with t4:
                mc_items = [
                    ("MG 1-2", "Multigol 1-2"), ("MG 1-3", "Multigol 1-3"), ("MG 1-4", "Multigol 1-4"),
                    ("MG 2-3", "Multigol 2-3"), ("MG 2-4", "Multigol 2-4"), ("MG 2-5", "Multigol 2-5"),
                    ("MG 3-5", "Multigol 3-5"),
                    ("MG Casa 1-2", "Multigol Casa 1-2"), ("MG Casa 1-3", "Multigol Casa 1-3"),
                    ("MG Casa 2-3", "Multigol Casa 2-3"), ("MG Casa 2-4", "Multigol Casa 2-4"),
                    ("MG Ospite 1-2", "Multigol Trasf. 1-2"), ("MG Ospite 1-3", "Multigol Trasf. 1-3"),
                    ("MG Ospite 2-3", "Multigol Trasf. 2-3"), ("MG Ospite 2-4", "Multigol Trasf. 2-4"),
                    ("SEGNA_H_SI", "Segna Casa (Sì)"), ("SEGNA_H_NO", "Non Segna Casa (No)"),
                    ("SEGNA_A_SI", "Segna Trasferta (Sì)"), ("SEGNA_A_NO", "Non Segna Trasferta (No)"),
                    ("O2.5+GG", "Over 2.5 & Goal (BTTS Sì)"), ("O2.5+NG", "Over 2.5 & No Goal (BTTS No)"),
                    ("U2.5+GG", "Under 2.5 & Goal (BTTS Sì)"), ("U2.5+NG", "Under 2.5 & No Goal (BTTS No)")
                ]
                render_excel_table(m_ft, mc_items, matched_b365_odds, "", tol_pct)

            with t5:
                if matched_b365_odds:
                    raw_rows = [{"Mercato Bet365": k, "Quota Bet365": v} for k, v in sorted(matched_b365_odds.items()) if "[" in k]
                    st.dataframe(pd.DataFrame(raw_rows), use_container_width=True, hide_index=True)
                else:
                    st.info("Premi **Scarica Quote Reali Bet365** nella barra laterale per popolare le quote di questo campionato.")

    if filter_similar and shown_count == 0:
        st.info("Nessuna partita trovata con questa soglia. Prova ad aumentare la **Soglia massima aggio accettato (%)**.")
