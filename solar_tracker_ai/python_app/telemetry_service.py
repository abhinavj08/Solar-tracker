"""
=================================================================================================
TELEMETRY & HARDWARE COMMUNICATION SERVICE
Manages background USB Serial thread, bi-directional commands, astronomical angle streaming,
and full realistic hardware simulation fallback.
=================================================================================================
"""

import time
import json
import threading
import random
import datetime
from typing import Optional, List, Dict, Any

try:
    import serial
    import serial.tools.list_ports
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False

from solar_math import SolarPositionEngine
import database

class TelemetryService:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(TelemetryService, cls).__new__(cls)
                cls._instance._init_service()
            return cls._instance

    def _init_service(self):
        self.serial_port: Optional[Any] = None
        self.connected_port: Optional[str] = None
        self.baud_rate: int = 115200
        self.is_running: bool = False
        self.is_simulation: bool = True
        
        self.worker_thread: Optional[threading.Thread] = None
        self.latest_data: Dict[str, Any] = self._get_default_packet()
        
        self.solar_engine = SolarPositionEngine()
        
        # Simulation parameters
        self.sim_weather_condition = "Sunny / Clear" # "Sunny / Clear", "Cloudy / Overcast", "Night"
        self.sim_manual_pan = 90
        self.sim_manual_tilt = 60
        self.sim_cloud_threshold = 180
        self.sim_tolerance = 25
        self.current_mode = "HYBRID_AUTO" # HYBRID_AUTO, MANUAL, FORCE_ALGO

        # Start the background data acquisition loop
        self.start()

    def _get_default_packet(self) -> Dict[str, Any]:
        return {
            "timestamp": time.time(),
            "iso_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "tl": 650, "tr": 645, "bl": 640, "br": 635,
            "avg": 642,
            "v_pv": 5.40, "i_pv": 220.0, "p_pv": 1188.0,
            "pan": 90, "tilt": 60,
            "mode": "ACTIVE_LDR",
            "hunting": False,
            "ina": True,
            "is_simulated": True,
            "astro_pan": 90,
            "astro_tilt": 60,
            "elevation_deg": 45.0,
            "azimuth_deg": 180.0
        }

    def list_available_ports(self) -> List[str]:
        """Returns list of detected USB COM serial ports."""
        if not SERIAL_AVAILABLE:
            return []
        ports = serial.tools.list_ports.comports()
        return [p.device for p in ports]

    def connect_serial(self, port_name: str) -> bool:
        """Attempts to open USB serial connection to the hardware board."""
        if not SERIAL_AVAILABLE:
            return False
        try:
            self.disconnect_serial()
            self.serial_port = serial.Serial(port_name, self.baud_rate, timeout=1.0)
            time.sleep(2.0) # Allow Arduino reset time
            self.connected_port = port_name
            self.is_simulation = False
            return True
        except Exception as e:
            print(f"[ERROR] Failed to open port {port_name}: {e}")
            self.is_simulation = True
            self.connected_port = None
            return False

    def disconnect_serial(self):
        if self.serial_port and self.serial_port.is_open:
            try:
                self.serial_port.close()
            except Exception:
                pass
        self.serial_port = None
        self.connected_port = None
        self.is_simulation = True

    def set_mode(self, mode: str):
        """Sets tracking mode: 'AUTO', 'MANUAL', or 'ALGO'."""
        self.current_mode = mode
        if self.serial_port and self.serial_port.is_open:
            self._send_raw_command(f"CMD:MODE:{mode}\n")

    def set_manual_position(self, pan: int, tilt: int):
        self.sim_manual_pan = pan
        self.sim_manual_tilt = tilt
        if self.serial_port and self.serial_port.is_open:
            self._send_raw_command(f"CMD:MANUAL:{pan}:{tilt}\n")

    def set_thresholds(self, cloud_thresh: int, tolerance: int):
        self.sim_cloud_threshold = cloud_thresh
        self.sim_tolerance = tolerance
        if self.serial_port and self.serial_port.is_open:
            self._send_raw_command(f"CMD:CONFIG:{cloud_thresh}:{tolerance}\n")

    def set_sim_weather(self, weather: str):
        self.sim_weather_condition = weather

    def _send_raw_command(self, cmd_str: str):
        try:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.write(cmd_str.encode('utf-8'))
        except Exception as e:
            print(f"[ERROR] Serial write failure: {e}")

    def start(self):
        if not self.is_running:
            self.is_running = True
            self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
            self.worker_thread.start()

    def stop(self):
        self.is_running = False
        self.disconnect_serial()

    def _worker_loop(self):
        last_db_save = 0
        last_astro_sync = 0

        while self.is_running:
            now = time.time()
            astro_pos = self.solar_engine.calculate_sun_position()

            # 1. Hardware Serial Mode
            if self.serial_port and self.serial_port.is_open:
                try:
                    # Sync theoretical astronomical coordinates to Arduino periodically
                    if now - last_astro_sync >= 2.0:
                        last_astro_sync = now
                        self._send_raw_command(f"CMD:ASTRONOMY:{astro_pos['servo_pan_target']}:{astro_pos['servo_tilt_target']}\n")

                    line = self.serial_port.readline().decode('utf-8', errors='ignore').strip()
                    if line.startswith('{') and line.endswith('}'):
                        try:
                            packet = json.loads(line)
                            packet["timestamp"] = now
                            packet["iso_time"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            packet["is_simulated"] = False
                            packet["astro_pan"] = astro_pos["servo_pan_target"]
                            packet["astro_tilt"] = astro_pos["servo_tilt_target"]
                            packet["elevation_deg"] = astro_pos["elevation_deg"]
                            packet["azimuth_deg"] = astro_pos["azimuth_deg"]

                            self.latest_data = packet

                            if now - last_db_save >= 0.5:
                                last_db_save = now
                                database.insert_telemetry(packet)
                        except json.JSONDecodeError:
                            pass
                except Exception as e:
                    print(f"[WARN] Serial read error: {e}")
                    self.disconnect_serial()

            # 2. Simulator Fallback Mode
            else:
                sim_packet = self._generate_simulated_step(astro_pos)
                self.latest_data = sim_packet

                if now - last_db_save >= 0.5:
                    last_db_save = now
                    database.insert_telemetry(sim_packet)

            time.sleep(0.1)

    def _generate_simulated_step(self, astro_pos: Dict[str, Any]) -> Dict[str, Any]:
        """Synthesizes high-fidelity physical responses and environmental sensor data."""
        now = time.time()
        weather = self.sim_weather_condition

        # Base light based on weather and sun elevation
        elevation = astro_pos["elevation_deg"]
        
        if weather == "Night" or elevation <= 0:
            base_light = random.randint(15, 45)
            mode = "NIGHT_STANDBY"
            hunting = True
            pan = 30 # Home East
            tilt = 45
            voltage = random.uniform(0.2, 0.6)
            current = random.uniform(0.0, 5.0)

        elif weather == "Cloudy / Overcast":
            # Cloud cover: diffused light with random fluctuations
            base_light = random.randint(90, 150)
            if self.current_mode == "MANUAL":
                mode = "MANUAL_OVERRIDE"
                hunting = False
                pan = self.sim_manual_pan
                tilt = self.sim_manual_tilt
            else:
                # Intelligent Algorithmic stance kicks in!
                mode = "ALGORITHMIC_PREDICTIVE"
                hunting = True # Hunting is suppressed!
                # Aligns with theoretical astronomical trajectory
                pan = astro_pos["servo_pan_target"]
                tilt = astro_pos["servo_tilt_target"]

            # Diffused power generation
            voltage = random.uniform(3.8, 4.4)
            current = random.uniform(40.0, 85.0)

        else: # "Sunny / Clear"
            base_light = int(600 + (elevation / 90.0) * 350 + random.randint(-15, 15))
            base_light = max(100, min(1010, base_light))

            if self.current_mode == "MANUAL":
                mode = "MANUAL_OVERRIDE"
                hunting = False
                pan = self.sim_manual_pan
                tilt = self.sim_manual_tilt
            elif self.current_mode == "ALGO":
                mode = "FORCED_ASTRONOMICAL"
                hunting = True
                pan = astro_pos["servo_pan_target"]
                tilt = astro_pos["servo_tilt_target"]
            else:
                mode = "ACTIVE_LDR"
                hunting = False
                # Tracking aligns perfectly with sun with tiny realistic tracking noise
                pan = astro_pos["servo_pan_target"] + random.randint(-1, 1)
                tilt = astro_pos["servo_tilt_target"] + random.randint(-1, 1)

            # High power generation
            voltage = round(5.2 + (elevation / 90.0) * 0.7 + random.uniform(-0.05, 0.05), 2)
            current = round(180.0 + (elevation / 90.0) * 160.0 + random.uniform(-5.0, 5.0), 1)

        # 4 Quadrant LDR values around the base light
        tl = max(0, min(1023, base_light + random.randint(-8, 8)))
        tr = max(0, min(1023, base_light + random.randint(-8, 8)))
        bl = max(0, min(1023, base_light + random.randint(-8, 8)))
        br = max(0, min(1023, base_light + random.randint(-8, 8)))
        avg_light = (tl + tr + bl + br) // 4
        power = round(voltage * current, 1)

        return {
            "timestamp": now,
            "iso_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "tl": tl, "tr": tr, "bl": bl, "br": br,
            "avg": avg_light,
            "v_pv": voltage,
            "i_pv": current,
            "p_pv": power,
            "pan": int(pan),
            "tilt": int(tilt),
            "mode": mode,
            "hunting": hunting,
            "ina": True,
            "is_simulated": True,
            "astro_pan": astro_pos["servo_pan_target"],
            "astro_tilt": astro_pos["servo_tilt_target"],
            "elevation_deg": astro_pos["elevation_deg"],
            "azimuth_deg": astro_pos["azimuth_deg"]
        }

