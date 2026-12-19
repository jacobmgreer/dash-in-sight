-- Single source of truth: constant value -> bit lookup (safe inside lambdas)
CREATE OR REPLACE MACRO get_content_type_map() AS (
    map {
        'Film':         0,
        'Short':        1,
        'Video':        2,
        'Series':       3,
        'TV':           4,
        'Music Video':  5,
        'TV Special':   6,
        'Mini Series':  7
    }
);

-- Derived table macro for parity with existing callers and tests/test_bitmask_infer.py
CREATE OR REPLACE MACRO get_content_type_mapping() AS TABLE (
    SELECT
        entry.value::INTEGER AS bit,
        entry.key::VARCHAR   AS value
    FROM (
        SELECT UNNEST(map_entries(get_content_type_map())) AS entry
    )
    ORDER BY bit
);

CREATE OR REPLACE MACRO infer_type(arr) AS (
    CASE WHEN len(arr) = 0 THEN NULL ELSE
        list_reduce(
            list_transform(arr, lambda v: COALESCE(1::BIGINT << get_content_type_map()[v], 0::BIGINT)),
            lambda a, b: a | b
        )
    END
);
