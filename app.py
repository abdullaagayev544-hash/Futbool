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


def over(mean, line):
    """Poisson: cəmin line-dan çox olma ehtimalı."""
    k = int(line)
    return 1 - sum(math.exp(-mean) * mean**i / math.factorial(i) for i in range(k + 1))


def analyse(results, home, away):
    cols = ["FTHG", "FTAG", "HTHG", "HTAG", "HC", "AC"]
    results = results.dropna(subset=cols)
    h = results[results.HomeTeam == home].tail(LAST_GAMES)
    a = results[results.AwayTeam == away].tail(LAST_GAMES)
    if len(h) < MIN_GAMES or len(a) < MIN_GAMES:
        return None

    def expected(hf, ha, af, aa):
        # ev sahibinin vurduğu/buraxdığı + qonağın vurduğu/buraxdığı
        return (h[hf].mean() + a[ha].mean()) / 2 + (a[af].mean() + h[aa].mean()) / 2

    goals = expected("FTHG", "FTHG", "FTAG", "FTAG")
    first = expected("HTHG", "HTHG", "HTAG", "HTAG")
    corners = expected("HC", "HC", "AC", "AC")
    return {
        "goals": goals,
        "corners": corners,
        "Üst 2.5 qol": over(goals, 2.5),
        "Alt 2.5 qol": 1 - over(goals, 2.5),
        "1-ci hissə qol": over(first, 0.5),
        "Üst 9.5 korner": over(corners, 9.5),
        "Alt 9.5 korner": 1 - over(corners, 9.5),
    }


st.set_page_config(page_title="Futbol analizi", page_icon="⚽")
st.title("⚽ Futbol analizi")

try:
    fixtures = load_csv(f"{BASE}/fixtures.csv")
except Exception as e:
    st.error(f"Oyun siyahısı yüklənmədi. Bir az sonra yeniləyin. ({e})")
    st.stop()

fixtures = fixtures[fixtures.Div.isin(LEAGUES)].copy()
kick = pd.to_datetime(
    fixtures.Date + " " + fixtures.Time.fillna("12:00"),
    dayfirst=True, errors="coerce",
)
fixtures["kick"] = kick.dt.tz_localize("Europe/London").dt.tz_convert(BAKU)
fixtures = fixtures.dropna(subset=["kick"]).sort_values("kick")

today = datetime.now(BAKU).date()
days = sorted(d for d in set(fixtures.kick.dt.date) if d >= today)
if not days:
    st.info("Yeni oyun siyahısı hələ dərc olunmayıb. Sonra yenidən baxın.")
    st.stop()

day = st.selectbox("Gün", days, format_func=lambda d: d.strftime("%d.%m.%Y"))
threshold = st.slider("Güclü seçim üçün minimum ehtimal, %", 55, 85, 65) / 100

matches, strong, skipped = [], [], 0
with st.spinner("Oyunlar analiz olunur..."):
    for _, m in fixtures[fixtures.kick.dt.date == day].iterrows():
        try:
            res = load_csv(f"{BASE}/mmz4281/{season_code()}/{m.Div}.csv")
            r = analyse(res, m.HomeTeam, m.AwayTeam)
        except Exception:
            r = None
        if r is None:
            skipped += 1
            continue
        name = f"{m.kick:%H:%M}  {m.HomeTeam} - {m.AwayTeam}"
        matches.append((name, LEAGUES[m.Div], r))
        for key, p in r.items():
            if key not in ("goals", "corners") and p >= threshold:
                strong.append((p, name, key))

st.subheader("Ən güclü seçimlər")
if not strong:
    st.write("Bu gün seçilmiş həddi keçən təxmin yoxdur.")
for p, name, key in sorted(strong, reverse=True)[:10]:
    st.write(f"**{key}: {p:.0%}**  \n{name}")

st.subheader(f"Bütün oyunlar ({len(matches)})")
for name, league, r in matches:
    with st.expander(name):
        st.caption(league)
        st.write(f"Gözlənilən qol: {r['goals']:.1f}, korner: {r['corners']:.1f}")
        for key, p in r.items():
            if key not in ("goals", "corners"):
                st.progress(float(p), text=f"{key}: {p:.0%}")

if skipped:
    st.caption(f"{skipped} oyun kifayət qədər məlumat olmadığı üçün göstərilmədi.")
st.caption("Bunlar statistik ehtimallardır, zəmanət deyil.")
