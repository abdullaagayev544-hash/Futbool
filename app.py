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


def load_results(div):
    """Keçən və cari mövsümün nəticələri (köhnədən yeniyə)."""
    cur = season_code()
    y = int(cur[:2])
    frames = []
    for code in (f"{(y - 1) % 100:02d}{y:02d}", cur):
        try:
            frames.append(load_csv(f"{BASE}/mmz4281/{code}/{div}.csv"))
        except Exception:
            pass
    return pd.concat(frames, ignore_index=True)


def form(results, team):
    """Son 5 oyun: Q = qələbə, H = heç-heçə, M = məğlubiyyət."""
    games = results[(results.HomeTeam == team) | (results.AwayTeam == team)].tail(5)
    out = []
    for _, g in games.iterrows():
        diff = g.FTHG - g.FTAG if g.HomeTeam == team else g.FTAG - g.FTHG
        out.append("Q" if diff > 0 else "H" if diff == 0 else "M")
    return " ".join(out)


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
    scores = []
    for i in range(11):
        for j in range(11):
            p = pois(hg, i) * pois(ag, j)
            scores.append((p, f"{i}:{j}"))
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
    total_goals = hg + ag
    markets = [
        ("Ev sahibinin qələbəsi", win / total),
        ("Heç-heçə", draw / total),
        ("Qonağın qələbəsi", loss / total),
        ("Üst 1.5 qol", over(total_goals, 1.5)),
        ("Üst 2.5 qol", over(total_goals, 2.5)),
        ("Üst 3.5 qol", over(total_goals, 3.5)),
        ("Hər iki komanda qol vurar", over(hg, 0.5) * over(ag, 0.5)),
        ("1-ci hissədə qol", over(first, 0.5)),
        ("Üst 8.5 korner", over(corners, 8.5)),
        ("Üst 9.5 korner", over(corners, 9.5)),
        ("Üst 10.5 korner", over(corners, 10.5)),
    ]
    if {"HY", "AY"} <= set(results.columns):
        cards = (h.HY.mean() + h.AY.mean() + a.HY.mean() + a.AY.mean()) / 2
        if pd.notna(cards):
            markets += [("Üst 3.5 sarı kart", over(cards, 3.5)),
                        ("Üst 4.5 sarı kart", over(cards, 4.5))]

    stats = pd.DataFrame({
        "Göstərici": ["Vurduğu qol", "Buraxdığı qol", "Qazandığı korner"],
        "Ev sahibi (evdə)": [h.FTHG.mean(), h.FTAG.mean(), h.HC.mean()],
        "Qonaq (səfərdə)": [a.FTAG.mean(), a.FTHG.mean(), a.AC.mean()],
    }).round(2)

    h2h = results[((results.HomeTeam == home) & (results.AwayTeam == away)) |
                  ((results.HomeTeam == away) & (results.AwayTeam == home))].tail(5)

    return {
        "picks": picks[:4], "goals": total_goals, "corners": corners,
        "hg": hg, "ag": ag, "markets": markets, "stats": stats,
        "scores": sorted(scores, reverse=True)[:3], "total": total,
        "form_h": form(results, home), "form_a": form(results, away),
        "h2h": [f"{g.Date}: {g.HomeTeam} {int(g.FTHG)}:{int(g.FTAG)} {g.AwayTeam}"
                for _, g in h2h.iterrows()],
    }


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
        res = load_results(m.Div)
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
        with st.expander("Ətraflı analiz"):
            st.write(f"Gözlənilən qol: {m.HomeTeam} {r['hg']:.1f}, {m.AwayTeam} {r['ag']:.1f}")
            st.write(f"Forma (soldan köhnə): {m.HomeTeam} **{r['form_h']}**, "
                     f"{m.AwayTeam} **{r['form_a']}**")
            st.dataframe(r["stats"], hide_index=True)
            st.write("Ən ehtimallı hesablar: " + ", ".join(
                f"{sc} ({p / r['total']:.0%})" for p, sc in r["scores"]))
            for label, p in r["markets"]:
                st.progress(min(float(p), 1.0), text=f"{label}: {p:.0%}")
            st.write("**Qarşılıqlı oyunlar**")
            for line in r["h2h"] or ["Son iki mövsümdə məlumat yoxdur."]:
                st.write(line)

if skipped:
    st.caption(f"{skipped} oyun kifayət qədər məlumat olmadığı üçün göstərilmədi.")
st.caption("Bunlar statistik ehtimallardır, zəmanət deyil.")
