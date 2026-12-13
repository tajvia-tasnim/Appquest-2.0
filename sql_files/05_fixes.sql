-- QueStudy database, FILE 5: fee lines per centre / per payment stage, plus two data fixes.
-- Safe to run more than once: a second run leaves the data exactly as it is after the first.
-- Rows are found by university short name, so it does not depend on id numbers.
-- Run it in pgAdmin on your local database AND on Neon (same file, one after the other).

-- 1. New table: one row per fee line of a unit.
--    kind = 'centre' (fee depends on the exam centre) or 'stage' (first payment now, later payment after selection).
CREATE TABLE IF NOT EXISTS unit_fees (
    id         BIGSERIAL PRIMARY KEY,
    unit_id    BIGINT NOT NULL REFERENCES units (id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    label      TEXT NOT NULL,
    fee_bdt    NUMERIC(10, 2) NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS unit_fees_unit_idx ON unit_fees (unit_id);

-- 2. Fee lines for KUET (per centre) and BUTEX (two stages). Old lines of these two are cleared first.
DELETE FROM unit_fees
WHERE unit_id IN (SELECT u.id FROM units u JOIN universities un ON un.id = u.university_id
                  WHERE un.short_name IN ('KUET', 'BUTEX') AND u.session_year = 2026);

INSERT INTO unit_fees (unit_id, kind, label, fee_bdt, sort_order)
SELECT u.id, v.kind, v.label, v.fee, v.ord
FROM units u
JOIN universities un ON un.id = u.university_id
JOIN (VALUES
        ('KUET',  'centre', 'Khulna centre',                                              1500, 1),
        ('KUET',  'centre', 'Dhaka centre',                                               1800, 2),
        ('KUET',  'centre', 'Rajshahi centre',                                            1800, 3),
        ('BUTEX', 'stage',  'Application fee (pay when you apply)',                       300,  1),
        ('BUTEX', 'stage',  'Written test fee (only if you are on the eligible list)',    1200, 2)
     ) AS v(uni, kind, label, fee, ord) ON v.uni = un.short_name
WHERE u.session_year = 2026;

-- 3. BUTEX: applications close on 10 January 2027 (the circular says 10/01/2027), not 10 December 2026.
UPDATE units u
SET application_end = DATE '2027-01-10'
FROM universities un
WHERE un.id = u.university_id AND un.short_name = 'BUTEX' AND u.session_year = 2026;

-- 4. KUET notes: one point per line (the app shows each line as its own bullet).
UPDATE units u
SET requirements = E'Applicants should have passed SSC or equivalent in 2023 or 2024 with a GPA of at least 4.00, and HSC or equivalent in 2026.\n'
 || E'A total GPA of at least 16.00 is needed in HSC Math, Physics, Chemistry and English. Biomedical Engineering also needs a Biology GPA of at least 4.00.\n'
 || E'The admission test is a 3-hour MCQ test of 500 marks (Math 150, Physics 150, Chemistry 150, English 50), held from 9:30 am to 12:30 pm.\n'
 || E'The same question paper is used for BSc Engineering, BURP and BArch. The syllabus is the 2026 HSC Math, Physics and Chemistry syllabus, plus Functional English.\n'
 || E'The test is held at three centres: Khulna, Dhaka and Rajshahi. Please choose your centre when you apply, because the fee depends on it.\n'
 || E'The fees shown do not include the service charge.\n'
 || E'The list of applicants who may sit the test will be published on 20 Dec 2026, and the merit list is expected on 21 Jan 2027.'
FROM universities un
WHERE un.id = u.university_id AND un.short_name = 'KUET' AND u.session_year = 2026;

-- 5. BUTEX notes: one point per line.
UPDATE units u
SET requirements = E'Applications are accepted online from 1 Dec 2026 (10:00 am) until 10 Jan 2027 (11:59 pm).\n'
 || E'The application fee is 300 taka. Applicants who are on the eligible list then pay a further 1,200 taka to sit the written test.\n'
 || E'The list of applicants eligible for the written test will be published on 15 Jan 2027, on the website and by SMS.\n'
 || E'Admit cards can be downloaded from 17 Jan 2027 to 24 Jan 2027.\n'
 || E'The written test is held on 29 Jan 2027, from 10:00 am to 12:00 noon. It has 100 marks (Math 30, Physics 30, Chemistry 30, English 10).\n'
 || E'Applicants should have a GPA of at least 4.00 in both SSC and HSC, and a total of 16.50 in HSC Math, Physics, Chemistry and English, with at least 3.50 in each.\n'
 || E'The result is expected on 15 Feb 2027.'
FROM universities un
WHERE un.id = u.university_id AND un.short_name = 'BUTEX' AND u.session_year = 2026;

-- Check (you should see 3 KUET rows and 2 BUTEX rows, and BUTEX closing on 2027-01-10):
SELECT un.short_name, u.application_end, f.label, f.fee_bdt
FROM unit_fees f JOIN units u ON u.id = f.unit_id JOIN universities un ON un.id = u.university_id
ORDER BY un.short_name, f.sort_order;
