# Hardware Wiring, Circuit Diagram & Assembly Guide

## Project: Solar Tracker with AI Sun-Position Optimization
**Chandigarh Engineering College, CGC University Mohali (B.Tech 3rd Semester)**

---

## 1. Bill of Materials (BOM)

| Component | Specification | Quantity | Purpose |
| :--- | :--- | :--- | :--- |
| **Microcontroller** | Arduino Uno R3 / Mega 2560 (or ESP32) | 1 | Embedded processing, ADC sampling & PWM control |
| **Actuator 1 (Azimuth / Pan)** | SG90 Micro Servo (or MG996R) | 1 | Horizontal East-West axis rotation ($0^\circ - 180^\circ$) |
| **Actuator 2 (Elevation / Tilt)**| SG90 Micro Servo (or MG996R) | 1 | Vertical Altitude axis rotation ($15^\circ - 165^\circ$) |
| **Light Sensors** | Standard 5mm LDRs (Photoresistors) | 4 | Quadrant light detection (TL, TR, BL, BR) |
| **Power Sensor** | INA219 I2C High-Side Sensor | 1 | Continuous PV voltage, current, and power monitoring |
| **Solar Module** | 5V–6V / 1W–3W Polycrystalline Panel | 1 | Energy harvesting and telemetry evaluation |
| **Fixed Resistors** | $10\,\text{k}\Omega$ ($\frac{1}{4}\text{W}$) | 4 | Voltage divider pull-down resistors for LDRs |
| **External Power Supply** | 5V, 2A Regulated DC Adapter | 1 | Servo power supply (prevents Arduino brownout/reset) |
| **Mechanical Chassis** | 2-DOF Pan-Tilt Bracket Gimbal | 1 | Two-axis mechanical mount with cross baffle for LDRs |
| **Prototyping** | Half/Full Breadboard & Jumper Wires | 1 Set | Solderless wiring & signal distribution |

---

## 2. Complete Pin Mapping Table

### A. LDR 4-Quadrant Sensor Array (Voltage Divider Network)
Each LDR is connected in series with a $10\,\text{k}\Omega$ pull-down resistor:
- **5V** $\rightarrow$ One leg of LDR
- **Common Junction (LDR second leg + $10\,\text{k}\Omega$ resistor leg)** $\rightarrow$ Arduino Analog Pin
- **Other leg of $10\,\text{k}\Omega$ resistor** $\rightarrow$ **GND**

| Sensor Quadrant | Arduino Uno / Mega Pin | ESP32 Pin | Connection Details |
| :--- | :--- | :--- | :--- |
| **Top-Left (TL)** | `A0` | `GPIO 34` | Analog Voltage Divider Junction |
| **Top-Right (TR)** | `A1` | `GPIO 35` | Analog Voltage Divider Junction |
| **Bottom-Left (BL)** | `A2` | `GPIO 32` | Analog Voltage Divider Junction |
| **Bottom-Right (BR)** | `A3` | `GPIO 33` | Analog Voltage Divider Junction |

---

### B. Servomotors (Azimuth Pan & Elevation Tilt)
> [!IMPORTANT]
> **Power Isolation Rule**: Servomotors can draw current spikes up to $500\,\text{mA} - 1\,\text{A}$ under load. **Never power servos directly from the Arduino's 5V pin**, as this causes brownout resets. Connect the servo power lines (Red wire) to an **external 5V 2A power supply** and connect **all GND lines together (Common Ground)**.

| Servo Axis | Signal Wire (Orange / Yellow) | Power Wire (Red) | Ground Wire (Brown / Black) |
| :--- | :--- | :--- | :--- |
| **Pan (Azimuth / Horizontal)** | Arduino Pin `9` (PWM) / ESP32 `GPIO 18` | External +5V PSU | Common GND |
| **Tilt (Elevation / Vertical)** | Arduino Pin `10` (PWM) / ESP32 `GPIO 19` | External +5V PSU | Common GND |

---

### C. INA219 I2C Current & Voltage Power Sensor

| INA219 Pin | Arduino Uno Pin | Arduino Mega 2560 Pin | ESP32 Pin | Connection Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **VCC** | `5V` (or `3.3V`) | `5V` | `3.3V` | Sensor Logic Power |
| **GND** | `GND` | `GND` | `GND` | Common Ground |
| **SCL** | `A5` (or dedicated SCL) | Pin `21` | `GPIO 22` | I2C Clock Line |
| **SDA** | `A4` (or dedicated SDA) | Pin `20` | `GPIO 21` | I2C Data Line |
| **VIN+** | Solar Panel Positive (+) | Solar Panel Positive (+) | Solar Panel Positive (+) | High-side power input |
| **VIN-** | Load / PV circuit output | Load / PV circuit output | Load / PV circuit output | Load supply |

---

## 3. Schematic Diagram & Flow

```
                  +----------------------------------------------+
                  |         EXTERNAL 5V, 2A POWER SUPPLY         |
                  +-------+------------------------------+-------+
                          | +5V (Servos Only)            | GND
                          |                              |
         +----------------v---------------+              |
         |  PAN SERVO (Pin 9 PWM Signal)  |              |
         +--------------------------------+              |
         |  TILT SERVO (Pin 10 PWM Signal)|              |
         +--------------------------------+              |
                                                         | (Common Ground)
  +------------------------------------------------------+-----------------------+
  |                                                                              |
  |                           ARDUINO UNO R3 / MEGA / ESP32                      |
  |                                                                              |
  |   A0 <--- [ LDR TL ] ---\                                                    |
  |   A1 <--- [ LDR TR ] ----+--- (Each with 10k pull-down to GND, top to +5V)   |
  |   A2 <--- [ LDR BL ] ----+                                                   |
  |   A3 <--- [ LDR BR ] ---/                                                    |
  |                                                                              |
  |   A4 (SDA) <---------> INA219 SDA                                            |
  |   A5 (SCL) <---------> INA219 SCL                                            |
  |                                                                              |
  |   USB Port <==================================> Host PC (Streamlit / Python) |
  |                         (115200 Baud JSON)                                   |
  +------------------------------------------------------------------------------+
```

---

## 4. Mechanical 4-Quadrant Baffle Assembly
1. Fabricate or 3D print a **cross-shaped (+) partition/baffle** (approx. $2.5\,\text{cm} \times 2.5\,\text{cm}$).
2. Mount the 4 LDRs into the 4 quadrants:
   - **TL (Top-Left)**: Upper-left quadrant
   - **TR (Top-Right)**: Upper-right quadrant
   - **BL (Bottom-Left)**: Lower-left quadrant
   - **BR (Bottom-Right)**: Lower-right quadrant
3. When direct sunlight shines at an angle, the cross partition casts a shadow on the opposite LDRs. The differential error triggers servo rotation until all 4 LDRs receive equal light.
4. If sunlight drops below the `cloudThreshold`, the AI software layer autonomously suspends hunting and takes over using mathematical astronomical trajectory.

