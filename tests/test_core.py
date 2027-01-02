import math
from nhl_tim.normalize import norm_name, norm_team
from nhl_tim.odds_math import american_to_prob, devig2, fmt_american, implied_team_totals
from nhl_tim.history import _ranks
from nhl_tim.output.table import team_color, third_color


def test_american_prob():
    assert math.isclose(american_to_prob(100), 0.5)
    assert math.isclose(american_to_prob(-200), 2 / 3)
    assert math.isclose(american_to_prob(150), 0.4)


def test_devig_symmetric():
    assert math.isclose(devig2(-110, -110), 0.5)


def test_fmt_american():
    assert fmt_american(140) == "+140" and fmt_american(-155) == "-155"


def test_implied_totals_favorite_gets_more():
    home, away = implied_team_totals(6.5, -110, -110, -220, 185)
    assert home > away and math.isclose(home + away, 6.5, abs_tol=1e-9)


def test_names_and_teams():
    assert norm_name("Jiříček, Jr.".replace(",", "")) == "jiricek"
    assert norm_name("T.J. Hughes") == norm_name("TJ Hughes")
    assert norm_team("NAS") == "NSH" and norm_team("MON") == "MTL" and norm_team("TOR") == "TOR"


def test_ranks_direction():
    low_best = _ranks([("a", 2.5), ("b", 3.0), ("c", 3.5)], "x", True)
    high_best = _ranks([("a", .91), ("b", .90), ("c", .89)], "x", False)
    assert low_best["a"] == 1 and high_best["a"] == 1 and low_best["c"] == 3


def test_color_bands():
    assert [team_color(r) for r in (1, 10, 11, 20, 21, 32)] == ["red", "red", "gray", "gray", "green", "green"]
    assert third_color(5, 66) == "red" and third_color(30, 66) == "gray" and third_color(60, 66) == "green"


def test_preseason_defense_ranks():
    from nhl_tim.config import PRESEASON_D, PRESEASON_D_TIES
    assert sorted(PRESEASON_D.values()) == list(range(1, 33)) and len(PRESEASON_D) == 32
    assert PRESEASON_D["COL"] == 1 and PRESEASON_D["VAN"] == 32 and "UTA" in PRESEASON_D_TIES


def test_update_daily_steps_exist():
    """Guards against deleting an updater that update_daily calls (happened once)."""
    import inspect
    from nhl_tim import daily
    src = inspect.getsource(daily.update_daily)
    import re
    for name in re.findall(r"\b(update_\w+|ingest_\w+)\(", src):
        assert callable(getattr(daily, name, None)), name


def test_game_outcome_probs():
    from nhl_tim.games import outcome_probs
    p, over, reg = outcome_probs(3.0, 3.0, None)
    assert abs(p - 0.5) < 1e-5                      # equal teams: coin flip
    p2, _, _ = outcome_probs(3.5, 2.5, None)
    assert p2 > 0.5
    o, u, push = over(6.0)
    assert abs(o + u + push - 1) < 1e-6 and 0 < o < 1
    assert over(5.5)[0] > over(6.5)[0]               # higher line, lower P(over)


def test_only_approved_books_allowed():
    from nhl_tim.config import ALLOWED_BOOKS
    assert set(ALLOWED_BOOKS) == {"fanduel", "draftkings", "betmgm", "caesars"}  # ESPN BET and Bovada removed on request
    from nhl_tim.db import connect
    con = connect()
    for tbl in ("odds_game", "odds_atg", "odds_sog", "odds_spread"):
        assert not con.execute(f"SELECT 1 FROM {tbl} WHERE book NOT IN ({','.join('?' * len(ALLOWED_BOOKS))}) LIMIT 1", ALLOWED_BOOKS).fetchone()


def test_team_season_insert_keeps_extra_columns():
    """Regression: update_team_stats must work after sa_pg/sa_rank columns were added to team_season."""
    import inspect
    from nhl_tim import daily, history
    for mod in (daily, history):
        src = inspect.getsource(mod)
        assert "INSERT OR REPLACE INTO team_season VALUES" not in src


def test_margin_distribution_and_puck_line():
    from nhl_tim.games import margin_pmf, cover_prob
    pmf = margin_pmf(3.1, 2.9)
    assert abs(sum(pmf.values()) - 1) < 1e-4
    assert pmf.get(0, 0) == 0                          # no ties after overtime / shootout
    fav_cover, _ = cover_prob(pmf, -1.5)               # favorite must win by 2+
    dog_cover, _ = cover_prob({-m: p for m, p in pmf.items()}, 1.5)
    assert abs(fav_cover + dog_cover - 1) < 1e-4       # half-point lines: exactly one side covers
    stronger = margin_pmf(3.6, 2.6)
    assert cover_prob(stronger, -1.5)[0] > fav_cover   # stronger favorite covers more often
    # league-average matchup should look like 2025-26: one-goal games about 43% of finals
    avg = margin_pmf(3.05, 3.05)
    one = sum(p for m, p in avg.items() if abs(m) == 1)
    assert 0.38 < one < 0.48


def test_moneypuck_attempts_add_up():
    """Shot attempts = on goal + missed + blocked for every player (the attempt model relies on it)."""
    from nhl_tim.config import RAW
    from nhl_tim.sources import moneypuck
    if not (RAW / "moneypuck_2025.csv").exists():
        return
    for d in moneypuck.fetch(2025, force=False).values():
        assert abs(d["att"] - d["sog"] - d["missed"] - d["blocked"]) < 0.5


def test_player_prop_exclude_config():
    from nhl_tim.config import ALLOWED_BOOKS, PLAYER_PROP_EXCLUDE
    for books in PLAYER_PROP_EXCLUDE.values():
        assert set(books) <= set(ALLOWED_BOOKS)


def test_board_template_keeps_its_fields():
    """The page template must keep every stat the user relies on (guards against silently dropping one)."""
    from nhl_tim.config import ROOT
    t = (ROOT / "nhl_tim" / "output" / "site_template.html").read_text(encoding="utf8")
    for label in ("PK time", "PP goals", "Preseason projected defence ranking", "Current defence ranking",
                  "Shots against to", "Shot attempts last 5", "Attempt projection", "lineTag(r.line)", "lineTag(r.tline)",
                  "PP time", "TOI/G", "Hit rate", "Opp D", "Shot attempts against", "blocked", "Team matchup score", "Team goals", "tmBadge(", "smBadge(", "pkRank("):
        assert label in t, label
    assert t.count("PK time") >= 2  # goal tab and shots tab


def test_ppg_share_of_goals():
    import sqlite3
    from nhl_tim.output import site
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE player_ppg(nhl_id INTEGER, season INTEGER, pp_goals INTEGER)")
    con.execute("INSERT INTO player_ppg VALUES(1, 20252026, 9)")
    assert site._ppg(con, 1, 20252026, 30) == {"pp": 9, "g": 30, "pct": 30}
    assert site._ppg(con, 1, 20252026, 0)["pct"] is None   # no goals: no percentage
    assert site._ppg(con, 2, 20252026, 5) is None          # unknown player


def test_dailyfaceoff_reads_team_list_and_code_from_team_page(monkeypatch):
    from nhl_tim.sources import dailyfaceoff as df
    page = {"nhlTeams": [{"slug": "toronto-maple-leafs", "name": "Toronto Maple Leafs"}],
            "combinations": {"teamAbbreviation": "TOR", "updatedAt": "2027-01-01", "players": [
                {"groupIdentifier": "pp1", "positionIdentifier": "d", "name": "A Defender"},
                {"groupIdentifier": "f1", "positionIdentifier": "c", "name": "A Center"}]}}
    monkeypatch.setattr(df, "_next_data", lambda url: page)
    monkeypatch.setattr(df.time, "sleep", lambda s: None)
    assert df.fetch_all() == [{"team": "TOR", "name": "A Defender", "pos": "D", "unit": 1, "updated_at": "2027-01-01"}]
    assert {"team": "TOR", "name": "A Center", "group": "f1", "pos": "c"} in df.fetch_lines()
