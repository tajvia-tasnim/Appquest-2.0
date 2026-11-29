-- QueStudy database, FILE 3 of 3: test. Year 2025 rows are the old-circular (coming soon) cards. Shows which units a sample student is eligible for.
-- Change the numbers in the first block to try other students. Group: 'science', 'commerce' or 'arts'.
-- Subject numbers are GPAs (5.00 = A+). Leave them as NULL for commerce/arts students.

WITH student AS (
  SELECT 5.00 AS ssc, 4.00 AS hsc, 'science' AS grp,
         5.00 AS math, 4.00 AS physics, 4.00 AS chemistry, 4.00 AS english, 4.00 AS biology
)
SELECT un.short_name AS university, u.name AS unit, u.session_year AS year, u.fee_bdt AS fee,
       u.application_end, u.exam_date
FROM student s
JOIN eligibility_rules r ON r.group_name = s.grp
JOIN units u             ON u.id = r.unit_id
JOIN universities un     ON un.id = u.university_id
WHERE (r.min_ssc        IS NULL OR s.ssc >= r.min_ssc)
  AND (r.min_hsc        IS NULL OR s.hsc >= r.min_hsc)
  AND (r.min_combined   IS NULL OR s.ssc + s.hsc >= r.min_combined)
  AND (r.min_pcm_total  IS NULL OR s.math + s.physics + s.chemistry >= r.min_pcm_total)
  AND (r.min_each_pcm   IS NULL OR LEAST(s.math, s.physics, s.chemistry) >= r.min_each_pcm)
  AND (r.min_english    IS NULL OR s.english >= r.min_english)
  AND (r.min_pcme_total IS NULL OR s.math + s.physics + s.chemistry + s.english >= r.min_pcme_total)
  AND (r.min_biology    IS NULL OR s.biology >= r.min_biology)
ORDER BY (un.status = 'coming_soon'), un.display_order, u.id;
