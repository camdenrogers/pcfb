from app.normalize import (
    normalize_advanced,
    normalize_game,
    normalize_lines,
    normalize_returning,
    normalize_talent,
    normalize_team,
)


def test_normalize_game_camel_case():
    raw = {
        "id": 401628374, "season": 2024, "week": 1, "seasonType": "regular",
        "startDate": "2024-08-31T16:00:00.000Z", "neutralSite": True, "completed": True,
        "homeId": 61, "homeTeam": "Georgia", "homePoints": 34,
        "awayId": 333, "awayTeam": "Clemson", "awayPoints": 3,
    }
    g = normalize_game(raw)
    assert g["home_team"] == "Georgia" and g["away_points"] == 3
    assert g["neutral_site"] is True and g["completed"] is True
    assert g["start_date"].year == 2024 and g["start_date"].tzinfo is not None


def test_normalize_game_snake_case_and_unplayed():
    raw = {"id": 1, "season": 2026, "week": 14, "season_type": "regular", "start_date": None,
           "neutral_site": False, "home_id": 2, "home_team": "Auburn", "home_points": None,
           "away_id": 333, "away_team": "Alabama", "away_points": None}
    g = normalize_game(raw)
    assert g["completed"] is False and g["home_points"] is None and g["start_date"] is None


def test_normalize_team_and_talent():
    t = normalize_team({"id": 61, "school": "Georgia", "mascot": "Bulldogs", "abbreviation": "UGA",
                        "conference": "SEC", "color": "#ba0c2f", "alternateColor": "#000000",
                        "logos": ["http://a.espncdn.com/i/teamlogos/ncaa/500/61.png"]})
    assert t["alt_color"] == "#000000" and t["logo"].endswith("61.png")
    assert normalize_team({"school": "No id"}) is None
    assert normalize_talent({"year": 2025, "team": "Georgia", "talent": "1009.5"}, 2025)["talent"] == 1009.5
    assert normalize_talent({"school": "Georgia", "talent": 990}, 2024)["season"] == 2024
    assert normalize_talent({"team": "X", "talent": None}, 2024) is None


def test_normalize_lines_camel_and_snake():
    raw = {"id": 42, "season": 2026, "lines": [
        {"provider": "DraftKings", "spread": -2.5, "spreadOpen": -3, "overUnder": "51.5"},
        {"provider": "Bovada", "spread": None, "spread_open": "-3", "over_under": None},
        {"spread": -1},  # no provider: dropped
    ]}
    rows = {r["provider"]: r for r in normalize_lines(raw)}
    assert set(rows) == {"DraftKings", "Bovada"}
    assert rows["DraftKings"] == {"game_id": 42, "season": 2026, "provider": "DraftKings",
                                  "spread": -2.5, "spread_open": -3.0, "over_under": 51.5}
    assert rows["Bovada"]["spread"] is None and rows["Bovada"]["spread_open"] == -3.0
    assert normalize_lines({"id": None, "lines": []}) == []


def test_normalize_advanced_and_returning():
    raw = {"gameId": 7, "season": 2025, "team": "Georgia", "week": 3,
           "offense": {"ppa": 0.31, "successRate": 0.52}, "defense": {"ppa": "-0.05", "success_rate": 0.38}}
    assert normalize_advanced(raw) == {"game_id": 7, "team": "Georgia", "season": 2025, "off_ppa": 0.31,
                                       "off_success_rate": 0.52, "def_ppa": -0.05, "def_success_rate": 0.38}
    assert normalize_advanced({"gameId": 7, "season": 2025}) is None
    r = normalize_returning({"team": "Utah", "percentPPA": 0.6, "percentPassingPPA": None}, 2026)
    assert r == {"season": 2026, "team": "Utah", "percent_ppa": 0.6, "percent_passing_ppa": None}
    assert normalize_returning({"percentPPA": 0.5}, 2026) is None
