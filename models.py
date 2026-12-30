"""Database schema — SQLAlchemy 2.0 declarative models.

Runs on SQLite (local dev / tests) and PostgreSQL (production, e.g. Neon free).
Every table is deliberately small: the whole service fits comfortably in the
Faable free plan (0.5 vCPU, 512 MB) and in a free Neon database.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import utcnow


class Base(DeclarativeBase):
    pass


class Player(Base):
    __tablename__ = "players"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    username: Mapped[str | None] = mapped_column(String(24), nullable=True)
    username_lower: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    pass_hash: Mapped[str | None] = mapped_column(String(160), nullable=True)
    salt: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_guest: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    xp: Mapped[int] = mapped_column(Integer, default=0)
    level: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(40), default="")
    country: Mapped[str] = mapped_column(String(2), default="")
    clan_id: Mapped[str | None] = mapped_column(String(24), nullable=True)
    progress: Mapped[str] = mapped_column(Text, default="{}")
    progress_version: Mapped[int] = mapped_column(Integer, default=0)
    progress_updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    stats: Mapped[str] = mapped_column(Text, default="{}")


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("player_id", "run_uuid", name="uq_run_player_uuid"),
        Index("ix_runs_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_uuid: Mapped[str] = mapped_column(String(40))
    player_id: Mapped[str] = mapped_column(String(24), ForeignKey("players.id"), index=True)
    mode: Mapped[str] = mapped_column(String(16), default="classic")
    world: Mapped[int] = mapped_column(Integer, default=1)
    level: Mapped[int] = mapped_column(Integer, default=1)
    score: Mapped[int] = mapped_column(Integer, default=0)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    stars: Mapped[int] = mapped_column(Integer, default=0)
    fish_eaten: Mapped[int] = mapped_column(Integer, default=0)
    max_combo: Mapped[float] = mapped_column(Float, default=0.0)
    lives_lost: Mapped[int] = mapped_column(Integer, default=0)
    finished_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(12), default="accepted")
    reason: Mapped[str] = mapped_column(String(80), default="")
    day_key: Mapped[str] = mapped_column(String(10), index=True)
    week_key: Mapped[str] = mapped_column(String(10), index=True)
    month_key: Mapped[str] = mapped_column(String(7), index=True)
    year_key: Mapped[str] = mapped_column(String(4), index=True)
    season_id: Mapped[int] = mapped_column(Integer, default=0, index=True)
    ip: Mapped[str] = mapped_column(String(48), default="")


class BestScore(Base):
    """The player's best score inside one competition period."""

    __tablename__ = "best_scores"
    __table_args__ = (
        UniqueConstraint("player_id", "period", "period_key", name="uq_best_player_period"),
        Index("ix_best_board", "period", "period_key", "score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    player_id: Mapped[str] = mapped_column(String(24), ForeignKey("players.id"))
    period: Mapped[str] = mapped_column(String(8))          # today|week|month|year|all
    period_key: Mapped[str] = mapped_column(String(12))
    score: Mapped[int] = mapped_column(Integer, default=0)
    run_id: Mapped[int] = mapped_column(Integer, default=0)
    achieved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    prev_rank: Mapped[int] = mapped_column(Integer, default=0)
    rank: Mapped[int] = mapped_column(Integer, default=0)


class PeriodArchive(Base):
    """A closed period: the frozen top list plus its champion."""

    __tablename__ = "period_archive"
    __table_args__ = (UniqueConstraint("period", "period_key", name="uq_archive_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    period: Mapped[str] = mapped_column(String(8))
    period_key: Mapped[str] = mapped_column(String(12))
    closed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    participants: Mapped[int] = mapped_column(Integer, default=0)
    winner_player_id: Mapped[str] = mapped_column(String(24), default="")
    winner_score: Mapped[int] = mapped_column(Integer, default=0)
    entries: Mapped[str] = mapped_column(Text, default="[]")


class AchievementDef(Base):
    __tablename__ = "achievement_defs"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name_key: Mapped[str] = mapped_column(String(48))
    tier: Mapped[str] = mapped_column(String(12), default="common")   # common|rare|legendary
    xp: Mapped[int] = mapped_column(Integer, default=50)
    title: Mapped[str] = mapped_column(String(40), default="")
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    metric: Mapped[str] = mapped_column(String(24), default="")
    target: Mapped[int] = mapped_column(Integer, default=0)


class PlayerAchievement(Base):
    __tablename__ = "player_achievements"
    __table_args__ = (UniqueConstraint("player_id", "code", name="uq_player_ach"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    player_id: Mapped[str] = mapped_column(String(24), index=True)
    code: Mapped[str] = mapped_column(String(32))
    unlocked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    run_id: Mapped[int] = mapped_column(Integer, default=0)


class QuestDef(Base):
    __tablename__ = "quest_defs"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), default="daily")      # daily|weekly
    metric: Mapped[str] = mapped_column(String(24), default="score")   # score|fish_eaten|games
    target: Mapped[int] = mapped_column(Integer, default=1000)
    xp: Mapped[int] = mapped_column(Integer, default=120)


class PlayerQuest(Base):
    __tablename__ = "player_quests"
    __table_args__ = (UniqueConstraint("player_id", "code", "period_key", name="uq_player_quest"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    player_id: Mapped[str] = mapped_column(String(24), index=True)
    code: Mapped[str] = mapped_column(String(32))
    period_key: Mapped[str] = mapped_column(String(12))
    progress: Mapped[int] = mapped_column(Integer, default=0)
    claimed: Mapped[bool] = mapped_column(Boolean, default=False)


class DailyReward(Base):
    __tablename__ = "daily_rewards"
    __table_args__ = (UniqueConstraint("player_id", "day_key", name="uq_daily_reward"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    player_id: Mapped[str] = mapped_column(String(24), index=True)
    day_key: Mapped[str] = mapped_column(String(10))
    streak: Mapped[int] = mapped_column(Integer, default=1)
    xp: Mapped[int] = mapped_column(Integer, default=50)
    claimed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RewardLog(Base):
    """Idempotency ledger: one row per (player, source, key) reward."""

    __tablename__ = "reward_log"
    __table_args__ = (UniqueConstraint("player_id", "source", "key", name="uq_reward_once"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    player_id: Mapped[str] = mapped_column(String(24), index=True)
    source: Mapped[str] = mapped_column(String(16))
    key: Mapped[str] = mapped_column(String(48))
    xp: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Friendship(Base):
    __tablename__ = "friendships"
    __table_args__ = (UniqueConstraint("low_id", "high_id", name="uq_friend_pair"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    low_id: Mapped[str] = mapped_column(String(24), index=True)
    high_id: Mapped[str] = mapped_column(String(24), index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending|accepted
    requested_by: Mapped[str] = mapped_column(String(24), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Clan(Base):
    __tablename__ = "clans"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    name: Mapped[str] = mapped_column(String(28), unique=True)
    name_lower: Mapped[str] = mapped_column(String(28), index=True)
    tag: Mapped[str] = mapped_column(String(6), default="")
    owner_id: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    score_total: Mapped[int] = mapped_column(Integer, default=0)
    members: Mapped[int] = mapped_column(Integer, default=1)


class ClanMember(Base):
    __tablename__ = "clan_members"

    player_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    clan_id: Mapped[str] = mapped_column(String(24), index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClanMatch(Base):
    __tablename__ = "clan_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clan_a: Mapped[str] = mapped_column(String(24))
    clan_b: Mapped[str] = mapped_column(String(24))
    score_a: Mapped[int] = mapped_column(Integer, default=0)
    score_b: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Season(Base):
    __tablename__ = "seasons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(40))
    key: Mapped[str] = mapped_column(String(12), unique=True)      # YYYY-MM
    starts_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ends_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class SeasonScore(Base):
    __tablename__ = "season_scores"
    __table_args__ = (UniqueConstraint("season_id", "player_id", name="uq_season_player"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    season_id: Mapped[int] = mapped_column(Integer, index=True)
    player_id: Mapped[str] = mapped_column(String(24), index=True)
    score: Mapped[int] = mapped_column(Integer, default=0)
    achieved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Tournament(Base):
    __tablename__ = "tournaments"
    __table_args__ = (UniqueConstraint("kind", "key", name="uq_tournament"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(8))     # daily|weekly
    key: Mapped[str] = mapped_column(String(12))
    starts_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ends_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    winner_player_id: Mapped[str] = mapped_column(String(24), default="")
    winner_score: Mapped[int] = mapped_column(Integer, default=0)


class TournamentScore(Base):
    __tablename__ = "tournament_scores"
    __table_args__ = (UniqueConstraint("tournament_id", "player_id", name="uq_tour_player"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tournament_id: Mapped[int] = mapped_column(Integer, index=True)
    player_id: Mapped[str] = mapped_column(String(24), index=True)
    score: Mapped[int] = mapped_column(Integer, default=0)
    achieved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Champion(Base):
    """Archive of every finished competition, for the 'hall of fame' screen."""

    __tablename__ = "champions"
    __table_args__ = (UniqueConstraint("kind", "key", name="uq_champion"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(12))    # month|year|season|tournament_daily|...
    key: Mapped[str] = mapped_column(String(12))
    player_id: Mapped[str] = mapped_column(String(24), default="")
    score: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Challenge(Base):
    """A shared goal the whole player base pushes forward together."""

    __tablename__ = "challenges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day_key: Mapped[str] = mapped_column(String(10), unique=True)
    code: Mapped[str] = mapped_column(String(24), default="fish_today")
    metric: Mapped[str] = mapped_column(String(24), default="fish_eaten")
    goal: Mapped[int] = mapped_column(Integer, default=50000)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    reward_xp: Mapped[int] = mapped_column(Integer, default=200)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class ChallengeContrib(Base):
    __tablename__ = "challenge_contrib"
    __table_args__ = (UniqueConstraint("challenge_id", "player_id", name="uq_challenge_player"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    challenge_id: Mapped[int] = mapped_column(Integer, index=True)
    player_id: Mapped[str] = mapped_column(String(24), index=True)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    claimed: Mapped[bool] = mapped_column(Boolean, default=False)
