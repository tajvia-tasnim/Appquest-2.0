-- QueStudy database, FILE 1 of 3: creates the empty tables.
-- Run this first, once. Running it again wipes the tables and starts fresh.

DROP TABLE IF EXISTS eligibility_rules, units, universities CASCADE;

-- One row per university (or cluster / medical system).
CREATE TABLE universities (
  id             SERIAL PRIMARY KEY,           -- automatic number: 1, 2, 3...
  short_name     TEXT NOT NULL,                -- e.g. JU
  full_name      TEXT NOT NULL,
  type           TEXT,                         -- Engineering, General, Medical...
  display_order  INT  NOT NULL,                -- card order only; never shown to students
  website        TEXT,                         -- admission portal link
  status         TEXT NOT NULL DEFAULT 'published'
                 CHECK (status IN ('published', 'coming_soon'))
);

-- One row per unit you can apply to (e.g. JU Unit A, MIST Unit C).
CREATE TABLE units (
  id                 SERIAL PRIMARY KEY,
  university_id      INT  NOT NULL REFERENCES universities(id),  -- which university
  name               TEXT NOT NULL,
  session_year       INT  NOT NULL DEFAULT 2026,                 -- 2026 normal, 2025 = old-circular card
  fee_bdt            NUMERIC,                                    -- empty = not known yet
  application_start  DATE,
  application_end    DATE,
  admit_card_date    DATE,
  exam_date          DATE,
  requirements       TEXT                                        -- plain-words summary for the card
);

-- One row per unit and student group. Every filled-in minimum must be met.
CREATE TABLE eligibility_rules (
  id             SERIAL PRIMARY KEY,
  unit_id        INT  NOT NULL REFERENCES units(id),             -- which unit
  group_name     TEXT NOT NULL CHECK (group_name IN ('science', 'commerce', 'arts')),
  min_ssc        NUMERIC(3,2),   -- empty = no separate minimum
  min_hsc        NUMERIC(3,2),
  min_combined   NUMERIC(4,2),   -- SSC GPA + HSC GPA
  min_pcm_total  NUMERIC(4,2),   -- physics + chemistry + math GPA added together
  min_each_pcm   NUMERIC(3,2),   -- each of physics, chemistry, math
  min_english    NUMERIC(3,2),
  min_pcme_total NUMERIC(4,2),   -- physics + chemistry + math + English added together
  min_biology    NUMERIC(3,2)
);
