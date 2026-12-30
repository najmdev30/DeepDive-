"""Game rules that the server owns: XP curve, achievements, quests, validation.

The client never decides any of this. It sends a raw run summary, the server
checks it against the rules below, and only then writes scores or rewards.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .config import settings, utcnow

# ------------------------------------------------------------------ XP / level
def xp_for_level(level: int) -> int:
    """Total XP needed to reach `level` (level 1 = 0 XP)."""
    if level <= 1:
        return 0
    return 100 * (level - 1) ** 2


def level_for_xp(xp: int) -> int:
    level = 1
    while xp_for_level(level + 1) <= xp:
        level += 1
    return level


TITLE_BANDS = (
    (50, "title_legend"),
    (40, "title_apex"),
    (30, "title_predator"),
    (20, "title_hunter"),
    (10, "title_diver"),
    (1, "title_rookie"),
)


def title_for_level(level: int) -> str:
    for min_level, code in TITLE_BANDS:
        if level >= min_level:
            return code
    return "title_rookie"


def xp_for_run(score: int, stars: int, fish_eaten: int, lives_lost: int) -> int:
    """Activity XP. Small enough that levelling still takes real play."""
    xp = int(score / 12) + 8 * int(fish_eaten) + 30 * int(stars)
    if lives_lost == 0:
        xp += 25
    return max(0, min(xp, 900))


# --------------------------------------------------------------- achievements
# metric is read from the player's aggregated stats after a run is accepted.
ACHIEVEMENTS: list[dict] = [
    {"code": "first_dive",   "name_key": "ach_first_dive",   "tier": "common",    "xp": 50,   "metric": "games",         "target": 1,     "title": ""},
    {"code": "fish_25",      "name_key": "ach_fish_25",      "tier": "common",    "xp": 60,   "metric": "fish",          "target": 25,    "title": ""},
    {"code": "fish_100",     "name_key": "ach_fish_100",     "tier": "common",    "xp": 120,  "metric": "fish",          "target": 100,   "title": ""},
    {"code": "fish_500",     "name_key": "ach_fish_500",     "tier": "rare",      "xp": 250,  "metric": "fish",          "target": 500,   "title": ""},
    {"code": "fish_2000",    "name_key": "ach_fish_2000",    "tier": "rare",      "xp": 500,  "metric": "fish",          "target": 2000,  "title": "title_glutton"},
    {"code": "fish_10000",   "name_key": "ach_fish_10000",   "tier": "legendary", "xp": 1500, "metric": "fish",          "target": 10000, "title": "title_ocean_maw"},
    {"code": "score_1k",     "name_key": "ach_score_1k",     "tier": "common",    "xp": 70,   "metric": "best",          "target": 1000,  "title": ""},
    {"code": "score_5k",     "name_key": "ach_score_5k",     "tier": "common",    "xp": 150,  "metric": "best",          "target": 5000,  "title": ""},
    {"code": "score_15k",    "name_key": "ach_score_15k",    "tier": "rare",      "xp": 400,  "metric": "best",          "target": 15000, "title": ""},
    {"code": "score_50k",    "name_key": "ach_score_50k",    "tier": "legendary", "xp": 1200, "metric": "best",          "target": 50000, "title": "title_storm"},
    {"code": "combo_3",      "name_key": "ach_combo_3",      "tier": "common",    "xp": 80,   "metric": "combo_x100",    "target": 300,   "title": ""},
    {"code": "combo_5",      "name_key": "ach_combo_5",      "tier": "rare",      "xp": 300,  "metric": "combo_x100",    "target": 500,   "title": "title_combo_king"},
    {"code": "perfect_1",    "name_key": "ach_perfect_1",    "tier": "rare",      "xp": 200,  "metric": "perfect_runs",  "target": 1,     "title": ""},
    {"code": "perfect_10",   "name_key": "ach_perfect_10",   "tier": "legendary", "xp": 900,  "metric": "perfect_runs",  "target": 10,    "title": "title_untouchable"},
    {"code": "stars_15",     "name_key": "ach_stars_15",     "tier": "common",    "xp": 180,  "metric": "stars",         "target": 15,    "title": ""},
    {"code": "stars_60",     "name_key": "ach_stars_60",     "tier": "rare",      "xp": 450,  "metric": "stars",         "target": 60,    "title": "title_star_collector"},
    {"code": "level_5",      "name_key": "ach_level_5",      "tier": "common",    "xp": 100,  "metric": "level",         "target": 5,     "title": ""},
    {"code": "level_10",     "name_key": "ach_level_10",     "tier": "rare",      "xp": 300,  "metric": "level",         "target": 10,    "title": ""},
    {"code": "level_25",     "name_key": "ach_level_25",     "tier": "legendary", "xp": 1000, "metric": "level",         "target": 25,    "title": "title_deep_lord"},
    {"code": "world1_clear", "name_key": "ach_world1_clear", "tier": "rare",      "xp": 350,  "metric": "worlds_cleared", "target": 1,    "title": ""},
    {"code": "daily_7",      "name_key": "ach_daily_7",      "tier": "rare",      "xp": 260,  "metric": "daily_streak",  "target": 7,     "title": "title_loyal"},
    {"code": "boss_slayer",  "name_key": "ach_boss_slayer",  "tier": "rare",      "xp": 320,  "metric": "bosses",        "target": 1,     "title": ""},
    {"code": "rank_1",       "name_key": "ach_rank_1",       "tier": "legendary", "xp": 800,  "metric": "rank1_count",   "target": 1,     "title": "title_champion"},
    {"code": "challenge_hero", "name_key": "ach_challenge_hero", "tier": "rare",  "xp": 240,  "metric": "challenges",    "target": 1,     "title": ""},
]

# --------------------------------------------------------------- daily quests
QUESTS: list[dict] = [
    {"code": "q_daily_score", "kind": "daily",  "metric": "score",      "target": 3000,  "xp": 120},
    {"code": "q_daily_fish",  "kind": "daily",  "metric": "fish_eaten", "target": 60,    "xp": 100},
    {"code": "q_daily_games", "kind": "daily",  "metric": "games",      "target": 3,     "xp": 80},
    {"code": "q_week_score",  "kind": "weekly", "metric": "score",      "target": 25000, "xp": 400},
    {"code": "q_week_fish",   "kind": "weekly", "metric": "fish_eaten", "target": 400,   "xp": 350},
    {"code": "q_week_perfect", "kind": "weekly", "metric": "perfect",   "target": 3,     "xp": 450},
]

DAILY_REWARD_XP = 60
DAILY_REWARD_STREAK_BONUS = 25
CHALLENGE_DAILY_GOAL = 20000          # fish eaten by everyone together
CHALLENGE_DAILY_XP = 220


# ------------------------------------------------------------------ validation
class RunPayload:
    __slots__ = ("run_uuid", "mode", "world", "level", "score", "duration", "stars",
                 "fish_eaten", "max_combo", "lives_lost", "finished_at", "boss_defeated")


def score_cap(duration: float) -> int:
    return int(settings.max_score_per_second * max(duration, 1.0)) + 500


def validate_run(p: RunPayload, now: datetime | None = None) -> tuple[bool, str]:
    """Server-side sanity check. Rejects impossible or replayed runs."""
    now = now or utcnow()
    if not p.run_uuid or len(p.run_uuid) < 8 or len(p.run_uuid) > 40:
        return False, "bad_run_uuid"
    if p.mode not in ("classic", "endless", "boss"):
        return False, "bad_mode"
    if not (1 <= int(p.world) <= 10) or not (1 <= int(p.level) <= 10):
        return False, "bad_level"
    if not (settings.min_duration <= float(p.duration) <= settings.max_duration):
        return False, "bad_duration"
    if p.score < 0 or p.score > settings.max_score_abs:
        return False, "bad_score"
    if p.score > score_cap(float(p.duration)):
        return False, "score_too_high_for_duration"
    if p.fish_eaten < 0 or p.fish_eaten > float(p.duration) * 4 + 20:
        return False, "fish_too_high_for_duration"
    if not (0 <= int(p.stars) <= 3):
        return False, "bad_stars"
    if not (0.0 <= float(p.max_combo) <= 20.0):
        return False, "bad_combo"
    if not (0 <= int(p.lives_lost) <= 9):
        return False, "bad_lives"
    if isinstance(p.finished_at, datetime):
        delta = abs((now - p.finished_at).total_seconds())
        if delta > settings.run_max_age_hours * 3600:
            return False, "run_too_old"
    return True, "ok"


# ------------------------------------------------------- achievement checking
def stats_metric(stats: dict, metric: str, player_level: int) -> float:
    if metric == "level":
        return float(player_level)
    if metric == "combo_x100":
        return float(stats.get("max_combo", 0.0)) * 100.0
    return float(stats.get(metric, 0))


def newly_unlocked(stats: dict, level: int, owned: set[str]) -> list[dict]:
    """Achievements whose target is met now and that the player does not own yet."""
    out: list[dict] = []
    for ach in ACHIEVEMENTS:
        if ach["code"] in owned:
            continue
        if stats_metric(stats, ach["metric"], level) >= float(ach["target"]):
            out.append(ach)
    return out


def quest_period_key(kind: str, now: datetime) -> str:
    from .periods import day_key, week_key
    return day_key(now) if kind == "daily" else week_key(now)


def next_day(now: datetime) -> datetime:
    return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
