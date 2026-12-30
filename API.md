# DeepDive Online — API reference (v1)

Base URL: `https://<your-app>.faable.run` (local dev: `http://127.0.0.1:8000`)
Interactive docs: `/docs` · OpenAPI JSON: `/openapi.json` · Health: `/health`

Every response is JSON. Errors use the shape `{"error": {"code": "...", "hint": "..."}}`
and a matching HTTP status (`400`, `401`, `403`, `404`, `409`, `429`).

---

## Authentication

The client never holds a secret. It creates a **guest** (or registers / logs in)
and receives a per-device JWT that says only *who* it is:

| Step | Call | Result |
|---|---|---|
| first launch | `POST /v1/players/guest` | `{token, player}` — a real account with a fixed `player_id` |
| later launches | send `Authorization: Bearer <token>` | 30-day token, refreshed by logging in again |
| optional | `POST /v1/players/register` (with the guest token) | upgrades in place: same `player_id`, XP, medals, history |
| other device | `POST /v1/auth/login` | new token for the same account (cross-device sync) |

A token grants **no** ability to write scores or ranks. The only thing a token
can submit is a *run summary*, and the server validates it (see §Runs).

---

## 1. Accounts

### `POST /v1/players/guest`
```json
{"device_id": "optional-device-id"}
→ 200 {"token": "eyJ...", "player": {...}}
```

### `POST /v1/players/register`
```json
{"username": "Nadia", "password": "hunter2!", "guest_token": "eyJ..."}
→ 200 {"token": "...", "player": {...}, "upgraded_guest": true}
```
Rules: username 3–16 chars (`A-Z a-z 0-9 _` + Arabic letters), unique
case-insensitively, no reserved words; password ≥ 6 chars (PBKDF2-SHA256,
150 000 rounds, per-user salt). `409 username_taken`, `400 bad_username`,
`400 password_too_short`.

### `POST /v1/auth/login`
```json
{"username": "nadia", "password": "hunter2!"}
→ 200 {"token": "...", "player": {...}}     // 401 bad_credentials
```

### `GET /v1/me`  *(auth)*
Full profile: `player_id`, `username`, `is_guest`, `level`, `xp`,
`xp_into_level`, `xp_for_next`, `title`, `clan_id`, `progress_version`,
`stats{games,best,fish,stars,max_combo,perfect_runs,bosses,...}`,
`achievements_unlocked`, `achievements_total`, `friends`, `clan`,
and `boards{today,week,month,year,all}` = `{key,score,rank,participants,gap_to_above,delta}`.

### `PATCH /v1/me`  *(auth)* — progress sync / rename
```json
{"progress": {"w1l1": {"stars": 3, "score": 4200}}, "progress_version": 7,
 "username": "Nadia", "country": "EG", "title": "title_hunter"}
→ 200 {..., "progress": {...}, "conflict": false}
```
**Conflict handling:** the client sends the version it holds. If the server
already has a newer version, nothing is overwritten and `conflict: true` is
returned together with the server state, so a stale phone cannot erase progress.

### `GET /v1/players/{player_id}` — public profile (no auth)
### `GET /v1/players/search?q=na&limit=20` — name search (prefix, ≥2 chars)

---

## 2. Leaderboards

### `GET /v1/leaderboards/{period}?limit=100&offset=0&key=`
`period` ∈ `today | week | month | year | all` (keys are UTC:
`2026-12-29`, `2026-W53`, `2026-12`, `2026`, `all`).

```json
{
  "period": "today", "key": "2026-12-29", "participants": 5,
  "entries": [{"rank":1,"player_id":"p_...","username":"Nadia","level":5,
               "title":"title_diver","country":"EG","score":1400,"clan_id":null}],
  "me": {"player_id":"p_...","rank":2,"score":1400,"participants":5,
         "gap_to_above":100,"rank_delta":1},
  "archived": false
}
```
* top `limit` (max 100) with exact ranks,
* `me.rank` is the player's real rank **even outside the top 100**,
* `me.gap_to_above` = points needed to reach the player directly above,
* `me.rank_delta` = places gained (+ up) or lost (− down) on the last result,
* `participants` = players who scored in that period,
* after a period is closed: `archived: true` + `archive_winner`.

Related:
* `GET /v1/leaderboards/friends/list?period=week` *(auth)* — friends + you only.
* `GET /v1/leaderboards/rivals/list?period=today&span=5` *(auth)* — the players
  ranked just around you (`my_rank`, nearest above and below).
* `GET /v1/leaderboards/archive/{period}/{key}` — the frozen top 100 of a closed period.
* `GET /v1/history/hall-of-fame` — champions archive + all-time top 100.

---

## 3. Runs — the only way a score can exist

### `POST /v1/runs`  *(auth, rate-limited)*
```json
{
  "run_uuid": "17287451234561234",   // client-generated, unique per run
  "mode": "classic", "world": 1, "level": 3,
  "score": 1400, "duration": 52.4, "stars": 2,
  "fish_eaten": 18, "max_combo": 4.5, "lives_lost": 1,
  "boss_defeated": false,
  "finished_at": 1767225600.0        // unix seconds
}
```
Accepted:
```json
{"accepted": true, "duplicate": false, "score": 1400, "xp": 320, "level": 3,
 "title": "title_diver", "achievements": [{"code":"first_dive","xp":50,...}],
 "boards": {"today":{"score":1400,"rank":1,"gap":0,"delta":0,"key":"2026-12-29"}, ...},
 "challenge": {"code":"fish_together","progress":114,"goal":20000,"completed":false},
 "stats": {...}}
```
Re-sending the same `run_uuid` returns `duplicate: true` and changes nothing —
this is what makes offline flushing safe.

Rejected (`accepted: false` + reason, nothing is written to any board):

| reason | meaning |
|---|---|
| `score_too_high_for_duration` | score > 320 × seconds + 500 |
| `bad_score` | negative or > 400 000 |
| `bad_duration` | outside 10 s – 1200 s |
| `fish_too_high_for_duration` | more than 4 fish per second |
| `run_too_old` | `finished_at` more than 48 h away from server time |
| `bad_level` / `bad_stars` / `bad_combo` / `bad_lives` / `bad_mode` / `bad_run_uuid` | malformed |

`GET /v1/me/runs?limit=20` — your history with each run's `status` and `reason`.

---

## 4. XP, levels, medals, missions, rewards

* `GET /v1/achievements` — 24 definitions (common / rare / legendary) with
  `metric`, `target`, `progress`, `unlocked`, `unlocked_at`, plus `level`, `xp`.
  Every medal grants XP **once** (unique `(player, code)` + idempotent ledger).
* `GET /v1/quests` — 3 daily + 3 weekly missions with progress/claimed.
* `POST /v1/quests/{code}/claim` — pays once, `400 quest_not_complete` otherwise.
* `POST /v1/daily/claim` — daily gift (XP grows with the streak, max 7 days).
* `GET /v1/me/rewards` — the reward ledger (what was paid, when, from where).

Level curve: `xp_for_level(n) = 100 × (n−1)²`; titles every 10 levels
(`title_rookie → title_diver → title_hunter → title_predator → title_apex → title_legend`,
plus cosmetic titles from legendary medals). All of it is computed server-side.

---

## 5. Friends, rivals, clans

| Call | Purpose |
|---|---|
| `GET /v1/friends` | `{friends, incoming, outgoing}` |
| `POST /v1/friends/{player_id}` | send / auto-accept a request |
| `POST /v1/friends/{player_id}/accept` | accept |
| `DELETE /v1/friends/{player_id}` | remove |
| `GET /v1/clans` | global clan leaderboard |
| `POST /v1/clans` | create `{name, tag}` (registered players only) |
| `POST /v1/clans/{id}/join` | join (max 30 members) |
| `GET /v1/clans/{id}` | clan + member list |
| `POST /v1/clans/leave` | leave |

Clan scores accumulate from member runs and feed the global clan board.

---

## 6. Seasons & cups

* `GET /v1/seasons/current` *(optional auth)* — the current monthly season
  (`2026-12`), its top 100 and `me{score,rank,participants}`.
* `GET /v1/seasons/champions` — past season/month champions.
* `GET /v1/tournaments/current` — today's cup and this week's cup with top 50.

Periods are **computed lazily** on read/write (no cron on the free plan);
the archive is frozen by an admin call (see §9).

---

## 7. Global challenges

* `GET /v1/challenges/today` — one goal for the whole player base
  (default: 20 000 fish eaten today), with `progress`, `goal`, `percent`,
  `participants` and your own `contribution`.
* `POST /v1/challenges/claim` — pays the reward once the goal is reached
  (requires a contribution).
* `GET /v1/challenges/history` — the last 30 challenges.

---

## 8. Live counters

`GET /v1/stats/global` →
`{total_players, registered_players, players_active_today, runs_today,
players_online_10m, daily_board_entries, challenge{...}, server_time}`

Everything is a real `COUNT(*)` over the tables, no estimates.

---

## 9. Admin (header `X-Admin-Token`)

| Call | Purpose |
|---|---|
| `POST /v1/admin/close-period` `{period,key}` | freeze a period: archive top 100 + champion |
| `POST /v1/admin/close-season` `{season_id}` | close the season, record its champion |
| `POST /v1/admin/close-tournament` `{kind}` | close today's/this week's cup |
| `POST /v1/admin/seed` | re-seed medal/quest definitions |
| `GET /v1/admin/overview` | row counts per table |

The token is only accepted when `ADMIN_TOKEN` is set in the environment; if it
is empty the whole admin surface answers `403 admin_disabled`.

---

## 10. Security summary

* **No secrets in the app.** The APK stores only a JWT and the server URL.
* **The client cannot write scores.** It can only *offer a run*; the server
  derives score → boards → XP → medals → quests → challenge → season → cups.
* **Duplicate protection** by `(player_id, run_uuid)` unique index.
* **Impossible runs** rejected by 6 independent checks (see §3).
* **Rate limits** per IP: 20 submissions/min, 60 writes/min, 240 reads/min,
  20 auth calls/min → `429 {"code":"rate_limited"}`.
* **Passwords** are PBKDF2-SHA256 with per-user salt; tokens are HS256 JWTs
  with issuer + expiry checks.
* **SQL injection** impossible: every query goes through SQLAlchemy parameters.
* **Progress tampering**: version-guarded sync; a stale device cannot roll back
  a newer state.

## 11. Offline behaviour

1. The game always works: no network call is ever on the critical path.
2. A finished level is queued in `user://pending_runs.json`.
3. On the next successful request the queue is flushed in order; the server
   de-duplicates by `run_uuid`, so a retry after a timeout never double-counts.
4. Rejections are dropped (not retried forever) and visible in `/v1/me/runs`.
5. Cross-device: log in on the new phone → `GET /v1/me` brings level, XP,
   medals, boards and progress; `PATCH /v1/me` refuses stale overwrites.
