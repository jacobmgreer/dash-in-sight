import glob
import os
import pathlib

import duckdb
import streamlit as st

# =============================================================================
# CONFIGURATION & PATH RESOLUTION
# =============================================================================

# Per-type exports from in-SIGHT functions_scoring/<TYPE>/G_artifacts.py,
# published under <TYPE>/dashboard_export_<type>.parquet
HF_DATASET_ROOT = "hf://datasets/jacobmgreer/in-sight"
LOCAL_DATA_ROOT = os.environ.get("INSIGHT_DATA_ROOT", "data")
MACRO_DIR = "macros"

ENTITIES = ("CONTENT", "CREATOR", "COMPANY")

# (dimension key, dim table, mapping macro, numeric values)
DIMENSIONS = {
    "decades": ("dim_decade", "get_decade_mapping", True),
    "roles": ("dim_role", "get_role_mapping", False),
    "langs": ("dim_lang", "get_language_mapping", False),
    "origins": ("dim_origin", "get_origin_mapping", False),
    "genres": ("dim_genre", "get_genre_mapping", False),
    "content_types": ("dim_content_type", "get_content_type_mapping", False),
}

REQUIRED_COLUMNS = ["big_source", "comp", "prefix", "prefixes", *DIMENSIONS]


def resolve_dataset_location(entity: str) -> str:

    """
    Checks local disk for the per-type export first (data/<TYPE>/, then a flat
    data/ copy); falls back to Hugging Face.
    """

    file_name = f"dashboard_export_{entity.lower()}.parquet"
    for local in (
        os.path.join(LOCAL_DATA_ROOT, entity, file_name),
        os.path.join(LOCAL_DATA_ROOT, file_name),
    ):
        if os.path.exists(local):
            return local
    return f"{HF_DATASET_ROOT}/{entity}/{file_name}"

# =============================================================================
# ENGINE INITIALIZATION & DATABASE SETUP
# =============================================================================

def _register_macros(con):
    for macro_file in sorted(glob.glob(os.path.join(MACRO_DIR, "*.sql"))):
        sql_text = pathlib.Path(macro_file).read_text(encoding="utf-8")
        if sql_text.strip():
            con.execute(sql_text)


def _load_bits(con, macro_name: str) -> dict:
    df = con.execute(f"SELECT bit, value FROM {macro_name}() ORDER BY bit DESC").df()
    return dict(zip(df["value"].astype(str), df["bit"].astype(int)))


@st.cache_resource(show_spinner="Loading export…")
def get_engine_state(entity: str):

    """
    Initializes an in-memory DuckDB connection for one record type, registers
    SQL macros, materializes dimension tables, validates the export schema, and
    loads the export into RAM.
    """

    con = duckdb.connect(database=":memory:", read_only=False)

    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET http_timeout = 120000;")
    con.execute("SET http_retries = 5;")
    con.execute("SET http_retry_backoff = 2.0;")
    con.execute("SET preserve_insertion_order = false;")
    con.execute("PRAGMA threads=6;")

    _register_macros(con)

    bits = {key: _load_bits(con, macro) for key, (_, macro, _) in DIMENSIONS.items()}
    graph_bits = _load_bits(con, "get_comp_mapping")

    for key, (table, macro, _) in DIMENSIONS.items():
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT bit, value FROM {macro}()")

    con.execute("CREATE OR REPLACE TABLE dim_source AS SELECT bit, value FROM get_source_mapping()")
    con.execute("CREATE OR REPLACE TABLE dim_prefix AS FROM get_prefix_mapping()")

    data_loc = resolve_dataset_location(entity)
    try:
        cols = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{data_loc}')").df()["column_name"].tolist()
    except (duckdb.IOException, duckdb.HTTPException) as exc:
        raise FileNotFoundError(
            f"No {entity} dashboard export found locally in {LOCAL_DATA_ROOT}/{entity}/ or {LOCAL_DATA_ROOT}/, "
            f"and {data_loc} could not be read ({exc.__class__.__name__}). "
            "Run in-SIGHT scripts/sync_dashboard.py --data, or publish with scripts/publish_hf.py."
        ) from exc
    missing = [c for c in REQUIRED_COLUMNS if c not in cols]
    if missing:
        raise ValueError(
            f"{data_loc} is missing columns {missing}; "
            "re-run the in-SIGHT G_artifacts export (comp/big_source were added to dashboard_export_*)."
        )

    con.execute(f"CREATE TABLE nc_data AS SELECT * FROM read_parquet('{data_loc}');")

    # Distinct filter choices; dimensions with no populated bits are hidden for this type
    choices = {}
    for key, (table, _, numeric) in DIMENSIONS.items():
        vals = con.execute(
            f"""
            SELECT DISTINCT d.value AS val
            FROM nc_data p
            JOIN {table} d ON (COALESCE(p.{key}, 0)::BIGINT & (1::BIGINT << d.bit)) <> 0
            ORDER BY val
            """
        ).df()["val"].tolist()
        choices[key] = [int(v) for v in vals] if numeric else [str(v) for v in vals]

    sources_df = con.execute(
        """
        SELECT DISTINCT p.big_source AS source_id,
               COALESCE(d.value, 'Source ' || CAST(p.big_source AS VARCHAR)) AS source_name
        FROM nc_data p
        LEFT JOIN dim_source d ON p.big_source = d.bit
        WHERE p.big_source IS NOT NULL
        ORDER BY source_name
        """
    ).df()
    choices["sources"] = dict(zip(sources_df["source_name"], sources_df["source_id"].astype(int)))

    prefixes = con.execute("SELECT bit, value, label, big_source FROM dim_prefix ORDER BY bit").df()

    return {
        "con": con,
        "entity": entity,
        "bits": bits,
        "graph_bits": graph_bits,
        "choices": choices,
        "prefixes": prefixes,
        "source_names": dict(con.execute("SELECT bit, value FROM dim_source").fetchall()),
        "data_location": data_loc,
    }
