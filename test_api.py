"""End-to-end API tests against a real (SQLite) database.

Run:  cd server && python -m pytest -q
Every test talks to the actual FastAPI app through TestClient, so it covers
routing, auth, validation, the DB schema and the leaderboard maths together.
"""
from __future__ import annotations

import time
import uuid

import pytest
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)
ADMIN = {"X-Admin-Token": "test-admin-token"}

state: dict = {}


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def new_uuid() -> str:
    return uuid.uuid4().hex


def make_run(token: str, score: int = 1200, duration: float = 60.0, fish: int = 12,
             stars: int = 2, combo: float = 4.0, lives: int = 1, world: int = 1,
             level: int = 1, run_uuid: str | None = None) -> dict:
    body = {
        "run_uuid": run_uuid or new_uuid(), "mode": "classic", "world": world,
        "level": level, "score": score, "duration": duration, "stars": stars,
        "fish_eaten": fish, "max_combo": combo, "lives_lost": lives,
        "finished_at": time.time(),
    }
    return client.post("/v1/runs", json=body, headers=auth(token)).json()


def new_player(username: str) -> dict:
    r = client.post("/v1/players/register",
                    json={"username": username, "password": "hunter2!"})
    assert r.status_code == 200, r.text
    return r.json()


# --------------------------------------------------------------- meta
def test_health_and_root():
    assert client.get("/health").json()["ok"] is True
    root = client.get("/").json()
    assert root["service"] == "DeepDive Online"
    assert client.get("/openapi.json").status_code == 200


# --------------------------------------------------------------- accounts
def test_guest_then_upgrade_keeps_progress():
    guest = client.post("/v1/players/guest", json={}).json()
    token = guest["token"]
    pid = guest["player"]["player_id"]
    assert guest["player"]["is_guest"] is True
    assert pid.startswith("p_")

    # play as a guest
    res = make_run(token, score=1500, fish=20)
    assert res["accepted"] is True
    guest_level = res["level"]

    # upgrade to a real account with the guest token
    r = client.post("/v1/players/register", json={
        "username": "Upgraded_" + pid[-4:], "password": "secret123", "guest_token": token})
    assert r.status_code == 200, r.text
    upgraded = r.json()
    assert upgraded["upgraded_guest"] is True
    assert upgraded["player"]["player_id"] == pid            # same identity
    assert upgraded["player"]["is_guest"] is False
    assert upgraded["player"]["xp"] == guest["player"]["xp"] or upgraded["player"]["xp"] > 0
    assert upgraded["player"]["level"] == guest_level
    # the old board entry is still there
    me = client.get("/v1/me", headers=auth(upgraded["token"])).json()
    assert me["boards"]["week"]["score"] >= 1500
    state["upgraded_token"] = upgraded["token"]


def test_register_login_and_validation():
    p = new_player("Nadia")
    assert p["player"]["username"] == "Nadia"
    assert p["player"]["is_guest"] is False
    state["nadia_token"] = p["token"]
    state["nadia_id"] = p["player"]["player_id"]

    dup = client.post("/v1/players/register", json={"username": "nadia", "password": "x123456"})
    assert dup.status_code == 409

    weak = client.post("/v1/players/register", json={"username": "Shorty", "password": "123"})
    assert weak.status_code == 400

    bad = client.post("/v1/players/register", json={"username": "a", "password": "123456"})
    assert bad.status_code == 400

    login = client.post("/v1/auth/login", json={"username": "nadia", "password": "hunter2!"})
    assert login.status_code == 200
    assert login.json()["player"]["player_id"] == state["nadia_id"]

    wrong = client.post("/v1/auth/login", json={"username": "Nadia", "password": "nope"})
    assert wrong.status_code == 401


def test_auth_is_required_everywhere_it_matters():
    assert client.get("/v1/me").status_code == 401
    assert client.post("/v1/runs", json={"run_uuid": new_uuid()}).status_code == 401
    assert client.get("/v1/me", headers=auth("garbage.token.here")).status_code == 401
    assert client.post("/v1/admin/seed", headers={"X-Admin-Token": "wrong"}).status_code == 403


# --------------------------------------------------------------- runs & scores
def test_run_is_accepted_and_creates_board_entries():
    token = state["nadia_token"]
    res = make_run(token, score=2000, duration=90, fish=25, stars=3, combo=5.5, lives=0)
    assert res["accepted"] is True
    assert res["score"] == 2000
    assert res["xp"] > 0
    assert res["boards"]["today"]["rank"] == 1
    assert [a["code"] for a in res["achievements"]]           # something unlocked
    state["nadia_xp"] = res["xp_total"]


def test_duplicate_run_uuid_is_not_counted_twice():
    token = state["nadia_token"]
    rid = new_uuid()
    first = make_run(token, score=900, fish=10, run_uuid=rid)
    assert first["accepted"] is True and first["duplicate"] is False
    xp_after_first = client.get("/v1/me", headers=auth(token)).json()["xp"]
    second = make_run(token, score=900, fish=10, run_uuid=rid)
    assert second["duplicate"] is True
    assert second["xp"] == 0
    xp_after_second = client.get("/v1/me", headers=auth(token)).json()["xp"]
    assert xp_after_second == xp_after_first


def test_impossible_runs_are_rejected():
    token = state["nadia_token"]
    cheated = make_run(token, score=999999, duration=20, fish=10)
    assert cheated["accepted"] is False
    assert cheated["reason"] in ("score_too_high_for_duration", "bad_score")

    # a score that only exceeds the per-second ceiling (not the absolute cap)
    over_rate = make_run(token, score=60000, duration=20, fish=10)
    assert over_rate["accepted"] is False
    assert over_rate["reason"] == "score_too_high_for_duration"

    too_short = make_run(token, score=100, duration=0.5)
    assert too_short["accepted"] is False

    too_many_fish = make_run(token, score=500, duration=20, fish=500)
    assert too_many_fish["accepted"] is False

    bogus_level = make_run(token, score=500, duration=20, world=99)
    assert bogus_level["accepted"] is False

    # a rejected run never reaches the leaderboard
    board = client.get("/v1/leaderboards/all", headers=auth(token)).json()
    assert all(e["score"] < 999999 for e in board["entries"])


def test_leaderboards_all_periods_and_rank_block():
    token = state["nadia_token"]
    for period in ("today", "week", "month", "year", "all"):
        data = client.get(f"/v1/leaderboards/{period}", headers=auth(token)).json()
        assert data["period"] == period
        assert data["participants"] >= 1
        assert data["entries"][0]["rank"] == 1
        assert len(data["entries"]) <= 100
        assert data["me"]["rank"] >= 1
        assert data["me"]["participants"] >= data["me"]["rank"]
        assert isinstance(data["me"]["gap_to_above"], int)


def test_bad_period_is_rejected():
    assert client.get("/v1/leaderboards/forever").status_code == 400


def test_second_player_ranks_below_and_sees_the_gap():
    other = new_player("Rival")
    token = other["token"]
    state["rival_token"] = token
    state["rival_id"] = other["player"]["player_id"]
    make_run(token, score=1000, duration=60, fish=10)

    board = client.get("/v1/leaderboards/today", headers=auth(token)).json()
    me = board["me"]
    assert me["rank"] >= 2, board
    assert me["score"] == 1000
    assert me["participants"] == board["participants"]
    above = next(e for e in board["entries"] if e["rank"] == me["rank"] - 1)
    assert me["gap_to_above"] == above["score"] - 1000
    assert [e["rank"] for e in board["entries"]] == list(range(1, len(board["entries"]) + 1))
    assert board["entries"][0]["username"] == "Nadia"


def test_rank_changes_when_a_better_run_lands():
    token = state["rival_token"]
    res = make_run(token, score=5000, duration=120, fish=40, stars=3, combo=6, lives=0)
    assert res["accepted"] is True
    board = client.get("/v1/leaderboards/today", headers=auth(token)).json()
    assert board["me"]["rank"] == 1
    assert board["entries"][0]["player_id"] == state["rival_id"]
    assert board["me"]["rank_delta"] >= 1          # moved up
    state["rival_xp"] = res["xp_total"]


def test_my_runs_history():
    runs = client.get("/v1/me/runs", headers=auth(state["nadia_token"])).json()["runs"]
    assert runs and runs[0]["status"] in ("accepted", "rejected")


# --------------------------------------------------------------- xp / levels
def test_xp_and_level_are_server_side():
    me = client.get("/v1/me", headers=auth(state["rival_token"])).json()
    assert me["xp"] >= state["rival_xp"]
    assert me["level"] >= 1
    assert me["xp_for_next"] > 0
    assert 0 <= me["xp_into_level"] < me["xp_for_next"]


def test_achievements_unlock_once_and_grant_xp():
    token = state["nadia_token"]
    before = client.get("/v1/achievements", headers=auth(token)).json()
    owned_codes = {a["code"] for a in before["achievements"] if a["unlocked"]}
    assert "first_dive" in owned_codes

    xp_before = client.get("/v1/me", headers=auth(token)).json()["xp"]
    make_run(token, score=800, fish=15, duration=40)
    after = client.get("/v1/achievements", headers=auth(token)).json()
    assert after["unlocked"] >= before["unlocked"]
    # cannot be re-awarded: same achievement codes are unique per player
    codes = [a["code"] for a in after["achievements"] if a["unlocked"]]
    assert len(codes) == len(set(codes))
    assert client.get("/v1/me", headers=auth(token)).json()["xp"] >= xp_before


def test_rewards_log_is_idempotent():
    token = state["nadia_token"]
    rewards = client.get("/v1/me/rewards", headers=auth(token)).json()["rewards"]
    keys = [(r["source"], r["key"]) for r in rewards]
    assert len(keys) == len(set(keys))


# --------------------------------------------------------------- quests & daily
def test_quests_progress_and_claim():
    token = state["rival_token"]
    quests = client.get("/v1/quests", headers=auth(token)).json()["quests"]
    daily_games = next(q for q in quests if q["code"] == "q_daily_games")
    assert daily_games["progress"] >= 1

    # a quest that is not finished cannot be claimed
    not_done = client.post("/v1/quests/q_week_score/claim", headers=auth(token))
    assert not_done.status_code == 400

    make_run(token, score=4000, fish=30, duration=120)
    quests = client.get("/v1/quests", headers=auth(token)).json()["quests"]
    score_quest = next(q for q in quests if q["code"] == "q_daily_score")
    if score_quest["done"]:
        first = client.post("/v1/quests/q_daily_score/claim", headers=auth(token)).json()
        assert first["claimed"] is True and first["xp"] > 0
        again = client.post("/v1/quests/q_daily_score/claim", headers=auth(token)).json()
        assert again["claimed"] is False
    else:                                     # pragma: no cover - depends on scores
        assert score_quest["progress"] > 0


def test_daily_reward_can_only_be_claimed_once_per_day():
    token = state["upgraded_token"]
    first = client.post("/v1/daily/claim", headers=auth(token)).json()
    assert first["claimed"] is True and first["xp"] > 0 and first["streak"] == 1
    second = client.post("/v1/daily/claim", headers=auth(token)).json()
    assert second["claimed"] is False and second["reason"] == "already_claimed"


# --------------------------------------------------------------- social
def test_search_and_public_profile():
    res = client.get("/v1/players/search?q=nad").json()["results"]
    assert any(p["username"] == "Nadia" for p in res)
    prof = client.get(f"/v1/players/{state['nadia_id']}").json()
    assert prof["username"] == "Nadia"
    assert prof["boards"]["today"]["rank"] >= 1
    assert isinstance(prof["achievements"], list)
    assert client.get("/v1/players/p_nope").status_code == 404


def test_friends_flow_and_friends_board():
    nadia = auth(state["nadia_token"])
    rival = auth(state["rival_token"])
    rival_id = state["rival_id"]

    assert client.post(f"/v1/friends/{rival_id}", headers=nadia).json()["status"] == "pending"
    assert client.post(f"/v1/friends/{state['nadia_id']}", headers=rival).json()["status"] == "accepted"
    fr = client.get("/v1/friends", headers=nadia).json()
    assert any(f["username"] == "Rival" for f in fr["friends"])

    board = client.get("/v1/leaderboards/friends/list?period=today", headers=nadia).json()
    names = {e["username"] for e in board["entries"]}
    assert names <= {"Nadia", "Rival"} and "Nadia" in names

    assert client.delete(f"/v1/friends/{rival_id}", headers=nadia).json()["removed"] is True


def test_rivals_are_my_neighbours():
    data = client.get("/v1/leaderboards/rivals/list?period=today&span=5",
                      headers=auth(state["nadia_token"])).json()
    assert data["my_rank"] >= 1
    scores = [e["score"] for e in data["entries"]]
    assert scores == sorted(scores, reverse=True)
    assert any(e["player_id"] == state["nadia_id"] for e in data["entries"])


def test_clans_create_join_and_global_board():
    founder = new_player("ClanLead")
    clan = client.post("/v1/clans", json={"name": "Abyss Lords", "tag": "ABY"},
                       headers=auth(founder["token"])).json()
    assert clan["tag"] == "ABY"

    member = new_player("ClanMate")
    joined = client.post(f"/v1/clans/{clan['id']}/join", headers=auth(member["token"])).json()
    assert joined["members"] == 2

    board = client.get("/v1/clans").json()["clans"]
    assert any(c["name"] == "Abyss Lords" and c["members"] == 2 for c in board)

    detail = client.get(f"/v1/clans/{clan['id']}").json()
    assert {m["username"] for m in detail["members"]} == {"ClanLead", "ClanMate"}

    left = client.post("/v1/clans/leave", headers=auth(member["token"])).json()
    assert left["left"] is True
    assert client.post("/v1/clans", json={"name": "Abyss Lords"},
                       headers=auth(member["token"])).status_code == 409


# --------------------------------------------------------------- progress sync
def test_progress_sync_and_conflict_resolution():
    token = state["nadia_token"]
    first = client.patch("/v1/me", json={
        "progress": {"world": 3, "level": 4, "coins": 120}, "progress_version": 5},
        headers=auth(token)).json()
    assert first["conflict"] is False
    assert first["progress"]["world"] == 3

    # another device with an older version must not overwrite the newer state
    stale = client.patch("/v1/me", json={
        "progress": {"world": 1, "level": 1, "coins": 0}, "progress_version": 2},
        headers=auth(token)).json()
    assert stale["conflict"] is True
    assert stale["progress"]["world"] == 3
    assert stale["progress_version"] == 5

    # cross-device: a fresh login sees the synced progress
    login = client.post("/v1/auth/login",
                        json={"username": "Nadia", "password": "hunter2!"}).json()
    again = client.patch("/v1/me", json={}, headers=auth(login["token"])).json()
    assert again["progress"]["world"] == 3


# --------------------------------------------------------------- seasons etc.
def test_season_and_tournaments_are_live():
    season = client.get("/v1/seasons/current", headers=auth(state["rival_token"])).json()
    assert season["season"]["key"]
    assert season["entries"] and season["entries"][0]["rank"] == 1
    assert season["me"]["rank"] >= 1

    tours = client.get("/v1/tournaments/current").json()["tournaments"]
    assert {t["kind"] for t in tours} == {"daily", "weekly"}
    assert tours[0]["entries"]


def test_global_challenge_accumulates_and_pays_out(monkeypatch):
    from app import rules
    monkeypatch.setattr(rules, "CHALLENGE_DAILY_GOAL", 60)
    data = client.get("/v1/challenges/today", headers=auth(state["nadia_token"])).json()
    goal = data["goal"]
    # push the shared goal over the line with real runs
    token = state["rival_token"]
    for _ in range(6):
        make_run(token, score=1200, fish=25, duration=60)
        if client.get("/v1/challenges/today").json()["completed"]:
            break
    after = client.get("/v1/challenges/today", headers=auth(token)).json()
    assert after["progress"] > 0
    if after["completed"]:
        claim = client.post("/v1/challenges/claim", headers=auth(token)).json()
        assert claim["claimed"] is True and claim["xp"] > 0
        again = client.post("/v1/challenges/claim", headers=auth(token)).json()
        assert again["claimed"] is False
    assert after["goal"] == goal


def test_challenge_history():
    hist = client.get("/v1/challenges/history").json()["challenges"]
    assert hist and "day" in hist[0]


# --------------------------------------------------------------- archiving
def test_admin_close_period_archives_and_crowns():
    from app import periods
    from app.config import utcnow
    key = periods.day_key(utcnow())
    res = client.post("/v1/admin/close-period", json={"period": "today", "key": key},
                      headers=ADMIN).json()
    assert res["participants"] >= 1
    assert res["winner"]

    arch = client.get(f"/v1/leaderboards/archive/today/{key}").json()
    assert arch["entries"][0]["rank"] == 1
    assert arch["winner_player_id"] == res["winner"]
    assert client.get("/v1/leaderboards/today").json()["archived"] is True

    fam = client.get("/v1/history/hall-of-fame").json()
    assert fam["champions"] and fam["all_time_top"]


def test_season_and_tournament_can_be_closed():
    season = client.get("/v1/seasons/current").json()["season"]
    closed = client.post("/v1/admin/close-season", json={"season_id": season["id"]},
                         headers=ADMIN).json()
    assert closed["ok"] is True
    champs = client.get("/v1/seasons/champions").json()
    assert "champions" in champs

    tour = client.post("/v1/admin/close-tournament", json={"kind": "daily"},
                       headers=ADMIN).json()
    assert tour["ok"] is True


# --------------------------------------------------------------- live stats
def test_global_stats_counts_real_rows():
    stats = client.get("/v1/stats/global").json()
    assert stats["total_players"] >= 4
    assert stats["runs_today"] >= 1
    assert stats["players_active_today"] >= 1
    assert stats["challenge"]["goal"] > 0
    assert stats["registered_players"] >= 1


def test_rate_limiting_kicks_in(monkeypatch):
    from app import security
    monkeypatch.setattr(security.settings, "rl_read_per_minute", 3)
    security.reset_rate_limits()
    codes = [client.get("/v1/leaderboards/all").status_code for _ in range(6)]
    assert 429 in codes
    security.reset_rate_limits()
