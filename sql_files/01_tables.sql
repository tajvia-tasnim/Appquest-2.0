-- QueStudy database, FILE 1 of 3: creates the university tables. Safe to run again (IF NOT EXISTS).
-- Order: 01_tables.sql, 02_data.sql, then `python manage.py migrate`.
-- Django does not manage these three tables (managed = False), so this file is what creates them.

CREATE TABLE IF NOT EXISTS universities (
    id            BIGSERIAL PRIMARY KEY,
    short_name    TEXT NOT NULL,
    full_name     TEXT NOT NULL,
    type          TEXT,
    display_order INTEGER NOT NULL,
    website       TEXT,
    status        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS units (
    id                BIGSERIAL PRIMARY KEY,
    university_id     BIGINT NOT NULL REFERENCES universities (id) ON DELETE CASCADE,
    name              TEXT NOT NULL,
    session_year      INTEGER NOT NULL,
    fee_bdt           NUMERIC(10, 2),
    application_start DATE,
    application_end   DATE,
    admit_card_date   DATE,
    exam_date         DATE,
    exam_date_text    TEXT,
    requirements      TEXT
);

CREATE TABLE IF NOT EXISTS eligibility_rules (
    id             BIGSERIAL PRIMARY KEY,
    unit_id        BIGINT NOT NULL REFERENCES units (id) ON DELETE CASCADE,
    group_name     TEXT NOT NULL,
    min_ssc        NUMERIC(3, 2),
    min_hsc        NUMERIC(3, 2),
    min_combined   NUMERIC(4, 2),
    min_pcm_total  NUMERIC(4, 2),
    min_each_pcm   NUMERIC(3, 2),
    min_english    NUMERIC(3, 2),
    min_pcme_total NUMERIC(4, 2),
    min_biology    NUMERIC(3, 2)
);

-- For a database that was made before exam_date_text existed (does nothing otherwise):
ALTER TABLE units ADD COLUMN IF NOT EXISTS exam_date_text TEXT;

CREATE INDEX IF NOT EXISTS units_university_idx ON units (university_id);
CREATE INDEX IF NOT EXISTS eligibility_rules_unit_idx ON eligibility_rules (unit_id);
