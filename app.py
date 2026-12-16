import re
import streamlit as st
import pandas as pd
import numpy as np
import requests
import difflib
from scipy.stats import poisson
from datetime import datetime, timezone

st.set_page_config(page_title="Calcolatore Quote Teoriche Poisson v6 PRO", page_icon="⚽", layout="wide")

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
</style>""", unsafe_allow_html=True)

# ==============================================================================
# 1. MAPPATURA SLUG ESPN & CSV FOOTBALL-DATA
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

def normalize_espn_slug(raw_slug):
    if not raw_slug or raw_slug == "unknown":
        return None
    clean = re.sub(r"^\d{4}-\d{2}-", "", raw_slug.lower()).strip()
    return SLUG_ALIASES.get(clean, clean)

# ==============================================================================
# 2. PALINSESTO MONDIALE ODIERNO AUTOMATICO (0 CREDITI API)
# ==============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def get_daily_global_slate_v7(date_str):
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
# 3. DATI CLASSIFICA GREZZI (G, GF, GS) DA ESPN & FOOTBALL-DATA
# ==============================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def get_espn_raw_table(espn_slug):
    """Restituisce Partite Giocate (G), Gol Fatti (GF) e Gol Subiti (GS) reali dalla classifica ESPN."""
    standings = {}
    if not espn_slug or espn_slug == "unknown":
        return standings
    try:
        r = requests.get(f"https://site.api.espn.com/apis/v2/sports/soccer/{espn_slug}/standings", timeout=10).json()
        for child in r.get("children", []):
            for entry in child.get("standings", {}).get("entries", []):
                name = entry["team"]["displayName"]
                s = {st_item["name"]: st_item["value"] for st_item in entry.get("stats", [])}
                gp = int(s.get("gamesPlayed", 0))
                gf = int(s.get("pointsFor", 0))
                ga = int(s.get("pointsAgainst", 0))
                if gp > 0:
                    standings[name] = {"gp": gp, "gf": gf, "ga": ga}
    except Exception:
        pass
    return standings

@st.cache_data(ttl=21600, show_spinner=False)
def get_fd_raw_table(fd_code):
    """Restituisce G, GF, GS totali (e 1°/2° tempo) dal CSV reale Football-Data."""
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
                        gp = len(h) + len(a)
                        if gp > 0:
                            out[t] = {
                                "gp": gp,
                                "gf": int(h["FTHG"].sum() + a["FTAG"].sum()),
                                "ga": int(h["FTAG"].sum() + a["FTHG"].sum()),
                                "gf_ht": int(h["HTHG"].sum() + a["HTAG"].sum()) if has_ht else None,
                                "ga_ht": int(h["HTAG"].sum() + a["HTHG"].sum()) if has_ht else None,
                                "gf_2h": int(h["2HG"].sum() + a["2AG"].sum()) if has_ht else None,
                                "ga_2h": int(h["2AG"].sum() + a["2HG"].sum()) if has_ht else None,
                            }
                    return out
        except Exception:
            continue
    return {}

# ==============================================================================
# 4. ODDSPAPI BET365 (TORNEI, PARTECIPANTI, MERCATI & QUOTE REALI BET365)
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

            if mname.startswith("1x2") or mname in ["match result full time", "full time result"]:
                if oname in ["1", "home"] or oname.startswith("1 "):
                    extracted[f"{prefix}1"] = val
                elif oname in ["x", "draw"] or oname.startswith("x "):
                    extracted[f"{prefix}X"] = val
                elif oname in ["2", "away"] or oname.startswith("2 "):
                    extracted[f"{prefix}2"] = val

            elif "both teams to score" in mname or "btts" in mname:
                if "yes" in oname:
                    extracted[f"{prefix}GG"] = val
                elif "no" in oname:
                    extracted[f"{prefix}NG"] = val

            elif ("home team" in mname or "team 1" in mname) and ("over under" in mname or "over/under" in mname or "total" in mname):
                if "0.5" in oname or "0.5" in ohcap:
                    if "over" in oname: extracted[f"{prefix}SEGNA_H_SI"] = val
                    elif "under" in oname: extracted[f"{prefix}SEGNA_H_NO"] = val
            elif ("away team" in mname or "team 2" in mname) and ("over under" in mname or "over/under" in mname or "total" in mname):
                if "0.5" in oname or "0.5" in ohcap:
                    if "over" in oname: extracted[f"{prefix}SEGNA_A_SI"] = val
                    elif "under" in oname: extracted[f"{prefix}SEGNA_A_NO"] = val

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
    """Replica al centesimo la matrice 0-5 gol e tutte le formule del foglio 'Quote Teoriche (Poisson)'."""
    p_h = [poisson.pmf(i, lam_h) for i in range(6)]
    p_a = [poisson.pmf(j, lam_a) for j in range(6)]
    mat = np.outer(p_h, p_a)
    h21 = float(np.sum(mat))  # Copertura Modello (H21)
    if h21 <= 0:
        h21 = 1.0

    # 1X2
    p1 = (mat[1,0] + mat[2,0]+mat[2,1] + mat[3,0]+mat[3,1]+mat[3,2] +
          mat[4,0]+mat[4,1]+mat[4,2]+mat[4,3] + mat[5,0]+mat[5,1]+mat[5,2]+mat[5,3]+mat[5,4]) / h21
    px = (mat[0,0] + mat[1,1] + mat[2,2] + mat[3,3] + mat[4,4] + mat[5,5]) / h21
    p2 = (sum(mat[0, 1:6]) + sum(mat[1, 2:6]) + sum(mat[2, 3:6]) + sum(mat[3, 4:6]) + mat[4, 5]) / h21

    # Under / Over
    u05 = mat[0, 0] / h21
    o05 = 1.0 - u05
    u15 = (mat[0,0] + mat[0,1] + mat[1,0]) / h21
    o15 = 1.0 - u15
    u25 = (mat[0,0] + mat[0,1] + mat[0,2] + mat[1,0] + mat[1,1] + mat[2,0]) / h21
    o25 = 1.0 - u25
    u35 = (sum(mat[0, 0:4]) + sum(mat[1, 0:3]) + sum(mat[2, 0:2]) + mat[3, 0]) / h21
    o35 = 1.0 - u35

    # Entrambe Segnano (Goal / No Goal)
    p_gg = float(np.sum(mat[1:6, 1:6])) / h21
    p_ng = 1.0 - p_gg

    # Segna Squadra Casa / Trasferta
    row_sums = [float(np.sum(mat[i, :])) for i in range(6)]
    col_sums = [float(np.sum(mat[:, j])) for j in range(6)]
    p_segna_h_si = sum(row_sums[1:6]) / h21
    p_segna_h_no = row_sums[0] / h21
    p_segna_a_si = sum(col_sums[1:6]) / h21
    p_segna_a_no = col_sums[0] / h21

    # Multigol Partita
    mg_1_2 = (mat[0,1] + mat[0,2] + mat[1,0] + mat[1,1] + mat[2,0]) / h21
    mg_1_3 = (sum(mat[0,1:4]) + sum(mat[1,0:3]) + sum(mat[2,0:2]) + mat[3,0]) / h21
    mg_1_4 = (sum(mat[0,1:5]) + sum(mat[1,0:4]) + sum(mat[2,0:3]) + sum(mat[3,0:2]) + mat[4,0]) / h21
    mg_2_3 = (mat[0,2] + mat[0,3] + mat[1,1] + mat[1,2] + mat[2,0] + mat[2,1] + mat[3,0]) / h21
    mg_2_4 = (sum(mat[0,2:5]) + sum(mat[1,1:4]) + sum(mat[2,0:3]) + sum(mat[3,0:2]) + mat[4,0]) / h21
    mg_2_5 = (sum(mat[0,2:6]) + sum(mat[1,1:5]) + sum(mat[2,0:4]) + sum(mat[3,0:3]) + sum(mat[4,0:2]) + mat[5,0]) / h21
    mg_3_5 = (sum(mat[0,3:6]) + sum(mat[1,2:5]) + sum(mat[2,1:4]) + sum(mat[3,0:3]) + sum(mat[4,0:2]) + mat[5,0]) / h21

    # Multigol Casa & Trasferta
    mg_h_1_2 = (row_sums[1] + row_sums[2]) / h21
    mg_h_1_3 = (row_sums[1] + row_sums[2] + row_sums[3]) / h21
    mg_h_2_3 = (row_sums[2] + row_sums[3]) / h21
    mg_h_2_4 = (row_sums[2] + row_sums[3] + row_sums[4]) / h21

    mg_a_1_2 = (col_sums[1] + col_sums[2]) / h21
    mg_a_1_3 = (col_sums[1] + col_sums[2] + col_sums[3]) / h21
    mg_a_2_3 = (col_sums[2] + col_sums[3]) / h21
    mg_a_2_4 = (col_sums[2] + col_sums[3] + col_sums[4]) / h21

    # Combo U/O 2.5 + BTTS (C55:C58)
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

def render_excel_table(markets_dict, keys_labels, b365_odds, b365_prefix="", tol_pct=5.0):
    """Replica le colonne del foglio Excel: Mercato | Prob. Reale (%) | Quota Teorica (Fair) | Quota Bookmaker | Margine/Valore (%) | Lettura."""
    rows_html = []
    for key, label in keys_labels:
        prob_pct, fair_q = markets_dict[key]
        prob_dec = prob_pct / 100.0
        b365_q = b365_odds.get(f"{b365_prefix}{key}") if b365_odds else None

        if b365_q:
            ev = (prob_dec * b365_q) - 1.0  # Formula G25 Excel: =(C25*E25)-1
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
# 6. INTERFACCIA UTENTE (IDENTICA AL FILE EXCEL v6 + PALINSESTO & BET365)
# ==============================================================================
st.title("⚽ Calcolatore Quote Teoriche (Poisson v6) — Scanner & Bet365")

with st.sidebar:
    st.header("⚙️ Impostazioni & Palinsesto")
    default_key = st.secrets.get("ODDSPAPI_KEY", "") if hasattr(st, "secrets") else ""
    api_key = st.text_input("Chiave API OddsPapi", value=default_key, type="password")

    sel_date = st.date_input("📅 Data Palinsesto", value=datetime.now(timezone.utc).date())
    date_str = sel_date.strftime("%Y%m%d")

    slate = get_daily_global_slate_v7(date_str)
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
    filter_similar = st.toggle("Mostra solo partite con quote in linea o +EV", value=False)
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

    espn_table = get_espn_raw_table(slug)
    fd_table = get_fd_raw_table(fd_code)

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

    fonte_label = "✅ Classifica Reale ESPN (G, GF, GS)" if espn_table else ("✅ Statistiche Reali CSV (G, GF, GS)" if fd_table else "✏️ Inserisci i 6 Dati Grezzi dalla Classifica (G, GF, GS)")
    st.subheader(f"🏆 {selected_league} ({len(fixtures)} partite) — {fonte_label}")

    shown_count = 0
    for idx, fx in enumerate(fixtures):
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

        # Cerca G, GF, GS reali (prima su ESPN, poi su Football-Data)
        def_h_gp, def_h_gf, def_h_ga = 5, 7, 7
        def_a_gp, def_a_gf, def_a_ga = 5, 7, 7
        found_stats = False

        if espn_table:
            mh = match_team_name(h_name, espn_table.keys())
            ma = match_team_name(a_name, espn_table.keys())
            if mh and ma:
                def_h_gp, def_h_gf, def_h_ga = espn_table[mh]["gp"], espn_table[mh]["gf"], espn_table[mh]["ga"]
                def_a_gp, def_a_gf, def_a_ga = espn_table[ma]["gp"], espn_table[ma]["gf"], espn_table[ma]["ga"]
                found_stats = True
        if not found_stats and fd_table:
            mh = match_team_name(h_name, fd_table.keys())
            ma = match_team_name(a_name, fd_table.keys())
            if mh and ma:
                def_h_gp, def_h_gf, def_h_ga = fd_table[mh]["gp"], fd_table[mh]["gf"], fd_table[mh]["ga"]
                def_a_gp, def_a_gf, def_a_ga = fd_table[ma]["gp"], fd_table[ma]["gf"], fd_table[ma]["ga"]
                found_stats = True

        # Calcolo anteprima per filtro
        lam_h_pre = ((def_h_gf / max(def_h_gp, 1)) + (def_a_ga / max(def_a_gp, 1))) / 2.0
        lam_a_pre = ((def_a_gf / max(def_a_gp, 1)) + (def_h_ga / max(def_h_gp, 1))) / 2.0
        m_pre = calc_excel_v6_poisson(lam_h_pre, lam_a_pre)

        aligned_list = []
        if matched_b365_odds:
            check_keys = [
                ("1", "1"), ("X", "X"), ("2", "2"),
                ("O1.5", "Over 1.5"), ("U1.5", "Under 1.5"),
                ("O2.5", "Over 2.5"), ("U2.5", "Under 2.5"),
                ("GG", "Goal"), ("NG", "No Goal")
            ]
            for k, lbl in check_keys:
                b_q = matched_b365_odds.get(k)
                if b_q:
                    prob_pct, fair_q = m_pre[k]
                    ev = ((prob_pct / 100.0) * b_q) - 1.0
                    if ev >= -(tol_pct / 100.0):
                        aligned_list.append(f"{lbl} (Fair {fair_q:.2f} vs B365 {b_q:.2f})")

        if filter_similar and not aligned_list:
            continue

        shown_count += 1
        badge_hdr = f" | ✅ {len(aligned_list)} mercati in linea/+EV" if aligned_list else (" | 🟢 Bet365 Attivo" if matched_b365_odds else "")

        with st.expander(f"🕒 {fx['time']} UTC | **{h_name} vs {a_name}** — Lambda: {round(lam_h_pre, 3)} vs {round(lam_a_pre, 3)}{badge_hdr}", expanded=True):
            # SEZIONE 1 IDENTICA AL FOGLIO EXCEL: CELLE MODIFICABILI (G, GF, GS)
            st.markdown("##### 1. Dati Grezzi dalla Classifica (Modificabili come nelle celle azzurre del tuo Excel)")
            c1, c2, c3, c4 = st.columns([2.2, 1, 1, 1])
            c1.markdown(f"**🏠 {h_name}**")
            h_gp = c2.number_input("Partite Giocate (G)", 1, 100, int(def_h_gp), 1, key=f"hgp_{idx}")
            h_gf = c3.number_input("Gol Fatti (GF)", 0, 300, int(def_h_gf), 1, key=f"hgf_{idx}")
            h_ga = c4.number_input("Gol Subiti (GS)", 0, 300, int(def_h_ga), 1, key=f"hga_{idx}")

            c1b, c2b, c3b, c4b = st.columns([2.2, 1, 1, 1])
            c1b.markdown(f"**✈️ {a_name}**")
            a_gp = c2b.number_input("Partite Giocate (G)", 1, 100, int(def_a_gp), 1, key=f"agp_{idx}")
            a_gf = c3b.number_input("Gol Fatti (GF)", 0, 300, int(def_a_gf), 1, key=f"agf_{idx}")
            a_ga = c4b.number_input("Gol Subiti (GS)", 0, 300, int(def_a_ga), 1, key=f"aga_{idx}")

            # Formula ESATTA delle celle D9 e D10 del tuo Excel:
            # D9 = ((C6/B6)+(D7/B7))/2   |   D10 = ((C7/B7)+(D6/B6))/2
            lam_h_ft = ((h_gf / h_gp) + (a_ga / a_gp)) / 2.0
            lam_a_ft = ((a_gf / a_gp) + (h_ga / h_gp)) / 2.0

            # 1° Tempo (44%) e 2° Tempo (56%)
            lam_h_ht, lam_a_ht = lam_h_ft * 0.44, lam_a_ft * 0.44
            lam_h_2h, lam_a_2h = lam_h_ft * 0.56, lam_a_ft * 0.56

            m_ft = calc_excel_v6_poisson(lam_h_ft, lam_a_ft)
            m_ht = calc_excel_v6_poisson(lam_h_ht, lam_a_ht)
            m_2h = calc_excel_v6_poisson(lam_h_2h, lam_a_2h)

            st.caption(
                f"📐 **Media Casa:** {h_gf/h_gp:.2f} GF / {h_ga/h_gp:.2f} GS  •  "
                f"**Media Trasferta:** {a_gf/a_gp:.2f} GF / {a_ga/a_gp:.2f} GS  •  "
                f"**Lambda Casa:** `{m_ft['lam_h']}`  •  **Lambda Trasf.:** `{m_ft['lam_a']}`  •  "
                f"**Lambda Totale:** `{m_ft['lam_tot']}`  •  **Copertura Modello (0-5 gol):** `{m_ft['cov']}%`"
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
