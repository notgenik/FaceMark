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
    page_title="FaceMark",
    layout="centered",
    initial_sidebar_state="collapsed",
)

CLEAN_UI_CSS = """
<style>
#MainMenu, header, footer, [data-testid="stToolbar"], [data-testid="stSidebar"], [data-testid="collapsedControl"] {
    display: none !important;
}
html, body, [data-testid="stAppViewContainer"], .main {
    background-color: #0b0d12 !important;
    color: #f8fafc !important;
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, sans-serif !important;
}
.block-container {
    max-width: 420px !important;
    padding: 1rem 1rem 2.5rem 1rem !important;
    margin: 0 auto !important;
}

/* Surface Cards */
.fm-card {
    background: #141720;
    border: 1px solid #222634;
    border-radius: 16px;
    padding: 16px;
    margin-bottom: 14px;
}
.fm-row-between {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
}

/* Status Pills */
.fm-pill-subj {
    background: rgba(99, 102, 241, 0.16);
    color: #a5b4fc;
    padding: 4px 10px;
    border-radius: 8px;
    font-size: 12px;
    font-weight: 600;
}
.fm-pill-ok {
    background: rgba(16, 185, 129, 0.14);
    color: #34d399;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 500;
}
.fm-pill-warn {
    background: rgba(245, 158, 11, 0.14);
    color: #fbbf24;
    padding: 4px 10px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 500;
}

/* Typography */
.fm-heading {
    font-size: 20px;
    font-weight: 700;
    color: #f8fafc;
    margin: 10px 0 2px 0;
    letter-spacing: -0.01em;
}
.fm-subtext {
    font-size: 13px;
    color: #94a3b8;
}
.fm-section-label {
    font-size: 12px;
    font-weight: 600;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin: 18px 0 8px 2px;
}

/* Student Identity Strip */
.fm-student-bar {
    display: flex;
    align-items: center;
    gap: 12px;
}
.fm-avatar {
    width: 40px;
    height: 40px;
    border-radius: 12px;
    background: #4f46e5;
    color: #ffffff;
    font-weight: 700;
    font-size: 14px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}

/* Success State */
.fm-success {
    background: #111c1a;
    border: 1px solid rgba(16, 185, 129, 0.35);
    border-radius: 18px;
    padding: 24px 16px;
    text-align: center;
    margin-bottom: 14px;
}
.fm-check-icon {
    width: 52px;
    height: 52px;
    margin: 0 auto 12px auto;
    border-radius: 50%;
    background: rgba(16, 185, 129, 0.18);
    color: #34d399;
    font-size: 24px;
    line-height: 52px;
    font-weight: 700;
}
.fm-receipt {
    display: flex;
    align-items: center;
    gap: 12px;
    background: #0d1314;
    border-radius: 12px;
    padding: 10px 12px;
    margin-top: 16px;
    text-align: left;
}
.fm-thumb {
    width: 48px;
    height: 48px;
    border-radius: 10px;
    object-fit: cover;
    flex-shrink: 0;
}

/* History Row */
.fm-history-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: #141720;
    border: 1px solid #222634;
    border-radius: 12px;
    padding: 10px 14px;
    margin-bottom: 8px;
}

/* Streamlit Widget Overrides */
div[data-testid="stCameraInput"] > div {
    background: #141720 !important;
    border: 1.5px dashed #2e3446 !important;
    border-radius: 16px !important;
    padding: 4px !important;
}
div[data-testid="stTextInput"] input,
div[data-testid="stNumberInput"] input {
    background-color: #141720 !important;
    color: #f8fafc !important;
    border: 1px solid #282d3d !important;
    border-radius: 12px !important;
    min-height: 44px !important;
}
div[data-testid="stButton"] > button {
    border-radius: 12px !important;
    font-weight: 600 !important;
    min-height: 46px !important;
    border: 1px solid #282d3d !important;
}
div[data-testid="stButton"] > button[kind="primary"] {
    background: #4f46e5 !important;
    border: none !important;
    color: #ffffff !important;
}
</style>
"""

st.markdown(CLEAN_UI_CSS, unsafe_allow_html=True)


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


def render_student_history(service: AttendanceService, student_id: str) -> None:
    if not student_id:
        return
    items, _ = service.get_recent_checkins(limit=30)
    my_items = [i for i in items if i["id_no"].upper() == student_id.upper()][:4]
    if not my_items:
        return

    st.markdown('<div class="fm-section-label">Your Recent Check-Ins</div>', unsafe_allow_html=True)
    rows = []
    for item in my_items:
        subj = html.escape(item["subject"] or "CLASS")
        when = html.escape(item["when"])
        status = html.escape(item["status"])
        rows.append(
            f'<div class="fm-history-row">'
            f'  <div>'
            f'    <div style="font-size:14px;font-weight:600;color:#f8fafc;">{subj}</div>'
            f'    <div style="font-size:12px;color:#94a3b8;">{when}</div>'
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
    top_l, top_r = st.columns([2.5, 1.2])
    top_l.markdown('<div class="fm-heading" style="margin:6px 0;">Admin Portal</div>', unsafe_allow_html=True)
    if top_r.button("Exit Admin", use_container_width=True):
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
            c_id = st.text_input("Student ID No.", placeholder="IAER/2026/0060", key="adm_id")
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

        with tab_logs:
            render_logs_view(service, "admin")
            if st.button("Sign Out Admin", use_container_width=True):
                st.session_state["is_admin"] = False
                st.rerun()
    st.stop()

# Clean 3-Tab Navigation
if "nav" not in st.session_state or st.session_state["nav"] not in {"Attend", "Register", "Teacher"}:
    st.session_state["nav"] = "Attend"

nav_cols = st.columns(3)
for idx, (key, label) in enumerate([("Attend", "Attend"), ("Register", "Register"), ("Teacher", "Teacher")]):
    btn_type = "primary" if st.session_state["nav"] == key else "secondary"
    if nav_cols[idx].button(label, type=btn_type, use_container_width=True, key=f"nav_{key}"):
        st.session_state["nav"] = key
        st.rerun()

page = st.session_state["nav"]

# ---------------------------------------------------------
# 1. ATTEND SCREEN (PROGRESSIVE 2-STEP FLOW)
# ---------------------------------------------------------
if page == "Attend":
    loc = get_geolocation()
    lat = lon = acc = None
    if loc and "coords" in loc:
        lat, lon, acc = loc["coords"]["latitude"], loc["coords"]["longitude"], loc["coords"]["accuracy"]

    subj_code = html.escape(active_session["subject"] if active_session else "NO ACTIVE CLASS")
    subj_title = html.escape(active_session.get("subject_title", "Waiting for teacher session") if active_session else "Waiting for teacher session")
    room_name = html.escape(active_session.get("room", "Campus") if active_session else "Campus")
    gps_badge = (
        f'<span class="fm-pill-ok">● {room_name}</span>'
        if lat is not None
        else '<span class="fm-pill-warn">● Enable GPS</span>'
    )

    st.markdown(
        f"""
        <div class="fm-card">
          <div class="fm-row-between">
            <span class="fm-pill-subj">{subj_code}</span>
            {gps_badge}
          </div>
          <div class="fm-heading">{subj_title}</div>
          <div class="fm-subtext">{now_ist.strftime("%a, %d %b • %I:%M %p")}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    saved_id = st.session_state.get("stu_id", "")
    saved_name = st.session_state.get("stu_name", "")
    editing_id = st.session_state.get("editing_id", not (saved_id and saved_name))

    # Step 1: Identify Student (Collapsed into compact pill once saved)
    if editing_id or not (saved_id and saved_name):
        st.markdown('<div class="fm-section-label">Step 1 • Your Details</div>', unsafe_allow_html=True)
        in_id = st.text_input("Student ID", value=saved_id, placeholder="e.g. IAER/2026/0060", key="att_id_in")
        summary = service.get_student_summary(in_id) if in_id.strip() else None
        in_name = st.text_input(
            "Full Name",
            value=(summary["name"] if summary else saved_name),
            placeholder="Enter your full name",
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
                  <div style="font-size:15px;font-weight:600;color:#f8fafc;">{html.escape(saved_name)}</div>
                  <div style="font-size:12px;color:#94a3b8;font-family:monospace;">{html.escape(saved_id)}</div>
                </div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if c_edit.button("Switch", use_container_width=True):
            st.session_state["editing_id"] = True
            st.session_state.pop("last_checkin", None)
            st.rerun()

        # Step 2: Check-in or Receipt
        last = st.session_state.get("last_checkin")
        if last:
            st.markdown(
                f"""
                <div class="fm-success">
                  <div class="fm-check-icon">✓</div>
                  <div style="font-size:20px;font-weight:700;color:#f8fafc;">Attendance Recorded</div>
                  <div style="font-size:13px;color:#94a3b8;margin-top:4px;">
                    Marked present for <b style="color:#e2e8f0;">{html.escape(last['subject'])}</b>
                  </div>
                  <div class="fm-receipt">
                    <img class="fm-thumb" src="data:image/jpeg;base64,{last['photo_b64']}" />
                    <div>
                      <div style="font-size:14px;font-weight:600;color:#f8fafc;">{html.escape(last['name'])}</div>
                      <div style="font-size:12px;color:#34d399;">{html.escape(last['time_ist'])} • Match {last['similarity']}%</div>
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
            st.markdown('<div class="fm-section-label">Step 2 • Verify & Snap</div>', unsafe_allow_html=True)
            session_code = st.text_input("6-Digit Class Code", max_chars=6, placeholder="Code shown by teacher")
            camera_photo = st.camera_input("Center your face in the frame")

            if st.button("Submit Attendance", type="primary", use_container_width=True):
                if camera_photo is None:
                    st.error("Please take a selfie first.")
                else:
                    try:
                        raw_bytes = camera_photo.getvalue()
                        with st.spinner("Verifying face and location..."):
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
                        st.rerun()
                    except AttendanceAppError as err:
                        st.error(err.message)
                    except Exception:
                        st.error("Could not verify attendance. Please try again.")

        render_student_history(service, saved_id)

# ---------------------------------------------------------
# 2. FIRST-TIME REGISTRATION
# ---------------------------------------------------------
elif page == "Register":
    st.markdown(
        '<div class="fm-card">'
        '  <div class="fm-heading" style="margin-top:0;">Face Registration</div>'
        '  <div class="fm-subtext">One-time setup linked to your college ID card.</div>'
        '</div>',
        unsafe_allow_html=True,
    )
    id_no = st.text_input("Student ID", placeholder="e.g. IAER/2026/0060", key="reg_id")
    name = st.text_input("Full Name", placeholder="As written on your ID card", key="reg_name")
    camera_photo = st.camera_input("Take a clear, well-lit selfie", key="reg_cam")

    if st.button("Complete Registration", type="primary", use_container_width=True):
        if camera_photo is None:
            st.error("Please capture your selfie first.")
        else:
            try:
                with st.spinner("Matching with college ID record..."):
                    res = service.register_first_time_student(id_no, name, camera_photo.getvalue())
                st.session_state["stu_id"] = res["id_no"]
                st.session_state["stu_name"] = res["name"]
                st.session_state["editing_id"] = False
                st.success(f"Registered {res['name']}! Switch to the Attend tab to mark attendance.")
            except AttendanceAppError as err:
                st.error(err.message)
            except Exception:
                st.error("Registration failed. Please try again.")

# ---------------------------------------------------------
# 3. TEACHER PORTAL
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

            with st.expander("Geofence & Timer Settings"):
                c5, c6 = st.columns(2)
                radius = c5.number_input("Radius (m)", 20, 200, int(os.getenv("GEOFENCE_RADIUS_METERS", "80")))
                ttl = c6.number_input("Code TTL (sec)", 20, 180, int(os.getenv("SESSION_CODE_TTL_SECONDS", "60")))

            t_loc = get_geolocation()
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
                        f'  <div class="fm-section-label" style="margin-top:0;">Share Code With Students</div>'
                        f'  <div style="font-size:38px;font-weight:800;letter-spacing:8px;color:#a5b4fc;font-family:monospace;margin:6px 0;">{html.escape(s["code"])}</div>'
                        f'  <div class="fm-subtext">{html.escape(s["subject"])} • Valid for {ttl} seconds</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.warning("Allow browser location access to start a class session.")

        with tab_logs:
            render_logs_view(service, "teacher")