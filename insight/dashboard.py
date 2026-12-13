import pandas as pd
import streamlit as st

from insight.engine import DIMENSIONS, get_engine_state, is_local_dataset

from insight.upset import render_upset_tab

# dimension key -> (tab label, column label, subheader)
TAB_LABELS = {
    "roles": ("By Role", "Role", "Records by Credited Role(s)"),
    "decades": ("By Decade", "Decade", "Records by Decade(s)"),
    "langs": ("By Language", "Language", "Records by Language(s)"),
    "origins": ("By Origin", "Origin", "Records by Origin(s)"),
    "genres": ("By Genre", "Genre", "Records by Genre(s)"),
    "content_types": ("By Content Type", "Content Type", "Records by Content Type(s)"),
}

# graph label -> comp mapping name
GRAPHS = {
    "Artifact": "artifact",
    "Base": "crowd",
    "Proposed": "discovery",
}

SHARED_DEC_FROM_KEY = "shared_dec_from"
SHARED_DEC_TO_KEY = "shared_dec_to"
SHARED_SOURCES_KEY = "shared_sources"


def _shared_dim_key(dim_key: str) -> str:
    return f"shared_{dim_key}"


# =============================================================================
# BITMASK SQL BUILDERS
# =============================================================================

def build_bitmask_clause(selected_values: list, bitmask_col: str, bits_dict: dict) -> str:
    """Generates bitwise AND filtering clause for multi-select bitmask values."""
    positions = [bits_dict[str(v)] for v in selected_values if str(v) in bits_dict]

    if not positions:
        return ""

    mask_val = sum(1 << pos for pos in positions)

    return f" AND ((COALESCE({bitmask_col}, 0)::BIGINT & {mask_val}::BIGINT) <> 0)"


def build_filter_clauses(engine: dict, filters: dict) -> str:
    """Translates UI widget states into SQL predicates (values come from mapping tables)."""
    clauses = []
    choices = engine["choices"]
    bits = engine["bits"]

    selected_sources = filters["sources"]
    if not selected_sources:
        clauses.append(" AND 1=0")
    elif len(selected_sources) < len(choices["sources"]):
        src_list = ", ".join(str(int(s)) for s in selected_sources)
        clauses.append(f" AND big_source IN ({src_list})")

    dec_from, dec_to = filters.get("decade_from"), filters.get("decade_to")
    if dec_from and dec_to:
        if dec_from > dec_to:
            dec_from, dec_to = dec_to, dec_from
        selected_decs = [d for d in choices["decades"] if dec_from <= d <= dec_to]
        clauses.append(build_bitmask_clause(selected_decs, "decades", bits["decades"]))

    for key in ("langs", "origins", "roles", "genres", "content_types"):
        clauses.append(build_bitmask_clause(filters.get(key, []), key, bits[key]))

    return " ".join(clauses)


def graph_counts_sql(engine: dict, alias: str = "f") -> str:
    exprs = []
    for label, name in GRAPHS.items():
        bit = engine["graph_bits"][name]
        exprs.append(
            f"COUNT(*) FILTER (WHERE (COALESCE({alias}.comp, 0)::BIGINT & (1::BIGINT << {bit})) <> 0) AS {name}_matched"
        )
    disc_bit = engine["graph_bits"]["discovery"]
    exprs.append(
        f"COUNT(*) FILTER (WHERE (COALESCE({alias}.comp, 0)::BIGINT & (1::BIGINT << {disc_bit})) = 0) AS unmatched"
    )
    exprs.append("COUNT(*) AS total")
    return ",\n            ".join(exprs)


# =============================================================================
# DATA ANALYSIS & QUERY PIPELINES
# =============================================================================

@st.cache_data
def query_overview(_engine, entity: str, filter_clause: str) -> pd.DataFrame:
    return _engine["con"].execute(
        f"""
        SELECT {graph_counts_sql(_engine)}
        FROM nc_data f
        WHERE 1=1 {filter_clause}
        """
    ).df()


@st.cache_data
def query_dimension(_engine, entity: str, dim_key: str, filter_clause: str) -> pd.DataFrame:
    dim_table = DIMENSIONS[dim_key][0]
    return _engine["con"].execute(
        f"""
        SELECT
            d.value AS grouping,
            {graph_counts_sql(_engine)}
        FROM nc_data f
        JOIN {dim_table} d ON (COALESCE(f.{dim_key}, 0)::BIGINT & (1::BIGINT << d.bit)) <> 0
        WHERE 1=1 {filter_clause}
        GROUP BY d.value
        ORDER BY total DESC
        """
    ).df()


@st.cache_data
def query_by_source(_engine, entity: str, filter_clause: str) -> pd.DataFrame:
    return _engine["con"].execute(
        f"""
        SELECT
            COALESCE(s.value, 'Source ' || CAST(f.big_source AS VARCHAR)) AS grouping,
            {graph_counts_sql(_engine)}
        FROM nc_data f
        LEFT JOIN dim_source s ON f.big_source = s.bit
        WHERE 1=1 {filter_clause}
        GROUP BY 1
        ORDER BY total DESC
        """
    ).df()


# =============================================================================
# FORMATTING & PRESENTATION HELPERS
# =============================================================================

def format_summary_dataframe(df: pd.DataFrame, group_col_name: str) -> pd.DataFrame:
    """Formats raw count dataframes with percentage calculations and clean schema names."""
    if df.empty:
        return pd.DataFrame()

    out = pd.DataFrame()
    out[group_col_name] = df["grouping"]

    for label, name in GRAPHS.items():
        out[f"{label} %"] = (100 * df[f"{name}_matched"] / df["total"]).map("{:.1f}%".format)
        out[label] = df[f"{name}_matched"].map("{:,}".format)

    out["Unmatched"] = df["unmatched"].map("{:,}".format)
    out["Total"] = df["total"].map("{:,}".format)

    return out


def render_overview_cards(df_ov: pd.DataFrame):
    """Renders match rates for Graph A (artifact), B (crowd/base), C (discovery/proposed)."""
    if df_ov.empty or df_ov["total"].iloc[0] == 0:
        st.warning("No data available for current filter selection.")
        return

    total = int(df_ov["total"].iloc[0])
    cols = st.columns(len(GRAPHS))

    for col, (label, name) in zip(cols, GRAPHS.items()):
        matched = int(df_ov[f"{name}_matched"].iloc[0])
        col.metric(
            label=f"{label} Graph",
            value=f"{(100 * matched / total):.1f}%",
            delta=f"{matched:,} connected / {total - matched:,} unmatched",
            delta_color="off",
        )


# =============================================================================
# SIDEBAR CONTROLS & FILTER WIDGETS
# =============================================================================

def _prune_selectbox_state(state_key: str, valid_options: list):
    """Resets a shared selectbox value to None if it is not valid for the active entity."""
    if state_key in st.session_state and st.session_state[state_key] not in valid_options:
        st.session_state[state_key] = None


def _prune_multiselect_state(state_key: str, valid_options: list):
    """Drops any selected items not present in the active entity's options."""
    if state_key in st.session_state:
        valid_set = set(valid_options)
        st.session_state[state_key] = [v for v in st.session_state[state_key] if v in valid_set]


def _sync_sources_state(valid_source_ids: list[int]):
    """
    Preserves selected source IDs across entity switches while initializing to all
    sources on first load. If a user had narrowed to sources that do not exist in the
    new entity, reset to all valid sources for that entity rather than leaving an
    accidental empty selection.
    """
    valid_set = set(valid_source_ids)
    if SHARED_SOURCES_KEY not in st.session_state:
        st.session_state[SHARED_SOURCES_KEY] = list(valid_source_ids)
        return

    current = st.session_state[SHARED_SOURCES_KEY]
    filtered = [s for s in current if s in valid_set]
    if current and not filtered and valid_source_ids:
        st.session_state[SHARED_SOURCES_KEY] = list(valid_source_ids)
    else:
        st.session_state[SHARED_SOURCES_KEY] = filtered


def render_sidebar(engine: dict) -> dict:
    choices = engine["choices"]

    st.sidebar.title("Cross-Filters")

    if st.sidebar.button("Reset Filters", key="shared_reset_filters"):
        for k in [
            SHARED_DEC_FROM_KEY,
            SHARED_DEC_TO_KEY,
            SHARED_SOURCES_KEY,
            *(_shared_dim_key(d) for d in ("langs", "origins", "roles", "genres", "content_types")),
        ]:
            st.session_state.pop(k, None)
        st.rerun()

    filters = {}

    if choices["decades"]:
        decade_options = [None] + choices["decades"]
        _prune_selectbox_state(SHARED_DEC_FROM_KEY, decade_options)
        _prune_selectbox_state(SHARED_DEC_TO_KEY, decade_options)

        fmt = lambda x: "All" if x is None else f"{x}s"
        filters["decade_from"] = st.sidebar.selectbox(
            "From Decade",
            decade_options,
            format_func=fmt,
            key=SHARED_DEC_FROM_KEY,
        )
        filters["decade_to"] = st.sidebar.selectbox(
            "To Decade",
            decade_options,
            format_func=fmt,
            key=SHARED_DEC_TO_KEY,
        )
    else:
        filters["decade_from"] = None
        filters["decade_to"] = None

    for dim_key, label in [
        ("langs", "Language(s)"),
        ("origins", "Origin(s)"),
        ("roles", "Role(s)"),
        ("genres", "Genre(s)"),
        ("content_types", "Content Type(s)"),
    ]:
        state_key = _shared_dim_key(dim_key)
        if choices[dim_key]:
            _prune_multiselect_state(state_key, choices[dim_key])
            filters[dim_key] = st.sidebar.multiselect(
                label,
                choices[dim_key],
                key=state_key,
            )
        else:
            st.session_state.pop(state_key, None)
            filters[dim_key] = []

    sources = choices["sources"]
    valid_source_ids = [int(v) for v in sources.values()]
    _sync_sources_state(valid_source_ids)

    names = {int(v): k for k, v in sources.items()}
    filters["sources"] = st.sidebar.multiselect(
        "Select Sources",
        options=valid_source_ids,
        placeholder="SELECT SOURCES",
        format_func=lambda src_id: names[int(src_id)],
        key=SHARED_SOURCES_KEY,
    )

    return filters


# =============================================================================
# DASHBOARD
# =============================================================================

def render_dashboard(entity: str):
    if entity == "COMPANY" and not is_local_dataset("COMPANY"):
        st.info("The Company view is only available when running locally with local Parquet exports.")
        st.stop()

    engine = get_engine_state(entity)

    filters = render_sidebar(engine)
    filter_sql = build_filter_clauses(engine, filters)

    st.title(f"🪬 SEER in-SIGHTS · {entity}")
    st.caption(f"Data: `{engine['data_location']}`")

    render_overview_cards(query_overview(engine, entity, filter_sql))

    st.space()

    # only show dimension tabs that are populated for this record type
    dims = [k for k in TAB_LABELS if engine["choices"][k]]
    tabs = st.tabs(["By Source", *[TAB_LABELS[k][0] for k in dims], "Prefix Overlap"])

    with tabs[0]:
        st.subheader("Records by Source(s)")
        st.dataframe(format_summary_dataframe(query_by_source(engine, entity, filter_sql), "Source"), width="stretch")

    for tab, dim_key in zip(tabs[1:-1], dims):
        _, col_label, subheader = TAB_LABELS[dim_key]
        with tab:
            st.subheader(subheader)
            st.dataframe(
                format_summary_dataframe(query_dimension(engine, entity, dim_key, filter_sql), col_label),
                width="stretch",
            )

    with tabs[-1]:
        render_upset_tab(engine, filter_sql)
