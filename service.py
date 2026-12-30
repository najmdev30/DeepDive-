"""Business logic: runs, scores, XP, achievements, quests, boards, seasons.

Everything that can change a player's numbers lives here and runs on the server.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import periods, rules
from .config import settings, utcnow
from .models import (
    AchievementDef, BestScore, Challenge, ChallengeContrib, Champion, Clan, ClanMember,
    DailyReward, Friendship, PeriodArchive, Player, PlayerAchievement, PlayerQuest, QuestDef,
    RewardLog, Run, Season, SeasonScore, Tournament, TournamentScore,
)

PERIODS = periods.PERIODS


# --------------------------------------------------------------------- players
def default_stats() -> dict:
    return {
        "games": 0, "best": 0, "fish": 0, "stars": 0, "max_combo": 0.0,
        "perfect_runs": 0, "bosses": 0, "worlds_cleared": 0, "levels_done": 0,
        "daily_streak": 0, "rank1_count": 0, "challenges": 0, "playtime": 0.0,
    }


def load_stats(player: Player) -> dict:
    try:
        data = json.loads(player.stats or "{}")
    except json.JSONDecodeError:
        data = {}
    merged = default_stats()
    merged.update({k: v for k, v in data.items() if k in merged})
    return merged


def save_stats(player: Player, stats: dict) -> None:
    player.stats = json.dumps(stats, separators=(",", ":"))


def load_progress(player: Player) -> dict:
    try:
        return json.loads(player.progress or "{}")
    except json.JSONDecodeError:
        return {}


def apply_level(player: Player) -> tuple[int, int]:
    """Recompute level/title from XP. Returns (old_level, new_level)."""
    old = player.level
    level = rules.level_for_xp(player.xp)
    player.level = level
    auto_title = rules.title_for_level(level)
    if player.title in ("", None) or player.title.startswith("title_") and player.title in {
        t for _, t in rules.TITLE_BANDS
    }:
        player.title = auto_title
    return old, level


def grant_xp(db: Session, player: Player, amount: int, source: str, key: str) -> int:
    """Idempotent XP grant. Returns the XP actually added (0 when already granted)."""
    if amount <= 0:
        return 0
    try:
        with db.begin_nested():          # savepoint: a duplicate must not kill the run
            db.add(RewardLog(player_id=player.id, source=source, key=key[:48], xp=amount))
    except IntegrityError:
        return 0
    player.xp += amount
    apply_level(player)
    return amount


def already_granted(db: Session, player_id: str, source: str, key: str) -> bool:
    row = db.execute(
        select(RewardLog.id).where(
            RewardLog.player_id == player_id,
            RewardLog.source == source,
            RewardLog.key == key[:48],
        )
    ).first()
    return row is not None


# ----------------------------------------------------------------- leaderboard
def board_rows(db: Session, period: str, key: str, limit: int = 100, offset: int = 0,
               only_ids: list[str] | None = None):
    q = (
        select(BestScore, Player)
        .join(Player, Player.id == BestScore.player_id)
        .where(BestScore.period == period, BestScore.period_key == key, BestScore.score > 0)
        .order_by(BestScore.score.desc(), BestScore.id.asc())
        .limit(limit)
        .offset(offset)
    )
    if only_ids is not None:
        if not only_ids:
            return []
        q = q.where(BestScore.player_id.in_(only_ids))
    return db.execute(q).all()


def row_and_rank(db: Session, period: str, key: str, player_id: str) -> tuple[BestScore | None, int, int, int]:
    """(row, rank, participants, gap_to_next) for one player in one board."""
    row = db.execute(
        select(BestScore).where(
            BestScore.period == period, BestScore.period_key == key,
            BestScore.player_id == player_id,
        )
    ).scalar_one_or_none()
    participants = db.execute(
        select(func.count()).select_from(BestScore).where(
            BestScore.period == period, BestScore.period_key == key, BestScore.score > 0
        )
    ).scalar_one()
    if row is None or row.score <= 0:
        return None, 0, int(participants or 0), 0
    better = or_(
        BestScore.score > row.score,
        and_(BestScore.score == row.score, BestScore.id < row.id),
    )
    rank = db.execute(
        select(func.count()).select_from(BestScore).where(
            BestScore.period == period, BestScore.period_key == key, better
        )
    ).scalar_one() + 1
    above = db.execute(
        select(func.min(BestScore.score)).where(
            BestScore.period == period, BestScore.period_key == key, better
        )
    ).scalar_one()
    gap = int(above - row.score) if above is not None else 0
    return row, int(rank), int(participants or 0), gap


def serialize_entry(rank: int, bs: BestScore, p: Player) -> dict:
    return {
        "rank": rank,
        "player_id": p.id,
        "username": p.username or "Guest",
        "is_guest": bool(p.is_guest),
        "level": p.level,
        "title": p.title,
        "country": p.country,
        "score": bs.score,
        "clan_id": p.clan_id,
    }


def leaderboard(db: Session, period: str, key: str, viewer: Player | None = None,
                limit: int = 100, offset: int = 0) -> dict:
    rows = board_rows(db, period, key, limit=limit, offset=offset)
    entries = [serialize_entry(offset + i + 1, bs, p) for i, (bs, p) in enumerate(rows)]
    me_block = None
    if viewer is not None:
        row, rank, participants, gap = row_and_rank(db, period, key, viewer.id)
        delta = 0
        if row is not None and row.prev_rank > 0 and rank > 0:
            delta = row.prev_rank - rank
        me_block = {
            "player_id": viewer.id,
            "username": viewer.username or "Guest",
            "level": viewer.level,
            "score": row.score if row is not None else 0,
            "rank": rank,
            "participants": participants,
            "gap_to_above": gap,
            "rank_delta": delta,
        }
    participants = me_block["participants"] if me_block else db.execute(
        select(func.count()).select_from(BestScore).where(
            BestScore.period == period, BestScore.period_key == key, BestScore.score > 0
        )
    ).scalar_one()
    return {
        "period": period,
        "key": key,
        "participants": int(participants or 0),
        "entries": entries,
        "me": me_block,
    }


def update_best(db: Session, player: Player, run: Run, now: datetime) -> dict[str, dict]:
    """Update the five personal boards. Returns {period: {rank, delta, gap, score}}."""
    keys = periods.keys_for(now)
    out: dict[str, dict] = {}
    for period in PERIODS:
        pkey = keys[period]
        row = db.execute(
            select(BestScore).where(
                BestScore.player_id == player.id,
                BestScore.period == period,
                BestScore.period_key == pkey,
            )
        ).scalar_one_or_none()
        if row is None:
            row = BestScore(player_id=player.id, period=period, period_key=pkey,
                            score=run.score, run_id=run.id, achieved_at=now, prev_rank=0)
            db.add(row)
            db.flush()
        elif run.score > row.score:
            row.prev_rank = row.rank
            row.score = run.score
            row.run_id = run.id
            row.achieved_at = now
            db.flush()
        else:
            # still record a rank for the delta display
            pass
        _, rank, _participants, gap = row_and_rank(db, period, pkey, player.id)
        row.rank = rank
        out[period] = {"score": row.score, "rank": rank, "gap": gap,
                       "delta": (row.prev_rank - rank) if row.prev_rank else 0,
                       "key": pkey}
    db.flush()
    return out


# ------------------------------------------------------- seasons & tournaments
def ensure_season(db: Session, now: datetime) -> Season:
    key = periods.month_key(now)
    season = db.execute(select(Season).where(Season.key == key)).scalar_one_or_none()
    if season is None:
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = (start + timedelta(days=32)).replace(day=1)
        season = Season(name="Season " + key, key=key, starts_at=start, ends_at=end, active=True)
        db.add(season)
        db.flush()
    return season


def ensure_tournament(db: Session, kind: str, now: datetime) -> Tournament:
    key = periods.day_key(now) if kind == "daily" else periods.week_key(now)
    t = db.execute(
        select(Tournament).where(Tournament.kind == kind, Tournament.key == key)
    ).scalar_one_or_none()
    if t is None:
        start, end = periods.period_bounds("today" if kind == "daily" else "week", now)
        t = Tournament(kind=kind, key=key, starts_at=start, ends_at=end)
        db.add(t)
        db.flush()
    return t


def update_competitions(db: Session, player: Player, run: Run, now: datetime) -> Season:
    season = ensure_season(db, now)
    row = db.execute(
        select(SeasonScore).where(SeasonScore.season_id == season.id,
                                SeasonScore.player_id == player.id)
    ).scalar_one_or_none()
    if row is None:
        db.add(SeasonScore(season_id=season.id, player_id=player.id, score=run.score, achieved_at=now))
    elif run.score > row.score:
        row.score = run.score
        row.achieved_at = now
    for kind in ("daily", "weekly"):
        t = ensure_tournament(db, kind, now)
        trow = db.execute(
            select(TournamentScore).where(TournamentScore.tournament_id == t.id,
                                          TournamentScore.player_id == player.id)
        ).scalar_one_or_none()
        if trow is None:
            db.add(TournamentScore(tournament_id=t.id, player_id=player.id,
                                   score=run.score, achieved_at=now))
        elif run.score > trow.score:
            trow.score = run.score
            trow.achieved_at = now
    db.flush()
    return season


# --------------------------------------------------------- global challenge
def ensure_challenge(db: Session, now: datetime) -> Challenge:
    key = periods.day_key(now)
    ch = db.execute(select(Challenge).where(Challenge.day_key == key)).scalar_one_or_none()
    if ch is None:
        ch = Challenge(day_key=key, code="fish_together", metric="fish_eaten",
                       goal=rules.CHALLENGE_DAILY_GOAL, reward_xp=rules.CHALLENGE_DAILY_XP)
        db.add(ch)
        db.flush()
    return ch


def contribute_challenge(db: Session, player: Player, run: Run, now: datetime) -> Challenge:
    ch = ensure_challenge(db, now)
    amount = max(0, int(run.fish_eaten))
    ch.progress += amount
    contrib = db.execute(
        select(ChallengeContrib).where(ChallengeContrib.challenge_id == ch.id,
                                       ChallengeContrib.player_id == player.id)
    ).scalar_one_or_none()
    if contrib is None:
        db.add(ChallengeContrib(challenge_id=ch.id, player_id=player.id, amount=amount))
    else:
        contrib.amount += amount
    if ch.completed_at is None and ch.progress >= ch.goal:
        ch.completed_at = now
    db.flush()
    return ch


# ---------------------------------------------------------------- achievements
def seed_definition_tables(db: Session) -> None:
    for ach in rules.ACHIEVEMENTS:
        row = db.get(AchievementDef, ach["code"])
        if row is None:
            db.add(AchievementDef(
                code=ach["code"], name_key=ach["name_key"], tier=ach["tier"],
                xp=ach["xp"], title=ach.get("title", ""), metric=ach["metric"],
                target=ach["target"], hidden=False,
            ))
        else:
            row.name_key = ach["name_key"]
            row.tier = ach["tier"]
            row.xp = ach["xp"]
            row.title = ach.get("title", "")
            row.metric = ach["metric"]
            row.target = ach["target"]
    for q in rules.QUESTS:
        row = db.get(QuestDef, q["code"])
        if row is None:
            db.add(QuestDef(code=q["code"], kind=q["kind"], metric=q["metric"],
                            target=q["target"], xp=q["xp"]))
        else:
            row.kind, row.metric = q["kind"], q["metric"]
            row.target, row.xp = q["target"], q["xp"]
    db.flush()


def owned_achievements(db: Session, player_id: str) -> set[str]:
    rows = db.execute(
        select(PlayerAchievement.code).where(PlayerAchievement.player_id == player_id)
    ).scalars().all()
    return set(rows)


def unlock_achievements(db: Session, player: Player, stats: dict, run_id: int) -> list[dict]:
    owned = owned_achievements(db, player.id)
    fresh = rules.newly_unlocked(stats, player.level, owned)
    unlocked: list[dict] = []
    for ach in fresh:
        try:
            with db.begin_nested():
                db.add(PlayerAchievement(player_id=player.id, code=ach["code"], run_id=run_id))
        except IntegrityError:
            continue
        xp = grant_xp(db, player, int(ach["xp"]), "ach", ach["code"])
        if ach.get("title"):
            player.title = ach["title"]
        unlocked.append({"code": ach["code"], "name_key": ach["name_key"],
                         "tier": ach["tier"], "xp": xp, "title": ach.get("title", "")})
    return unlocked


# --------------------------------------------------------------------- quests
def ensure_quest_rows(db: Session, player: Player, now: datetime) -> list[dict]:
    out: list[dict] = []
    for q in rules.QUESTS:
        pkey = rules.quest_period_key(q["kind"], now)
        row = db.execute(
            select(PlayerQuest).where(PlayerQuest.player_id == player.id,
                                      PlayerQuest.code == q["code"],
                                      PlayerQuest.period_key == pkey)
        ).scalar_one_or_none()
        if row is None:
            row = PlayerQuest(player_id=player.id, code=q["code"], period_key=pkey, progress=0)
            db.add(row)
            db.flush()
        out.append({
            "code": q["code"], "kind": q["kind"], "metric": q["metric"],
            "target": q["target"], "xp": q["xp"], "progress": min(row.progress, q["target"]),
            "claimed": bool(row.claimed), "period_key": pkey,
            "done": row.progress >= q["target"],
        })
    return out


def advance_quests(db: Session, player: Player, run: Run, now: datetime) -> None:
    for q in rules.QUESTS:
        pkey = rules.quest_period_key(q["kind"], now)
        row = db.execute(
            select(PlayerQuest).where(PlayerQuest.player_id == player.id,
                                      PlayerQuest.code == q["code"],
                                      PlayerQuest.period_key == pkey)
        ).scalar_one_or_none()
        if row is None:
            row = PlayerQuest(player_id=player.id, code=q["code"], period_key=pkey, progress=0)
            db.add(row)
            db.flush()
        if row.claimed:
            continue
        if q["metric"] == "score":
            row.progress = max(row.progress, int(run.score))
        elif q["metric"] == "fish_eaten":
            row.progress += int(run.fish_eaten)
        elif q["metric"] == "games":
            row.progress += 1
        elif q["metric"] == "perfect":
            if int(run.lives_lost) == 0:
                row.progress += 1
    db.flush()


# ------------------------------------------------------------------ daily gift
def claim_daily(db: Session, player: Player, now: datetime) -> dict:
    key = periods.day_key(now)
    existing = db.execute(
        select(DailyReward).where(DailyReward.player_id == player.id, DailyReward.day_key == key)
    ).scalar_one_or_none()
    if existing is not None:
        return {"claimed": False, "reason": "already_claimed", "xp": 0, "streak": existing.streak}
    yesterday = periods.day_key(now - timedelta(days=1))
    prev = db.execute(
        select(DailyReward).where(DailyReward.player_id == player.id,
                                  DailyReward.day_key == yesterday)
    ).scalar_one_or_none()
    streak = (prev.streak + 1) if prev is not None else 1
    xp = rules.DAILY_REWARD_XP + min(streak, 7) * rules.DAILY_REWARD_STREAK_BONUS
    db.add(DailyReward(player_id=player.id, day_key=key, streak=streak, xp=xp))
    db.flush()
    grant_xp(db, player, xp, "daily", key)
    stats = load_stats(player)
    stats["daily_streak"] = max(int(stats.get("daily_streak", 0)), streak)
    save_stats(player, stats)
    return {"claimed": True, "xp": xp, "streak": streak}


# --------------------------------------------------------------- run pipeline
def submit_run(db: Session, player: Player, payload: rules.RunPayload, ip: str) -> dict:
    now = utcnow()
    # --- idempotency: the same run_uuid is never counted twice
    dup = db.execute(
        select(Run).where(Run.player_id == player.id, Run.run_uuid == payload.run_uuid)
    ).scalar_one_or_none()
    if dup is not None:
        return {
            "accepted": dup.status == "accepted", "duplicate": True,
            "reason": dup.reason or "duplicate_run", "score": dup.score,
            "xp": 0, "level": player.level, "achievements": [], "boards": {},
            "challenge": None,
        }

    ok, reason = rules.validate_run(payload, now)
    keys = periods.keys_for(now)
    season = ensure_season(db, now)
    run = Run(
        run_uuid=payload.run_uuid, player_id=player.id, mode=payload.mode,
        world=int(payload.world), level=int(payload.level), score=int(payload.score),
        duration=float(payload.duration), stars=int(payload.stars),
        fish_eaten=int(payload.fish_eaten), max_combo=float(payload.max_combo),
        lives_lost=int(payload.lives_lost),
        finished_at=payload.finished_at if isinstance(payload.finished_at, datetime) else now,
        created_at=now, status="accepted" if ok else "rejected", reason=reason, ip=ip[:46],
        day_key=keys["today"], week_key=keys["week"], month_key=keys["month"],
        year_key=keys["year"], season_id=season.id,
    )
    db.add(run)
    db.flush()
    if not ok:
        db.flush()
        return {"accepted": False, "duplicate": False, "reason": reason, "score": run.score,
                "xp": 0, "level": player.level, "achievements": [], "boards": {},
                "challenge": None}

    # --- stats
    stats = load_stats(player)
    stats["games"] = int(stats.get("games", 0)) + 1
    stats["best"] = max(int(stats.get("best", 0)), run.score)
    stats["fish"] = int(stats.get("fish", 0)) + run.fish_eaten
    stats["stars"] = int(stats.get("stars", 0)) + run.stars
    stats["max_combo"] = max(float(stats.get("max_combo", 0.0)), run.max_combo)
    stats["playtime"] = float(stats.get("playtime", 0.0)) + run.duration
    if run.lives_lost == 0:
        stats["perfect_runs"] = int(stats.get("perfect_runs", 0)) + 1
    if payload.boss_defeated:
        stats["bosses"] = int(stats.get("bosses", 0)) + 1
    if run.level == 10 and run.stars > 0:
        stats["levels_done"] = int(stats.get("levels_done", 0)) + 1
        if run.world == 1:
            stats["worlds_cleared"] = max(int(stats.get("worlds_cleared", 0)), 1)

    # --- boards
    boards = update_best(db, player, run, now)
    update_competitions(db, player, run, now)
    ch = contribute_challenge(db, player, run, now)
    if any(b.get("rank") == 1 for b in boards.values()):
        stats["rank1_count"] = int(stats.get("rank1_count", 0)) + 1
    save_stats(player, stats)

    # --- quests
    advance_quests(db, player, run, now)

    # --- XP (idempotent per run)
    base_xp = rules.xp_for_run(run.score, run.stars, run.fish_eaten, run.lives_lost)
    xp_gain = grant_xp(db, player, base_xp, "run", run.run_uuid)

    # --- achievements (may add more XP and change the level)
    unlocked = unlock_achievements(db, player, stats, run.id)
    save_stats(player, stats)

    player.last_seen = now
    db.flush()
    return {
        "accepted": True, "duplicate": False, "reason": "ok",
        "run_id": run.id, "score": run.score, "xp": xp_gain,
        "xp_total": player.xp, "level": player.level, "title": player.title,
        "achievements": unlocked, "boards": boards,
        "challenge": {
            "code": ch.code, "progress": ch.progress, "goal": ch.goal,
            "completed": ch.completed_at is not None, "reward_xp": ch.reward_xp,
        },
        "stats": stats,
    }


# ------------------------------------------------------------------- archiving
def close_period(db: Session, period: str, key: str, now: datetime | None = None) -> dict:
    now = now or utcnow()
    rows = board_rows(db, period, key, limit=settings.leaderboard_size)
    entries = [serialize_entry(i + 1, bs, p) for i, (bs, p) in enumerate(rows)]
    participants = len(entries)
    winner_id = entries[0]["player_id"] if entries else ""
    winner_score = entries[0]["score"] if entries else 0
    existing = db.execute(
        select(PeriodArchive).where(PeriodArchive.period == period, PeriodArchive.period_key == key)
    ).scalar_one_or_none()
    if existing is None:
        db.add(PeriodArchive(period=period, period_key=key, closed_at=now,
                             participants=participants, winner_player_id=winner_id,
                             winner_score=winner_score, entries=json.dumps(entries)))
    else:
        existing.participants = participants
        existing.winner_player_id = winner_id
        existing.winner_score = winner_score
        existing.entries = json.dumps(entries)
    if winner_id:
        _record_champion(db, "month" if period == "month" else period, key, winner_id, winner_score)
    db.flush()
    return {"period": period, "key": key, "participants": participants,
            "winner": winner_id, "winner_score": winner_score}


def _record_champion(db: Session, kind: str, key: str, player_id: str, score: int) -> None:
    existing = db.execute(
        select(Champion).where(Champion.kind == kind, Champion.key == key)
    ).scalar_one_or_none()
    if existing is None:
        db.add(Champion(kind=kind, key=key, player_id=player_id, score=score))


def close_season(db: Session, season_id: int, now: datetime | None = None) -> dict:
    now = now or utcnow()
    season = db.get(Season, season_id)
    if season is None:
        return {"ok": False, "reason": "no_season"}
    rows = db.execute(
        select(SeasonScore, Player).join(Player, Player.id == SeasonScore.player_id)
        .where(SeasonScore.season_id == season_id, SeasonScore.score > 0)
        .order_by(SeasonScore.score.desc(), SeasonScore.achieved_at.asc())
        .limit(settings.leaderboard_size)
    ).all()
    if rows:
        best_bs, best_p = rows[0]
        _record_champion(db, "season", season.key, best_p.id, best_bs.score)
    season.active = False
    db.flush()
    return {"ok": True, "season": season.key, "champions": len(rows)}


def close_tournament(db: Session, tournament_id: int) -> dict:
    t = db.get(Tournament, tournament_id)
    if t is None:
        return {"ok": False, "reason": "no_tournament"}
    best = db.execute(
        select(TournamentScore).where(TournamentScore.tournament_id == t.id,
                                      TournamentScore.score > 0)
        .order_by(TournamentScore.score.desc(), TournamentScore.achieved_at.asc())
    ).scalars().first()
    if best is not None:
        t.winner_player_id = best.player_id
        t.winner_score = best.score
        _record_champion(db, "tournament_" + t.kind, t.key, best.player_id, best.score)
    t.closed = True
    db.flush()
    return {"ok": True, "kind": t.kind, "key": t.key,
            "winner": t.winner_player_id, "score": t.winner_score}
