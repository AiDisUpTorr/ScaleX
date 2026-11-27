import os
import time
import pandas as pd
import streamlit as st
from autoscaler import active_worker_count, apply_scaling_rule
from db import (
    UPLOAD_DIR,
    export_backup,
    export_logs_json,
    get_conn,
    init_db,
    log_event,
    record_metric,
    restore_backup,
)
from traffic import simulate_traffic

NGINX_WORK_URL = os.getenv("NGINX_WORK_URL", "http://nginx/work")
COST_PER_INSTANCE_HOUR = float(os.getenv("COST_PER_INSTANCE_HOUR", "0.05"))

st.set_page_config(page_title="Cloud Autoscaling & Load Balancing Simulator", layout="wide")
init_db()

if "cumulative_instance_hours" not in st.session_state:
    st.session_state.cumulative_instance_hours = 0.0

st.sidebar.title("Test Account Login")
user_choice = st.sidebar.selectbox(
    "Select Synthetic Account",
    [
        ("student1", "student"),
        ("faculty1", "faculty"),
        ("admin1", "admin"),
    ],
    format_func=lambda x: f"{x[0]} ({x[1]})",
)
username, role = user_choice
st.sidebar.info(f"Logged in as **{username}** | Role: **{role.upper()}**")

st.title("Scalex->Cloud Autoscaling & Load Balancing Simulator")
st.caption("Docker-based CaaS/IaaS simulation comparing queueing delay and instance-hours across low and high traffic.")

col_a, col_b, col_c = st.columns(3)
autoscaling_on = col_a.toggle("Enable Autoscaling Rule", value=(role == "admin"))
traffic_profile = col_b.selectbox("Traffic Profile", ["low", "high"], format_func=lambda p: f"{p.upper()} Traffic")
can_run_high = role in ("faculty", "admin")

if col_c.button("Run Traffic Simulation"):
    if traffic_profile == "high" and not can_run_high:
        msg = "403 Forbidden: Role 'student' cannot trigger HIGH traffic spike."
        log_event("ACCESS_DENIED", username, "Blocked student1 from triggering HIGH traffic spike")
        st.error(msg)
    else:
        with st.spinner(f"Simulating {traffic_profile.upper()} traffic..."):
            res = simulate_traffic(NGINX_WORK_URL, traffic_profile)
            workers_now, scale_msg = apply_scaling_rule(
                autoscaling_on, res["avg_queue_delay_ms"], actor=username
            )
            inc_hours = (res["duration_s"] / 3600.0) * workers_now * 60.0
            st.session_state.cumulative_instance_hours += inc_hours

            record_metric(
                mode=traffic_profile,
                autoscaling_enabled=autoscaling_on,
                rps=res["achieved_rps"],
                avg_queue_delay_ms=res["avg_queue_delay_ms"],
                active_workers=workers_now,
                instance_hours=st.session_state.cumulative_instance_hours,
            )
            log_event(
                "SIMULATION_RUN",
                username,
                f"Profile={traffic_profile}, RPS={res['achieved_rps']}, QueueDelay={res['avg_queue_delay_ms']}ms, {scale_msg}",
            )
            st.success(f"Done: {res['achieved_rps']} RPS | Avg Queue Delay: {res['avg_queue_delay_ms']} ms | {scale_msg}")

workers_count = active_worker_count()
est_cost = st.session_state.cumulative_instance_hours * COST_PER_INSTANCE_HOUR

m1, m2, m3, m4 = st.columns(4)
m1.metric("Active Worker Containers", workers_count)
m2.metric("Cumulative Instance-Hours (60x demo)", f"{st.session_state.cumulative_instance_hours:.4f}")
m3.metric("Estimated Resource Cost ($)", f"${est_cost:.4f}")
m4.metric("Current Role", role.upper())

conn = get_conn()
metrics_df = pd.read_sql_query("SELECT * FROM metrics ORDER BY id ASC", conn)
logs_df = pd.read_sql_query("SELECT * FROM event_logs ORDER BY id DESC LIMIT 30", conn)
files_df = pd.read_sql_query("SELECT * FROM files ORDER BY id DESC", conn)
conn.close()

if not metrics_df.empty:
    st.subheader("Queueing Delay & Instance-Hours Comparison")
    c1, c2 = st.columns(2)
    with c1:
        st.caption("Average Queueing Delay (ms) per Run")
        st.bar_chart(metrics_df[["id", "avg_queue_delay_ms"]].set_index("id"))
    with c2:
        st.caption("Cumulative Instance-Hours")
        st.line_chart(metrics_df[["id", "instance_hours"]].set_index("id"))
    st.dataframe(metrics_df.tail(10), use_container_width=True)

st.divider()
st.subheader("Synthetic File Storage & RBAC Check")

f_col1, f_col2 = st.columns(2)
with f_col1:
    uploaded = st.file_uploader("Upload Synthetic Dummy File", type=["txt", "csv", "json", "log"])
    if uploaded is not None and st.button("Save Synthetic File"):
        t_start = time.perf_counter()
        safe_name = f"{username}_{uploaded.name}"
        dest = os.path.join(UPLOAD_DIR, safe_name)
        raw_bytes = uploaded.getvalue()
        with open(dest, "wb") as f:
            f.write(raw_bytes)
        upload_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        c = get_conn()
        c.execute(
            "INSERT INTO files (owner, filename, size_bytes, upload_ms, created_at) VALUES (?, ?, ?, ?, datetime('now'))",
            (username, safe_name, len(raw_bytes), upload_ms),
        )
        c.commit()
        c.close()
        log_event("FILE_UPLOAD", username, f"Uploaded {safe_name} ({len(raw_bytes)} bytes) in {upload_ms} ms")
        st.success(f"Stored {safe_name} in {upload_ms} ms")

with f_col2:
    st.write("**Unauthorized Action Test**")
    if st.button("Test Admin-Only Action as Current User"):
        if role != "admin":
            msg = f"HTTP 403 Forbidden: User '{username}' with role '{role}' is not authorized for admin actions."
            log_event("RBAC_403_TEST", username, msg)
            st.error(msg)
        else:
            log_event("RBAC_ADMIN_TEST", username, "Admin user authorized for admin action.")
            st.info("Authorized: Current user has 'admin' privileges.")

if not files_df.empty:
    visible_files = files_df[files_df["owner"] == username] if role == "student" else files_df
    st.caption(f"Permitted Files View for role '{role}'")
    st.dataframe(visible_files, use_container_width=True)

st.divider()
st.subheader("Operations: Event Logs, Backup & Restoration")

op1, op2, op3 = st.columns(3)
if op1.button("Export DB Backup"):
    if role == "admin":
        path = export_backup()
        st.success(f"Backup saved to {path}")
    else:
        log_event("ACCESS_DENIED", username, "Blocked non-admin from exporting backup")
        st.error("403 Forbidden: Only 'admin' can export database backups.")

if op2.button("Restore DB From Backup"):
    if role == "admin":
        if restore_backup():
            st.success("Database restored from backup.")
            st.rerun()
        else:
            st.warning("No backup file found yet. Export a backup first.")
    else:
        log_event("ACCESS_DENIED", username, "Blocked non-admin from restoring backup")
        st.error("403 Forbidden: Only 'admin' can restore database backups.")

op3.download_button(
    label="Download Event Logs (JSON)",
    data=export_logs_json(),
    file_name="event_logs.json",
    mime="application/json",
)

st.dataframe(logs_df, use_container_width=True)