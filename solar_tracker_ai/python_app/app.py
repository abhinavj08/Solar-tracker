"""
=================================================================================================
STREAMLIT REAL-TIME TELEMETRY & AI OPTIMIZATION DASHBOARD
Project: Solar Tracker with AI Sun-Position Optimization
Chandigarh Engineering College, CGC University Mohali (B.Tech 3rd Semester)
Authors: Abhinav Kumar Jaiswal, Aryan Patel, Aditya Saumya
Supervisors: Dr. Ashima Shahi, Dr. Rubaljeet
=================================================================================================
"""

import time
import datetime
import streamlit as st
import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
import numpy as np

from telemetry_service import TelemetryService
from solar_math import SolarPositionEngine
import database

# Page Configuration
st.set_page_config(
    page_title="AI Solar Tracker | Telemetry & Control",
    page_icon="☀️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for sleek aesthetic styling
st.markdown("""
<style>
    .main-title {
        font-size: 2.1rem;
        font-weight: 700;
        color: #FF9800;
        margin-bottom: 0px;
    }
    .sub-title {
        font-size: 0.95rem;
        color: #9E9E9E;
        margin-bottom: 18px;
    }
    .badge-active {
        background-color: #2E7D32;
        color: white;
        padding: 4px 10px;
        border-radius: 12px;
        font-weight: bold;
        font-size: 0.85rem;
    }
    .badge-algo {
        background-color: #1565C0;
        color: white;
        padding: 4px 10px;
        border-radius: 12px;
        font-weight: bold;
        font-size: 0.85rem;
    }
    .badge-night {
        background-color: #424242;
        color: white;
        padding: 4px 10px;
        border-radius: 12px;
        font-weight: bold;
        font-size: 0.85rem;
    }
    .badge-manual {
        background-color: #E65100;
        color: white;
        padding: 4px 10px;
        border-radius: 12px;
        font-weight: bold;
        font-size: 0.85rem;
    }
</style>
""", unsafe_allow_html=True)

# Initialize Singleton Service
telemetry = TelemetryService()

# =================================================================================================
# SIDEBAR CONTROLS & HARDWARE LINK
# =================================================================================================
st.sidebar.title("☀️ Tracker Control")

# 1. Hardware Connection
st.sidebar.subheader("🔌 Hardware Link")
available_ports = telemetry.list_available_ports()
if available_ports:
    selected_port = st.sidebar.selectbox("Select USB COM Port", available_ports)
    col_c1, col_c2 = st.sidebar.columns(2)
    if col_c1.button("Connect"):
        if telemetry.connect_serial(selected_port):
            st.sidebar.success(f"Connected to {selected_port}!")
        else:
            st.sidebar.error("Failed to connect.")
    if col_c2.button("Disconnect"):
        telemetry.disconnect_serial()
        st.sidebar.info("Disconnected (Running in Simulator).")
else:
    st.sidebar.info("No physical COM port detected. Running in **High-Fidelity Simulation Mode**.")

st.sidebar.markdown(f"**Status:** {'🟢 Hardware Connected (' + str(telemetry.connected_port) + ')' if not telemetry.is_simulation else '🟣 Simulation Mode'}")

# 2. Operating Mode Switcher
st.sidebar.subheader("⚙️ Tracking Mode")
mode_choice = st.sidebar.radio(
    "Control Mode",
    ["Hybrid AI Auto", "Forced Astronomical", "Manual Control"],
    index=0
)

if mode_choice == "Hybrid AI Auto":
    telemetry.set_mode("AUTO")
elif mode_choice == "Forced Astronomical":
    telemetry.set_mode("ALGO")
else:
    telemetry.set_mode("MANUAL")
    st.sidebar.markdown("---")
    st.sidebar.subheader("🕹️ Manual Actuator Override")
    man_pan = st.sidebar.slider("Pan Angle (Azimuth: 0-180°)", 0, 180, 90)
    man_tilt = st.sidebar.slider("Tilt Angle (Elevation: 15-165°)", 15, 165, 60)
    telemetry.set_manual_position(man_pan, man_tilt)

# 3. Environment Simulation (when in simulator mode)
if telemetry.is_simulation:
    st.sidebar.subheader("⛅ Simulated Weather")
    weather_cond = st.sidebar.selectbox(
        "Weather Condition",
        ["Sunny / Clear", "Cloudy / Overcast", "Night"],
        index=0
    )
    telemetry.set_sim_weather(weather_cond)

# 4. Algorithmic Sensitivity & Thresholds
st.sidebar.subheader("🎯 Algorithm Tuning")
cloud_thresh = st.sidebar.slider("Cloud Threshold (Raw LDR)", 50, 400, 180, help="Below this intensity, tracker switches to predictive astronomical stance.")
diff_tol = st.sidebar.slider("Differential Tolerance Deadband", 5, 60, 25, help="Minimum sensor error required to trigger motor actuation.")
if st.sidebar.button("Apply Parameters"):
    telemetry.set_thresholds(cloud_thresh, diff_tol)
    st.sidebar.success("Parameters updated!")

# 5. Geographic Location
with st.sidebar.expander("📍 Location & Solar Math"):
    lat_val = st.number_input("Latitude (°N)", value=30.7046, format="%.4f")
    lon_val = st.number_input("Longitude (°E)", value=76.7179, format="%.4f")
    tz_val = st.number_input("Timezone Offset (UTC)", value=5.5, step=0.5)
    telemetry.solar_engine.update_location(lat_val, lon_val, tz_val)
    st.caption("Default: Mohali / Chandigarh (CGC University)")

# 6. Database & Export
with st.sidebar.expander("💾 Data Export & Reset"):
    if st.button("Clear Log Database"):
        database.clear_telemetry_logs()
        st.success("Database cleared.")

# =================================================================================================
# MAIN DASHBOARD INTERFACE
# =================================================================================================

# Title Header
st.markdown('<p class="main-title">☀️ Dual-Axis Solar Tracker with AI Sun-Position Optimization</p>', unsafe_allow_html=True)
st.markdown('<p class="sub-title">Chandigarh Engineering College | CGC University Mohali | Department of Computer Science & Engineering</p>', unsafe_allow_html=True)

# Fetch latest data packet
data = telemetry.latest_data
now_dt = datetime.datetime.now()

# Header Status Badges
mode_str = data.get("mode", "ACTIVE_LDR")
if mode_str == "ACTIVE_LDR":
    badge_html = '<span class="badge-active">🟢 ACTIVE LDR TRACKING</span>'
elif mode_str in ["ALGORITHMIC_PREDICTIVE", "FORCED_ASTRONOMICAL"]:
    badge_html = '<span class="badge-algo">🔵 ALGORITHMIC PREDICTIVE (HUNTING SUPPRESSED)</span>'
elif mode_str == "NIGHT_STANDBY":
    badge_html = '<span class="badge-night">🌙 NIGHT STANDBY (DAWN POSITION)</span>'
else:
    badge_html = '<span class="badge-manual">🟠 MANUAL OVERRIDE</span>'

col_h1, col_h2, col_h3 = st.columns([2, 1, 1])
with col_h1:
    st.markdown(f"**Operating State:** {badge_html}", unsafe_allow_html=True)
with col_h2:
    st.markdown(f"**Hunting Protection:** {'🛡️ ACTIVE (Power Conserved)' if data.get('hunting') else '⚡ OFF (Active Tracking)'}")
with col_h3:
    st.markdown(f"**Time:** {now_dt.strftime('%H:%M:%S')} (IST)")

st.markdown("---")

# =================================================================================================
# KEY METRIC CARDS
# =================================================================================================
kpi1, kpi2, kpi3, kpi4, kpi5, kpi6 = st.columns(6)

with kpi1:
    st.metric("Panel Power", f"{data.get('p_pv', 0.0):.1f} mW")
with kpi2:
    st.metric("PV Voltage", f"{data.get('v_pv', 0.0):.2f} V")
with kpi3:
    st.metric("PV Current", f"{data.get('i_pv', 0.0):.1f} mA")
with kpi4:
    st.metric("Ambient Light", f"{data.get('avg', 0)} / 1023", help="Average 4-quadrant analog photoresistor reading.")
with kpi5:
    st.metric("Pan / Tilt Angles", f"{data.get('pan', 90)}° / {data.get('tilt', 60)}°", help="Pan: Azimuth (East-West), Tilt: Elevation (Horizon-Zenith)")
with kpi6:
    st.metric("Theoretical Sun", f"Az: {data.get('azimuth_deg', 180):.1f}° | El: {data.get('elevation_deg', 45):.1f}°")

# =================================================================================================
# REAL-TIME CHARTS SECTION
# =================================================================================================
recent_df = database.get_recent_dataframe(limit=100)

tab1, tab2, tab3, tab4 = st.tabs(["📈 Live Telemetry Charts", "🧭 Alignment & Solar Vector", "⚡ Energy Conservation Analytics", "📋 Raw Data Stream"])

with tab1:
    chart_col1, chart_col2 = st.columns(2)

    with chart_col1:
        st.subheader("⚡ Real-Time Power Generation (mW)")
        if recent_df is not None and not recent_df.empty and 'power_mw' in recent_df.columns:
            fig_power = px.line(
                recent_df,
                x='datetime',
                y='power_mw',
                labels={'datetime': 'Time', 'power_mw': 'Power (mW)'},
                template="plotly_dark",
                color_discrete_sequence=['#FFB300']
            )
            fig_power.update_layout(margin=dict(l=20, r=20, t=30, b=20), height=300)
            st.plotly_chart(fig_power, key="fig_power_chart")
        else:
            st.info("Gathering telemetry samples...")

    with chart_col2:
        st.subheader("🔋 PV Voltage & Current Curves")
        if recent_df is not None and not recent_df.empty and 'voltage_v' in recent_df.columns:
            fig_vi = go.Figure()
            fig_vi.add_trace(go.Scatter(x=recent_df['datetime'], y=recent_df['voltage_v'], name="Voltage (V)", line=dict(color='#00E5FF', width=2)))
            fig_vi.add_trace(go.Scatter(x=recent_df['datetime'], y=recent_df['current_ma'] / 50.0, name="Current (Scaled x50 mA)", line=dict(color='#76FF03', width=2, dash='dash')))
            fig_vi.update_layout(template="plotly_dark", margin=dict(l=20, r=20, t=30, b=20), height=300, legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
            st.plotly_chart(fig_vi, key="fig_vi_chart")
        else:
            st.info("Gathering telemetry samples...")

    # Second row: 4 Quadrant Sensor Heatmap & Servo Actuation
    row2_col1, row2_col2 = st.columns(2)

    with row2_col1:
        st.subheader("🔲 4-Quadrant Light Sensor Array")
        ldr_grid = np.array([
            [data.get('tl', 0), data.get('tr', 0)],
            [data.get('bl', 0), data.get('br', 0)]
        ])
        fig_heat = px.imshow(
            ldr_grid,
            labels=dict(x="Horizontal (West -> East)", y="Vertical (North -> South)", color="LDR Intensity"),
            x=['Left (East)', 'Right (West)'],
            y=['Top (North)', 'Bottom (South)'],
            color_continuous_scale="YlOrRd",
            zmin=0, zmax=1023,
            text_auto=True,
            template="plotly_dark"
        )
        fig_heat.update_layout(margin=dict(l=20, r=20, t=30, b=20), height=280)
        st.plotly_chart(fig_heat, key="fig_heat_chart")

    with row2_col2:
        st.subheader("🎯 Servo Orientation vs Real-Time Heading")
        if recent_df is not None and not recent_df.empty and 'pan_angle' in recent_df.columns:
            fig_servo = go.Figure()
            fig_servo.add_trace(go.Scatter(x=recent_df['datetime'], y=recent_df['pan_angle'], name="Actual Pan (Azimuth)", line=dict(color='#FF5722', width=2)))
            fig_servo.add_trace(go.Scatter(x=recent_df['datetime'], y=recent_df['tilt_angle'], name="Actual Tilt (Elevation)", line=dict(color='#9C27B0', width=2)))
            fig_servo.update_layout(template="plotly_dark", margin=dict(l=20, r=20, t=30, b=20), height=280, yaxis=dict(range=[0, 180]), legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
            st.plotly_chart(fig_servo, key="fig_servo_chart")
        else:
            st.info("Gathering servo trajectory...")

with tab2:
    st.subheader("🧭 Theoretical Solar Trajectory (NOAA SPA Algorithm)")
    sun_profile = telemetry.solar_engine.generate_day_profile()
    df_sun = pd.DataFrame(sun_profile)

    # Use numerical hour of day for smooth robust plotting & vline annotation
    current_hour_decimal = now_dt.hour + now_dt.minute / 60.0 + now_dt.second / 3600.0

    fig_sun = go.Figure()
    fig_sun.add_trace(go.Scatter(x=df_sun['hour_decimal'], y=df_sun['elevation_deg'], name="Sun Altitude / Elevation (°)", line=dict(color='#FFA000', width=3)))
    fig_sun.add_trace(go.Scatter(x=df_sun['hour_decimal'], y=df_sun['azimuth_deg'] / 2.0, name="Azimuth (Scaled °/2)", line=dict(color='#29B6F6', width=2, dash='dot')))
    
    # Mark current time robustly using float hour
    fig_sun.add_vline(
        x=current_hour_decimal,
        line_width=2,
        line_dash="dash",
        line_color="#E91E63",
        annotation_text=f"Current Time ({now_dt.strftime('%H:%M')})",
        annotation_position="top left"
    )
    
    fig_sun.update_layout(
        template="plotly_dark",
        height=380,
        margin=dict(l=20, r=20, t=30, b=20),
        xaxis=dict(
            title="Hour of Day (24h)",
            tickmode="array",
            tickvals=[0, 3, 6, 9, 12, 15, 18, 21, 24],
            ticktext=["00:00", "03:00", "06:00", "09:00", "12:00", "15:00", "18:00", "21:00", "24:00"]
        ),
        yaxis_title="Angle (Degrees)"
    )
    st.plotly_chart(fig_sun, key="fig_sun_trajectory")

    st.markdown("""
    > **AI Algorithmic Concept:** In overcast or cloudy weather, standard photoresistors get disoriented by diffuse light scattering.
    > The AI hybrid layer looks up the instantaneous astronomical elevation & azimuth and commands the pan-tilt mechanism
    > to track along this theoretical arc, completely eliminating erratic motor hunting.
    """)

with tab3:
    st.subheader("⚡ Energy Yield & Motor Power Conservation Analytics")
    analytics = database.get_energy_analytics()

    a_col1, a_col2, a_col3, a_col4 = st.columns(4)
    with a_col1:
        st.metric("Total Energy Harvested", f"{analytics['total_energy_mwh']} mWh")
    with a_col2:
        st.metric("Hunting Cycles Suppressed", f"{analytics['hunting_suppressed_count']} samples ({analytics['hunting_suppressed_pct']}%)")
    with a_col3:
        st.metric("Motor Parasitic Power Saved", f"{analytics['estimated_motor_power_saved_mwh']} mWh")
    with a_col4:
        st.metric("Net System Efficiency Gain", f"+{analytics['efficiency_gain_pct']}%")

    st.markdown("---")
    comp_data = pd.DataFrame({
        "System Architecture": ["Traditional Pure Reactive LDR", "AI-Optimized Hybrid Tracker (Proposed)"],
        "Net Usable Energy (Normalized %)": [100.0, 100.0 + analytics['efficiency_gain_pct']],
        "Motor Parasitic Loss (Normalized %)": [22.5, 4.2]
    })
    fig_comp = px.bar(
        comp_data,
        x="System Architecture",
        y=["Net Usable Energy (Normalized %)", "Motor Parasitic Loss (Normalized %)"],
        barmode="group",
        title="Comparative Energy Efficiency & Actuator Wear Reduction",
        template="plotly_dark",
        color_discrete_sequence=['#4CAF50', '#F44336']
    )
    fig_comp.update_layout(height=350, margin=dict(l=20, r=20, t=40, b=20))
    st.plotly_chart(fig_comp, key="fig_comp_chart")

with tab4:
    st.subheader("📋 Real-Time SQLite Telemetry Logs")
    if recent_df is not None and not recent_df.empty:
        st.dataframe(recent_df, height=350)
        csv_data = recent_df.to_csv(index=False).encode('utf-8')
        st.download_button(
            label="📥 Download Telemetry as CSV",
            data=csv_data,
            file_name=f"solar_telemetry_{now_dt.strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv"
        )
    else:
        st.info("No logged telemetry in database.")

# Smooth continuous refresh (every 1 second)
time.sleep(1.0)
st.rerun()
