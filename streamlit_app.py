import streamlit as st

from insight.engine import is_local_dataset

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
    initial_sidebar_state="collapsed",
)

pages = [
    st.Page("pages_insight/content.py", title="Content", url_path="content", default=True),
    st.Page("pages_insight/creator.py", title="Creator", url_path="creator"),
]

# Show the Company tab only when local parquet exports are present
if is_local_dataset("COMPANY"):
    pages.append(st.Page("pages_insight/company.py", title="Company", url_path="company"))

pg = st.navigation(pages, position="top")
pg.run()
