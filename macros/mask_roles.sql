-- Single source of truth: constant value -> bit lookup (safe inside lambdas)
CREATE OR REPLACE MACRO get_role_map() AS (
    map {
        'music_department':      0,
        'actor':                 1,
        'director':              2,
        'company':               3,
        'production_department': 4,
        'writer':                5,
        'camera_department':     6,
        'editor':                7,
        'miscellaneous':         8,
        'art_department':        9,
        'sound_department':      10,
        'visual_effects':        11,
        'costume_department':    12,
        'casting_department':    13,
        'stunt_department':      14
    }
);

-- Derived table macro for parity with existing callers and tests/test_bitmask_infer.py
CREATE OR REPLACE MACRO get_role_mapping() AS TABLE (
    SELECT
        entry.value::INTEGER AS bit,
        entry.key::VARCHAR   AS value
    FROM (
        SELECT UNNEST(map_entries(get_role_map())) AS entry
    )
    ORDER BY bit
);

CREATE OR REPLACE MACRO infer_role(arr) AS (
    CASE WHEN len(arr) = 0 THEN NULL ELSE
        list_reduce(
            list_transform(arr, lambda v: COALESCE(1::BIGINT << get_role_map()[v], 0::BIGINT)),
            lambda a, b: a | b
        )
    END
);
