/**
 * =================================================================================================
 * PROJECT: Dual-Axis Solar Tracker with AI & Algorithmic Sun-Position Optimization
 * INSTITUTION: Chandigarh Engineering College, CGC University Mohali
 * DEPARTMENT: Computer Science & Engineering (B.Tech - 3rd Semester)
 * 
 * AUTHORS:
 *  - Abhinav Kumar Jaiswal (2546023)
 *  - Aryan Patel (2546081)
 *  - Aditya Saumya (2546040)
 * SUPERVISORS:
 *  - Dr. Ashima Shahi
 *  - Dr. Rubaljeet
 * 
 * DESCRIPTION:
 *  Embedded firmware for Arduino Uno R3 / Mega 2560 / ESP32.
 *  Features:
 *   1. 4-Quadrant LDR sampling for active closed-loop tracking during high visibility.
 *   2. INA219 I2C High-side Current & Voltage sensor for live PV generation monitoring.
 *   3. Intelligent Fallback Logic: Detects cloud cover / diffused light and suppresses
 *      actuator "hunting" by falling back to mathematical astronomical sun coordinates.
 *   4. Night-standby return-to-East positioning.
 *   5. Full bidirectional JSON Serial Telemetry interface with Python / Streamlit host.
 * =================================================================================================
 */

#include <Wire.h>

#if defined(ESP32)
  #include <ESP32Servo.h>
#else
  #include <Servo.h>
#endif

#include <Adafruit_INA219.h>

// =================================================================================================
// PIN DEFINITIONS & HARDWARE CONSTANTS
// =================================================================================================

// LDR Pins (Analog Inputs)
#if defined(ESP32)
  const int PIN_LDR_TL = 34; // Top-Left
  const int PIN_LDR_TR = 35; // Top-Right
  const int PIN_LDR_BL = 32; // Bottom-Left
  const int PIN_LDR_BR = 33; // Bottom-Right
  const int PIN_SERVO_PAN  = 18; // Azimuth (Horizontal Pan)
  const int PIN_SERVO_TILT = 19; // Elevation (Vertical Tilt)
#else
  // Standard Arduino Uno / Mega
  const int PIN_LDR_TL = A0; // Top-Left
  const int PIN_LDR_TR = A1; // Top-Right
  const int PIN_LDR_BL = A2; // Bottom-Left
  const int PIN_LDR_BR = A3; // Bottom-Right
  const int PIN_SERVO_PAN  = 9;  // Azimuth (Horizontal Pan)
  const int PIN_SERVO_TILT = 10; // Elevation (Vertical Tilt)
#endif

// Actuator Objects
Servo servoPan;   // Azimuth (East-West)
Servo servoTilt;  // Elevation (Horizon-Zenith)

// INA219 Current & Voltage Sensor
Adafruit_INA219 ina219;
bool hasINA219 = false;

// =================================================================================================
// MECHANICAL & ALGORITHMIC TUNING PARAMETERS
// =================================================================================================

// Angular Range Limits (Protects wiring & mechanical joints)
const int PAN_MIN  = 0;    // 0 deg = Full East
const int PAN_MAX  = 180;  // 180 deg = Full West
const int TILT_MIN = 15;   // 15 deg = Near Horizontal (Morning/Evening)
const int TILT_MAX = 165;  // 165 deg = Maximum Elevation Tilt

// Default Morning Rest / Dawn Reset Position
const int HOME_PAN  = 30;  // Point toward East
const int HOME_TILT = 45;  // 45 degree tilt toward sunrise

// Operating Thresholds (Configurable dynamically via Serial)
int diffTolerance   = 25;   // Deadband to avoid micro-jitter (0-1023 analog scale)
int cloudThreshold  = 180;  // Below this average LDR value => Cloud cover / diffused light
int nightThreshold  = 60;   // Below this average LDR value => Night / darkness
int maxStepPerCycle = 1;    // Max degrees moved per update loop (smooth speed damping)

// System Operating Modes
enum OperationalMode {
  MODE_HYBRID_AUTO,       // Intelligent auto switching (Active LDR <-> Algorithmic <-> Night)
  MODE_MANUAL,            // Commanded directly by Python UI sliders
  MODE_FORCE_ALGO,        // Purely astronomical tracking (LDRs ignored)
  MODE_CALIBRATION        // Diagnostic test mode
};

OperationalMode currentMode = MODE_HYBRID_AUTO;
String activeStateString    = "ACTIVE_LDR";
bool huntingSuppressed      = false;

// Current Servo Positions
int currentPanAngle  = 90;
int currentTiltAngle = 60;

// Commanded Target Angles (for algorithmic / manual mode)
int targetAlgoPan  = 90;
int targetAlgoTilt = 60;
int targetManualPan  = 90;
int targetManualTilt = 60;

// Sensor Readings Storage
int rawTL = 0, rawTR = 0, rawBL = 0, rawBR = 0;
int avgTop = 0, avgBottom = 0, avgLeft = 0, avgRight = 0;
int avgAmbientLight = 0;

// Power Metrics (from INA219 or simulated fallback)
float pvVoltage_V = 0.0f;
float pvCurrent_mA = 0.0f;
float pvPower_mW = 0.0f;

// Loop Timing Management (Non-blocking)
unsigned long lastControlTime   = 0;
const unsigned long CONTROL_INTERVAL_MS = 60;  // Control loop runs @ ~16.6 Hz for smoothness

unsigned long lastTelemetryTime = 0;
const unsigned long TELEMETRY_INTERVAL_MS = 250; // Telemetry streamed every 250ms

// Serial Buffer
String inputStringBuffer = "";
bool stringComplete = false;

// =================================================================================================
// SETUP
// =================================================================================================

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 2000) {
    // Wait for serial monitor connection if native USB
  }

  // Initialize Servos
  servoPan.attach(PIN_SERVO_PAN);
  servoTilt.attach(PIN_SERVO_TILT);

  // Set to Initial Home Position
  currentPanAngle  = HOME_PAN;
  currentTiltAngle = HOME_TILT;
  servoPan.write(currentPanAngle);
  servoTilt.write(currentTiltAngle);

  // Initialize I2C and INA219
  Wire.begin();
  if (ina219.begin()) {
    hasINA219 = true;
    ina219.setCalibration_32V_2A();
  } else {
    hasINA219 = false;
  }

  // Pre-allocate Serial String Buffer
  inputStringBuffer.reserve(128);

  // Send Boot Header
  Serial.println(F("{\"event\":\"BOOT\",\"system\":\"Dual-Axis Solar Tracker AI\",\"version\":\"2.0.0\"}"));
}

// =================================================================================================
// MAIN LOOP
// =================================================================================================

void loop() {
  // 1. Process Incoming Commands from Python Serial
  processIncomingSerial();

  unsigned long currentMillis = millis();

  // 2. Control Loop Execution
  if (currentMillis - lastControlTime >= CONTROL_INTERVAL_MS) {
    lastControlTime = currentMillis;
    readSensors();
    executeTrackingLogic();
    applyActuatorLimits();
  }

  // 3. Telemetry Broadcast
  if (currentMillis - lastTelemetryTime >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryTime = currentMillis;
    broadcastTelemetryJSON();
  }
}

// =================================================================================================
// SENSOR ACQUISITION MODULE
// =================================================================================================

void readSensors() {
  // Read 4-Quadrant Light Dependent Resistors
  rawTL = analogRead(PIN_LDR_TL);
  rawTR = analogRead(PIN_LDR_TR);
  rawBL = analogRead(PIN_LDR_BL);
  rawBR = analogRead(PIN_LDR_BR);

  // Calculate Quadrant Averages
  avgTop    = (rawTL + rawTR) / 2;
  avgBottom = (rawBL + rawBR) / 2;
  avgLeft   = (rawTL + rawBL) / 2;
  avgRight  = (rawTR + rawBR) / 2;
  avgAmbientLight = (rawTL + rawTR + rawBL + rawBR) / 4;

  // Read INA219 Power Sensor
  if (hasINA219) {
    float shuntVoltage_mV = ina219.getShuntVoltage_mV();
    float busVoltage_V   = ina219.getBusVoltage_V();
    pvCurrent_mA         = ina219.getCurrent_mA();
    pvVoltage_V          = busVoltage_V + (shuntVoltage_mV / 1000.0f);
    pvPower_mW           = ina219.getPower_mW();

    // Prevent negative readings due to noise
    if (pvCurrent_mA < 0) pvCurrent_mA = 0.0f;
    if (pvPower_mW < 0) pvPower_mW = 0.0f;
  } else {
    // Graceful fallback estimation based on light intensity if INA219 is unattached
    // 5V panel scaled with light intensity
    pvVoltage_V  = (avgAmbientLight / 1023.0f) * 5.8f;
    pvCurrent_mA = (avgAmbientLight / 1023.0f) * 350.0f;
    pvPower_mW   = pvVoltage_V * pvCurrent_mA;
  }
}

// =================================================================================================
// INTELLIGENT TRACKING CONTROL LOGIC
// =================================================================================================

void executeTrackingLogic() {
  switch (currentMode) {

    case MODE_HYBRID_AUTO: {
      // -----------------------------------------------------------------------
      // CASE A: NIGHT / DEEP DARKNESS (< nightThreshold)
      // -----------------------------------------------------------------------
      if (avgAmbientLight < nightThreshold) {
        activeStateString = "NIGHT_STANDBY";
        huntingSuppressed = true;

        // Smoothly return panel to morning East stance
        stepTowardsTarget(HOME_PAN, HOME_TILT);
      }
      // -----------------------------------------------------------------------
      // CASE B: CLOUD COVER / LOW DIFFUSED LIGHT (nightThreshold <= light < cloudThreshold)
      // -----------------------------------------------------------------------
      else if (avgAmbientLight < cloudThreshold) {
        activeStateString = "ALGORITHMIC_PREDICTIVE";
        huntingSuppressed = true;

        // In cloudy conditions, active LDRs hunt frantically due to diffused skylight.
        // We SUPPRESS LDR tracking and lock/smoothly transition to theoretical sun coordinates.
        stepTowardsTarget(targetAlgoPan, targetAlgoTilt);
      }
      // -----------------------------------------------------------------------
      // CASE C: HIGH VISIBILITY / CLEAR SKY (light >= cloudThreshold)
      // -----------------------------------------------------------------------
      else {
        activeStateString = "ACTIVE_LDR";
        huntingSuppressed = false;

        // Compute Error Deltas
        int diffVertical   = avgTop - avgBottom;    // Positive => Top brighter (Tilt up)
        int diffHorizontal = avgLeft - avgRight;    // Positive => Left brighter (Pan East)

        // Elevation (Vertical Tilt) Adjustment
        if (abs(diffVertical) > diffTolerance) {
          if (diffVertical > 0) {
            currentTiltAngle += maxStepPerCycle;
          } else {
            currentTiltAngle -= maxStepPerCycle;
          }
        }

        // Azimuth (Horizontal Pan) Adjustment
        if (abs(diffHorizontal) > diffTolerance) {
          if (diffHorizontal > 0) {
            currentPanAngle -= maxStepPerCycle; // Adjust according to physical mount orientation
          } else {
            currentPanAngle += maxStepPerCycle;
          }
        }
      }
      break;
    }

    case MODE_FORCE_ALGO: {
      activeStateString = "FORCED_ASTRONOMICAL";
      huntingSuppressed = true;
      stepTowardsTarget(targetAlgoPan, targetAlgoTilt);
      break;
    }

    case MODE_MANUAL: {
      activeStateString = "MANUAL_OVERRIDE";
      huntingSuppressed = false;
      stepTowardsTarget(targetManualPan, targetManualTilt);
      break;
    }

    case MODE_CALIBRATION: {
      activeStateString = "CALIBRATION_TEST";
      huntingSuppressed = false;
      break;
    }
  }
}

// =================================================================================================
// SMOOTH STEPPING & ACTUATOR SAFETY CLAMPING
// =================================================================================================

void stepTowardsTarget(int targetPan, int targetTilt) {
  // Clamp targets within safety limits
  targetPan  = constrain(targetPan, PAN_MIN, PAN_MAX);
  targetTilt = constrain(targetTilt, TILT_MIN, TILT_MAX);

  // Smooth Pan Step
  if (currentPanAngle < targetPan) {
    currentPanAngle = min(currentPanAngle + maxStepPerCycle, targetPan);
  } else if (currentPanAngle > targetPan) {
    currentPanAngle = max(currentPanAngle - maxStepPerCycle, targetPan);
  }

  // Smooth Tilt Step
  if (currentTiltAngle < targetTilt) {
    currentTiltAngle = min(currentTiltAngle + maxStepPerCycle, targetTilt);
  } else if (currentTiltAngle > targetTilt) {
    currentTiltAngle = max(currentTiltAngle - maxStepPerCycle, targetTilt);
  }
}

void applyActuatorLimits() {
  // Enforce mechanical limit constraints
  currentPanAngle  = constrain(currentPanAngle, PAN_MIN, PAN_MAX);
  currentTiltAngle = constrain(currentTiltAngle, TILT_MIN, TILT_MAX);

  // Write PWM signal to Servos
  servoPan.write(currentPanAngle);
  servoTilt.write(currentTiltAngle);
}

// =================================================================================================
// SERIAL TELEMETRY JSON TRANSMISSION
// =================================================================================================

void broadcastTelemetryJSON() {
  // Transmit clean JSON single-line packet for Python consumption
  Serial.print(F("{\"ts\":"));
  Serial.print(millis());
  Serial.print(F(",\"tl\":"));
  Serial.print(rawTL);
  Serial.print(F(",\"tr\":"));
  Serial.print(rawTR);
  Serial.print(F(",\"bl\":"));
  Serial.print(rawBL);
  Serial.print(F(",\"br\":"));
  Serial.print(rawBR);
  Serial.print(F(",\"avg\":"));
  Serial.print(avgAmbientLight);
  Serial.print(F(",\"v_pv\":"));
  Serial.print(pvVoltage_V, 2);
  Serial.print(F(",\"i_pv\":"));
  Serial.print(pvCurrent_mA, 1);
  Serial.print(F(",\"p_pv\":"));
  Serial.print(pvPower_mW, 1);
  Serial.print(F(",\"pan\":"));
  Serial.print(currentPanAngle);
  Serial.print(F(",\"tilt\":"));
  Serial.print(currentTiltAngle);
  Serial.print(F(",\"mode\":\""));
  Serial.print(activeStateString);
  Serial.print(F("\",\"hunting\":"));
  Serial.print(huntingSuppressed ? F("true") : F("false"));
  Serial.print(F(",\"ina\":"));
  Serial.print(hasINA219 ? F("true") : F("false"));
  Serial.println(F("}"));
}

// =================================================================================================
// INCOMING SERIAL PARSING & PROTOCOL DECODER
// =================================================================================================

void processIncomingSerial() {
  while (Serial.available() > 0) {
    char inChar = (char)Serial.read();
    if (inChar == '\n' || inChar == '\r') {
      if (inputStringBuffer.length() > 0) {
        parseCommand(inputStringBuffer);
        inputStringBuffer = "";
      }
    } else {
      if (inputStringBuffer.length() < 120) {
        inputStringBuffer += inChar;
      }
    }
  }
}

void parseCommand(String cmd) {
  cmd.trim();
  if (cmd.length() == 0) return;

  // Command 1: Mode Selection => "CMD:MODE:AUTO" | "CMD:MODE:MANUAL" | "CMD:MODE:ALGO"
  if (cmd.startsWith("CMD:MODE:")) {
    String modeVal = cmd.substring(9);
    if (modeVal == "AUTO") {
      currentMode = MODE_HYBRID_AUTO;
    } else if (modeVal == "MANUAL") {
      currentMode = MODE_MANUAL;
    } else if (modeVal == "ALGO") {
      currentMode = MODE_FORCE_ALGO;
    }
    Serial.print(F("{\"ack\":\"MODE_SET\",\"mode\":\""));
    Serial.print(modeVal);
    Serial.println(F("\"}"));
  }

  // Command 2: Manual Position Override => "CMD:MANUAL:<pan>:<tilt>"
  else if (cmd.startsWith("CMD:MANUAL:")) {
    int firstColon = cmd.indexOf(':', 11);
    if (firstColon != -1) {
      int panVal = cmd.substring(11, firstColon).toInt();
      int tiltVal = cmd.substring(firstColon + 1).toInt();
      targetManualPan  = constrain(panVal, PAN_MIN, PAN_MAX);
      targetManualTilt = constrain(tiltVal, TILT_MIN, TILT_MAX);
      currentMode = MODE_MANUAL;
      Serial.println(F("{\"ack\":\"MANUAL_POS_UPDATED\"}"));
    }
  }

  // Command 3: Algorithmic Astronomical Angle Sync => "CMD:ASTRONOMY:<pan>:<tilt>"
  else if (cmd.startsWith("CMD:ASTRONOMY:")) {
    int firstColon = cmd.indexOf(':', 14);
    if (firstColon != -1) {
      int panVal = cmd.substring(14, firstColon).toInt();
      int tiltVal = cmd.substring(firstColon + 1).toInt();
      targetAlgoPan  = constrain(panVal, PAN_MIN, PAN_MAX);
      targetAlgoTilt = constrain(tiltVal, TILT_MIN, TILT_MAX);
    }
  }

  // Command 4: Thresholds & Parameters => "CMD:CONFIG:<cloud_thresh>:<tolerance>"
  else if (cmd.startsWith("CMD:CONFIG:")) {
    int firstColon = cmd.indexOf(':', 11);
    if (firstColon != -1) {
      int cloudVal = cmd.substring(11, firstColon).toInt();
      int tolVal   = cmd.substring(firstColon + 1).toInt();
      cloudThreshold = cloudVal;
      diffTolerance  = tolVal;
      Serial.println(F("{\"ack\":\"CONFIG_SAVED\"}"));
    }
  }

  // Command 5: Ping / Identification
  else if (cmd.equalsIgnoreCase("PING")) {
    Serial.println(F("{\"ack\":\"PONG\",\"device\":\"SOLAR_TRACKER_AI\"}"));
  }
}

