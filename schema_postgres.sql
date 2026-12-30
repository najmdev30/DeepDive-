CREATE TABLE achievement_defs (
	code VARCHAR(32) NOT NULL, 
	name_key VARCHAR(48) NOT NULL, 
	tier VARCHAR(12) NOT NULL, 
	xp INTEGER NOT NULL, 
	title VARCHAR(40) NOT NULL, 
	hidden BOOLEAN NOT NULL, 
	metric VARCHAR(24) NOT NULL, 
	target INTEGER NOT NULL, 
	PRIMARY KEY (code)
);
CREATE TABLE challenge_contrib (
	id SERIAL NOT NULL, 
	challenge_id INTEGER NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	amount INTEGER NOT NULL, 
	claimed BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_challenge_player UNIQUE (challenge_id, player_id)
);
CREATE INDEX ix_challenge_contrib_challenge_id ON challenge_contrib (challenge_id);
CREATE INDEX ix_challenge_contrib_player_id ON challenge_contrib (player_id);
CREATE TABLE challenges (
	id SERIAL NOT NULL, 
	day_key VARCHAR(10) NOT NULL, 
	code VARCHAR(24) NOT NULL, 
	metric VARCHAR(24) NOT NULL, 
	goal INTEGER NOT NULL, 
	progress INTEGER NOT NULL, 
	reward_xp INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	completed_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	UNIQUE (day_key)
);
CREATE TABLE champions (
	id SERIAL NOT NULL, 
	kind VARCHAR(12) NOT NULL, 
	key VARCHAR(12) NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	score INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_champion UNIQUE (kind, key)
);
CREATE TABLE clan_matches (
	id SERIAL NOT NULL, 
	clan_a VARCHAR(24) NOT NULL, 
	clan_b VARCHAR(24) NOT NULL, 
	score_a INTEGER NOT NULL, 
	score_b INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE clan_members (
	player_id VARCHAR(24) NOT NULL, 
	clan_id VARCHAR(24) NOT NULL, 
	joined_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (player_id)
);
CREATE INDEX ix_clan_members_clan_id ON clan_members (clan_id);
CREATE TABLE clans (
	id VARCHAR(24) NOT NULL, 
	name VARCHAR(28) NOT NULL, 
	name_lower VARCHAR(28) NOT NULL, 
	tag VARCHAR(6) NOT NULL, 
	owner_id VARCHAR(24) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	score_total INTEGER NOT NULL, 
	members INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);
CREATE INDEX ix_clans_name_lower ON clans (name_lower);
CREATE TABLE daily_rewards (
	id SERIAL NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	day_key VARCHAR(10) NOT NULL, 
	streak INTEGER NOT NULL, 
	xp INTEGER NOT NULL, 
	claimed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_daily_reward UNIQUE (player_id, day_key)
);
CREATE INDEX ix_daily_rewards_player_id ON daily_rewards (player_id);
CREATE TABLE friendships (
	id SERIAL NOT NULL, 
	low_id VARCHAR(24) NOT NULL, 
	high_id VARCHAR(24) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	requested_by VARCHAR(24) NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_friend_pair UNIQUE (low_id, high_id)
);
CREATE INDEX ix_friendships_high_id ON friendships (high_id);
CREATE INDEX ix_friendships_low_id ON friendships (low_id);
CREATE TABLE period_archive (
	id SERIAL NOT NULL, 
	period VARCHAR(8) NOT NULL, 
	period_key VARCHAR(12) NOT NULL, 
	closed_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	participants INTEGER NOT NULL, 
	winner_player_id VARCHAR(24) NOT NULL, 
	winner_score INTEGER NOT NULL, 
	entries TEXT NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_archive_period UNIQUE (period, period_key)
);
CREATE TABLE player_achievements (
	id SERIAL NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	code VARCHAR(32) NOT NULL, 
	unlocked_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	run_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_player_ach UNIQUE (player_id, code)
);
CREATE INDEX ix_player_achievements_player_id ON player_achievements (player_id);
CREATE TABLE player_quests (
	id SERIAL NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	code VARCHAR(32) NOT NULL, 
	period_key VARCHAR(12) NOT NULL, 
	progress INTEGER NOT NULL, 
	claimed BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_player_quest UNIQUE (player_id, code, period_key)
);
CREATE INDEX ix_player_quests_player_id ON player_quests (player_id);
CREATE TABLE players (
	id VARCHAR(24) NOT NULL, 
	username VARCHAR(24), 
	username_lower VARCHAR(24), 
	pass_hash VARCHAR(160), 
	salt VARCHAR(64), 
	is_guest BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	last_seen TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	xp INTEGER NOT NULL, 
	level INTEGER NOT NULL, 
	title VARCHAR(40) NOT NULL, 
	country VARCHAR(2) NOT NULL, 
	clan_id VARCHAR(24), 
	progress TEXT NOT NULL, 
	progress_version INTEGER NOT NULL, 
	progress_updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	stats TEXT NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_players_username_lower ON players (username_lower);
CREATE TABLE quest_defs (
	code VARCHAR(32) NOT NULL, 
	kind VARCHAR(8) NOT NULL, 
	metric VARCHAR(24) NOT NULL, 
	target INTEGER NOT NULL, 
	xp INTEGER NOT NULL, 
	PRIMARY KEY (code)
);
CREATE TABLE reward_log (
	id SERIAL NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	source VARCHAR(16) NOT NULL, 
	key VARCHAR(48) NOT NULL, 
	xp INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_reward_once UNIQUE (player_id, source, key)
);
CREATE INDEX ix_reward_log_player_id ON reward_log (player_id);
CREATE TABLE season_scores (
	id SERIAL NOT NULL, 
	season_id INTEGER NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	score INTEGER NOT NULL, 
	achieved_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_season_player UNIQUE (season_id, player_id)
);
CREATE INDEX ix_season_scores_season_id ON season_scores (season_id);
CREATE INDEX ix_season_scores_player_id ON season_scores (player_id);
CREATE TABLE seasons (
	id SERIAL NOT NULL, 
	name VARCHAR(40) NOT NULL, 
	key VARCHAR(12) NOT NULL, 
	starts_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	active BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (key)
);
CREATE TABLE tournament_scores (
	id SERIAL NOT NULL, 
	tournament_id INTEGER NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	score INTEGER NOT NULL, 
	achieved_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_tour_player UNIQUE (tournament_id, player_id)
);
CREATE INDEX ix_tournament_scores_tournament_id ON tournament_scores (tournament_id);
CREATE INDEX ix_tournament_scores_player_id ON tournament_scores (player_id);
CREATE TABLE tournaments (
	id SERIAL NOT NULL, 
	kind VARCHAR(8) NOT NULL, 
	key VARCHAR(12) NOT NULL, 
	starts_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	ends_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	closed BOOLEAN NOT NULL, 
	winner_player_id VARCHAR(24) NOT NULL, 
	winner_score INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_tournament UNIQUE (kind, key)
);
CREATE TABLE best_scores (
	id SERIAL NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	period VARCHAR(8) NOT NULL, 
	period_key VARCHAR(12) NOT NULL, 
	score INTEGER NOT NULL, 
	run_id INTEGER NOT NULL, 
	achieved_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	prev_rank INTEGER NOT NULL, 
	rank INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_best_player_period UNIQUE (player_id, period, period_key), 
	FOREIGN KEY(player_id) REFERENCES players (id)
);
CREATE INDEX ix_best_board ON best_scores (period, period_key, score);
CREATE TABLE runs (
	id SERIAL NOT NULL, 
	run_uuid VARCHAR(40) NOT NULL, 
	player_id VARCHAR(24) NOT NULL, 
	mode VARCHAR(16) NOT NULL, 
	world INTEGER NOT NULL, 
	level INTEGER NOT NULL, 
	score INTEGER NOT NULL, 
	duration FLOAT NOT NULL, 
	stars INTEGER NOT NULL, 
	fish_eaten INTEGER NOT NULL, 
	max_combo FLOAT NOT NULL, 
	lives_lost INTEGER NOT NULL, 
	finished_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	status VARCHAR(12) NOT NULL, 
	reason VARCHAR(80) NOT NULL, 
	day_key VARCHAR(10) NOT NULL, 
	week_key VARCHAR(10) NOT NULL, 
	month_key VARCHAR(7) NOT NULL, 
	year_key VARCHAR(4) NOT NULL, 
	season_id INTEGER NOT NULL, 
	ip VARCHAR(48) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_run_player_uuid UNIQUE (player_id, run_uuid), 
	FOREIGN KEY(player_id) REFERENCES players (id)
);
CREATE INDEX ix_runs_season_id ON runs (season_id);
CREATE INDEX ix_runs_day_key ON runs (day_key);
CREATE INDEX ix_runs_month_key ON runs (month_key);
CREATE INDEX ix_runs_created ON runs (created_at);
CREATE INDEX ix_runs_year_key ON runs (year_key);
CREATE INDEX ix_runs_player_id ON runs (player_id);
CREATE INDEX ix_runs_week_key ON runs (week_key);
