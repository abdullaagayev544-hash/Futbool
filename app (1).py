import io
import math
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

BASE = "https://www.football-data.co.uk"
BAKU = ZoneInfo("Asia/Baku")
LEAGUES = {
    "E0": "İngiltərə Premyer Liqa", "E1": "İngiltərə Çempionşip",
    "E2": "İngiltərə Liqa 1", "E3": "İngiltərə Liqa 2",
    "SC0": "Şotlandiya", "D1": "Almaniya Bundesliqa", "D2": "Almaniya 2",
    "I1": "İtaliya Seriya A", "I2": "İtaliya Seriya B",
    "SP1": "İspaniya La Liqa", "SP2": "İspaniya 2",
    "F1": "Fransa Liqa 1", "F2": "Fransa Liqa 2",
    "N1": "Niderland", "B1": "Belçika", "P1": "Portuqaliya",
    "T1": "Türkiyə", "G1": "Yunanıstan",
}
MIN_GAMES = 5    # bundan az oyun varsa təxmin vermirik
LAST_GAMES = 10  # son neçə ev / səfər oyunu


@st.cache_data(ttl=3600)
def load_csv(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=30).read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    return pd.read_csv(io.StringIO(text), on_bad_lines="skip")


def season_code():
    now = datetime.now(BAKU)
    y = now.year if now.month >= 7 else now.year - 1
    return f"{y % 100:02d}{(y + 1) % 100:02d}"


def pois(mean, k):
    return math.exp(-mean) * mean**k / math.factorial(k)


def over(mean, line):
    return 1 - sum(pois(mean, i) for i in range(int(line) + 1))


def side(p, yes, no):
    """İki tərəfdən ehtimalı yüksək olanı seçir."""
    return (yes, p) if p >= 0.5 else (no, 1 - p)


def analyse(results, home, away):
    results = results.dropna(subset=["FTHG", "FTAG", "HTHG", "HTAG", "HC", "AC"])
    h = results[results.HomeTeam == home].tail(LAST_GAMES)
    a = results[results.AwayTeam == away].tail(LAST_GAMES)
    if len(h) < MIN_GAMES or len(a) < MIN_GAMES:
        return None

    hg = (h.FTHG.mean() + a.FTHG.mean()) / 2   # ev sahibinin gözlənilən qolu
    ag = (a.FTAG.mean() + h.FTAG.mean()) / 2   # qonağın gözlənilən qolu
    first = (h.HTHG.mean() + a.HTHG.mean() + a.HTAG.mean() + h.HTAG.mean()) / 2
    corners = (h.HC.mean() + a.HC.mean() + a.AC.mean() + h.AC.mean()) / 2

    win = draw = loss = 0.0
    for i in range(11):
        for j in range(11):
            p = pois(hg, i) * pois(ag, j)
            if i > j:
                win += p
            elif i == j:
                draw += p
            else:
                loss += p
    total = win + draw + loss
    chance = max(
        [("1X (ev sahibi uduzmaz)", win + draw), ("X2 (qonaq uduzmaz)", draw + loss),
         ("12 (heç-heçə olmaz)", win + loss)], key=lambda x: x[1])

    picks = [
        (chance[0], chance[1] / total),
        side(over(hg + ag, 2.5), "Üst 2.5 qol", "Alt 2.5 qol"),
        side(over(hg, 0.5) * over(ag, 0.5), "Hər iki komanda qol vurar", "Hər iki komanda qol vurmaz"),
        side(over(first, 0.5), "1-ci hissədə qol olar", "1-ci hissədə qol olmaz"),
        side(over(corners, 9.5), "Üst 9.5 korner", "Alt 9.5 korner"),
    ]
    picks.sort(key=lambda x: x[1], reverse=True)
    return {"picks": picks[:4], "goals": hg + ag, "corners": corners}


st.set_page_config(page_title="Futbol analizi", page_icon="⚽")
st.title("⚽ Futbol analizi")

try:
    fixtures = load_csv(f"{BASE}/fixtures.csv")
except Exception as e:
    st.error(f"Oyun siyahısı yüklənmədi. Bir az sonra yeniləyin. ({e})")
    st.stop()

fixtures = fixtures[fixtures.Div.isin(LEAGUES)].copy()
kick = pd.to_datetime(fixtures.Date + " " + fixtures.Time.fillna("12:00"),
                      dayfirst=True, errors="coerce")
fixtures["kick"] = kick.dt.tz_localize("Europe/London").dt.tz_convert(BAKU)
fixtures = fixtures.dropna(subset=["kick"]).sort_values("kick")

today = datetime.now(BAKU).date()
days = sorted(d for d in set(fixtures.kick.dt.date) if d >= today)
if not days:
    st.info("Yeni oyun siyahısı hələ dərc olunmayıb. Sonra yenidən baxın.")
    st.stop()

day = st.selectbox("Gün", days, format_func=lambda d: d.strftime("%d.%m.%Y"))

skipped = 0
for _, m in fixtures[fixtures.kick.dt.date == day].iterrows():
    try:
        res = load_csv(f"{BASE}/mmz4281/{season_code()}/{m.Div}.csv")
        r = analyse(res, m.HomeTeam, m.AwayTeam)
    except Exception:
        r = None
    if r is None:
        skipped += 1
        continue
    with st.container(border=True):
        st.markdown(f"**{m.kick:%H:%M}  {m.HomeTeam} - {m.AwayTeam}**")
        st.caption(f"{LEAGUES[m.Div]} | gözlənilən qol {r['goals']:.1f}, korner {r['corners']:.1f}")
        for label, p in r["picks"]:
            st.progress(min(float(p), 1.0), text=f"{label}: {p:.0%}")

if skipped:
    st.caption(f"{skipped} oyun kifayət qədər məlumat olmadığı üçün göstərilmədi.")
st.caption("Bunlar statistik ehtimallardır, zəmanət deyil.")
