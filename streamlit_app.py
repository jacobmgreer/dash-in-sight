import streamlit as st

# PREREQS
# curl -LsSf https://astral.sh/uv/install.sh | sh
# SYNC DEPENDENCIES
# uv sync
# LOAD
# uv run streamlit run streamlit_app.py
#
# DATA: data/<TYPE>/dashboard_export_<type>.parquet (or flat data/), else
# hf://datasets/jacobmgreer/in-sight/<TYPE>/. Macros in macros/ are synced from
# in-SIGHT macros/bitmasks via in-SIGHT scripts/sync_dashboard.py; do not edit here.

st.set_page_config(
    page_title="In-SIGHTS",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# One dashboard per record type, each backed by its own export
pg = st.navigation(
    [
        st.Page("pages_insight/content.py", title="Content", url_path="content", default=True),
        st.Page("pages_insight/creator.py", title="Creator", url_path="creator"),
        st.Page("pages_insight/company.py", title="Company", url_path="company"),
    ],
    position="top",
)

pg.run()
