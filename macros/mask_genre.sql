-- Single source of truth: constant value -> bit lookup (safe inside lambdas)
CREATE OR REPLACE MACRO get_genre_map() AS (
    map {
        'Drama':                 0,
        'Comedy':                1,
        'Documentary':           2,
        'Horror':                3,
        'Adult':                 4,
        'Action & Adventure':    5,
        'Romance':               6,
        'Animation':             7,
        'Thriller':              8,
        'Music':                 9,
        'Crime & Mystery':       10,
        'Family':                11,
        'Sci-Fi & Fantasy':      12,
        'Sport':                 13,
        'Biography & History':   14,
        'Reality-TV':            15,
        'Talk-Show':             16,
        'Musical':               17,
        'War & Politics':        18,
        'News':                  19,
        'Western':               20,
        'Game-Show':             21
    }
);

-- Derived table macro for parity with existing callers and tests/test_bitmask_infer.py
CREATE OR REPLACE MACRO get_genre_mapping() AS TABLE (
    SELECT
        entry.value::INTEGER AS bit,
        entry.key::VARCHAR   AS value
    FROM (
        SELECT UNNEST(map_entries(get_genre_map())) AS entry
    )
    ORDER BY bit
);

CREATE OR REPLACE MACRO infer_genre(arr) AS (
    CASE WHEN len(arr) = 0 THEN NULL ELSE
        list_reduce(
            list_transform(arr, lambda v: COALESCE(1::BIGINT << get_genre_map()[v], 0::BIGINT)),
            lambda a, b: a | b
        )
    END
);
