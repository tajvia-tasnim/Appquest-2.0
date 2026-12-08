-- QueStudy database, FILE 4: unit names now carry the subject area.
-- Safe to run more than once: a second run changes nothing.
-- Rows are found by university short name + old unit name, so it does not depend on id numbers.
-- Expected result: UPDATE 23 on the first run, UPDATE 0 after that.

UPDATE units u
SET name = v.new_name
FROM universities un,
     (VALUES
        -- Dhaka University
        ('DU',  'Science Unit',                 'A Unit (Science)'),
        ('DU',  'Arts, Law & Social Science',   'B Unit (Arts, Law & Social Science)'),
        ('DU',  'Business Studies',             'C Unit (Business Studies)'),
        -- Jahangirnagar University
        ('JU',  'A Unit',   'A Unit (Mathematical & Physical Sciences)'),
        ('JU',  'B Unit',   'B Unit (Social Sciences)'),
        ('JU',  'C Unit',   'C Unit (Arts & Humanities)'),
        ('JU',  'C1 Unit',  'C1 Unit (Drama, Music & Fine Arts)'),
        ('JU',  'D Unit',   'D Unit (Biological Sciences)'),
        ('JU',  'E Unit',   'E Unit (Business Studies)'),
        ('JU',  'IBA-JU',   'IBA-JU (BBA)'),
        -- Jagannath University
        ('JnU', 'Unit A',   'A Unit (Science, Life & Earth Sciences)'),
        ('JnU', 'Unit B',   'B Unit (Arts & Law)'),
        ('JnU', 'Unit C',   'C Unit (Business Studies)'),
        ('JnU', 'Unit D',   'D Unit (Social Sciences)'),
        ('JnU', 'Unit E',   'E Unit (Fine Arts)'),
        -- University of Chittagong
        ('CU',  'A Unit',        'A Unit (Science, Biological Sciences, Engineering & Marine Sciences)'),
        ('CU',  'B Unit',        'B Unit (Arts & Humanities)'),
        ('CU',  'C Unit',        'C Unit (Business Administration)'),
        ('CU',  'D Unit',        'D Unit (Social Sciences & Law)'),
        ('CU',  'B1 Sub-unit',   'B1 Sub-unit (Fine Arts)'),
        ('CU',  'B2 Sub-unit',   'B2 Sub-unit (Islamic Studies & Arabic)'),
        ('CU',  'D1 Sub-unit',   'D1 Sub-unit (Physical Education)'),
        -- Khulna University
        ('KU',  'D Unit (BBA)',  'D Unit (Management & Business Administration)')
     ) AS v(uni, old_name, new_name)
WHERE un.id = u.university_id
  AND un.short_name = v.uni
  AND u.name = v.old_name;
