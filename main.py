"""DeepDive online service — FastAPI application.

Runs on the Faable free plan (Python buildpack). Local dev: `uvicorn main:app`.
Interactive API docs: /docs  (OpenAPI JSON at /openapi.json)

Security model in one paragraph: the client is untrusted. It can create a guest
or register, then it submits *runs*. The server validates each run (duration vs
score, duplicates, age), owns the XP/achievement/quest maths and is the only
thing that can write scores. Secrets live in environment variables only.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import periods, rules, service
from app.config import check_production_secrets, iso, settings, utcnow
from app.db import get_db, init_db
from app.models import (
    AchievementDef, BestScore, Challenge, ChallengeContrib, Champion, Clan, ClanMember,
    Friendship, PeriodArchive, Player, PlayerAchievement, PlayerQuest, QuestDef, Run,
    Season, SeasonScore, Tournament, TournamentScore,
)
from app.security import (
    PlayerDep, client_ip, current_player, hash_password, issue_token, new_player_id,
    rate_limit, read_token, require_admin, reset_rate_limits, touch, verify_password,
)

app = FastAPI(
    title="DeepDive Online",
    version="1.0.0",
    description="Accounts, leaderboards, XP, achievements, friends, clans, seasons, "
                "tournaments and global challenges for the game DeepDive.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")] if settings.cors_origins else ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------- startup / misc
def bootstrap() -> None:
    """Create the schema if needed and (re)seed the static rule tables.

    Idempotent, so it is safe on every cold start (Faable sleeps the app after
    30 idle minutes and wakes it on the next request).
    """
    init_db()
    from app.db import SessionLocal
    db = SessionLocal()
    try:
        service.seed_definition_tables(db)
        db.commit()
    finally:
        db.close()


@app.on_event("startup")
def _startup() -> None:
    bootstrap()


bootstrap()          # also run at import: TestClient/ASGI servers that never
                     # emit startup still get a usable database


@app.get("/", tags=["meta"])
def root() -> dict:
    return {
        "service": "DeepDive Online",
        "version": app.version,
        "docs": "/docs",
        "health": "/health",
        "endpoints": [
            "/v1/players/guest", "/v1/players/register", "/v1/auth/login", "/v1/me",
            "/v1/runs", "/v1/leaderboards/{period}", "/v1/achievements", "/v1/quests",
            "/v1/friends", "/v1/clans", "/v1/seasons/current", "/v1/tournaments/current",
            "/v1/challenges/today", "/v1/stats/global",
        ],
    }


@app.get("/health", tags=["meta"])
def health(db: Session = Depends(get_db)) -> dict:
    players = db.execute(select(func.count()).select_from(Player)).scalar_one()
    runs = db.execute(select(func.count()).select_from(Run)).scalar_one()
    problems = check_production_secrets()
    return {
        "ok": True, "time": iso(utcnow()), "players": players, "runs": runs,
        "storage": "postgres" if not settings.database_url.startswith("sqlite") else "sqlite",
        "warnings": problems,
    }


def _optional_player(
    authorization: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
) -> Player | None:
    if not authorization:
        return None
    try:
        claims = read_token(authorization.split(" ", 1)[1].strip())
    except HTTPException:
        return None
    return db.get(Player, str(claims.get("sub", "")))


OptionalPlayer = Annotated[Player | None, Depends(_optional_player)]

USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u0600-\u06FF\u0750-\u077F]{3,16}$")
RESERVED = {"admin", "deepdive", "system", "root", "support", "moderator", "guest"}


def _player_json(p: Player, db: Session | None = None) -> dict:
    stats = service.load_stats(p)
    out = {
        "player_id": p.id,
        "username": p.username,
        "is_guest": bool(p.is_guest),
        "level": p.level,
        "xp": p.xp,
        "xp_into_level": p.xp - rules.xp_for_level(p.level),
        "xp_for_next": rules.xp_for_level(p.level + 1) - rules.xp_for_level(p.level),
        "title": p.title,
        "country": p.country,
        "clan_id": p.clan_id,
        "created_at": iso(p.created_at),
        "last_seen": iso(p.last_seen),
        "progress_version": p.progress_version,
        "stats": stats,
    }
    if db is not None:
        owned = db.execute(
            select(func.count()).select_from(PlayerAchievement)
            .where(PlayerAchievement.player_id == p.id)
        ).scalar_one()
        out["achievements_unlocked"] = int(owned or 0)
        out["achievements_total"] = len(rules.ACHIEVEMENTS)
    return out


def _check_username(db: Session, username: str, allow_guest: bool = False) -> str:
    name = username.strip()
    if not USERNAME_RE.match(name):
        raise HTTPException(400, detail={"code": "bad_username",
                                         "hint": "3-16 letters, digits or underscore"})
    if name.lower() in RESERVED:
        raise HTTPException(400, detail={"code": "reserved_username"})
    exists = db.execute(
        select(Player.id).where(Player.username_lower == name.lower())
    ).first()
    if exists is not None:
        raise HTTPException(409, detail={"code": "username_taken"})
    return name


def _password_problem(pw: str) -> str | None:
    if len(pw) < 6:
        return "password_too_short"
    if len(pw) > 72:
        return "password_too_long"
    return None


# ============================================================ 1. accounts
class GuestIn(BaseModel):
    device_id: str = Field(default="", max_length=64)


class RegisterIn(BaseModel):
    username: str
    password: str
    guest_token: str | None = None


class LoginIn(BaseModel):
    username: str
    password: str


class ProfilePatch(BaseModel):
    username: str | None = None
    country: str | None = Field(default=None, max_length=2)
    title: str | None = Field(default=None, max_length=40)
    progress: dict[str, Any] | None = None
    progress_version: int | None = None


@app.post("/v1/players/guest", tags=["1. accounts"])
def create_guest(body: GuestIn, request: Request, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "auth")
    pid = new_player_id()
    while db.get(Player, pid) is not None:
        pid = new_player_id()
    suffix = pid[-5:].upper()
    player = Player(id=pid, username=f"Guest_{suffix}", username_lower=f"guest_{suffix.lower()}",
                    is_guest=True, stats=json.dumps(service.default_stats()))
    db.add(player)
    db.commit()
    return {"token": issue_token(player), "player": _player_json(player, db),
            "note": "guest accounts can be upgraded later without losing progress"}


@app.post("/v1/players/register", tags=["1. accounts"])
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "auth")
    problem = _password_problem(body.password)
    if problem:
        raise HTTPException(400, detail={"code": problem})
    name = _check_username(db, body.username)
    guest: Player | None = None
    if body.guest_token:
        try:
            claims = read_token(body.guest_token)
            guest = db.get(Player, str(claims.get("sub", "")))
        except HTTPException:
            guest = None
    ph, salt = hash_password(body.password)
    if guest is not None and guest.is_guest:
        # upgrade in place: progress, XP, achievements all stay
        guest.username = name
        guest.username_lower = name.lower()
        guest.pass_hash = ph
        guest.salt = salt
        guest.is_guest = False
        player = guest
    else:
        player = Player(id=new_player_id(), username=name, username_lower=name.lower(),
                        pass_hash=ph, salt=salt, is_guest=False,
                        stats=json.dumps(service.default_stats()))
        db.add(player)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail={"code": "username_taken"}) from None
    return {"token": issue_token(player), "player": _player_json(player, db),
            "upgraded_guest": guest is not None}


@app.post("/v1/auth/login", tags=["1. accounts"])
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "auth")
    player = db.execute(
        select(Player).where(Player.username_lower == body.username.strip().lower())
    ).scalar_one_or_none()
    if player is None or not player.pass_hash or not player.salt:
        raise HTTPException(401, detail={"code": "bad_credentials"})
    if not verify_password(body.password, player.pass_hash, player.salt):
        raise HTTPException(401, detail={"code": "bad_credentials"})
    touch(player)
    db.commit()
    return {"token": issue_token(player), "player": _player_json(player, db)}


@app.get("/v1/me", tags=["1. accounts"])
def me(player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    data = _player_json(player, db)
    boards = {}
    now = utcnow()
    for period in periods.PERIODS:
        key = periods.current_key(period, now)
        row, rank, participants, gap = service.row_and_rank(db, period, key, player.id)
        boards[period] = {
            "key": key, "score": row.score if row else 0, "rank": rank,
            "participants": participants, "gap_to_above": gap,
            "delta": (row.prev_rank - rank) if row is not None and row.prev_rank else 0,
        }
    data["boards"] = boards
    clan = db.get(Clan, player.clan_id) if player.clan_id else None
    data["clan"] = {"id": clan.id, "name": clan.name, "tag": clan.tag} if clan else None
    friends = db.execute(
        select(func.count()).select_from(Friendship).where(
            Friendship.status == "accepted",
            (Friendship.low_id == player.id) | (Friendship.high_id == player.id),
        )
    ).scalar_one()
    data["friends"] = int(friends or 0)
    return data


@app.patch("/v1/me", tags=["1. accounts", "10. sync"])
def patch_me(body: ProfilePatch, request: Request, player: PlayerDep,
             db: Session = Depends(get_db)) -> dict:
    """Profile + progress sync. Progress is version-guarded: the server wins when
    it already holds a newer version, so a stale device cannot erase progress."""
    rate_limit(request, "write")
    if body.username and body.username != player.username:
        name = _check_username(db, body.username)
        player.username = name
        player.username_lower = name.lower()
    if body.country is not None:
        player.country = body.country.upper()
    if body.title is not None and body.title.startswith("title_"):
        player.title = body.title
    conflict = False
    if body.progress is not None:
        client_version = int(body.progress_version or 0)
        if client_version >= player.progress_version:
            player.progress = json.dumps(body.progress, separators=(",", ":"))
            player.progress_version = client_version
            player.progress_updated_at = utcnow()
        else:
            conflict = True
    touch(player)
    db.commit()
    data = _player_json(player, db)
    data["progress"] = service.load_progress(player)
    data["conflict"] = conflict
    return data


@app.get("/v1/players/search", tags=["6. social"])
def search_players(q: str = "", limit: int = 20, db: Session = Depends(get_db)) -> dict:
    q = q.strip().lower()
    if len(q) < 2:
        return {"results": []}
    rows = db.execute(
        select(Player).where(Player.username_lower.like(q + "%"))
        .order_by(Player.level.desc()).limit(min(limit, 50))
    ).scalars().all()
    return {"results": [{"player_id": p.id, "username": p.username, "level": p.level,
                         "title": p.title, "country": p.country} for p in rows]}


@app.get("/v1/players/{player_id}", tags=["1. accounts", "6. social"])
def public_profile(player_id: str, db: Session = Depends(get_db)) -> dict:
    p = db.get(Player, player_id)
    if p is None:
        raise HTTPException(404, detail={"code": "no_such_player"})
    data = _player_json(p, db)
    now = utcnow()
    data["boards"] = {}
    for period in periods.PERIODS:
        key = periods.current_key(period, now)
        row, rank, participants, gap = service.row_and_rank(db, period, key, p.id)
        data["boards"][period] = {"key": key, "score": row.score if row else 0,
                                  "rank": rank, "participants": participants,
                                  "gap_to_above": gap}
    owned = db.execute(
        select(PlayerAchievement.code).where(PlayerAchievement.player_id == p.id)
    ).scalars().all()
    data["achievements"] = list(owned)
    return data


# ============================================================ 2/3. leaderboards
@app.get("/v1/leaderboards/{period}", tags=["2. leaderboards"])
def leaderboard(period: str, request: Request, key: str | None = None,
                limit: int = 100, offset: int = 0,
                viewer: OptionalPlayer = None, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "read")
    if period not in periods.PERIODS:
        raise HTTPException(400, detail={"code": "bad_period", "allowed": list(periods.PERIODS)})
    pkey = key or periods.current_key(period, utcnow())
    data = service.leaderboard(db, period, pkey, viewer,
                               limit=max(1, min(limit, settings.leaderboard_size)),
                               offset=max(0, offset))
    archive = db.execute(
        select(PeriodArchive).where(PeriodArchive.period == period,
                                    PeriodArchive.period_key == pkey)
    ).scalar_one_or_none()
    data["archived"] = archive is not None
    if archive is not None:
        data["archive_winner"] = {"player_id": archive.winner_player_id,
                                  "score": archive.winner_score,
                                  "closed_at": iso(archive.closed_at)}
    return data


@app.get("/v1/leaderboards/friends/list", tags=["6. social"])
def friends_leaderboard(request: Request, player: PlayerDep,
                        period: str = "week", db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "read")
    if period not in periods.PERIODS:
        raise HTTPException(400, detail={"code": "bad_period"})
    ids = _friend_ids(db, player.id) + [player.id]
    pkey = periods.current_key(period, utcnow())
    rows = service.board_rows(db, period, pkey, limit=100, only_ids=ids)
    total = db.execute(
        select(func.count()).select_from(BestScore).where(
            BestScore.period == period, BestScore.period_key == pkey, BestScore.score > 0)
    ).scalar_one()
    return {"period": period, "key": pkey, "participants": int(total or 0),
            "entries": [service.serialize_entry(i + 1, bs, p) for i, (bs, p) in enumerate(rows)]}


@app.get("/v1/leaderboards/rivals/list", tags=["6. social"])
def rivals(request: Request, player: PlayerDep, period: str = "week", span: int = 5,
           db: Session = Depends(get_db)) -> dict:
    """Players ranked just around the player — the closest fight available."""
    rate_limit(request, "read")
    pkey = periods.current_key(period, utcnow())
    row, rank, participants, _gap = service.row_and_rank(db, period, pkey, player.id)
    if row is None:
        rows = service.board_rows(db, period, pkey, limit=span * 2)
        start = 0
    else:
        start = max(0, rank - 1 - span)
        rows = service.board_rows(db, period, pkey, limit=span * 2 + 1, offset=start)
    return {"period": period, "key": pkey, "my_rank": rank, "participants": participants,
            "entries": [service.serialize_entry(start + i + 1, bs, p)
                        for i, (bs, p) in enumerate(rows)]}


@app.get("/v1/leaderboards/archive/{period}/{pkey}", tags=["3. history"])
def archive(period: str, pkey: str, db: Session = Depends(get_db)) -> dict:
    row = db.execute(
        select(PeriodArchive).where(PeriodArchive.period == period,
                                    PeriodArchive.period_key == pkey)
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, detail={"code": "no_archive"})
    return {"period": period, "key": pkey, "closed_at": iso(row.closed_at),
            "participants": row.participants, "winner_player_id": row.winner_player_id,
            "winner_score": row.winner_score, "entries": json.loads(row.entries or "[]")}


@app.get("/v1/history/hall-of-fame", tags=["3. history"])
def hall_of_fame(db: Session = Depends(get_db)) -> dict:
    champs = db.execute(
        select(Champion, Player).join(Player, Player.id == Champion.player_id, isouter=True)
        .order_by(Champion.created_at.desc()).limit(60)
    ).all()
    records = db.execute(
        select(BestScore, Player).join(Player, Player.id == BestScore.player_id)
        .where(BestScore.period == "all").order_by(BestScore.score.desc()).limit(100)
    ).all()
    return {
        "champions": [{
            "kind": c.kind, "key": c.key, "player_id": c.player_id,
            "username": p.username if p else "", "score": c.score,
            "at": iso(c.created_at),
        } for c, p in champs],
        "all_time_top": [service.serialize_entry(i + 1, bs, p)
                         for i, (bs, p) in enumerate(records)],
    }


# ============================================================ 4/5. runs & rewards
class RunIn(BaseModel):
    run_uuid: str = Field(min_length=8, max_length=40)
    mode: str = "classic"
    world: int = 1
    level: int = 1
    score: int = 0
    duration: float = 0.0
    stars: int = 0
    fish_eaten: int = 0
    max_combo: float = 0.0
    lives_lost: int = 0
    boss_defeated: bool = False
    finished_at: float | None = None      # unix seconds from the phone


@app.post("/v1/runs", tags=["4. runs"])
def submit_run(body: RunIn, request: Request, player: PlayerDep,
               db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "submit")
    payload = rules.RunPayload()
    payload.run_uuid = body.run_uuid
    payload.mode = body.mode
    payload.world = body.world
    payload.level = body.level
    payload.score = body.score
    payload.duration = body.duration
    payload.stars = body.stars
    payload.fish_eaten = body.fish_eaten
    payload.max_combo = body.max_combo
    payload.lives_lost = body.lives_lost
    payload.boss_defeated = body.boss_defeated
    if body.finished_at:
        payload.finished_at = datetime.fromtimestamp(
            min(body.finished_at, 4102444800), timezone.utc).replace(tzinfo=None)
    else:
        payload.finished_at = utcnow()
    result = service.submit_run(db, player, payload, client_ip(request))
    db.commit()
    return result


@app.get("/v1/me/runs", tags=["4. runs", "12. history"])
def my_runs(player: PlayerDep, limit: int = 20, db: Session = Depends(get_db)) -> dict:
    rows = db.execute(
        select(Run).where(Run.player_id == player.id).order_by(Run.id.desc()).limit(min(limit, 100))
    ).scalars().all()
    return {"runs": [{
        "run_uuid": r.run_uuid, "world": r.world, "level": r.level, "score": r.score,
        "duration": r.duration, "stars": r.stars, "fish_eaten": r.fish_eaten,
        "status": r.status, "reason": r.reason, "at": iso(r.created_at),
    } for r in rows]}


@app.get("/v1/achievements", tags=["5. rewards"])
def achievements(player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    defs = db.execute(select(AchievementDef)).scalars().all()
    owned = {a.code: a for a in db.execute(
        select(PlayerAchievement).where(PlayerAchievement.player_id == player.id)
    ).scalars().all()}
    stats = service.load_stats(player)
    out = []
    for d in defs:
        mine = owned.get(d.code)
        out.append({
            "code": d.code, "name_key": d.name_key, "tier": d.tier, "xp": d.xp,
            "title": d.title, "metric": d.metric, "target": d.target,
            "progress": min(rules.stats_metric(stats, d.metric, player.level), d.target),
            "unlocked": mine is not None, "unlocked_at": iso(mine.unlocked_at) if mine else None,
            "hidden": bool(d.hidden),
        })
    out.sort(key=lambda a: (not a["unlocked"], a["tier"], a["code"]))
    return {"level": player.level, "xp": player.xp, "achievements": out,
            "unlocked": len(owned), "total": len(out)}


@app.get("/v1/quests", tags=["5. rewards"])
def quests(player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    rows = service.ensure_quest_rows(db, player, utcnow())
    db.commit()
    return {"quests": rows}


@app.post("/v1/quests/{code}/claim", tags=["5. rewards"])
def claim_quest(code: str, request: Request, player: PlayerDep,
                db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    qdef = next((q for q in rules.QUESTS if q["code"] == code), None)
    if qdef is None:
        raise HTTPException(404, detail={"code": "no_such_quest"})
    pkey = rules.quest_period_key(qdef["kind"], utcnow())
    row = db.execute(
        select(PlayerQuest).where(PlayerQuest.player_id == player.id,
                                  PlayerQuest.code == code, PlayerQuest.period_key == pkey)
    ).scalar_one_or_none()
    if row is None or row.progress < qdef["target"]:
        raise HTTPException(400, detail={"code": "quest_not_complete"})
    if row.claimed:
        return {"claimed": False, "reason": "already_claimed", "xp": 0}
    row.claimed = True
    xp = service.grant_xp(db, player, int(qdef["xp"]), "quest", f"{code}:{pkey}")
    db.commit()
    return {"claimed": True, "xp": xp, "level": player.level, "xp_total": player.xp}


@app.post("/v1/daily/claim", tags=["5. rewards"])
def daily_claim(request: Request, player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    res = service.claim_daily(db, player, utcnow())
    db.commit()
    res["level"] = player.level
    res["xp_total"] = player.xp
    return res


@app.get("/v1/me/rewards", tags=["5. rewards"])
def reward_history(player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    from app.models import RewardLog
    rows = db.execute(
        select(RewardLog).where(RewardLog.player_id == player.id)
        .order_by(RewardLog.id.desc()).limit(50)
    ).scalars().all()
    return {"rewards": [{"source": r.source, "key": r.key, "xp": r.xp,
                         "at": iso(r.created_at)} for r in rows]}


# ============================================================ 6. social
def _friend_ids(db: Session, player_id: str) -> list[str]:
    rows = db.execute(
        select(Friendship).where(
            Friendship.status == "accepted",
            (Friendship.low_id == player_id) | (Friendship.high_id == player_id),
        )
    ).scalars().all()
    return [r.high_id if r.low_id == player_id else r.low_id for r in rows]


@app.get("/v1/friends", tags=["6. social"])
def friends(player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    rows = db.execute(
        select(Friendship).where((Friendship.low_id == player.id) |
                                 (Friendship.high_id == player.id))
    ).scalars().all()
    accepted, incoming, outgoing = [], [], []
    for f in rows:
        other_id = f.high_id if f.low_id == player.id else f.low_id
        other = db.get(Player, other_id)
        if other is None:
            continue
        item = {"player_id": other.id, "username": other.username, "level": other.level,
                "title": other.title, "status": f.status}
        if f.status == "accepted":
            accepted.append(item)
        elif f.requested_by == player.id:
            outgoing.append(item)
        else:
            incoming.append(item)
    return {"friends": accepted, "incoming": incoming, "outgoing": outgoing}


@app.post("/v1/friends/{other_id}", tags=["6. social"])
def add_friend(other_id: str, request: Request, player: PlayerDep,
               db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    if other_id == player.id:
        raise HTTPException(400, detail={"code": "cannot_add_self"})
    other = db.get(Player, other_id)
    if other is None or other.is_guest:
        raise HTTPException(404, detail={"code": "no_such_player"})
    low, high = sorted([player.id, other_id])
    existing = db.execute(
        select(Friendship).where(Friendship.low_id == low, Friendship.high_id == high)
    ).scalar_one_or_none()
    if existing is not None:
        if existing.status == "pending" and existing.requested_by != player.id:
            existing.status = "accepted"
            db.commit()
            return {"status": "accepted"}
        return {"status": existing.status}
    db.add(Friendship(low_id=low, high_id=high, status="pending", requested_by=player.id))
    db.commit()
    return {"status": "pending"}


@app.post("/v1/friends/{other_id}/accept", tags=["6. social"])
def accept_friend(other_id: str, request: Request, player: PlayerDep,
                  db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    low, high = sorted([player.id, other_id])
    f = db.execute(
        select(Friendship).where(Friendship.low_id == low, Friendship.high_id == high)
    ).scalar_one_or_none()
    if f is None or f.requested_by == player.id:
        raise HTTPException(404, detail={"code": "no_request"})
    f.status = "accepted"
    db.commit()
    return {"status": "accepted"}


@app.delete("/v1/friends/{other_id}", tags=["6. social"])
def remove_friend(other_id: str, request: Request, player: PlayerDep,
                  db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    low, high = sorted([player.id, other_id])
    f = db.execute(
        select(Friendship).where(Friendship.low_id == low, Friendship.high_id == high)
    ).scalar_one_or_none()
    if f is not None:
        db.delete(f)
        db.commit()
    return {"removed": f is not None}


# ------------------------------------------------------------------- clans
class ClanIn(BaseModel):
    name: str = Field(min_length=3, max_length=24)
    tag: str = Field(default="", max_length=5)


@app.get("/v1/clans", tags=["6. social"])
def clan_board(request: Request, limit: int = 50, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "read")
    rows = db.execute(
        select(Clan).order_by(Clan.score_total.desc(), Clan.members.desc()).limit(min(limit, 100))
    ).scalars().all()
    return {"clans": [{"id": c.id, "name": c.name, "tag": c.tag, "score_total": c.score_total,
                       "members": c.members} for c in rows]}


@app.post("/v1/clans", tags=["6. social"])
def create_clan(body: ClanIn, request: Request, player: PlayerDep,
                db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    if player.clan_id:
        raise HTTPException(400, detail={"code": "already_in_clan"})
    if player.is_guest:
        raise HTTPException(403, detail={"code": "guests_cannot_create_clans"})
    name = body.name.strip()
    exists = db.execute(select(Clan.id).where(Clan.name_lower == name.lower())).first()
    if exists:
        raise HTTPException(409, detail={"code": "clan_name_taken"})
    clan = Clan(id=new_player_id(), name=name, name_lower=name.lower(), tag=body.tag.upper(),
                owner_id=player.id)
    db.add(clan)
    db.flush()
    db.add(ClanMember(player_id=player.id, clan_id=clan.id))
    player.clan_id = clan.id
    db.commit()
    return {"id": clan.id, "name": clan.name, "tag": clan.tag}


@app.post("/v1/clans/{clan_id}/join", tags=["6. social"])
def join_clan(clan_id: str, request: Request, player: PlayerDep,
              db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    clan = db.get(Clan, clan_id)
    if clan is None:
        raise HTTPException(404, detail={"code": "no_such_clan"})
    if player.clan_id:
        raise HTTPException(400, detail={"code": "already_in_clan"})
    if clan.members >= 30:
        raise HTTPException(400, detail={"code": "clan_full"})
    db.add(ClanMember(player_id=player.id, clan_id=clan.id))
    clan.members += 1
    player.clan_id = clan.id
    db.commit()
    return {"joined": clan.name, "members": clan.members}


@app.get("/v1/clans/{clan_id}", tags=["6. social"])
def clan_detail(clan_id: str, db: Session = Depends(get_db)) -> dict:
    clan = db.get(Clan, clan_id)
    if clan is None:
        raise HTTPException(404, detail={"code": "no_such_clan"})
    members = db.execute(
        select(Player).join(ClanMember, ClanMember.player_id == Player.id)
        .where(ClanMember.clan_id == clan_id).order_by(Player.level.desc()).limit(50)
    ).scalars().all()
    return {"id": clan.id, "name": clan.name, "tag": clan.tag, "score_total": clan.score_total,
            "members": [{"player_id": m.id, "username": m.username, "level": m.level,
                         "title": m.title} for m in members]}


@app.post("/v1/clans/leave", tags=["6. social"])
def leave_clan(request: Request, player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    if not player.clan_id:
        return {"left": False}
    clan = db.get(Clan, player.clan_id)
    mem = db.get(ClanMember, player.id)
    if mem is not None:
        db.delete(mem)
    if clan is not None:
        clan.members = max(1, clan.members - 1)
    player.clan_id = None
    db.commit()
    return {"left": True}


# ============================================================ 7. seasons & cups
@app.get("/v1/seasons/current", tags=["7. seasons"])
def current_season(player: OptionalPlayer = None, db: Session = Depends(get_db)) -> dict:
    now = utcnow()
    season = service.ensure_season(db, now)
    db.commit()
    rows = db.execute(
        select(SeasonScore, Player).join(Player, Player.id == SeasonScore.player_id)
        .where(SeasonScore.season_id == season.id, SeasonScore.score > 0)
        .order_by(SeasonScore.score.desc(), SeasonScore.achieved_at.asc()).limit(100)
    ).all()
    me_block = None
    if player is not None:
        mine = db.execute(
            select(SeasonScore).where(SeasonScore.season_id == season.id,
                                      SeasonScore.player_id == player.id)
        ).scalar_one_or_none()
        participants = db.execute(
            select(func.count()).select_from(SeasonScore).where(SeasonScore.season_id == season.id)
        ).scalar_one()
        if mine is not None:
            better = select(func.count()).select_from(SeasonScore).where(
                SeasonScore.season_id == season.id, SeasonScore.score > mine.score)
            rank = db.execute(better).scalar_one() + 1
            me_block = {"score": mine.score, "rank": int(rank),
                        "participants": int(participants or 0)}
    return {
        "season": {"id": season.id, "name": season.name, "key": season.key,
                   "starts_at": iso(season.starts_at), "ends_at": iso(season.ends_at),
                   "active": bool(season.active)},
        "entries": [{"rank": i + 1, "player_id": p.id, "username": p.username,
                     "level": p.level, "score": ss.score}
                    for i, (ss, p) in enumerate(rows)],
        "me": me_block,
    }


@app.get("/v1/seasons/champions", tags=["7. seasons"])
def season_champions(db: Session = Depends(get_db)) -> dict:
    rows = db.execute(
        select(Champion).where(Champion.kind.in_(("season", "month")))
        .order_by(Champion.created_at.desc()).limit(36)
    ).scalars().all()
    out = []
    for c in rows:
        p = db.get(Player, c.player_id)
        out.append({"kind": c.kind, "key": c.key, "player_id": c.player_id,
                    "username": p.username if p else "", "score": c.score,
                    "at": iso(c.created_at)})
    return {"champions": out}


@app.get("/v1/tournaments/current", tags=["7. seasons"])
def current_tournaments(db: Session = Depends(get_db)) -> dict:
    now = utcnow()
    out = []
    for kind in ("daily", "weekly"):
        t = service.ensure_tournament(db, kind, now)
        rows = db.execute(
            select(TournamentScore, Player).join(Player, Player.id == TournamentScore.player_id)
            .where(TournamentScore.tournament_id == t.id, TournamentScore.score > 0)
            .order_by(TournamentScore.score.desc(), TournamentScore.achieved_at.asc()).limit(50)
        ).all()
        out.append({
            "id": t.id, "kind": kind, "key": t.key, "ends_at": iso(t.ends_at),
            "closed": bool(t.closed), "winner": t.winner_player_id,
            "entries": [{"rank": i + 1, "player_id": p.id, "username": p.username,
                         "score": ts.score} for i, (ts, p) in enumerate(rows)],
        })
    db.commit()
    return {"tournaments": out}


# ============================================================ 8. global challenges
@app.get("/v1/challenges/today", tags=["8. challenges"])
def challenge_today(player: OptionalPlayer = None, db: Session = Depends(get_db)) -> dict:
    ch = service.ensure_challenge(db, utcnow())
    db.commit()
    mine = None
    if player is not None:
        contrib = db.execute(
            select(ChallengeContrib).where(ChallengeContrib.challenge_id == ch.id,
                                           ChallengeContrib.player_id == player.id)
        ).scalar_one_or_none()
        mine = {"contribution": contrib.amount if contrib else 0,
                "claimed": bool(contrib.claimed) if contrib else False}
    participants = db.execute(
        select(func.count()).select_from(ChallengeContrib).where(
            ChallengeContrib.challenge_id == ch.id)
    ).scalar_one()
    return {
        "code": ch.code, "day": ch.day_key, "metric": ch.metric,
        "progress": ch.progress, "goal": ch.goal,
        "percent": min(100.0, round(100.0 * ch.progress / max(1, ch.goal), 1)),
        "completed": ch.completed_at is not None, "reward_xp": ch.reward_xp,
        "participants": int(participants or 0), "me": mine,
    }


@app.post("/v1/challenges/claim", tags=["8. challenges"])
def claim_challenge(request: Request, player: PlayerDep, db: Session = Depends(get_db)) -> dict:
    rate_limit(request, "write")
    ch = service.ensure_challenge(db, utcnow())
    if ch.completed_at is None:
        raise HTTPException(400, detail={"code": "challenge_not_completed"})
    contrib = db.execute(
        select(ChallengeContrib).where(ChallengeContrib.challenge_id == ch.id,
                                       ChallengeContrib.player_id == player.id)
    ).scalar_one_or_none()
    if contrib is None:
        raise HTTPException(400, detail={"code": "no_contribution"})
    if contrib.claimed:
        return {"claimed": False, "reason": "already_claimed", "xp": 0}
    contrib.claimed = True
    xp = service.grant_xp(db, player, ch.reward_xp, "challenge", f"{ch.day_key}")
    stats = service.load_stats(player)
    stats["challenges"] = int(stats.get("challenges", 0)) + 1
    service.save_stats(player, stats)
    service.unlock_achievements(db, player, stats, 0)
    db.commit()
    return {"claimed": True, "xp": xp, "level": player.level, "xp_total": player.xp}


@app.get("/v1/challenges/history", tags=["8. challenges"])
def challenge_history(db: Session = Depends(get_db)) -> dict:
    rows = db.execute(
        select(Challenge).order_by(Challenge.day_key.desc()).limit(30)
    ).scalars().all()
    return {"challenges": [{
        "day": c.day_key, "progress": c.progress, "goal": c.goal,
        "completed": c.completed_at is not None, "reward_xp": c.reward_xp,
    } for c in rows]}


# ============================================================ 9. live stats
@app.get("/v1/stats/global", tags=["9. stats"])
def global_stats(db: Session = Depends(get_db)) -> dict:
    now = utcnow()
    total_players = db.execute(select(func.count()).select_from(Player)).scalar_one()
    registered = db.execute(
        select(func.count()).select_from(Player).where(Player.is_guest == False)  # noqa: E712
    ).scalar_one()
    day = periods.day_key(now)
    runs_today = db.execute(
        select(func.count()).select_from(Run).where(Run.day_key == day, Run.status == "accepted")
    ).scalar_one()
    players_today = db.execute(
        select(func.count(func.distinct(Run.player_id))).where(
            Run.day_key == day, Run.status == "accepted")
    ).scalar_one()
    online = db.execute(
        select(func.count()).select_from(Player).where(
            Player.last_seen >= now - timedelta(minutes=10))
    ).scalar_one()
    scores_today = db.execute(
        select(func.count()).select_from(BestScore).where(
            BestScore.period == "today", BestScore.period_key == day)
    ).scalar_one()
    ch = service.ensure_challenge(db, now)
    db.commit()
    return {
        "total_players": int(total_players or 0), "registered_players": int(registered or 0),
        "players_active_today": int(players_today or 0), "runs_today": int(runs_today or 0),
        "players_online_10m": int(online or 0), "daily_board_entries": int(scores_today or 0),
        "challenge": {"day": ch.day_key, "progress": ch.progress, "goal": ch.goal},
        "server_time": iso(now),
    }


# ============================================================ 10. admin
class ClosePeriodIn(BaseModel):
    period: str
    key: str


class CloseSeasonIn(BaseModel):
    season_id: int


class CloseTournamentIn(BaseModel):
    kind: str


@app.post("/v1/admin/close-period", tags=["10. admin"], dependencies=[Depends(require_admin)])
def admin_close_period(body: ClosePeriodIn, db: Session = Depends(get_db)) -> dict:
    result = service.close_period(db, body.period, body.key)
    db.commit()
    return result


@app.post("/v1/admin/close-season", tags=["10. admin"], dependencies=[Depends(require_admin)])
def admin_close_season(body: CloseSeasonIn, db: Session = Depends(get_db)) -> dict:
    result = service.close_season(db, body.season_id)
    db.commit()
    return result


@app.post("/v1/admin/close-tournament", tags=["10. admin"], dependencies=[Depends(require_admin)])
def admin_close_tournament(body: CloseTournamentIn, db: Session = Depends(get_db)) -> dict:
    now = utcnow()
    t = service.ensure_tournament(db, body.kind, now)
    result = service.close_tournament(db, t.id)
    db.commit()
    return result


@app.post("/v1/admin/seed", tags=["10. admin"], dependencies=[Depends(require_admin)])
def admin_seed(db: Session = Depends(get_db)) -> dict:
    service.seed_definition_tables(db)
    db.commit()
    return {"ok": True, "achievements": len(rules.ACHIEVEMENTS), "quests": len(rules.QUESTS)}


@app.get("/v1/admin/overview", tags=["10. admin"], dependencies=[Depends(require_admin)])
def admin_overview(db: Session = Depends(get_db)) -> dict:
    def count(model) -> int:
        return int(db.execute(select(func.count()).select_from(model)).scalar_one() or 0)
    return {
        "players": count(Player), "runs": count(Run), "best_scores": count(BestScore),
        "achievements_unlocked": count(PlayerAchievement), "clans": count(Clan),
        "seasons": count(Season), "tournaments": count(Tournament),
        "archives": count(PeriodArchive), "champions": count(Champion),
    }


@app.exception_handler(HTTPException)
def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})
