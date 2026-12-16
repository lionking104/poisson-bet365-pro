import re
import streamlit as st
import pandas as pd
import numpy as np
import requests
import difflib
from scipy.stats import poisson
from datetime import datetime, timezone

st.set_page_config(page_title="Poisson Bet365 Scanner PRO", page_icon="⚽", layout="wide")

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
.badge-match {
    background-color: #dcfce7;
    color: #166534;
    padding: 3px 8px;
    border-radius: 12px;
    font-weight: 600;
    font-size: 12px;
}
.badge-value {
    background-color: #fef3c7;
    color: #92400e;
    padding: 3px 8px;
    border-radius: 12px;
    font-weight: 600;
    font-size: 12px;
}
.badge-diff {
    background-color: #e2e8f0;
    color: #475569;
    padding: 3px 8px;
    border-radius: 12px;
    font-size: 12px;
}
</style>""", unsafe_allow_html=True)

# ==============================================================================
# 1. MAPPATURA CSV REALI & SLUG ESPN (INCLUSE LEGHE EXTRA-EUROPEE)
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
    "saudi-pro-league": "sau.1",
    "italian-serie-a": "ita.1",
    "italian-serie-b": "ita.2",
    "english-premier-league": "eng.1",
    "english-league-championship": "eng.2",
    "spanish-laliga": "esp.1",
    "german-bundesliga": "ger.1",
    "french-ligue-1": "fra.1",
    "dutch-eredivisie": "ned.1",
    "portuguese-liga": "por.1",
    "turkish-super-lig": "tur.1",
}

def normalize_espn_slug(raw_slug):
    if not raw_slug or raw_slug == "unknown":
        return None
    clean = re.sub(r"^\d{4}-\d{2}-", "", raw_slug.lower()).strip()
    return SLUG_ALIASES.get(clean, clean)

# ==============================================================================
# 2. PALINSESTO MONDIALE ODIERNO AUTOMATICO (0 CREDITI API)
# ==============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def get_daily_global_slate_v5(date_str):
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

            home = next(c["team"]["displayName"] for c in comp["competitors"] if c["homeAway"] == "home")
            away = next(c["team"]["displayName"] for c in comp["competitors"] if c["homeAway"] == "away")
            kickoff = ev["date"][11:16]

            if label not in leagues_map:
                leagues_map[label] = {"slug": norm_slug, "league_name": league_name, "matches": []}
            leagues_map[label]["matches"].append({
                "time": kickoff,
                "home": home,
                "away": away
            })
    except Exception:
        pass
    return dict(sorted(leagues_map.items()))

# ==============================================================================
# 3. STATISTICHE REALI (CSV CASA/TRASFERTA/HT/2H + CLASSIFICA ESPN)
# ==============================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def get_football_data_stats(fd_code):
    if not fd_code:
        return None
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

                    stats = {
                        "avg_h_ft": df["FTHG"].mean(), "avg_a_ft": df["FTAG"].mean(),
                        "avg_h_ht": df["HTHG"].mean() if has_ht else df["FTHG"].mean() * 0.44,
                        "avg_a_ht": df["HTAG"].mean() if has_ht else df["FTAG"].mean() * 0.44,
                        "avg_h_2h": df["2HG"].mean() if has_ht else df["FTHG"].mean() * 0.56,
                        "avg_a_2h": df["2AG"].mean() if has_ht else df["FTAG"].mean() * 0.56,
                        "teams": {}
                    }
                    teams = set(df["HomeTeam"]).union(set(df["AwayTeam"]))
                    for t in teams:
                        h_df = df[df["HomeTeam"] == t]
                        a_df = df[df["AwayTeam"] == t]
                        nh, na = max(len(h_df), 1), max(len(a_df), 1)
                        stats["teams"][t] = {
                            "h_gf_ft": h_df["FTHG"].sum() / nh, "h_ga_ft": h_df["FTAG"].sum() / nh,
                            "a_gf_ft": a_df["FTAG"].sum() / na, "a_ga_ft": a_df["FTHG"].sum() / na,
                            "h_gf_ht": (h_df["HTHG"].sum() / nh) if has_ht else (h_df["FTHG"].sum() / nh) * 0.44,
                            "h_ga_ht": (h_df["HTAG"].sum() / nh) if has_ht else (h_df["FTAG"].sum() / nh) * 0.44,
                            "a_gf_ht": (a_df["HTAG"].sum() / na) if has_ht else (a_df["FTAG"].sum() / na) * 0.44,
                            "a_ga_ht": (a_df["HTHG"].sum() / na) if has_ht else (a_df["FTHG"].sum() / na) * 0.44,
                            "h_gf_2h": (h_df["2HG"].sum() / nh) if has_ht else (h_df["FTHG"].sum() / nh) * 0.56,
                            "h_ga_2h": (h_df["2AG"].sum() / nh) if has_ht else (h_df["FTAG"].sum() / nh) * 0.56,
                            "a_gf_2h": (a_df["2AG"].sum() / na) if has_ht else (a_df["FTAG"].sum() / na) * 0.56,
                            "a_ga_2h": (a_df["2HG"].sum() / na) if has_ht else (a_df["FTHG"].sum() / na) * 0.56,
                        }
                    return stats
        except Exception:
            continue
    return None

@st.cache_data(ttl=21600, show_spinner=False)
def get_espn_standings(espn_slug):
    standings = {}
    if not espn_slug or espn_slug == "unknown":
        return standings
    try:
        r = requests.get(f"https://site.api.espn.com/apis/v2/sports/soccer/{espn_slug}/standings", timeout=10).json()
        for child in r.get("children", []):
            for entry in child.get("standings", {}).get("entries", []):
                name = entry["team"]["displayName"]
                s = {st_item["name"]: st_item["value"] for st_item in entry.get("stats", [])}
                gp = max(s.get("gamesPlayed", 1), 1)
                gf = s.get("pointsFor", gp * 1.3)
                ga = s.get("pointsAgainst", gp * 1.3)
                standings[name] = {"gf": gf / gp, "ga": ga / gp}
    except Exception:
        pass
    return standings

# ==============================================================================
# 4. ODDSPAPI BET365 (TORNEI, PARTECIPANTI, MERCATI & ESTRAZIONE ESATTA)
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
    """Mappa i nomi reali di Bet365 su OddsPapi (es. '1X2 Full Time', 'Over Under Full Time [Over 2.5]')."""
    extracted = {}
    b365 = fixture_obj.get("bookmakerOdds", {}).get("bet365", {})
    markets = b365.get("markets", {})

    # Parole che identificano mercati secondari (da NON confondere coi gol/esito finale)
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

            # Determina il periodo: Full Time, First Half (HT) o Second Half (2H)
            if "first half" in mname or "1st half" in mname or "first half" in period:
                prefix = "HT_"
            elif "second half" in mname or "2nd half" in mname or "second half" in period:
                prefix = "2H_"
            elif "full time" in mname or "regular time" in mname or period in ["", "fulltime", "full time", "regular time"]:
                prefix = ""
            else:
                continue

            # 1. Esito Finale / 1°T / 2°T ("1X2 Full Time", "1X2 First Half", "1X2 Second Half")
            if mname.startswith("1x2") or mname in ["match result full time", "full time result"]:
                if oname in ["1", "home"] or oname.startswith("1 "):
                    extracted[f"{prefix}1"] = val
                elif oname in ["x", "draw"] or oname.startswith("x "):
                    extracted[f"{prefix}X"] = val
                elif oname in ["2", "away"] or oname.startswith("2 "):
                    extracted[f"{prefix}2"] = val

            # 2. Goal / NoGoal ("Both Teams To Score Full Time", "Both Teams To Score First Half", ecc.)
            elif "both teams to score" in mname or "btts" in mname:
                if "yes" in oname:
                    extracted[f"{prefix}GG"] = val
                elif "no" in oname:
                    extracted[f"{prefix}NG"] = val

            # 3. Over / Under Squadra ("Home Team Over Under ...", "Away Team Over Under ...")
            elif ("home team" in mname or "team 1" in mname) and ("over under" in mname or "over/under" in mname or "total" in mname):
                if "0.5" in oname or "0.5" in ohcap:
                    if "over" in oname: extracted[f"{prefix}SEGNA_H_SI"] = val
                    elif "under" in oname: extracted[f"{prefix}SEGNA_H_NO"] = val
            elif ("away team" in mname or "team 2" in mname) and ("over under" in mname or "over/under" in mname or "total" in mname):
                if "0.5" in oname or "0.5" in ohcap:
                    if "over" in oname: extracted[f"{prefix}SEGNA_A_SI"] = val
                    elif "under" in oname: extracted[f"{prefix}SEGNA_A_NO"] = val

            # 4. Over / Under Partita ("Over Under Full Time [Over 2.5]", "Over Under First Half [Over 1.5]", ecc.)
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
# 5. MOTORE POISSON COMPLETO (FT, HT, 2H, SEGNA SQUADRA, MULTIGOL, COMBO)
# ==============================================================================
def calc_poisson_markets(lam_h, lam_a, vig_pct=5.5):
    max_g = 9
    p_h = [poisson.pmf(i, lam_h) for i in range(max_g + 1)]
    p_a = [poisson.pmf(j, lam_a) for j in range(max_g + 1)]
    mat = np.outer(p_h, p_a)

    p1 = np.sum(np.tril(mat, -1))
    px = np.sum(np.diag(mat))
    p2 = np.sum(np.triu(mat, 1))

    tot_probs = {k: sum(mat[i, j] for i in range(max_g+1) for j in range(max_g+1) if i + j == k) for k in range(15)}
    home_probs = {k: sum(mat[k, :]) for k in range(max_g+1)}
    away_probs = {k: sum(mat[:, k]) for k in range(max_g+1)}

    o05 = 1 - tot_probs[0]
    o15 = 1 - (tot_probs[0] + tot_probs[1])
    o25 = 1 - (tot_probs[0] + tot_probs[1] + tot_probs[2])
    o35 = 1 - sum(tot_probs[k] for k in range(4))

    p_ng = sum(mat[0, :]) + sum(mat[:, 0]) - mat[0, 0]
    p_gg = 1 - p_ng

    p_segna_casa_si = 1 - home_probs[0]
    p_segna_casa_no = home_probs[0]
    p_segna_ospite_si = 1 - away_probs[0]
    p_segna_ospite_no = away_probs[0]

    p_o25_gg = sum(mat[i, j] for i in range(1, max_g+1) for j in range(1, max_g+1) if i + j >= 3)
    p_o25_ng = max(o25 - p_o25_gg, 0.001)
    p_u25_gg = mat[1, 1]
    p_u25_ng = max((1 - o25) - p_u25_gg, 0.001)

    mg_1_2 = tot_probs[1] + tot_probs[2]
    mg_1_3 = tot_probs[1] + tot_probs[2] + tot_probs[3]
    mg_2_3 = tot_probs[2] + tot_probs[3]
    mg_2_4 = tot_probs[2] + tot_probs[3] + tot_probs[4]
    mg_3_5 = tot_probs[3] + tot_probs[4] + tot_probs[5]

    mg_h_1_2 = home_probs[1] + home_probs[2]
    mg_h_1_3 = home_probs[1] + home_probs[2] + home_probs[3]
    mg_a_1_2 = away_probs[1] + away_probs[2]
    mg_a_1_3 = away_probs[1] + away_probs[2] + away_probs[3]

    mult = 1 + (vig_pct / 100.0)
    def fair(p): return round(1 / max(p, 0.005), 2)
    def book(p): return round(1 / min(max(p, 0.005) * mult, 0.99), 2)

    return {
        "lam_h": round(lam_h, 2), "lam_a": round(lam_a, 2),
        "1": (fair(p1), book(p1)), "X": (fair(px), book(px)), "2": (fair(p2), book(p2)),
        "O0.5": (fair(o05), book(o05)), "U0.5": (fair(1-o05), book(1-o05)),
        "O1.5": (fair(o15), book(o15)), "U1.5": (fair(1-o15), book(1-o15)),
        "O2.5": (fair(o25), book(o25)), "U2.5": (fair(1-o25), book(1-o25)),
        "O3.5": (fair(o35), book(o35)), "U3.5": (fair(1-o35), book(1-o35)),
        "GG": (fair(p_gg), book(p_gg)), "NG": (fair(p_ng), book(p_ng)),
        "SEGNA_H_SI": (fair(p_segna_casa_si), book(p_segna_casa_si)),
        "SEGNA_H_NO": (fair(p_segna_casa_no), book(p_segna_casa_no)),
        "SEGNA_A_SI": (fair(p_segna_ospite_si), book(p_segna_ospite_si)),
        "SEGNA_A_NO": (fair(p_segna_ospite_no), book(p_segna_ospite_no)),
        "O2.5+GG": (fair(p_o25_gg), book(p_o25_gg)),
        "O2.5+NG": (fair(p_o25_ng), book(p_o25_ng)),
        "U2.5+GG": (fair(p_u25_gg), book(p_u25_gg)),
        "U2.5+NG": (fair(p_u25_ng), book(p_u25_ng)),
        "MG 1-2": (fair(mg_1_2), book(mg_1_2)),
        "MG 1-3": (fair(mg_1_3), book(mg_1_3)),
        "MG 2-3": (fair(mg_2_3), book(mg_2_3)),
        "MG 2-4": (fair(mg_2_4), book(mg_2_4)),
        "MG 3-5": (fair(mg_3_5), book(mg_3_5)),
        "MG Casa 1-2": (fair(mg_h_1_2), book(mg_h_1_2)),
        "MG Casa 1-3": (fair(mg_h_1_3), book(mg_h_1_3)),
        "MG Ospite 1-2": (fair(mg_a_1_2), book(mg_a_1_2)),
        "MG Ospite 1-3": (fair(mg_a_1_3), book(mg_a_1_3)),
    }

def match_team_name(target, pool):
    if not pool:
        return None
    if target in pool:
        return target
    lower_map = {p.lower(): p for p in pool}
    if target.lower() in lower_map:
        return lower_map[target.lower()]
    matches = difflib.get_close_matches(target.lower(), list(lower_map.keys()), n=1, cutoff=0.45)
    return lower_map[matches[0]] if matches else None

def render_zebra_table(markets_dict, keys_labels, b365_odds, b365_prefix="", vig_pct=5.5, tol_pct=6.0):
    rows_html = []
    for key, label in keys_labels:
        fair_q, book_q = markets_dict[key]
        b365_q = b365_odds.get(f"{b365_prefix}{key}") if b365_odds else None
        if b365_q:
            diff_pct = round(((b365_q - book_q) / book_q) * 100, 1)
            b365_str = f"<strong>{b365_q:.2f}</strong>"
            if abs(diff_pct) <= tol_pct:
                badge = f'<span class="badge-match">✅ Simile ({diff_pct:+.1f}%)</span>'
            elif diff_pct > tol_pct:
                badge = f'<span class="badge-value">🔥 Valore ({diff_pct:+.1f}%)</span>'
            else:
                badge = f'<span class="badge-diff">📉 Sotto ({diff_pct:+.1f}%)</span>'
        else:
            b365_str = "—"
            badge = '<span class="badge-diff">—</span>'

        rows_html.append(
            f'<tr><td><strong>{label}</strong></td>'
            f'<td class="num-col">{fair_q:.2f}</td>'
            f'<td class="num-col">{book_q:.2f}</td>'
            f'<td class="num-col">{b365_str}</td>'
            f'<td class="num-col">{badge}</td></tr>'
        )

    table_html = (
        '<table class="zebra-table">'
        '<thead><tr>'
        '<th>Mercato</th>'
        '<th class="num-col">Quota Reale (Fair 100%)</th>'
        f'<th class="num-col">Quota Allibrata (+{vig_pct}%)</th>'
        '<th class="num-col">Bet365 Reale</th>'
        '<th class="num-col">Confronto / Scostamento</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody>'
        '</table>'
    )
    st.markdown(table_html, unsafe_allow_html=True)

# ==============================================================================
# 6. INTERFACCIA UTENTE (PALINSESTO MONDIALE + BET365 + FILTRO SIMILI)
# ==============================================================================
st.title("⚽ Poisson Bet365 Scanner PRO — Palinsesto Mondiale")

with st.sidebar:
    st.header("⚙️ Impostazioni & Palinsesto")
    default_key = st.secrets.get("ODDSPAPI_KEY", "") if hasattr(st, "secrets") else ""
    api_key = st.text_input("Chiave API OddsPapi", value=default_key, type="password")

    sel_date = st.date_input("📅 Data Palinsesto", value=datetime.now(timezone.utc).date())
    date_str = sel_date.strftime("%Y%m%d")

    slate = get_daily_global_slate_v5(date_str)
    if slate:
        selected_league = st.selectbox(f"Campionati in programma ({len(slate)})", list(slate.keys()))
    else:
        selected_league = None

    vig_pct = st.slider("Allibramento Bookmaker (Aggio %)", 0.0, 12.0, 5.5, 0.5)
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

    st.subheader("🎯 Filtro Quote Simili / Allineate")
    filter_similar = st.toggle("Mostra solo partite con quote simili a Bet365", value=False)
    tol_pct = st.slider("Tolleranza massima scostamento (± %)", 1.0, 15.0, 6.0, 0.5)
    st.caption("Confronta la tua **Quota Allibrata** con la **Quota Reale Bet365**.")

if not slate or not selected_league:
    st.warning("Nessuna partita trovata per la data selezionata. Prova a selezionare un'altra data.")
else:
    league_data = slate[selected_league]
    slug = league_data["slug"]
    fixtures = league_data["matches"]
    fd_code = ESPN_TO_FD.get(slug)

    fd_stats = get_football_data_stats(fd_code)
    espn_standings = get_espn_standings(slug) if not fd_stats else {}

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

    fonte_label = "✅ CSV Reale Casa/Trasferta + 1°/2° Tempo" if fd_stats else ("📊 Classifica Reale ESPN" if espn_standings else "📐 Media Lega Standard")
    st.subheader(f"🏆 {selected_league} ({len(fixtures)} partite) — {fonte_label}")

    shown_count = 0
    for fx in fixtures:
        h_name, a_name = fx["home"], fx["away"]

        matched_b365_odds = {}
        if bet365_fixtures:
            target_prefix = f"{sel_date.strftime('%Y-%m-%d')}T{fx['time']}"
            for bfx in bet365_fixtures:
                st_time = bfx.get("startTime", "")
                p1_name = participants_map.get(bfx.get("participant1Id"), "")
                p2_name = participants_map.get(bfx.get("participant2Id"), "")
                same_time = st_time.startswith(target_prefix)
                same_teams = (
                    (p1_name and match_team_name(h_name, [p1_name])) or
                    (p2_name and match_team_name(a_name, [p2_name]))
                )
                if same_time and (same_teams or not p1_name):
                    matched_b365_odds = extract_bet365_fixture_odds(bfx, markets_meta)
                    break

        if fd_stats:
            mh = match_team_name(h_name, fd_stats["teams"].keys())
            ma = match_team_name(a_name, fd_stats["teams"].keys())
            if mh and ma:
                th, ta = fd_stats["teams"][mh], fd_stats["teams"][ma]
                lam_h_ft = (th["h_gf_ft"] / max(fd_stats["avg_h_ft"], 0.2)) * (ta["a_ga_ft"] / max(fd_stats["avg_h_ft"], 0.2)) * fd_stats["avg_h_ft"]
                lam_a_ft = (ta["a_gf_ft"] / max(fd_stats["avg_a_ft"], 0.2)) * (th["h_ga_ft"] / max(fd_stats["avg_a_ft"], 0.2)) * fd_stats["avg_a_ft"]

                lam_h_ht = (th["h_gf_ht"] / max(fd_stats["avg_h_ht"], 0.1)) * (ta["a_ga_ht"] / max(fd_stats["avg_h_ht"], 0.1)) * fd_stats["avg_h_ht"]
                lam_a_ht = (ta["a_gf_ht"] / max(fd_stats["avg_a_ht"], 0.1)) * (th["h_ga_ht"] / max(fd_stats["avg_a_ht"], 0.1)) * fd_stats["avg_a_ht"]

                lam_h_2h = (th["h_gf_2h"] / max(fd_stats["avg_h_2h"], 0.1)) * (ta["a_ga_2h"] / max(fd_stats["avg_h_2h"], 0.1)) * fd_stats["avg_h_2h"]
                lam_a_2h = (ta["a_gf_2h"] / max(fd_stats["avg_a_2h"], 0.1)) * (th["h_ga_2h"] / max(fd_stats["avg_a_2h"], 0.1)) * fd_stats["avg_a_2h"]
            else:
                lam_h_ft, lam_a_ft = 1.45, 1.15
                lam_h_ht, lam_a_ht = 0.64, 0.50
                lam_h_2h, lam_a_2h = 0.81, 0.65
        else:
            mh = match_team_name(h_name, espn_standings.keys())
            ma = match_team_name(a_name, espn_standings.keys())
            if mh and ma:
                lam_h_ft = (espn_standings[mh]["gf"] + espn_standings[ma]["ga"]) / 2
                lam_a_ft = (espn_standings[ma]["gf"] + espn_standings[mh]["ga"]) / 2
            else:
                lam_h_ft, lam_a_ft = 1.45, 1.15
            lam_h_ht, lam_a_ht = lam_h_ft * 0.44, lam_a_ft * 0.44
            lam_h_2h, lam_a_2h = lam_h_ft * 0.56, lam_a_ft * 0.56

        m_ft = calc_poisson_markets(lam_h_ft, lam_a_ft, vig_pct)
        m_ht = calc_poisson_markets(lam_h_ht, lam_a_ht, vig_pct)
        m_2h = calc_poisson_markets(lam_h_2h, lam_a_2h, vig_pct)

        similar_markets = []
        if matched_b365_odds:
            check_keys = [
                ("1", "1"), ("X", "X"), ("2", "2"),
                ("O1.5", "Over 1.5"), ("U1.5", "Under 1.5"),
                ("O2.5", "Over 2.5"), ("U2.5", "Under 2.5"),
                ("GG", "Goal (GG)"), ("NG", "NoGoal (NG)")
            ]
            for k, lbl in check_keys:
                b_q = matched_b365_odds.get(k)
                if b_q:
                    _, my_book_q = m_ft[k]
                    diff = abs((b_q - my_book_q) / my_book_q) * 100
                    if diff <= tol_pct:
                        similar_markets.append(f"{lbl} ({my_book_q:.2f} vs {b_q:.2f})")

        if filter_similar and not similar_markets:
            continue

        shown_count += 1
        sim_badge = f" | ✅ {len(similar_markets)} mercati allineati" if similar_markets else (" | 🟢 Bet365 Attivo" if matched_b365_odds else "")

        with st.expander(f"🕒 {fx['time']} UTC | **{h_name} vs {a_name}** — xG Poisson: {m_ft['lam_h']} - {m_ft['lam_a']}{sim_badge}", expanded=True):
            if similar_markets:
                st.success(f"🎯 **Mercati allineati (±{tol_pct}%):** " + " • ".join(similar_markets))

            t1, t2, t3, t4, t5 = st.tabs([
                "⏱️ 90 Minuti (FT)",
                "1️⃣ 1° Tempo (HT)",
                "2️⃣ 2° Tempo (2H)",
                "🎯 Segna Squadra, Multigol & Combo",
                "📋 Tutti i Mercati Bet365 Scaricati"
            ])

            with t1:
                ft_items = [
                    ("1", "1"), ("X", "X"), ("2", "2"),
                    ("O1.5", "Over 1.5"), ("U1.5", "Under 1.5"),
                    ("O2.5", "Over 2.5"), ("U2.5", "Under 2.5"),
                    ("O3.5", "Over 3.5"), ("U3.5", "Under 3.5"),
                    ("GG", "Goal (GG)"), ("NG", "NoGoal (NG)"),
                    ("SEGNA_H_SI", "Segna Casa Sì"), ("SEGNA_H_NO", "Segna Casa No"),
                    ("SEGNA_A_SI", "Segna Trasferta Sì"), ("SEGNA_A_NO", "Segna Trasferta No")
                ]
                render_zebra_table(m_ft, ft_items, matched_b365_odds, "", vig_pct, tol_pct)

            with t2:
                st.caption(f"Gol attesi 1° Tempo: **{m_ht['lam_h']}** vs **{m_ht['lam_a']}**")
                ht_items = [
                    ("1", "1 HT"), ("X", "X HT"), ("2", "2 HT"),
                    ("O0.5", "Over 0.5 HT"), ("U0.5", "Under 0.5 HT"),
                    ("O1.5", "Over 1.5 HT"), ("U1.5", "Under 1.5 HT"),
                    ("GG", "Goal (GG) HT"), ("NG", "NoGoal (NG) HT"),
                    ("SEGNA_H_SI", "Segna Casa 1°T Sì"), ("SEGNA_H_NO", "Segna Casa 1°T No"),
                    ("SEGNA_A_SI", "Segna Trasferta 1°T Sì"), ("SEGNA_A_NO", "Segna Trasferta 1°T No")
                ]
                render_zebra_table(m_ht, ht_items, matched_b365_odds, "HT_", vig_pct, tol_pct)

            with t3:
                st.caption(f"Gol attesi 2° Tempo: **{m_2h['lam_h']}** vs **{m_2h['lam_a']}**")
                h2_items = [
                    ("1", "1 2H"), ("X", "X 2H"), ("2", "2 2H"),
                    ("O0.5", "Over 0.5 2H"), ("U0.5", "Under 0.5 2H"),
                    ("O1.5", "Over 1.5 2H"), ("U1.5", "Under 1.5 2H"),
                    ("GG", "Goal (GG) 2H"), ("NG", "NoGoal (NG) 2H"),
                    ("SEGNA_H_SI", "Segna Casa 2°T Sì"), ("SEGNA_H_NO", "Segna Casa 2°T No"),
                    ("SEGNA_A_SI", "Segna Trasferta 2°T Sì"), ("SEGNA_A_NO", "Segna Trasferta 2°T No")
                ]
                render_zebra_table(m_2h, h2_items, matched_b365_odds, "2H_", vig_pct, tol_pct)

            with t4:
                mc_items = [
                    ("SEGNA_H_SI", "Segna Casa Sì"), ("SEGNA_H_NO", "Segna Casa No"),
                    ("SEGNA_A_SI", "Segna Trasferta Sì"), ("SEGNA_A_NO", "Segna Trasferta No"),
                    ("MG 1-2", "MG 1-2"), ("MG 1-3", "MG 1-3"), ("MG 2-3", "MG 2-3"),
                    ("MG 2-4", "MG 2-4"), ("MG 3-5", "MG 3-5"),
                    ("MG Casa 1-2", "MG Casa 1-2"), ("MG Casa 1-3", "MG Casa 1-3"),
                    ("MG Ospite 1-2", "MG Ospite 1-2"), ("MG Ospite 1-3", "MG Ospite 1-3"),
                    ("O2.5+GG", "Over 2.5 + GG"), ("O2.5+NG", "Over 2.5 + NG"),
                    ("U2.5+GG", "Under 2.5 + GG"), ("U2.5+NG", "Under 2.5 + NG")
                ]
                render_zebra_table(m_ft, mc_items, matched_b365_odds, "", vig_pct, tol_pct)

            with t5:
                if matched_b365_odds:
                    raw_rows = [{"Mercato Bet365": k, "Quota Bet365": v} for k, v in sorted(matched_b365_odds.items()) if "[" in k]
                    st.dataframe(pd.DataFrame(raw_rows), use_container_width=True, hide_index=True)
                else:
                    st.info("Premi **Scarica Quote Reali Bet365** nella barra laterale per popolare le quote di questo campionato.")

    if filter_similar and shown_count == 0:
        st.info("Nessuna partita trovata con questa soglia di tolleranza. Prova ad aumentare la **Tolleranza massima scostamento (± %)**.")
