import base64
import html
import io
import json
import os
from datetime import datetime

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from PIL import Image
from streamlit_js_eval import get_geolocation, streamlit_js_eval

from exceptions import AttendanceAppError
from services import IST, AttendanceService

load_dotenv(override=True)
st.set_page_config(
    page_title="FaceMark Attendance",
    layout="centered",
    initial_sidebar_state="collapsed",
)

MOBILE_DARK_CSS = """
<style>
#MainMenu, header, footer, [data-testid="stToolbar"], [data-testid="stSidebar"], [data-testid="collapsedControl"] {
    display: none !important;
}
html, body, [data-testid="stAppViewContainer"], .main {
    background-color: #0d0f14 !important;
    color: #f1f5f9 !important;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif !important;
}
.block-container {
    max-width: 460px !important;
    padding: 0.75rem 0.9rem 2.2rem 0.9rem !important;
    margin: 0 auto !important;
}
.fm-phone-shell {
    background: #13161e;
    border: 1px solid #232734;
    border-radius: 22px;
    padding: 14px;
    margin-bottom: 10px;
}
.fm-header-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
}
.fm-badge-subj {
    background: rgba(99, 102, 241, 0.2);
    color: #818cf8;
    border: 1px solid rgba(129, 140, 248, 0.35);
    padding: 3px 9px;
    border-radius: 7px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.3px;
}
.fm-time {
    color: #94a3b8;
    font-size: 12.5px;
    margin-left: 8px;
}
.fm-gps-ok {
    background: rgba(16, 185, 129, 0.14);
    color: #34d399;
    border: 1px solid rgba(16, 185, 129, 0.35);
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
    white-space: nowrap;
}
.fm-gps-warn {
    background: rgba(245, 158, 11, 0.14);
    color: #fbbf24;
    border: 1px solid rgba(245, 158, 11, 0.35);
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
    white-space: nowrap;
}
.fm-title {
    font-size: 19px;
    font-weight: 700;
    color: #f8fafc;
    margin: 8px 0 2px 0;
}
.fm-date {
    font-size: 12.5px;
    color: #94a3b8;
}
.fm-id-card {
    display: flex;
    align-items: center;
    gap: 12px;
    background: #181b24;
    border: 1px solid #262b38;
    border-radius: 14px;
    padding: 11px 13px;
    margin: 6px 0 12px 0;
}
.fm-avatar {
    width: 42px;
    height: 42px;
    border-radius: 11px;
    background: linear-gradient(135deg, #6366f1, #7c3aed);
    color: #ffffff;
    font-weight: 700;
    font-size: 15px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}
.fm-id-name {
    font-size: 14.5px;
    font-weight: 600;
    color: #f8fafc;
    line-height: 1.25;
}
.fm-id-roll {
    font-size: 12px;
    color: #94a3b8;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.fm-success-card {
    background: linear-gradient(180deg, rgba(16, 185, 129, 0.15) 0%, rgba(18, 22, 30, 0.96) 65%);
    border: 1px solid rgba(16, 185, 129, 0.38);
    border-radius: 20px;
    padding: 22px 16px 16px 16px;
    text-align: center;
    margin: 6px 0 14px 0;
}
.fm-check-circle {
    width: 56px;
    height: 56px;
    margin: 0 auto 12px auto;
    border-radius: 50%;
    background: rgba(16, 185, 129, 0.16);
    border: 1px solid rgba(16, 185, 129, 0.45);
    color: #34d399;
    font-size: 26px;
    line-height: 54px;
    font-weight: 700;
}
.fm-verified-pill {
    display: inline-block;
    background: rgba(16, 185, 129, 0.18);
    color: #34d399;
    border: 1px solid rgba(16, 185, 129, 0.35);
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.7px;
    margin-bottom: 8px;
}
.fm-success-inner {
    display: flex;
    align-items: center;
    gap: 12px;
    background: #11141b;
    border: 1px solid #262b38;
    border-radius: 14px;
    padding: 11px;
    margin-top: 14px;
    text-align: left;
}
.fm-thumb {
    width: 58px;
    height: 58px;
    border-radius: 10px;
    object-fit: cover;
    border: 1px solid #2d3343;
    flex-shrink: 0;
}
.fm-recent-hdr {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin: 14px 2px 8px 2px;
    font-size: 11.5px;
    color: #94a3b8;
    letter-spacing: 0.6px;
    font-weight: 700;
}
.fm-recent-list {
    max-height: 230px;
    overflow-y: auto;
    padding-right: 2px;
}
.fm-recent-item {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    background: #161922;
    border: 1px solid #242936;
    border-radius: 12px;
    padding: 9px 11px;
    margin-bottom: 8px;
}
.fm-recent-thumb {
    width: 34px;
    height: 34px;
    border-radius: 8px;
    object-fit: cover;
    background: rgba(99, 102, 241, 0.16);
    flex-shrink: 0;
}
.fm-present-pill {
    background: rgba(16, 185, 129, 0.14);
    color: #34d399;
    border: 1px solid rgba(16, 185, 129, 0.35);
    padding: 3px 9px;
    border-radius: 7px;
    font-size: 11.5px;
    font-weight: 600;
    flex-shrink: 0;
}
/* Dark input & camera styling */
div[data-testid="stCameraInput"] > div {
    background: #151822 !important;
    border: 1.5px dashed #333a4d !important;
    border-radius: 18px !important;
    padding: 6px !important;
}
div[data-testid="stTextInput"] input,
div[data-testid="stNumberInput"] input {
    background-color: #181b24 !important;
    color: #f8fafc !important;
    border: 1px solid #2b3142 !important;
    border-radius: 11px !important;
}
div[data-testid="stButton"] > button {
    border-radius: 12px !important;
    font-weight: 600 !important;
    min-height: 44px !important;
}
div[data-testid="stButton"] > button[kind="primary"] {
    background: linear-gradient(135deg, #6366f1, #7c3aed) !important;
    border: none !important;
    color: #ffffff !important;
}
</style>
"""

st.markdown(MOBILE_DARK_CSS, unsafe_allow_html=True)


@st.cache_resource
def get_service() -> AttendanceService:
    return AttendanceService()


def make_initials(name: str) -> str:
    parts = [p[0].upper() for p in name.strip().split() if p]
    return ("".join(parts[:2]) or "ST")


def to_thumb_b64(raw_bytes: bytes) -> str:
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    img.thumbnail((180, 180))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def render_logs_view(service: AttendanceService, key_prefix: str) -> None:
    subj = st.text_input("Filter by Subject (optional)", placeholder="e.g. CS101", key=f"{key_prefix}_subj")
    logs = service.get_attendance_logs(subject=subj)
    if not logs:
        st.info("No attendance records yet.")
        return
    df = pd.DataFrame(logs)
    if "marked_at" in df.columns:
        df["time"] = pd.to_datetime(df["marked_at"], utc=True).dt.tz_convert(IST).dt.strftime("%I:%M %p")
    cols = [c for c in ["date", "time", "period", "subject", "id_no", "name", "status", "similarity", "distance_m"] if c in df.columns]
    df_view = df[cols]
    st.dataframe(df_view, use_container_width=True, hide_index=True)
    buf = io.StringIO()
    df_view.to_csv(buf, index=False)
    st.download_button("Download CSV", buf.getvalue(), "attendance_logs.csv", "text/csv", key=f"{key_prefix}_dl")


def render_recent_checkins(service: AttendanceService) -> None:
    items, total = service.get_recent_checkins(limit=6)
    st.markdown(
        f'<div class="fm-recent-hdr"><span>RECENT CHECK-INS</span><span>{total} records</span></div>',
        unsafe_allow_html=True,
    )
    if not items:
        st.caption("No check-ins recorded yet.")
        return

    rows_html = ['<div class="fm-recent-list">']
    for item in items:
        subj = html.escape(item["subject"] or "CLASS")
        period = html.escape(item["period"] or "")
        id_no = html.escape(item["id_no"])
        when = html.escape(item["when"])
        status = html.escape(item["status"])
        initials = html.escape(make_initials(item.get("name", "") or id_no))
        thumb = item["photo_url"]
        if thumb:
            img_tag = f'<img class="fm-recent-thumb" src="{html.escape(thumb)}" />'
        else:
            img_tag = f'<div class="fm-recent-thumb" style="display:flex;align-items:center;justify-content:center;color:#818cf8;font-size:11px;font-weight:700;">{initials}</div>'
        rows_html.append(
            f'<div class="fm-recent-item">'
            f'  <div style="display:flex;align-items:center;gap:10px;min-width:0;">'
            f'    {img_tag}'
            f'    <div style="min-width:0;">'
            f'      <div style="font-size:13px;font-weight:600;color:#f8fafc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{subj} • {period}</div>'
            f'      <div style="font-size:11.5px;color:#94a3b8;font-family:monospace;">{id_no} • {when}</div>'
            f'    </div>'
            f'  </div>'
            f'  <span class="fm-present-pill">{status}</span>'
            f'</div>'
        )
    rows_html.append("</div>")
    st.markdown("".join(rows_html), unsafe_allow_html=True)


try:
    service = get_service()
except Exception as exc:
    st.error(f"Startup Error: {exc}")
    st.stop()

# Persist or restore remembered teacher login via browser localStorage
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

# Hidden Admin Portal: accessible only via ?portal=admin or ?admin=1
is_admin_route = (
    st.query_params.get("portal") == "admin"
    or st.query_params.get("admin") == "1"
)

if is_admin_route:
    top_l, top_r = st.columns([3, 1.3])
    top_l.markdown('<div class="fm-phone-shell" style="margin-bottom:8px;"><div class="fm-title" style="margin:0;">College Admin</div></div>', unsafe_allow_html=True)
    if top_r.button("Back to App", use_container_width=True):
        st.query_params.clear()
        st.rerun()

    if not st.session_state.get("is_admin"):
        admin_pwd = st.text_input("Admin Password", type="password", key="adm_login_pwd")
        if st.button("Admin Login", type="primary", use_container_width=True):
            expected = os.getenv("ADMIN_PASSWORD", "")
            if expected and admin_pwd == expected:
                st.session_state["is_admin"] = True
                st.rerun()
            else:
                st.error("Invalid Admin Password.")
    else:
        c1, c2 = st.columns([3, 1])
        c1.success("Signed in as College Admin")
        if c2.button("Logout"):
            st.session_state["is_admin"] = False
            st.rerun()

        tab_id, tab_teacher, tab_logs = st.tabs(["ID-Card", "Teachers", "Logs"])
        with tab_id:
            r1, r2 = st.columns(2)
            c_id = r1.text_input("Student ID No.", key="adm_id")
            c_name = r2.text_input("Student Full Name", key="adm_name")
            r3, r4 = st.columns(2)
            c_dept = r3.text_input("Department", key="adm_dept")
            c_batch = r4.text_input("Batch / Year", key="adm_batch")
            c_email = st.text_input("College Email", key="adm_email")
            c_photo = st.file_uploader("Upload Official ID-Card Photo", type=["jpg", "jpeg", "png"], key="adm_photo")
            if c_photo is not None:
                st.success(f"Uploaded: {c_photo.name}")
                st.image(c_photo, caption="ID-Card Photo Preview", width=160)

            if st.button("Save ID-Card Record", type="primary", use_container_width=True):
                if c_photo is None:
                    st.error("Please upload an official ID-Card photo first.")
                else:
                    try:
                        with st.spinner("Saving to MongoDB Atlas + S3..."):
                            service.add_college_id_card(c_id, c_name, c_dept, c_batch, c_email, c_photo.getvalue())
                        st.success(f"ID-Card saved for {c_id.strip().upper()}.")
                    except AttendanceAppError as err:
                        st.error(f"[{err.error_code}] {err.message}")

        with tab_teacher:
            t_name = st.text_input("Teacher Full Name", key="new_t_name")
            t_email = st.text_input("Teacher Email", key="new_t_email")
            t_dept = st.text_input("Department", key="new_t_dept")
            t_pwd = st.text_input("Password (min 6 chars)", type="password", key="new_t_pwd")
            if st.button("Save Teacher Account", type="primary", use_container_width=True):
                try:
                    saved = service.create_teacher(t_name, t_email, t_dept, t_pwd)
                    st.success(f"Teacher saved: {saved['name']} ({saved['email']})")
                except AttendanceAppError as err:
                    st.error(f"[{err.error_code}] {err.message}")

        with tab_logs:
            render_logs_view(service, "admin")
    st.stop()

# Public Mobile 3-tab Navigation (Admin is hidden)
if "nav" not in st.session_state or st.session_state["nav"] not in {"Attend", "Register", "Teacher"}:
    st.session_state["nav"] = "Attend"

nav_cols = st.columns(3)
for idx, (key, label) in enumerate([
    ("Attend", "Attend"),
    ("Register", "Register"),
    ("Teacher", "Teacher"),
]):
    btn_type = "primary" if st.session_state["nav"] == key else "secondary"
    if nav_cols[idx].button(label, type=btn_type, use_container_width=True, key=f"nav_{key}"):
        st.session_state["nav"] = key
        st.rerun()

page = st.session_state["nav"]

# ---------------------------------------------------------
# SCREEN 1 & 2: MOBILE STUDENT ATTENDANCE
# ---------------------------------------------------------
if page == "Attend":
    loc = get_geolocation()
    lat = lon = acc = None
    if loc and "coords" in loc:
        lat, lon, acc = loc["coords"]["latitude"], loc["coords"]["longitude"], loc["coords"]["accuracy"]

    subj_code = html.escape(active_session["subject"] if active_session else "CLASS")
    subj_title = html.escape(active_session.get("subject_title", "Campus Attendance") if active_session else "Campus Attendance")
    room_name = html.escape(active_session.get("room", "Classroom") if active_session else "Classroom")
    gps_badge = (
        f'<span class="fm-gps-ok">● {room_name} • GPS</span>'
        if lat is not None
        else '<span class="fm-gps-warn">● Enable GPS</span>'
    )

    st.markdown(
        f"""
        <div class="fm-phone-shell">
          <div class="fm-header-top">
            <div><span class="fm-badge-subj">{subj_code}</span><span class="fm-time">{now_ist.strftime("%H:%M")}</span></div>
            {gps_badge}
          </div>
          <div class="fm-title">{subj_title}</div>
          <div class="fm-date">{now_ist.strftime("%a, %d %b %Y")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    saved_id = st.session_state.get("stu_id", "")
    saved_name = st.session_state.get("stu_name", "")
    editing_id = st.session_state.get("editing_id", not (saved_id and saved_name))

    if not editing_id and saved_id and saved_name:
        c_card, c_btn = st.columns([3.2, 1.3])
        c_card.markdown(
            f"""
            <div class="fm-id-card" style="margin:0;">
              <div class="fm-avatar">{html.escape(make_initials(saved_name))}</div>
              <div>
                <div class="fm-id-name">{html.escape(saved_name)}</div>
                <div class="fm-id-roll">Roll: {html.escape(saved_id)}</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if c_btn.button("Change ID", use_container_width=True):
            st.session_state["editing_id"] = True
            st.rerun()
    else:
        c1, c2 = st.columns(2)
        in_id = c1.text_input("ID No.", value=saved_id, placeholder="IAER/2026/0060", key="att_id_in")
        summary = service.get_student_summary(in_id) if in_id.strip() else None
        in_name = c2.text_input("Full Name", value=(summary["name"] if summary else saved_name), placeholder="Your name", key="att_name_in")
        if st.button("Confirm ID", use_container_width=True):
            if in_id.strip() and in_name.strip():
                st.session_state["stu_id"] = in_id.strip().upper()
                st.session_state["stu_name"] = in_name.strip()
                st.session_state["editing_id"] = False
                st.rerun()
            else:
                st.error("Enter both ID No. and Full Name.")

    last = st.session_state.get("last_checkin")
    if last:
        st.markdown(
            f"""
            <div class="fm-success-card">
              <div class="fm-check-circle">✓</div>
              <div class="fm-verified-pill">VERIFIED &amp; RECORDED</div>
              <div style="font-size:21px;font-weight:700;color:#f8fafc;margin-bottom:4px;">Attendance Marked!</div>
              <div style="font-size:12.5px;color:#94a3b8;">
                Your selfie and campus location have been logged for <b style="color:#e2e8f0;">{html.escape(last['subject'])}</b>.
              </div>
              <div class="fm-success-inner">
                <img class="fm-thumb" src="data:image/jpeg;base64,{last['photo_b64']}" />
                <div>
                  <div style="font-size:14.5px;font-weight:700;color:#f8fafc;">{html.escape(last['name'])}</div>
                  <div style="font-size:12px;color:#818cf8;font-family:monospace;">{html.escape(last['id_no'])}</div>
                  <div style="font-size:11.5px;color:#34d399;margin-top:4px;">{html.escape(last['time_ist'])} • Verified ({last['similarity']}%)</div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Mark Another Student / Done", use_container_width=True):
            st.session_state.pop("last_checkin", None)
            st.rerun()
    else:
        session_code = st.text_input("Live Class Code", max_chars=6, placeholder="Enter 6-digit code shown in class")
        camera_photo = st.camera_input("Align your face and tap Take Photo")

        if st.button("Mark Attendance", type="primary", use_container_width=True):
            use_id = st.session_state.get("att_id_in", "") if editing_id else st.session_state.get("stu_id", "")
            use_name = st.session_state.get("att_name_in", "") if editing_id else st.session_state.get("stu_name", "")
            if camera_photo is None:
                st.error("Please capture your selfie first.")
            else:
                try:
                    raw_bytes = camera_photo.getvalue()
                    with st.spinner("Verifying code, GPS & face..."):
                        res = service.mark_attendance(
                            id_no=use_id, name=use_name, raw_camera_bytes=raw_bytes,
                            session_code=session_code, student_lat=lat, student_lon=lon, gps_accuracy=acc,
                        )
                    st.session_state["stu_id"] = res["id_no"]
                    st.session_state["stu_name"] = res["name"]
                    st.session_state["editing_id"] = False
                    st.session_state["last_checkin"] = {
                        **res,
                        "photo_b64": to_thumb_b64(raw_bytes),
                    }
                    st.rerun()
                except AttendanceAppError as err:
                    st.error(f"[{err.error_code}] {err.message}")
                except Exception:
                    st.error("Unexpected error occurred.")

    render_recent_checkins(service)

# ---------------------------------------------------------
# REGISTER FACE (ONLY ID NO. & NAME + SELFIE)
# ---------------------------------------------------------
elif page == "Register":
    st.markdown(
        '<div class="fm-phone-shell"><div class="fm-title" style="margin-top:0;">First-Time Registration</div>'
        '<div class="fm-date">Enter your ID No. and Name, then take a clear selfie.</div></div>',
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns(2)
    id_no = c1.text_input("ID No.", placeholder="IAER/2026/0060", key="reg_id")
    name = c2.text_input("Full Name", placeholder="Your name", key="reg_name")
    camera_photo = st.camera_input("Take a clear front-facing selfie", key="reg_cam")
    if camera_photo is not None:
        st.success("Selfie captured. Tap Register below.")

    if st.button("Register My Face", type="primary", use_container_width=True):
        if camera_photo is None:
            st.error("Please capture your selfie first.")
        else:
            try:
                with st.spinner("Checking ID-Card record & registering face..."):
                    res = service.register_first_time_student(id_no, name, camera_photo.getvalue())
                st.session_state["stu_id"] = res["id_no"]
                st.session_state["stu_name"] = res["name"]
                st.session_state["editing_id"] = False
                st.success(f"Registered {res['name']} ({res['id_no']})! Match: {res['similarity']}%")
            except AttendanceAppError as err:
                st.error(f"[{err.error_code}] {err.message}")
            except Exception:
                st.error("Unexpected registration error.")

# ---------------------------------------------------------
# TEACHER PORTAL (EMAIL + PASSWORD)
# ---------------------------------------------------------
elif page == "Teacher":
    st.markdown('<div class="fm-phone-shell"><div class="fm-title" style="margin-top:0;">Teacher Portal</div></div>', unsafe_allow_html=True)
    teacher = st.session_state.get("teacher")
    if not teacher:
        t_email = st.text_input("Teacher Email", key="t_login_email")
        t_pwd = st.text_input("Teacher Password", type="password", key="t_login_pwd")
        if st.button("Teacher Login", type="primary", use_container_width=True):
            try:
                auth_teacher = service.authenticate_teacher(t_email, t_pwd)
                tok = service.create_teacher_session(auth_teacher["email"])
                st.session_state["teacher"] = auth_teacher
                st.session_state["teacher_token"] = tok
                st.session_state["ls_sync"] = ("set", tok)
                st.rerun()
            except AttendanceAppError as err:
                st.error(f"[{err.error_code}] {err.message}")
    else:
        c1, c2 = st.columns([3, 1])
        c1.info(f"Signed in: **{teacher['name']}**")
        if c2.button("Logout"):
            service.revoke_teacher_session(st.session_state.get("teacher_token", ""))
            st.session_state.pop("teacher", None)
            st.session_state.pop("teacher_token", None)
            st.session_state["ls_sync"] = ("clear", "")
            st.rerun()

        tab_code, tab_logs = st.tabs(["Class Code", "Logs"])
        with tab_code:
            default_shift = 0 if now_ist.hour < 13 else 1
            shift = st.radio("Shift", ["Before 1 PM (Junior)", "After 1 PM (Senior)"], index=default_shift, horizontal=True)
            c1, c2 = st.columns(2)
            period_num = c1.selectbox("Period", ["Period 1", "Period 2", "Period 3", "Period 4"])
            subject = c2.text_input("Subject Code", value="CS-101")
            c3, c4 = st.columns(2)
            subject_title = c3.text_input("Subject Name", value="Data Structures & Algo")
            room = c4.text_input("Room", value="Room 304")
            period = f"{shift} - {period_num}"

            c5, c6 = st.columns(2)
            radius = c5.number_input("Radius (m)", 20, 200, int(os.getenv("GEOFENCE_RADIUS_METERS", "80")))
            ttl = c6.number_input("Valid (sec)", 20, 180, int(os.getenv("SESSION_CODE_TTL_SECONDS", "60")))

            t_loc = get_geolocation()
            c_lat = float(t_loc["coords"]["latitude"]) if t_loc and "coords" in t_loc else (float(os.getenv("CLASSROOM_LAT")) if os.getenv("CLASSROOM_LAT") else None)
            c_lon = float(t_loc["coords"]["longitude"]) if t_loc and "coords" in t_loc else (float(os.getenv("CLASSROOM_LON")) if os.getenv("CLASSROOM_LON") else None)
            if c_lat is not None and c_lon is not None:
                st.caption(f"Classroom GPS: {c_lat:.5f}, {c_lon:.5f}")
                if st.button("Generate / Refresh Class Code", type="primary", use_container_width=True):
                    s = service.create_class_session(
                        subject, period, c_lat, c_lon, float(radius), int(ttl),
                        teacher_email=teacher["email"], room=room, subject_title=subject_title,
                    )
                    st.markdown(
                        f'<div class="fm-phone-shell" style="text-align:center;">'
                        f'<div style="font-size:11px;color:#94a3b8;letter-spacing:1px;">LIVE SESSION CODE</div>'
                        f'<div style="font-size:36px;font-weight:800;letter-spacing:6px;color:#818cf8;font-family:monospace;margin:4px 0;">{html.escape(s["code"])}</div>'
                        f'<div style="font-size:12.5px;color:#cbd5e1;">{html.escape(s["subject"])} • {html.escape(s["subject_title"])} | {html.escape(s["period"])} | {ttl}s</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.warning("Allow browser GPS or set CLASSROOM_LAT / CLASSROOM_LON in .env.")

        with tab_logs:
            render_logs_view(service, "teacher")
