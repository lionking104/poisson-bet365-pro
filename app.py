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
# 1. MAPPATURA CSV REALI CASA/TRASFERTA & 1°/2° TEMPO (FOOTBALL-DATA.CO.UK)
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

# ==============================================================================
# 2. PALINSESTO MONDIALE ODIERNO AUTOMATICO (0 CREDITI API)
# ==============================================================================
@st.cache_data(ttl=1800, show_spinner=False)
def get_daily_global_slate(date_str):
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/all/scoreboard?dates={date_str}&limit=500"
    leagues_map = {}
    try:
        r = requests.get(url, timeout=15).json()
        # Mappa ID -> info campionato dall'array principale "leagues"
        id_to_league = {}
        for lg in r.get("leagues", []):
            lid = str(lg.get("id", ""))
            if lid:
                id_to_league[lid] = {
                    "slug": lg.get("slug", "unknown"),
                    "name": lg.get("name", lg.get("abbreviation", "Campionato")),
                }

        for ev in r.get("events", []):
            status = ev.get("status", {}).get("type", {}).get("state", "")
            if status != "pre":
                continue

            comp = ev["competitions"][0]
            uid = ev.get("uid", "") or comp.get("uid", "")
            m_lid = re.search(r"~l:(\d+)", uid)
            lid = m_lid.group(1) if m_lid else ""

            if lid in id_to_league:
                slug = id_to_league[lid]["slug"]
                league_name = id_to_league[lid]["name"]
            else:
                ev_lg = (ev.get("leagues") or [{}])[0] if isinstance(ev.get("leagues"), list) else ev.get("league", {})
                slug = ev_lg.get("slug", "unknown")
                league_name = ev_lg.get("name", slug)

            label = f"{league_name} ({slug})" if slug != "unknown" else league_name

            home = next(c["team"]["displayName"] for c in comp["competitors"] if c["homeAway"] == "home")
            away = next(c["team"]["displayName"] for c in comp["competitors"] if c["homeAway"] == "away")
            kickoff = ev["date"][11:16]

            if label not in leagues_map:
                leagues_map[label] = {"slug": slug, "league_name": league_name, "matches": []}
            leagues_map[label]["matches"].append({
                "time": kickoff,
                "home": home,
                "away": away
            })
    except Exception:
        pass
    return dict(sorted(leagues_map.items()))

# ==============================================================================
# 3. STATISTICHE REALI (CSV CASA/TRASFERTA/HT/2H + FALLBACK CLASSIFICA ESPN)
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
# 4. ODDSPAPI BET365 (ELENCO TORNEI + QUOTE BET365 IN CACHE)
# ==============================================================================
@st.cache_data(ttl=86400, show_spinner=False)
def get_oddspapi_tournaments(api_key):
    if not api_key:
        return {}
    url = "https://api.oddspapi.io/v4/tournaments"
    params = {"apiKey": api_key.strip(), "sportId": 10}
    try:
        r = requests.get(url, params=params, timeout=15)
        if r.status_code == 200:
            data = r.json()
            t_map = {}
            for t in data:
                cat = t.get("categoryName", "")
                name = t.get("tournamentName", "")
                tid = t.get("tournamentId")
                if tid:
                    label = f"{cat} - {name}".strip(" -")
                    t_map[label] = tid
            return dict(sorted(t_map.items()))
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
    # Confronto normalizzato case-insensitive
    lower_map = {p.lower(): p for p in pool}
    if target.lower() in lower_map:
        return lower_map[target.lower()]
    matches = difflib.get_close_matches(target.lower(), list(lower_map.keys()), n=1, cutoff=0.45)
    return lower_map[matches[0]] if matches else None

# ==============================================================================
# 6. INTERFACCIA UTENTE (PALINSESTO GIORNALIERO COMPLETO)
# ==============================================================================
st.title("⚽ Poisson Bet365 Scanner PRO — Palinsesto Mondiale")

with st.sidebar:
    st.header("⚙️ Impostazioni & Palinsesto")
    default_key = st.secrets.get("ODDSPAPI_KEY", "") if hasattr(st, "secrets") else ""
    api_key = st.text_input("Chiave API OddsPapi", value=default_key, type="password")

    sel_date = st.date_input("📅 Data Palinsesto", value=datetime.now(timezone.utc).date())
    date_str = sel_date.strftime("%Y%m%d")

    slate = get_daily_global_slate(date_str)
    if slate:
        selected_league = st.selectbox(f"Campionati in programma ({len(slate)})", list(slate.keys()))
    else:
        selected_league = None

    vig_pct = st.slider("Allibramento Bookmaker (Aggio %)", 0.0, 12.0, 5.5, 0.5)
    st.markdown("---")

    # Selettore torneo OddsPapi (pre-selezionato automaticamente, modificabile manualmente)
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
    st.caption("La lettura del palinsesto mondiale e i calcoli Poisson consumano **0 crediti**.")

if not slate or not selected_league:
    st.warning("Nessuna partita trovata per la data selezionata. Prova a selezionare un'altra data.")
else:
    league_data = slate[selected_league]
    slug = league_data["slug"]
    fixtures = league_data["matches"]
    fd_code = ESPN_TO_FD.get(slug)

    fd_stats = get_football_data_stats(fd_code)
    espn_standings = get_espn_standings(slug) if not fd_stats else {}

    bet365_data = None
    if fetch_b365:
        if not api_key:
            st.sidebar.error("Inserisci prima la tua Chiave API OddsPapi!")
        elif not selected_op_tid:
            st.sidebar.error("Impossibile caricare l'elenco tornei da OddsPapi. Verifica la chiave API.")
        else:
            with st.spinner("Scarico quote reali Bet365 da OddsPapi..."):
                bet365_data, err = fetch_oddspapi_bet365(api_key, selected_op_tid)
                if err:
                    st.error(f"Errore OddsPapi: {err}")
                else:
                    st.sidebar.success("✅ Quote Bet365 scaricate e salvate in cache!")

    fonte_label = "✅ CSV Reale Casa/Trasferta + 1°/2° Tempo" if fd_stats else "📊 Classifica Reale ESPN (Global)"
    st.subheader(f"🏆 {selected_league} ({len(fixtures)} partite) — {fonte_label}")

    for fx in fixtures:
        h_name, a_name = fx["home"], fx["away"]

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

        with st.expander(f"🕒 {fx['time']} UTC | **{h_name} vs {a_name}** — xG Poisson: {m_ft['lam_h']} - {m_ft['lam_a']}", expanded=True):
            t1, t2, t3, t4 = st.tabs(["⏱️ 90 Minuti (FT)", "1️⃣ 1° Tempo (HT)", "2️⃣ 2° Tempo (2H)", "🎯 Segna Squadra, Multigol & Combo"])

            with t1:
                df_ft = pd.DataFrame({
                    "Mercato": ["1", "X", "2", "Over 1.5", "Under 1.5", "Over 2.5", "Under 2.5", "Over 3.5", "Under 3.5", "Goal (GG)", "NoGoal (NG)", "Segna Casa Sì", "Segna Casa No", "Segna Trasferta Sì", "Segna Trasferta No"],
                    "Quota Reale (Fair 100%)": [m_ft[k][0] for k in ["1", "X", "2", "O1.5", "U1.5", "O2.5", "U2.5", "O3.5", "U3.5", "GG", "NG", "SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO"]],
                    f"Quota Allibrata (+{vig_pct}%)": [m_ft[k][1] for k in ["1", "X", "2", "O1.5", "U1.5", "O2.5", "U2.5", "O3.5", "U3.5", "GG", "NG", "SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO"]],
                })
                st.dataframe(df_ft, use_container_width=True, hide_index=True)

            with t2:
                st.caption(f"Gol attesi 1° Tempo: **{m_ht['lam_h']}** vs **{m_ht['lam_a']}**")
                df_ht = pd.DataFrame({
                    "Mercato 1° Tempo": ["1 HT", "X HT", "2 HT", "Over 0.5 HT", "Under 0.5 HT", "Over 1.5 HT", "Under 1.5 HT", "Goal (GG) HT", "Segna Casa 1°T Sì", "Segna Casa 1°T No", "Segna Trasferta 1°T Sì", "Segna Trasferta 1°T No"],
                    "Quota Reale (Fair)": [m_ht[k][0] for k in ["1", "X", "2", "O0.5", "U0.5", "O1.5", "U1.5", "GG", "SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO"]],
                    f"Quota Allibrata (+{vig_pct}%)": [m_ht[k][1] for k in ["1", "X", "2", "O0.5", "U0.5", "O1.5", "U1.5", "GG", "SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO"]],
                })
                st.dataframe(df_ht, use_container_width=True, hide_index=True)

            with t3:
                st.caption(f"Gol attesi 2° Tempo: **{m_2h['lam_h']}** vs **{m_2h['lam_a']}**")
                df_2h = pd.DataFrame({
                    "Mercato 2° Tempo": ["1 2H", "X 2H", "2 2H", "Over 0.5 2H", "Under 0.5 2H", "Over 1.5 2H", "Under 1.5 2H", "Goal (GG) 2H", "Segna Casa 2°T Sì", "Segna Casa 2°T No", "Segna Trasferta 2°T Sì", "Segna Trasferta 2°T No"],
                    "Quota Reale (Fair)": [m_2h[k][0] for k in ["1", "X", "2", "O0.5", "U0.5", "O1.5", "U1.5", "GG", "SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO"]],
                    f"Quota Allibrata (+{vig_pct}%)": [m_2h[k][1] for k in ["1", "X", "2", "O0.5", "U0.5", "O1.5", "U1.5", "GG", "SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO"]],
                })
                st.dataframe(df_2h, use_container_width=True, hide_index=True)

            with t4:
                df_mc = pd.DataFrame({
                    "Mercato": ["Segna Casa Sì", "Segna Casa No", "Segna Trasferta Sì", "Segna Trasferta No", "MG 1-2", "MG 1-3", "MG 2-3", "MG 2-4", "MG 3-5", "MG Casa 1-2", "MG Casa 1-3", "MG Ospite 1-2", "MG Ospite 1-3", "Over 2.5 + GG", "Over 2.5 + NG", "Under 2.5 + GG", "Under 2.5 + NG"],
                    "Quota Reale (Fair)": [m_ft[k][0] for k in ["SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO", "MG 1-2", "MG 1-3", "MG 2-3", "MG 2-4", "MG 3-5", "MG Casa 1-2", "MG Casa 1-3", "MG Ospite 1-2", "MG Ospite 1-3", "O2.5+GG", "O2.5+NG", "U2.5+GG", "U2.5+NG"]],
                    f"Quota Allibrata (+{vig_pct}%)": [m_ft[k][1] for k in ["SEGNA_H_SI", "SEGNA_H_NO", "SEGNA_A_SI", "SEGNA_A_NO", "MG 1-2", "MG 1-3", "MG 2-3", "MG 2-4", "MG 3-5", "MG Casa 1-2", "MG Casa 1-3", "MG Ospite 1-2", "MG Ospite 1-3", "O2.5+GG", "O2.5+NG", "U2.5+GG", "U2.5+NG"]],
                })
                st.dataframe(df_mc, use_container_width=True, hide_index=True)

    if bet365_data:
        st.markdown("---")
        st.subheader("📦 Risposta Grezza Bet365 (OddsPapi)")
        st.json(bet365_data, expanded=False)
