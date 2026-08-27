"""
Telemetry & Serial Communication Engine
Handles USB UART serial data acquisition, command packet encoding,
and physical simulation fallback.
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
        
        # State & Simulation Parameters
        self.sim_weather_condition = "Clear Sunlight (Direct Beam)"
        self.sim_manual_pan = 90
        self.sim_manual_tilt = 60
        self.sim_cloud_threshold = 175
        self.sim_tolerance = 20
        self.current_mode = "AUTO"

        # Sensor Trim Gains
        self.trim_tl = 1.00
        self.trim_tr = 1.00
        self.trim_bl = 1.00
        self.trim_br = 1.00

        self.start()

    def _get_default_packet(self) -> Dict[str, Any]:
        return {
            "timestamp": time.time(),
            "iso_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "tl": 620, "tr": 615, "bl": 618, "br": 612,
            "avg": 616,
            "v_pv": 5.24, "i_pv": 195.0, "p_pv": 1021.8,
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
        if not SERIAL_AVAILABLE:
            return []
        ports = serial.tools.list_ports.comports()
        return [p.device for p in ports]

    def connect_serial(self, port_name: str) -> bool:
        if not SERIAL_AVAILABLE:
            return False
        try:
            self.disconnect_serial()
            self.serial_port = serial.Serial(port_name, self.baud_rate, timeout=1.0)
            time.sleep(2.0)
            self.connected_port = port_name
            self.is_simulation = False
            return True
        except Exception as e:
            print(f"[UART] Connect error on {port_name}: {e}")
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

    def set_sensor_trims(self, tl: float, tr: float, bl: float, br: float):
        self.trim_tl = tl
        self.trim_tr = tr
        self.trim_bl = bl
        self.trim_br = br
        if self.serial_port and self.serial_port.is_open:
            self._send_raw_command(f"CMD:CAL:{tl:.2f}:{tr:.2f}:{bl:.2f}:{br:.2f}\n")

    def set_sim_weather(self, weather: str):
        self.sim_weather_condition = weather

    def _send_raw_command(self, cmd_str: str):
        try:
            if self.serial_port and self.serial_port.is_open:
                self.serial_port.write(cmd_str.encode('utf-8'))
        except Exception as e:
            print(f"[UART] TX error: {e}")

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

            # Hardware Mode
            if self.serial_port and self.serial_port.is_open:
                try:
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
                    print(f"[UART] RX Frame drop: {e}")
                    self.disconnect_serial()

            # Simulation Fallback
            else:
                sim_packet = self._generate_simulated_step(astro_pos)
                self.latest_data = sim_packet

                if now - last_db_save >= 0.5:
                    last_db_save = now
                    database.insert_telemetry(sim_packet)

            time.sleep(0.1)

    def _generate_simulated_step(self, astro_pos: Dict[str, Any]) -> Dict[str, Any]:
        now = time.time()
        weather = self.sim_weather_condition
        elevation = astro_pos["elevation_deg"]

        if "Night" in weather or elevation <= 0:
            base_light = random.randint(18, 38)
            mode = "NIGHT_PARK"
            hunting = True
            pan = 35
            tilt = 45
            voltage = random.uniform(0.35, 0.65)
            current = random.uniform(0.0, 4.0)

        elif "Overcast" in weather:
            base_light = random.randint(95, 145)
            if self.current_mode == "MANUAL":
                mode = "MANUAL_HOLD"
                hunting = False
                pan = self.sim_manual_pan
                tilt = self.sim_manual_tilt
            else:
                mode = "ALGO_FALLBACK"
                hunting = True
                pan = astro_pos["servo_pan_target"]
                tilt = astro_pos["servo_tilt_target"]

            voltage = random.uniform(3.7, 4.2)
            current = random.uniform(35.0, 70.0)

        else: # Clear Sunlight
            base_light = int(580 + (elevation / 90.0) * 380 + random.randint(-12, 12))
            base_light = max(100, min(1000, base_light))

            if self.current_mode == "MANUAL":
                mode = "MANUAL_HOLD"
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
                pan = astro_pos["servo_pan_target"] + random.randint(-1, 1)
                tilt = astro_pos["servo_tilt_target"] + random.randint(-1, 1)

            voltage = round(5.0 + (elevation / 90.0) * 0.8 + random.uniform(-0.04, 0.04), 2)
            current = round(170.0 + (elevation / 90.0) * 150.0 + random.uniform(-4.0, 4.0), 1)

        # Apply sensor gain trims & analog noise
        tl = int(max(0, min(1023, (base_light + random.randint(-6, 6)) * self.trim_tl)))
        tr = int(max(0, min(1023, (base_light + random.randint(-6, 6)) * self.trim_tr)))
        bl = int(max(0, min(1023, (base_light + random.randint(-6, 6)) * self.trim_bl)))
        br = int(max(0, min(1023, (base_light + random.randint(-6, 6)) * self.trim_br)))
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
