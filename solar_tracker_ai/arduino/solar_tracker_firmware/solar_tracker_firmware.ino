/*
 * Dual-Axis Solar Tracker with Algorithmic Fallback
 * Department of Computer Science & Engineering
 * Engineering Clinics Project (B.Tech - 3rd Sem)
 *
 * Microcontroller: Arduino Uno / Mega / ESP32
 * Sensors: 4x 5mm LDRs (A0-A3), INA219 Current/Power Monitor (I2C)
 * Actuators: 2x SG90 / MG996R Servos (Pan/Tilt on D9/D10)
 */

#include <Wire.h>

#if defined(ESP32)
  #include <ESP32Servo.h>
#else
  #include <Servo.h>
#endif

#include <Adafruit_INA219.h>

// Pin Configuration
#if defined(ESP32)
  const uint8_t PIN_LDR_TL = 34;
  const uint8_t PIN_LDR_TR = 35;
  const uint8_t PIN_LDR_BL = 32;
  const uint8_t PIN_LDR_BR = 33;
  const uint8_t PIN_SERVO_PAN  = 18;
  const uint8_t PIN_SERVO_TILT = 19;
#else
  const uint8_t PIN_LDR_TL = A0;
  const uint8_t PIN_LDR_TR = A1;
  const uint8_t PIN_LDR_BL = A2;
  const uint8_t PIN_LDR_BR = A3;
  const uint8_t PIN_SERVO_PAN  = 9;
  const uint8_t PIN_SERVO_TILT = 10;
#endif

Servo servoPan;   // Horizontal (Azimuth)
Servo servoTilt;  // Vertical (Elevation)
Adafruit_INA219 ina219;
bool ina219_ready = false;

// Mechanical Safety Limits
const int PAN_MIN  = 10;
const int PAN_MAX  = 170;
const int TILT_MIN = 20;
const int TILT_MAX = 160;

// Home / Sunrise Stance
const int HOME_PAN  = 35;
const int HOME_TILT = 45;

// Calibration & Tuning Parameters
int tolerance_deadband = 20;   // Error threshold to trigger servo movement
int cloud_threshold    = 175;  // ADC light average below which diffuse fallback activates
int night_threshold    = 45;   // Deep darkness threshold for night park
int step_size          = 1;    // Max degrees per control cycle (damps mechanical jerk)

// Individual LDR calibration trim multipliers (compensates for resistor & sensor tolerance)
float trim_tl = 1.00;
float trim_tr = 1.00;
float trim_bl = 1.00;
float trim_br = 1.00;

// Operational States
enum SystemMode {
  MODE_AUTO,       // Hybrid: LDR closed-loop with algorithmic cloud suppression
  MODE_MANUAL,     // Commanded directly via host UI
  MODE_ALGO_ONLY   // Pure theoretical astronomical tracking
};

SystemMode current_mode = MODE_AUTO;
const char* state_label = "ACTIVE_LDR";
bool hunting_suppressed = false;

// Servo Positions
int pos_pan  = HOME_PAN;
int pos_tilt = HOME_TILT;

// Commanded targets (from python math engine or manual controls)
int target_pan  = HOME_PAN;
int target_tilt = HOME_TILT;

// Filtered Sensor Values (Exponential Moving Average to suppress 50Hz lighting ripple)
float f_tl = 500.0, f_tr = 500.0, f_bl = 500.0, f_br = 500.0;
const float EMA_ALPHA = 0.25; // Smoothing factor (0.0 to 1.0)

int avg_light = 0;
float pv_voltage_v = 0.0;
float pv_current_ma = 0.0;
float pv_power_mw = 0.0;

// Non-blocking Timing
unsigned long t_last_control = 0;
const unsigned long CONTROL_DT = 50; // 20 Hz control loop

unsigned long t_last_telemetry = 0;
const unsigned long TELEMETRY_DT = 250; // 4 Hz serial stream

String serial_rx_buf = "";

void setup() {
  Serial.begin(115200);
  serial_rx_buf.reserve(64);

  // Attach servos
  servoPan.attach(PIN_SERVO_PAN);
  servoTilt.attach(PIN_SERVO_TILT);
  servoPan.write(pos_pan);
  servoTilt.write(pos_tilt);

  // I2C Sensor Init
  Wire.begin();
  if (ina219.begin()) {
    ina219_ready = true;
    ina219.setCalibration_32V_2A();
  } else {
    ina219_ready = false;
  }

  delay(200);
  Serial.println(F("{\"status\":\"INIT_OK\",\"firmware\":\"v2.3_hybrid\"}"));
}

void loop() {
  handleSerialInput();

  unsigned long now = millis();

  if (now - t_last_control >= CONTROL_DT) {
    t_last_control = now;
    sampleSensors();
    runTrackingController();
    updateServos();
  }

  if (now - t_last_telemetry >= TELEMETRY_DT) {
    t_last_telemetry = now;
    sendTelemetryPacket();
  }
}

void sampleSensors() {
  // Read raw ADC values
  int raw_tl = analogRead(PIN_LDR_TL);
  int raw_tr = analogRead(PIN_LDR_TR);
  int raw_bl = analogRead(PIN_LDR_BL);
  int raw_br = analogRead(PIN_LDR_BR);

  // Apply calibration trims and EMA low-pass filtering
  f_tl = (EMA_ALPHA * (raw_tl * trim_tl)) + ((1.0 - EMA_ALPHA) * f_tl);
  f_tr = (EMA_ALPHA * (raw_tr * trim_tr)) + ((1.0 - EMA_ALPHA) * f_tr);
  f_bl = (EMA_ALPHA * (raw_bl * trim_bl)) + ((1.0 - EMA_ALPHA) * f_bl);
  f_br = (EMA_ALPHA * (raw_br * trim_br)) + ((1.0 - EMA_ALPHA) * f_br);

  avg_light = (int)((f_tl + f_tr + f_bl + f_br) / 4.0);

  // Read INA219
  if (ina219_ready) {
    float bus_v = ina219.getBusVoltage_V();
    float shunt_mv = ina219.getShuntVoltage_mV();
    pv_voltage_v = bus_v + (shunt_mv / 1000.0);
    pv_current_ma = ina219.getCurrent_mA();
    pv_power_mw = ina219.getPower_mW();

    if (pv_current_ma < 0) pv_current_ma = 0.0;
    if (pv_power_mw < 0) pv_power_mw = 0.0;
  } else {
    // Estimator fallback when INA219 is unpopulated on test bench
    pv_voltage_v = (avg_light / 1023.0) * 5.5;
    pv_current_ma = (avg_light / 1023.0) * 280.0;
    pv_power_mw = pv_voltage_v * pv_current_ma;
  }
}

void runTrackingController() {
  if (current_mode == MODE_AUTO) {
    // State 1: Night Standby
    if (avg_light < night_threshold) {
      state_label = "NIGHT_PARK";
      hunting_suppressed = true;
      moveTowards(HOME_PAN, HOME_TILT);
      return;
    }

    // State 2: Cloud / Diffuse Lighting Fallback (Suppresses actuator oscillation)
    if (avg_light < cloud_threshold) {
      state_label = "ALGO_FALLBACK";
      hunting_suppressed = true;
      moveTowards(target_pan, target_tilt);
      return;
    }

    // State 3: Clear Sky Closed-Loop Active Tracking
    state_label = "ACTIVE_LDR";
    hunting_suppressed = false;

    float top_avg   = (f_tl + f_tr) / 2.0;
    float bot_avg   = (f_bl + f_br) / 2.0;
    float left_avg  = (f_tl + f_bl) / 2.0;
    float right_avg = (f_tr + f_br) / 2.0;

    float err_vert  = top_avg - bot_avg;
    float err_horiz = left_avg - right_avg;

    // Adjust Elevation
    if (abs(err_vert) > tolerance_deadband) {
      if (err_vert > 0) pos_tilt += step_size;
      else pos_tilt -= step_size;
    }

    // Adjust Azimuth
    if (abs(err_horiz) > tolerance_deadband) {
      if (err_horiz > 0) pos_pan -= step_size;
      else pos_pan += step_size;
    }
  }
  else if (current_mode == MODE_ALGO_ONLY) {
    state_label = "FORCED_ASTRONOMICAL";
    hunting_suppressed = true;
    moveTowards(target_pan, target_tilt);
  }
  else if (current_mode == MODE_MANUAL) {
    state_label = "MANUAL_HOLD";
    hunting_suppressed = false;
    moveTowards(target_pan, target_tilt);
  }
}

void moveTowards(int t_pan, int t_tilt) {
  t_pan  = constrain(t_pan, PAN_MIN, PAN_MAX);
  t_tilt = constrain(t_tilt, TILT_MIN, TILT_MAX);

  if (pos_pan < t_pan) pos_pan = min(pos_pan + step_size, t_pan);
  else if (pos_pan > t_pan) pos_pan = max(pos_pan - step_size, t_pan);

  if (pos_tilt < t_tilt) pos_tilt = min(pos_tilt + step_size, t_tilt);
  else if (pos_tilt > t_tilt) pos_tilt = max(pos_tilt - step_size, t_tilt);
}

void updateServos() {
  pos_pan  = constrain(pos_pan, PAN_MIN, PAN_MAX);
  pos_tilt = constrain(pos_tilt, TILT_MIN, TILT_MAX);

  servoPan.write(pos_pan);
  servoTilt.write(pos_tilt);
}

void sendTelemetryPacket() {
  Serial.print(F("{\"ts\":"));
  Serial.print(millis());
  Serial.print(F(",\"tl\":"));
  Serial.print((int)f_tl);
  Serial.print(F(",\"tr\":"));
  Serial.print((int)f_tr);
  Serial.print(F(",\"bl\":"));
  Serial.print((int)f_bl);
  Serial.print(F(",\"br\":"));
  Serial.print((int)f_br);
  Serial.print(F(",\"avg\":"));
  Serial.print(avg_light);
  Serial.print(F(",\"v_pv\":"));
  Serial.print(pv_voltage_v, 2);
  Serial.print(F(",\"i_pv\":"));
  Serial.print(pv_current_ma, 1);
  Serial.print(F(",\"p_pv\":"));
  Serial.print(pv_power_mw, 1);
  Serial.print(F(",\"pan\":"));
  Serial.print(pos_pan);
  Serial.print(F(",\"tilt\":"));
  Serial.print(pos_tilt);
  Serial.print(F(",\"mode\":\""));
  Serial.print(state_label);
  Serial.print(F("\",\"hunting\":"));
  Serial.print(hunting_suppressed ? F("true") : F("false"));
  Serial.print(F(",\"ina\":"));
  Serial.print(ina219_ready ? F("true") : F("false"));
  Serial.println(F("}"));
}

void handleSerialInput() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (serial_rx_buf.length() > 0) {
        parseCommand(serial_rx_buf);
        serial_rx_buf = "";
      }
    } else {
      if (serial_rx_buf.length() < 60) serial_rx_buf += c;
    }
  }
}

void parseCommand(String cmd) {
  cmd.trim();

  if (cmd.startsWith("CMD:MODE:")) {
    String m = cmd.substring(9);
    if (m == "AUTO") current_mode = MODE_AUTO;
    else if (m == "MANUAL") current_mode = MODE_MANUAL;
    else if (m == "ALGO") current_mode = MODE_ALGO_ONLY;
  }
  else if (cmd.startsWith("CMD:MANUAL:")) {
    int idx = cmd.indexOf(':', 11);
    if (idx != -1) {
      target_pan = cmd.substring(11, idx).toInt();
      target_tilt = cmd.substring(idx + 1).toInt();
      current_mode = MODE_MANUAL;
    }
  }
  else if (cmd.startsWith("CMD:ASTRONOMY:")) {
    int idx = cmd.indexOf(':', 14);
    if (idx != -1) {
      target_pan = cmd.substring(14, idx).toInt();
      target_tilt = cmd.substring(idx + 1).toInt();
    }
  }
  else if (cmd.startsWith("CMD:CONFIG:")) {
    int idx = cmd.indexOf(':', 11);
    if (idx != -1) {
      cloud_threshold    = cmd.substring(11, idx).toInt();
      tolerance_deadband = cmd.substring(idx + 1).toInt();
    }
  }
  else if (cmd.startsWith("CMD:CAL:")) {
    // Trim calibration values: CMD:CAL:1.02:0.98:1.00:1.01
    // Allows balancing real mismatched LDRs from the UI
    int p1 = cmd.indexOf(':', 8);
    int p2 = cmd.indexOf(':', p1 + 1);
    int p3 = cmd.indexOf(':', p2 + 1);
    if (p1 != -1 && p2 != -1 && p3 != -1) {
      trim_tl = cmd.substring(8, p1).toFloat();
      trim_tr = cmd.substring(p1 + 1, p2).toFloat();
      trim_bl = cmd.substring(p2 + 1, p3).toFloat();
      trim_br = cmd.substring(p3 + 1).toFloat();
    }
  }
}
