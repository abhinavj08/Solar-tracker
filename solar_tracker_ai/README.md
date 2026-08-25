# Solar Tracker with AI Sun-Position Optimization

**Engineering Clinics Project**  
**Department of Computer Science & Engineering | Chandigarh Engineering College, CGC University Mohali**  
**B.Tech - 3rd Semester**

**Submitted by:**
- Abhinav Kumar Jaiswal (2546023)
- Aryan Patel (2546081)
- Aditya Saumya (2546040)

**Under the Guidance of:**
- Dr. Ashima Shahi
- Dr. Rubaljeet

---

## 📌 Project Overview

This project implements a **Hybrid Dual-Axis Solar Tracker** enhanced with an **AI/Algorithmic Sun-Position Optimization Layer**. 

### 💡 The Core Innovation
Standard active solar trackers rely solely on Light Dependent Resistors (LDRs). In overcast, cloudy, or diffused lighting conditions, these trackers enter a continuous, erratic **"hunting" state** that wastes substantial generated power driving motors back and forth, degrading mechanical gears and dropping net energy yield.

This system solves this problem with an **intelligent dual-mode decision engine**:
1. **Clear Sky Mode (Active LDR Tracking)**: Uses a 4-quadrant photoresistor array with differential closed-loop feedback for millimeter-precise solar alignment.
2. **Cloudy/Overcast Mode (Algorithmic Predictive Fallback)**: When ambient light drops below a calibrated baseline, the microcontroller autonomously **suppresses LDR hunting** and locks into a theoretical astronomical trajectory computed via Solar Position Algorithms (SPA / NOAA equations).
3. **Night Standby Mode**: Returns smoothly to the dawn/morning East-facing stance to await sunrise.
4. **Live Telemetry & Analytics Dashboard**: Built with **Python, PySerial, SQLite, and Streamlit**, delivering real-time telemetry of PV voltage, current, power generation, servo angles, and comparative energy savings.

---

## 📁 Repository Structure

```
solar_tracker_ai/
│
├── arduino/
│   └── solar_tracker_firmware/
│       └── solar_tracker_firmware.ino      # Embedded C++ Arduino firmware
│
├── python_app/
│   ├── app.py                              # Streamlit real-time web telemetry dashboard
│   ├── telemetry_service.py                # Serial background communication & simulation engine
│   ├── solar_math.py                       # Astronomical solar positioning (NOAA SPA equations)
│   └── database.py                         # SQLite time-series logging & analytics
│
├── WIRING_AND_CIRCUIT_GUIDE.md             # Complete circuit schematic and pinout mapping
├── requirements.txt                        # Python dependencies
└── README.md                               # Project documentation and user manual
```

---

## 🚀 Quickstart Guide

### 1. Arduino Firmware Setup
1. Open the [Arduino IDE](https://www.arduino.cc/en/software).
2. Install the required Arduino libraries via **Tools -> Manage Libraries**:
   - `Servo` (Built-in for Uno/Mega)
   - `Adafruit INA219` (by Adafruit)
   - `Wire` (Built-in I2C)
3. Open `arduino/solar_tracker_firmware/solar_tracker_firmware.ino`.
4. Connect your Arduino board via USB, select your board and COM port, and click **Upload**.

---

### 2. Python Telemetry Dashboard Setup
1. Open a terminal / command prompt in the `solar_tracker_ai` directory.
2. Create and activate a virtual environment:
   ```bash
   # Windows (PowerShell)
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
3. Install the required Python packages:
   ```bash
   pip install -r requirements.txt
   ```
4. Launch the Streamlit dashboard:
   ```bash
   cd python_app
   streamlit run app.py
   ```
5. Your browser will automatically open to `http://localhost:8501`.

---

## 🖥️ Dashboard Features

- **Live System KPI Cards**: Real-time PV panel power ($mW$), voltage ($V$), current ($mA$), ambient light, servo pan/tilt angles, and theoretical sun vector.
- **Dynamic Plotly Graphs**: Live time-series charts of power generation curves and voltage/current characteristics.
- **4-Quadrant Sensor Heatmap**: Visualizes the light distribution across the 4 LDRs in real time.
- **Solar Vector Trajectory**: Visualizes the calculated astronomical path of the sun throughout the day.
- **Comparative Energy Conservation Analytics**: Quantifies the exact power saved by suppressing motor hunting during overcast intervals.
- **Hardware Link & Simulator Mode**: Seamlessly auto-detects USB COM ports or runs in high-fidelity simulation mode when hardware is disconnected.
- **CSV Data Export**: Export logged time-series solar telemetry with a single click.

---

## ⚡ Hardware Pinout Summary

| Component | Signal / Pin | Arduino Uno / Mega | ESP32 |
| :--- | :--- | :--- | :--- |
| **Top-Left LDR (TL)** | Analog In | `A0` | `GPIO 34` |
| **Top-Right LDR (TR)** | Analog In | `A1` | `GPIO 35` |
| **Bottom-Left LDR (BL)** | Analog In | `A2` | `GPIO 32` |
| **Bottom-Right LDR (BR)** | Analog In | `A3` | `GPIO 33` |
| **Pan Servo (Azimuth)** | PWM Signal | `Pin 9` | `GPIO 18` |
| **Tilt Servo (Elevation)**| PWM Signal | `Pin 10` | `GPIO 19` |
| **INA219 Sensor** | SDA / SCL | `A4` (SDA), `A5` (SCL) | `GPIO 21` (SDA), `GPIO 22` (SCL) |

*For complete wiring diagrams and power isolation instructions, see [WIRING_AND_CIRCUIT_GUIDE.md](WIRING_AND_CIRCUIT_GUIDE.md).*

