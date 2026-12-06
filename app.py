import base64
import html
import io
import json
import os
import secrets
from datetime import datetime
from urllib.parse import quote

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from dotenv import load_dotenv
from PIL import Image
from streamlit_js_eval import streamlit_js_eval

from exceptions import AttendanceAppError
from services import IST, AttendanceService
from liveness_cam import liveness_camera

load_dotenv(override=True)
st.set_page_config(
    page_title="FaceMark",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# Ensure mobile browsers (especially iPhone Safari) report safe-area-inset-top/bottom
components.html(
    """
    <script>
      (function () {
        var doc = window.parent.document;
        var vp = doc.querySelector('meta[name="viewport"]');
        var content = 'width=device-width, initial-scale=1, viewport-fit=cover';
        if (vp) { vp.setAttribute('content', content); }
        else {
          var m = doc.createElement('meta');
          m.name = 'viewport'; m.content = content;
          doc.head.appendChild(m);
        }
      })();
    </script>
    """,
    height=0,
)

CLEAN_UI_CSS = """
<style>
:root {
    --bg: #151B22; --surface: #1D252E; --ink: #E7EDF2; --muted: #98A6B3; --line: #2B3641;
    --accent: #34B3A6; --on-accent: #06201E; --ok: #5BC889; --ok-soft: #1B2E25;
    --warn: #E8A54B; --warn-soft: #33281A;
    color-scheme: dark;
}
#MainMenu, header, footer, [data-testid="stToolbar"], [data-testid="stSidebar"], [data-testid="collapsedControl"] {
    display: none !important;
}
html, body, [data-testid="stAppViewContainer"], .main {
    background-color: var(--bg) !important;
    color: var(--ink) !important;
    font-family: "Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
    overscroll-behavior-y: contain;
}
.block-container {
    width: 100% !important;
    max-width: 460px !important;
    padding-top: max(1.1rem, calc(env(safe-area-inset-top, 0px) + 0.9rem)) !important;
    padding-bottom: max(2.2rem, calc(env(safe-area-inset-bottom, 0px) + 1.4rem)) !important;
    padding-left: max(0.95rem, env(safe-area-inset-left, 0px)) !important;
    padding-right: max(0.95rem, env(safe-area-inset-right, 0px)) !important;
    margin: 0 auto !important;
    box-sizing: border-box !important;
}
p, label, span, div[data-testid="stWidgetLabel"] p { color: var(--ink); }

@keyframes fmFadeSlideUp {
    from { opacity: 0; transform: translateY(10px); }
    to { opacity: 1; transform: translateY(0); }
}
@keyframes fmSuccessPop {
    0% { opacity: 0; transform: scale(0.94) translateY(8px); }
    100% { opacity: 1; transform: scale(1) translateY(0); }
}
@keyframes fmCheckBounce {
    0% { transform: scale(0.4); opacity: 0; }
    65% { transform: scale(1.12); opacity: 1; }
    100% { transform: scale(1); }
}

.fm-card { background: var(--surface); border: 1px solid var(--line); border-radius: 16px; padding: 14px 16px; margin-bottom: 12px;
    animation: fmFadeSlideUp 0.32s cubic-bezier(0.22, 1, 0.36, 1) both; }
.fm-row-between { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }

.fm-pill-subj { color: var(--accent); font-size: 14px; font-weight: 700; }
.fm-pill-ok, .fm-pill-warn { padding: 4px 10px; border-radius: 999px; font-size: 12.5px; font-weight: 600; white-space: nowrap;
    transition: background-color 0.25s ease, color 0.25s ease; }
.fm-pill-ok { background: var(--ok-soft); color: var(--ok); }
.fm-pill-warn { background: var(--warn-soft); color: var(--warn); }

.fm-heading { font-size: 20px; font-weight: 800; color: var(--ink); margin: 6px 0 2px 0; letter-spacing: -0.01em; }
.fm-subtext { font-size: 13.5px; color: var(--muted); }
.fm-section-label { font-size: 15px; font-weight: 700; color: var(--ink); margin: 18px 0 8px 0; }

.fm-student-bar { display: flex; align-items: center; gap: 12px; min-width: 0; }
.fm-avatar { width: 40px; height: 40px; border-radius: 50%; background: var(--accent); color: var(--on-accent); font-weight: 700; font-size: 14px;
    display: flex; align-items: center; justify-content: center; flex-shrink: 0; }

.fm-success { background: var(--ok-soft); border: 1px solid #2F5A43; border-radius: 18px; padding: 20px 14px; text-align: center; margin-bottom: 14px;
    animation: fmSuccessPop 0.38s cubic-bezier(0.22, 1, 0.36, 1) both; }
.fm-check-icon { width: 52px; height: 52px; margin: 0 auto 12px auto; border-radius: 50%; background: var(--ok); color: #0E2418;
    font-size: 26px; line-height: 52px; font-weight: 700;
    animation: fmCheckBounce 0.45s cubic-bezier(0.34, 1.56, 0.64, 1) 0.08s both; }
.fm-receipt { display: flex; align-items: center; gap: 12px; background: var(--surface); border-radius: 12px; padding: 10px 12px; margin-top: 14px; text-align: left; }
.fm-thumb { width: 48px; height: 48px; border-radius: 10px; object-fit: cover; flex-shrink: 0; }

.fm-history-row { display: flex; justify-content: space-between; align-items: center; gap: 10px; background: var(--surface);
    border: 1px solid var(--line); border-radius: 12px; padding: 10px 14px; margin-bottom: 8px;
    animation: fmFadeSlideUp 0.32s cubic-bezier(0.22, 1, 0.36, 1) both;
    transition: border-color 0.2s ease, transform 0.18s ease; }
.fm-history-row:hover { border-color: var(--accent); transform: translateY(-1px); }

/* Keep horizontal button/tab rows side-by-side cleanly on narrow iPhones & Androids */
div[data-testid="stHorizontalBlock"] {
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    gap: 8px !important;
    align-items: stretch !important;
}
div[data-testid="stHorizontalBlock"] > div[data-testid="column"],
div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
    min-width: 0 !important;
    flex: 1 1 0 !important;
    width: auto !important;
}

/* Streamlit widgets + smooth button hover/press micro-interactions */
div[data-testid="stCameraInput"] > div { background: var(--surface) !important; border: 1.5px dashed var(--line) !important; border-radius: 16px !important; padding: 4px !important;
    animation: fmFadeSlideUp 0.35s cubic-bezier(0.22, 1, 0.36, 1) both; transition: border-color 0.2s ease; }
div[data-testid="stTextInput"] input, div[data-testid="stNumberInput"] input, div[data-baseweb="select"] > div {
    background-color: var(--surface) !important; color: var(--ink) !important; border: 1px solid var(--line) !important;
    border-radius: 12px !important; min-height: 46px !important; font-size: 16px !important;
    transition: border-color 0.2s ease, box-shadow 0.2s ease; }
div[data-testid="stButton"] > button { border-radius: 12px !important; font-weight: 700 !important; min-height: 46px !important;
    background: var(--surface) !important; color: var(--ink) !important; border: 1px solid var(--line) !important;
    padding: 0 8px !important; font-size: 14px !important; white-space: nowrap !important;
    display: inline-flex !important; align-items: center !important; justify-content: center !important; gap: 6px !important;
    -webkit-tap-highlight-color: transparent;
    transition: transform 0.16s cubic-bezier(0.22, 1, 0.36, 1), box-shadow 0.2s ease, border-color 0.2s ease, filter 0.2s ease !important; }
div[data-testid="stButton"] > button div {
    width: auto !important; flex: 0 1 auto !important; display: inline-flex !important; align-items: center !important; }
div[data-testid="stButton"] > button p { margin: 0 !important; }
.st-key-nav_Attend button, .st-key-nav_Teacher button {
    min-height: 40px !important; border-radius: 11px !important; font-size: 13.5px !important; padding: 0 8px !important; gap: 7px !important; }
div[data-testid="stHorizontalBlock"]:has(.fm-admin-hdr) {
    background: var(--surface); border: 1px solid var(--line); border-radius: 14px;
    padding: 10px 14px; margin-bottom: 12px; align-items: center !important; }
.st-key-adm_exit button {
    min-height: 34px !important; border-radius: 9px !important; font-size: 12.5px !important; padding: 0 10px !important; }
div[data-testid="stButton"] > button:hover {
    transform: translateY(-1px) !important;
    border-color: var(--accent) !important;
    box-shadow: 0 6px 16px rgba(0, 0, 0, 0.28) !important; }
div[data-testid="stButton"] > button:active {
    transform: scale(0.96) translateY(0px) !important;
    box-shadow: none !important; }
div[data-testid="stButton"] > button[kind="primary"] { background: var(--accent) !important; border: none !important; color: var(--on-accent) !important; }
div[data-testid="stButton"] > button[kind="primary"]:hover {
    filter: brightness(1.07) !important;
    box-shadow: 0 8px 22px rgba(52, 179, 166, 0.32) !important; }
div[data-testid="stButton"] > button:focus-visible, input:focus-visible { outline: 3px solid var(--accent) !important; outline-offset: 2px; }
button[data-baseweb="tab"] { color: var(--muted) !important; transition: color 0.2s ease !important; }
button[data-baseweb="tab"][aria-selected="true"] { color: var(--accent) !important; }

/* Adaptive tweaks for compact phones (iPhone SE / mini 320-380px) & wider tablets */
@media (max-width: 380px) {
    .fm-heading { font-size: 18px; }
    .fm-card { padding: 12px; }
    div[data-testid="stButton"] > button { font-size: 13px !important; min-height: 44px !important; }
}
@media (min-width: 768px) {
    .block-container { max-width: 500px !important; padding-top: 2rem !important; }
}
@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation: none !important; transition: none !important; }
}
</style>
"""

NAV_ICON_SPECS = {
    "nav_Attend": (
        15,
        15,
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none">'
        '<path d="M11 6.5C11 6.36739 11.0527 6.24021 11.1464 6.14645C11.2402 6.05268 11.3674 6 11.5 6H12.5C12.6326 6 12.7598 6.05268 12.8536 6.14645C12.9473 6.24021 13 6.36739 13 6.5V7.5C13 7.63261 12.9473 7.75979 12.8536 7.85355C12.7598 7.94732 12.6326 8 12.5 8H11.5C11.3674 8 11.2402 7.94732 11.1464 7.85355C11.0527 7.75979 11 7.63261 11 7.5V6.5Z" fill="black"/>'
        '<path d="M3.5 0C3.63261 0 3.75979 0.0526784 3.85355 0.146447C3.94732 0.240215 4 0.367392 4 0.5V1H12V0.5C12 0.367392 12.0527 0.240215 12.1464 0.146447C12.2402 0.0526784 12.3674 0 12.5 0C12.6326 0 12.7598 0.0526784 12.8536 0.146447C12.9473 0.240215 13 0.367392 13 0.5V1H14C14.5304 1 15.0391 1.21071 15.4142 1.58579C15.7893 1.96086 16 2.46957 16 3V14C16 14.5304 15.7893 15.0391 15.4142 15.4142C15.0391 15.7893 14.5304 16 14 16H2C1.46957 16 0.960859 15.7893 0.585786 15.4142C0.210714 15.0391 0 14.5304 0 14V3C0 2.46957 0.210714 1.96086 0.585786 1.58579C0.960859 1.21071 1.46957 1 2 1H3V0.5C3 0.367392 3.05268 0.240215 3.14645 0.146447C3.24021 0.0526784 3.36739 0 3.5 0ZM1 4V14C1 14.2652 1.10536 14.5196 1.29289 14.7071C1.48043 14.8946 1.73478 15 2 15H14C14.2652 15 14.5196 14.8946 14.7071 14.7071C14.8946 14.5196 15 14.2652 15 14V4H1Z" fill="black"/></svg>',
    ),
    "nav_Teacher": (
        18,
        14,
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 19 15" fill="none">'
        '<path d="M6 11C7.65625 11 9 12.3438 9 14C9 14.5531 8.55313 15 8 15H1C0.446875 15 0 14.5531 0 14C0 12.3438 1.34375 11 3 11H6ZM17 0C18.1031 0 19 0.896875 19 2V11C19 12.0344 18.2125 12.8875 17.2031 12.9906L17 13H10.4031C10.2437 12.2437 9.89375 11.5594 9.4 11H11V10C11 9.44687 11.4469 9 12 9H15C15.5531 9 16 9.44687 16 10V11H17V2H6V3.79063C5.5375 3.60313 5.03125 3.5 4.5 3.5C4.33125 3.5 4.1625 3.50938 4 3.53125V2C4 0.896875 4.89687 0 6 0H17ZM4.5 10C3.11875 10 2 8.88125 2 7.5C2 6.11875 3.11875 5 4.5 5C5.88125 5 7 6.11875 7 7.5C7 8.88125 5.88125 10 4.5 10Z" fill="black"/></svg>',
    ),
}

ADMIN_HEADER_ICON_SVG = (
    '<svg width="32" height="32" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">'
    '<path d="M16 30.6667C8.59063 29.02 2.66663 22.0293 2.66663 14.6667V6.66667L16 1.33334L29.3333 6.66667V14.6667C29.3333 22.032 23.4093 29.02 16 30.6667ZM5.33329 8V14.6667C5.40949 17.7495 6.49377 20.7225 8.4202 23.1305C10.3466 25.5385 13.009 27.2489 16 28C18.9909 27.2489 21.6533 25.5385 23.5797 23.1305C25.5061 20.7225 26.5904 17.7495 26.6666 14.6667V8L16 4L5.33329 8Z" fill="currentColor"/>'
    '<path d="M16 14.6667C17.8409 14.6667 19.3333 13.1743 19.3333 11.3333C19.3333 9.49238 17.8409 8 16 8C14.159 8 12.6666 9.49238 12.6666 11.3333C12.6666 13.1743 14.159 14.6667 16 14.6667Z" fill="currentColor"/>'
    '<path d="M9.33337 20C9.99034 21.1978 10.9539 22.1994 12.1253 22.9023C13.2968 23.6051 14.634 23.984 16 24C17.3661 23.984 18.7033 23.6051 19.8747 22.9023C21.0462 22.1994 22.0097 21.1978 22.6667 20C22.6334 17.472 18.2107 16 16 16C13.7774 16 9.36671 17.472 9.33337 20Z" fill="currentColor"/>'
    '</svg>'
)


def _nav_icon_css() -> str:
    """Build masked CSS icon rules for Streamlit top navigation buttons."""
    rules = []
    for key, (w, h, svg) in NAV_ICON_SPECS.items():
        uri = f"data:image/svg+xml,{quote(svg)}"
        rules.append(
            f'.st-key-{key} button::before {{ content: ""; display: inline-block; '
            f'width: {w}px; height: {h}px; flex-shrink: 0; background-color: currentColor; '
            f'-webkit-mask: url("{uri}") no-repeat center / contain; '
            f'mask: url("{uri}") no-repeat center / contain; }}'
        )
    return "<style>\n" + "\n".join(rules) + "\n</style>"


st.markdown(CLEAN_UI_CSS + _nav_icon_css(), unsafe_allow_html=True)


@st.cache_resource
def get_service() -> AttendanceService:
    return AttendanceService()


def make_initials(name: str) -> str:
    parts = [p[0].upper() for p in name.strip().split() if p]
    return "".join(parts[:2]) or "ST"


def to_thumb_b64(raw_bytes: bytes) -> str:
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    img.thumbnail((160, 160))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def get_high_accuracy_location(key: str) -> dict | None:
    """Request high-accuracy browser GPS (with coarse fallback on timeout)."""
    js = (
        "new Promise((resolve) => {"
        "  if (!navigator.geolocation) { resolve({error: {code: 0, message: 'No geolocation'}}); return; }"
        "  const pick = (p) => resolve({coords: {"
        "    latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy: p.coords.accuracy"
        "  }});"
        "  const fail = (e) => resolve({error: {code: e.code, message: e.message}});"
        "  navigator.geolocation.getCurrentPosition(pick, (err) => {"
        "    if (err.code === 3) {"
        "      navigator.geolocation.getCurrentPosition(pick, fail, {enableHighAccuracy: false, timeout: 5000, maximumAge: 30000});"
        "    } else { fail(err); }"
        "  }, {enableHighAccuracy: true, timeout: 10000, maximumAge: 5000});"
        "})"
    )
    return streamlit_js_eval(js_expressions=js, want_output=True, key=key)


def render_logs_view(service: AttendanceService, key_prefix: str) -> None:
    subj = st.text_input("Filter by Subject", placeholder="e.g. CS-101", key=f"{key_prefix}_subj")
    logs = service.get_attendance_logs(subject=subj)
    if not logs:
        st.info("No attendance records found.")
        return
    df = pd.DataFrame(logs)
    if "marked_at" in df.columns:
        df["time"] = pd.to_datetime(df["marked_at"], utc=True).dt.tz_convert(IST).dt.strftime("%I:%M %p")
    cols = [c for c in ["date", "time", "period", "subject", "id_no", "name", "status", "similarity"] if c in df.columns]
    df_view = df[cols]
    st.dataframe(df_view, use_container_width=True, hide_index=True)
    buf = io.StringIO()
    df_view.to_csv(buf, index=False)
    st.download_button("Export CSV", buf.getvalue(), "attendance_logs.csv", "text/csv", key=f"{key_prefix}_dl", use_container_width=True)


def render_admin_directory(
    title: str,
    key_prefix: str,
    search_placeholder: str,
    fetch_fn,
    display_cols: list[str],
    format_label,
    get_id,
    delete_fn,
    delete_label: str,
    empty_msg: str,
) -> None:
    """Render searchable table and confirmed delete action for Admin directory tabs."""
    st.markdown(f'<div class="fm-section-label">{html.escape(title)}</div>', unsafe_allow_html=True)
    flash = st.session_state.pop(f"{key_prefix}_msg", None)
    if flash:
        st.success(flash)

    query = st.text_input("Search", placeholder=search_placeholder, key=f"{key_prefix}_search")
    try:
        rows = fetch_fn(query)
    except AttendanceAppError as err:
        st.error(err.message)
        return

    if not rows:
        st.info(empty_msg)
        return

    df = pd.DataFrame(rows)
    cols = [c for c in display_cols if c in df.columns]
    st.caption(f"{len(rows)} record(s)")
    st.dataframe(df[cols], use_container_width=True, hide_index=True)

    if st.session_state.pop(f"{key_prefix}_reset_confirm", False):
        st.session_state[f"{key_prefix}_confirm"] = False
        st.session_state.pop(f"{key_prefix}_pick", None)

    pick_idx = st.selectbox(
        "Select record",
        options=range(len(rows)),
        format_func=lambda i: format_label(rows[i]),
        key=f"{key_prefix}_pick",
    )
    target_id = get_id(rows[pick_idx])
    confirmed = st.checkbox(f"Confirm deleting {target_id}", key=f"{key_prefix}_confirm")
    if st.button(delete_label, key=f"{key_prefix}_del", use_container_width=True):
        if not confirmed:
            st.warning("Check the confirmation box first.")
        else:
            try:
                if delete_fn(target_id):
                    st.session_state[f"{key_prefix}_reset_confirm"] = True
                    st.session_state[f"{key_prefix}_msg"] = f"Deleted {target_id}."
                    st.rerun()
                else:
                    st.error("Record not found.")
            except AttendanceAppError as err:
                st.error(err.message)


def render_student_history(service: AttendanceService, student_id: str) -> None:
    if not student_id:
        return
    items, _ = service.get_recent_checkins(limit=30)
    my_items = [i for i in items if i["id_no"].upper() == student_id.upper()][:4]
    if not my_items:
        return

    st.markdown('<div class="fm-section-label">Your recent check-ins</div>', unsafe_allow_html=True)
    rows = []
    for item in my_items:
        subj = html.escape(item["subject"] or "CLASS")
        when = html.escape(item["when"])
        status = html.escape(item["status"])
        rows.append(
            f'<div class="fm-history-row">'
            f'  <div>'
            f'    <div style="font-size:14px;font-weight:600;color:var(--ink);">{subj}</div>'
            f'    <div style="font-size:12px;color:var(--muted);">{when}</div>'
            f'  </div>'
            f'  <span class="fm-pill-ok">{status}</span>'
            f'</div>'
        )
    st.markdown("".join(rows), unsafe_allow_html=True)


try:
    service = get_service()
except Exception as exc:
    st.error(f"Startup Error: {exc}")
    st.stop()

# Restore remembered teacher login
ls_sync = st.session_state.pop("ls_sync", None)
if ls_sync:
    action, tok = ls_sync
    if action == "set":
        streamlit_js_eval(
            js_expressions=f"localStorage.setItem('fm_teacher_token', {json.dumps(tok)});",
            key=f"ls_set_{tok[:8]}",
        )
    elif action == "clear":
        streamlit_js_eval(
            js_expressions="localStorage.removeItem('fm_teacher_token');",
            key="ls_clear_teacher",
        )
elif not st.session_state.get("teacher"):
    stored_token = streamlit_js_eval(
        js_expressions="localStorage.getItem('fm_teacher_token');",
        want_output=True,
        key="ls_get_teacher",
    )
    if stored_token:
        restored = service.get_teacher_by_session_token(stored_token)
        if restored:
            st.session_state["teacher"] = restored
            st.session_state["teacher_token"] = stored_token

now_ist = datetime.now(IST)
active_session = service.get_active_session()

# Hidden Admin Route (?portal=admin or ?admin=1)
is_admin_route = st.query_params.get("portal") == "admin" or st.query_params.get("admin") == "1"

if is_admin_route:
    top_l, top_r = st.columns([2.5, 1.15])
    top_l.markdown(
        f'<div class="fm-admin-hdr" style="display:flex;align-items:center;gap:10px;">'
        f'  <span style="color:var(--ink);display:inline-flex;flex-shrink:0;">{ADMIN_HEADER_ICON_SVG}</span>'
        f'  <div>'
        f'    <div class="fm-heading" style="margin:0;font-size:18px;line-height:1.15;">Admin Portal</div>'
        f'    <div style="font-size:11px;color:var(--accent);font-family:monospace;">Hidden route: ?portal=admin</div>'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if top_r.button("Exit Admin", use_container_width=True, key="adm_exit"):
        st.query_params.clear()
        st.rerun()

    if not st.session_state.get("is_admin"):
        admin_pwd = st.text_input("Admin Password", type="password", key="adm_login_pwd")
        if st.button("Sign In", type="primary", use_container_width=True):
            expected = os.getenv("ADMIN_PASSWORD", "")
            if expected and admin_pwd == expected:
                st.session_state["is_admin"] = True
                st.rerun()
            else:
                st.error("Incorrect password.")
    else:
        tab_id, tab_teacher, tab_logs = st.tabs(["ID Cards", "Teachers", "Logs"])
        with tab_id:
            c_id = st.text_input("Student ID No.", placeholder="IAER/20XX/XXXX", key="adm_id")
            c_name = st.text_input("Full Name", key="adm_name")
            r1, r2 = st.columns(2)
            c_dept = r1.text_input("Department", key="adm_dept")
            c_batch = r2.text_input("Batch", key="adm_batch")
            c_email = st.text_input("College Email", key="adm_email")
            c_photo = st.file_uploader("Official ID Photo", type=["jpg", "jpeg", "png"], key="adm_photo")
            if c_photo is not None:
                st.image(c_photo, width=120)
            if st.button("Save ID Record", type="primary", use_container_width=True):
                if c_photo is None:
                    st.error("Please upload an official ID photo.")
                else:
                    try:
                        with st.spinner("Saving record..."):
                            service.add_college_id_card(c_id, c_name, c_dept, c_batch, c_email, c_photo.getvalue())
                        st.success(f"Saved ID record for {c_id.strip().upper()}.")
                    except AttendanceAppError as err:
                        st.error(err.message)
            render_admin_directory(
                title="Saved ID Cards",
                key_prefix="adm_ids",
                search_placeholder="Search by ID No. or Name",
                fetch_fn=service.list_id_cards,
                display_cols=["id_no", "name", "department", "batch", "email"],
                format_label=lambda r: f"{r['id_no']} — {r['name']}",
                get_id=lambda r: r["id_no"],
                delete_fn=service.delete_id_card,
                delete_label="Delete Selected ID Card",
                empty_msg="No ID-card records found.",
            )

        with tab_teacher:
            t_name = st.text_input("Full Name", key="new_t_name")
            t_email = st.text_input("Email", key="new_t_email")
            t_dept = st.text_input("Department", key="new_t_dept")
            t_pwd = st.text_input("Password (min 6 chars)", type="password", key="new_t_pwd")
            if st.button("Add Teacher", type="primary", use_container_width=True):
                try:
                    saved = service.create_teacher(t_name, t_email, t_dept, t_pwd)
                    st.success(f"Added {saved['name']}.")
                except AttendanceAppError as err:
                    st.error(err.message)
            render_admin_directory(
                title="Saved Teachers",
                key_prefix="adm_teachers",
                search_placeholder="Search by Name, Email, or Department",
                fetch_fn=service.list_teachers,
                display_cols=["name", "email", "department"],
                format_label=lambda r: f"{r['name']} ({r['email']})",
                get_id=lambda r: r["email"],
                delete_fn=service.delete_teacher,
                delete_label="Remove Selected Teacher",
                empty_msg="No teacher accounts found.",
            )

        with tab_logs:
            render_logs_view(service, "admin")
            if st.button("Sign Out Admin", use_container_width=True):
                st.session_state["is_admin"] = False
                st.rerun()
    st.stop()

# Clean 2-Tab Navigation (Attend | Teacher)
if "nav" not in st.session_state or st.session_state["nav"] not in {"Attend", "Teacher"}:
    st.session_state["nav"] = "Attend"

page = st.session_state["nav"]
showing_receipt = (
    page == "Attend"
    and bool(st.session_state.get("last_checkin"))
    and not st.session_state.get("editing_id")
    and bool(st.session_state.get("stu_id") and st.session_state.get("stu_name"))
)
if not showing_receipt:
    nav_cols = st.columns(2)
    for idx, (key, label) in enumerate([("Attend", "Attend"), ("Teacher", "Teacher")]):
        btn_type = "primary" if page == key else "secondary"
        if nav_cols[idx].button(label, type=btn_type, use_container_width=True, key=f"nav_{key}"):
            st.session_state["nav"] = key
            st.rerun()

# ---------------------------------------------------------
# 1. ATTEND SCREEN (PROGRESSIVE 2-STEP FLOW)
# ---------------------------------------------------------
if page == "Attend":
    loc = get_high_accuracy_location("loc_attend")
    lat = lon = acc = None
    if loc and "coords" in loc:
        lat, lon, acc = loc["coords"]["latitude"], loc["coords"]["longitude"], loc["coords"]["accuracy"]

    if active_session:
        subj_code = html.escape(active_session["subject"])
        subj_title = html.escape(active_session.get("subject_title", "Class in session"))
        room_name = html.escape(active_session.get("room", "Campus"))
        sub_line = f"{room_name} · {now_ist.strftime('%I:%M %p')}"
    else:
        subj_code, subj_title = "", "No class right now"
        sub_line = "Your teacher hasn't started a session yet."
    gps_badge = (
        '<span class="fm-pill-ok">Location on</span>'
        if lat is not None
        else '<span class="fm-pill-warn">Turn on location</span>'
    )

    st.markdown(
        f"""
        <div class="fm-card">
          <div class="fm-row-between">
            <span class="fm-pill-subj">{subj_code}</span>
            {gps_badge}
          </div>
          <div class="fm-heading">{subj_title}</div>
          <div class="fm-subtext">{sub_line}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    saved_id = st.session_state.get("stu_id", "")
    saved_name = st.session_state.get("stu_name", "")
    editing_id = st.session_state.get("editing_id", not (saved_id and saved_name))

    # Step 1: Identify Student (Collapsed into compact pill once saved)
    if editing_id or not (saved_id and saved_name):
        st.markdown('<div class="fm-section-label">Who are you?</div>', unsafe_allow_html=True)
        in_id = st.text_input("Student ID", value=saved_id, placeholder="e.g. IAER/20XX/XXXX", key="att_id_in")
        summary = service.get_student_summary(in_id) if in_id.strip() else None
        in_name = st.text_input(
            "Full Name",
            value=(summary["name"] if summary else saved_name),
            placeholder="As on your ID card",
            key="att_name_in",
        )
        if st.button("Continue", type="primary", use_container_width=True):
            if in_id.strip() and in_name.strip():
                st.session_state["stu_id"] = in_id.strip().upper()
                st.session_state["stu_name"] = in_name.strip()
                st.session_state["editing_id"] = False
                st.rerun()
            else:
                st.error("Please enter both your Student ID and Full Name.")
    else:
        c_info, c_edit = st.columns([3, 1.1])
        c_info.markdown(
            f"""
            <div class="fm-card" style="padding:12px 14px;margin-bottom:0;">
              <div class="fm-student-bar">
                <div class="fm-avatar">{html.escape(make_initials(saved_name))}</div>
                <div>
                  <div style="font-size:15px;font-weight:600;color:var(--ink);">{html.escape(saved_name)}</div>
                  <div style="font-size:12px;color:var(--muted);">{html.escape(saved_id)}</div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if c_edit.button("Switch", use_container_width=True):
            st.session_state["editing_id"] = True
            st.session_state.pop("last_checkin", None)
            st.session_state.pop("liveness_token", None)
            st.rerun()

        # Step 2: Check-in or Receipt
        last = st.session_state.get("last_checkin")
        if last:
            st.markdown(
                f"""
                <div class="fm-success">
                  <div class="fm-check-icon">✓</div>
                  <div style="font-size:20px;font-weight:700;color:var(--ink);">You're marked present</div>
                  <div style="font-size:13px;color:var(--muted);margin-top:4px;">
                    Subject: <b style="color:var(--ink);">{html.escape(last['subject'])}</b>
                  </div>
                  <div class="fm-receipt">
                    <img class="fm-thumb" src="data:image/jpeg;base64,{last['photo_b64']}" />
                    <div>
                      <div style="font-size:14px;font-weight:600;color:var(--ink);">{html.escape(last['name'])}</div>
                      <div style="font-size:12px;color:var(--ok);">{html.escape(last['time_ist'])} · Face match {last['similarity']}%</div>
                    </div>
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button("Done", use_container_width=True):
                st.session_state.pop("last_checkin", None)
                st.rerun()
        else:
            st.markdown('<div class="fm-section-label">Check in</div>', unsafe_allow_html=True)
            session_code = st.text_input("6-Digit Class Code", max_chars=6, placeholder="Code shown by teacher")
            if "liveness_token" not in st.session_state:
                st.session_state["liveness_token"] = (
                    secrets.choice(["blink", "turn_left", "turn_right", "smile"]),
                    secrets.token_hex(6),
                )
            challenge, nonce = st.session_state["liveness_token"]
            live_res = liveness_camera(challenge=challenge, nonce=nonce, key="att_liveness_cam")

            if st.button("Mark attendance", type="primary", use_container_width=True):
                if not (
                    isinstance(live_res, dict)
                    and live_res.get("liveness_passed")
                    and live_res.get("challenge") == challenge
                    and live_res.get("nonce") == nonce
                    and live_res.get("image_b64")
                ):
                    st.error("Please complete the live face check first.")
                else:
                    try:
                        raw_bytes = base64.b64decode(live_res["image_b64"])
                        with st.spinner("Checking your face and location..."):
                            res = service.mark_attendance(
                                id_no=saved_id,
                                name=saved_name,
                                raw_camera_bytes=raw_bytes,
                                session_code=session_code,
                                student_lat=lat,
                                student_lon=lon,
                                gps_accuracy=acc,
                            )
                        st.session_state["last_checkin"] = {
                            **res,
                            "photo_b64": to_thumb_b64(raw_bytes),
                        }
                        st.session_state.pop("liveness_token", None)
                        st.rerun()
                    except AttendanceAppError as err:
                        st.error(err.message)
                    except Exception:
                        st.error("Could not verify attendance. Please try again.")

        render_student_history(service, saved_id)

# ---------------------------------------------------------
# 2. TEACHER PORTAL
# ---------------------------------------------------------
elif page == "Teacher":
    teacher = st.session_state.get("teacher")
    if not teacher:
        st.markdown(
            '<div class="fm-card">'
            '  <div class="fm-heading" style="margin-top:0;">Teacher Sign In</div>'
            '  <div class="fm-subtext">Start a class session or view attendance logs.</div>'
            '</div>',
            unsafe_allow_html=True,
        )
        t_email = st.text_input("Email", key="t_login_email")
        t_pwd = st.text_input("Password", type="password", key="t_login_pwd")
        if st.button("Sign In", type="primary", use_container_width=True):
            try:
                auth_teacher = service.authenticate_teacher(t_email, t_pwd)
                tok = service.create_teacher_session(auth_teacher["email"])
                st.session_state["teacher"] = auth_teacher
                st.session_state["teacher_token"] = tok
                st.session_state["ls_sync"] = ("set", tok)
                st.rerun()
            except AttendanceAppError as err:
                st.error(err.message)
    else:
        top_l, top_r = st.columns([3, 1.1])
        top_l.markdown(f'<div style="padding-top:10px;font-weight:600;">{html.escape(teacher["name"])}</div>', unsafe_allow_html=True)
        if top_r.button("Logout", use_container_width=True):
            service.revoke_teacher_session(st.session_state.get("teacher_token", ""))
            st.session_state.pop("teacher", None)
            st.session_state.pop("teacher_token", None)
            st.session_state["ls_sync"] = ("clear", "")
            st.rerun()

        tab_code, tab_logs = st.tabs(["Start Class", "Attendance Logs"])
        with tab_code:
            default_shift = 0 if now_ist.hour < 13 else 1
            shift = st.radio("Shift", ["Before 1 PM", "After 1 PM"], index=default_shift, horizontal=True)
            c1, c2 = st.columns(2)
            period_num = c1.selectbox("Period", ["Period 1", "Period 2", "Period 3", "Period 4"])
            subject = c2.text_input("Subject Code", value="CS-101")
            c3, c4 = st.columns(2)
            subject_title = c3.text_input("Subject Name", value="Data Structures")
            room = c4.text_input("Room", value="Room 304")
            period = f"{shift} - {period_num}"

            with st.expander("Advanced settings"):
                c5, c6 = st.columns(2)
                default_radius = min(10, max(2, int(os.getenv("GEOFENCE_RADIUS_METERS", "10"))))
                radius = c5.number_input("Radius (m)", 2, 10, default_radius)
                ttl = c6.number_input("Code TTL (sec)", 20, 180, int(os.getenv("SESSION_CODE_TTL_SECONDS", "60")))

            t_loc = get_high_accuracy_location("loc_teacher")
            c_lat = float(t_loc["coords"]["latitude"]) if t_loc and "coords" in t_loc else (float(os.getenv("CLASSROOM_LAT")) if os.getenv("CLASSROOM_LAT") else None)
            c_lon = float(t_loc["coords"]["longitude"]) if t_loc and "coords" in t_loc else (float(os.getenv("CLASSROOM_LON")) if os.getenv("CLASSROOM_LON") else None)

            if c_lat is not None and c_lon is not None:
                if st.button("Generate Class Code", type="primary", use_container_width=True):
                    s = service.create_class_session(
                        subject, period, c_lat, c_lon, float(radius), int(ttl),
                        teacher_email=teacher["email"], room=room, subject_title=subject_title,
                    )
                    st.markdown(
                        f'<div class="fm-card" style="text-align:center;margin-top:12px;">'
                        f'  <div class="fm-section-label" style="margin-top:0;">Share this code with students</div>'
                        f'  <div style="font-size:38px;font-weight:800;letter-spacing:8px;color:var(--accent);margin:6px 0;">{html.escape(s["code"])}</div>'
                        f'  <div class="fm-subtext">{html.escape(s["subject"])} · valid for {ttl} seconds</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.warning("Allow browser location access to start a class session.")

        with tab_logs:
            render_logs_view(service, "teacher")