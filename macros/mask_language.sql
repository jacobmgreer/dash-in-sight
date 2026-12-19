-- Single source of truth: constant value -> bit lookup (safe inside lambdas)
CREATE OR REPLACE MACRO get_language_map() AS (
    map {
        'english':          0,
        'germanic':         1,
        'francophone':      2,
        'hispanophone':     3,
        'subcontinental':   4,
        'silent':           5,
        'japanese':         6,
        'sinophone':        7,
        'nordic':           8,
        'italophone':       9,
        'slavic_e':         10,
        'lusophone':        11,
        'slavic_w':         12,
        'asia_pacific':     13,
        'european_other':   14,
        'arabic':           15,
        'korean':           16,
        'middle_eastern':   17,
        'turkish':          18,
        'romance_other':    19,
        'african':          20,
        'special_language': 21,
        'indigenous':       22,
        'caribbean_creole': 23
    }
);

-- Derived table macro for parity with existing callers and tests/test_bitmask_infer.py
CREATE OR REPLACE MACRO get_language_mapping() AS TABLE (
    SELECT
        entry.value::INTEGER AS bit,
        entry.key::VARCHAR   AS value
    FROM (
        SELECT UNNEST(map_entries(get_language_map())) AS entry
    )
    ORDER BY bit
);

CREATE OR REPLACE MACRO infer_language(arr) AS (
    CASE WHEN len(arr) = 0 THEN NULL ELSE
        list_transform(arr, lambda v: COALESCE(1::BIGINT << get_language_map()[v], 0::BIGINT))
    END
);
