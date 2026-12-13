CREATE OR REPLACE MACRO get_prefix_mapping() AS TABLE (
    SELECT * FROM (VALUES
        (0, 'P345', 0, 'IMDb'),

        (1, 'P4985', 1, 'TMDb person'),
        (2, 'P4947', 1, 'TMDb movie'),
        (3, 'P4983', 1, 'TMDb series'),
        (4, 'P11806', 1, 'TMDb org'),

        (8, 'P2704', 2, 'EIDR content'),
        (9, 'V2704', 2, 'EIDR virtual'), -- org and person

        (10, 'P1629', 3, 'Wikidata'),

    ) AS t(bit, value, big_source, label)
);

-- unknown / NULL prefixes resolve to 0 (the scalar subquery alone would yield NULL)
CREATE OR REPLACE MACRO get_prefix_bit(pass_prefix) AS (
    COALESCE(
        (
            SELECT 1::BIGINT << m.bit
            FROM get_prefix_mapping() m
            WHERE m.value = pass_prefix
        ),
        0::BIGINT
    )
);

CREATE OR REPLACE MACRO get_id_prefix(id) AS (
    id[:strpos(id, ':') - 1]
);