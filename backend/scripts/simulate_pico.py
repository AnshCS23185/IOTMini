"""
PanelIQ Raspberry Pi Pico W Hardware Simulator
----------------------------------------------
Replicates the firmware behavior in `code.txt` over HTTP using Python's
standard library (no external dependencies required).

Features:
- Sends dual-channel (CH1 & CH2) sensor telemetry to POST /api/v1/iot/readings
- Polls pending relay commands via GET /api/v1/iot/devices/{uid}/commands?status=PENDING
- Executes Relay 2 (CH2) ON/OFF state (affecting CH2 current & power) and enforces
  Relay 1 (CH1) hardware safety lock
- Acknowledges commands via POST /api/v1/iot/devices/{uid}/commands/{id}/ack
- Sends periodic heartbeats via POST /api/v1/iot/heartbeat
- Supports fault simulation scenarios (healthy, shading, thermal, underperforming, fluctuating)

Examples:
    python backend/scripts/simulate_pico.py
    python backend/scripts/simulate_pico.py --device-uid PICO-W-01 --token pico_secret_token_123
    python backend/scripts/simulate_pico.py --scenario shading --rated-power 50
    python backend/scripts/simulate_pico.py --once
"""

import argparse
import json
import math
import random
import signal
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


DEFAULT_BASE_URL = "http://127.0.0.1:8000/api/v1"
DEFAULT_DEVICE_UID = "PICO-W-01"
DEFAULT_DEVICE_TOKEN = "pico_secret_token_123"


class PicoWSimulator:
    def __init__(
        self,
        base_url: str,
        device_uid: str,
        device_token: str,
        rated_power_w: float = 50.0,
        scenario: str = "healthy",
        telemetry_interval: float = 10.0,
        poll_interval: float = 2.0,
        heartbeat_interval: float = 30.0,
        relay2_initial_on: bool = True,
    ):
        self.base_url = base_url.rstrip("/")
        self.device_uid = device_uid
        self.device_token = device_token
        self.rated_power_w = rated_power_w
        self.scenario = scenario
        self.telemetry_interval = telemetry_interval
        self.poll_interval = poll_interval
        self.heartbeat_interval = heartbeat_interval

        # Hardware relay state: Relay 1 is hardwired NC (always active); Relay 2 is controllable
        self.relay1_active = True
        self.relay2_on = relay2_initial_on

        self._running = True
        self._tick = 0

    def stop(self):
        self._running = False

    def _headers(self) -> dict:
        return {
            "Content-Type": "application/json",
            "X-Device-Token": self.device_token,
        }

    def _request(self, method: str, path: str, payload=None):
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                body = json.loads(raw)
            except Exception:
                body = {"detail": raw}
            return e.code, body
        except urllib.error.URLError as e:
            return None, {"detail": f"Connection error: {e.reason}"}
        except Exception as e:
            return None, {"detail": str(e)}

    @staticmethod
    def _utc_timestamp() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _generate_channel_metrics(self, channel_number: int) -> dict:
        """
        Simulate INA219 (V/I/P), DHT22 (Temp/Humidity), and LDR (ADC u16 0..65535)
        for a given channel, respecting Relay 2 physical state and selected scenario.
        """
        self._tick += 1
        base_voltage = 18.2 + random.uniform(-0.3, 0.3)
        base_temp = 29.5 + random.uniform(-0.6, 0.6)
        base_humidity = 48.0 + random.uniform(-2.0, 2.0)
        base_ldr = 46000.0 + random.uniform(-1200.0, 1200.0)

        # Target nominal power around 88-95% of rated_power_w
        nominal_factor = random.uniform(0.88, 0.96)
        power_factor = nominal_factor
        temp = base_temp
        ldr = base_ldr

        # Apply fault scenarios (primarily on CH2 for easy A/B comparison against CH1,
        # or both channels for thermal/fluctuating).
        if self.scenario == "shading" and channel_number == 2:
            # Drop light intensity >30% below baseline and cut power sharply
            ldr = 18000.0 + random.uniform(-800.0, 800.0)
            power_factor = random.uniform(0.18, 0.30)
        elif self.scenario == "thermal":
            temp = 44.5 + random.uniform(-1.0, 1.5)
            power_factor = random.uniform(0.35, 0.48)
        elif self.scenario == "underperforming" and channel_number == 2:
            # Normal light & temp, unexplained power loss
            power_factor = random.uniform(0.22, 0.35)
        elif self.scenario == "fluctuating":
            wave = 0.55 + 0.40 * math.sin(self._tick * 0.35)
            power_factor = max(0.10, min(0.98, wave + random.uniform(-0.04, 0.04)))
            ldr = 25000.0 + 22000.0 * max(0.0, min(1.0, wave))

        # Relay 2 open-circuit behavior on CH2 when turned OFF
        if channel_number == 2 and not self.relay2_on:
            voltage = round(21.1 + random.uniform(-0.15, 0.15), 3)
            current = 0.0
            power = 0.0
        else:
            target_power = max(0.0, self.rated_power_w * power_factor)
            voltage = round(base_voltage, 3)
            current = round(target_power / voltage if voltage > 0 else 0.0, 3)
            power = round(voltage * current, 3)

        return {
            "device_id": self.device_uid,
            "channel_number": channel_number,
            "voltage": voltage,
            "current": current,
            "power": power,
            "temperature": round(temp, 2),
            "humidity": round(base_humidity, 2),
            "light_intensity": round(ldr, 1),
            "timestamp": self._utc_timestamp(),
        }

    def send_telemetry(self):
        print("\n==============================")
        print(f"SIMULATED TELEMETRY [{self._utc_timestamp()}] (scenario={self.scenario})")
        print("==============================")
        print(f"Relay 1 (CH1 NC): ON (hardwired) | Relay 2 (CH2 NO): {'ON' if self.relay2_on else 'OFF'}")

        for ch in (1, 2):
            payload = self._generate_channel_metrics(ch)
            status, body = self._request("POST", "/iot/readings", payload)
            if status and 200 <= status < 300:
                print(
                    f"  [CH{ch}] HTTP {status} | "
                    f"V={payload['voltage']}V I={payload['current']}A P={payload['power']}W "
                    f"T={payload['temperature']}C H={payload['humidity']}% LDR={payload['light_intensity']}"
                )
            else:
                print(f"  [CH{ch}] UPLOAD FAILED (HTTP {status}): {body}")

    def poll_and_execute_commands(self):
        status, body = self._request(
            "GET",
            f"/iot/devices/{self.device_uid}/commands?status=PENDING",
        )
        if status != 200:
            print(f"[CMD POLL] HTTP {status}: {body}")
            return

        if not body:
            return

        print(f"\n[CMD POLL] Received {len(body)} pending command(s)")
        for cmd in body:
            cmd_id = cmd.get("id")
            channel = cmd.get("panel_id")  # backend sends physical channel_number as panel_id
            action = cmd.get("command")
            print(f"  -> Command #{cmd_id}: channel={channel}, action={action}")

            if channel != 2:
                print("  !! SAFETY LOCK: Rejecting command because target is not CH2.")
                self._ack_command(cmd_id, "FAILED", "Only CH2 / Relay 2 is remotely controllable.")
                continue

            if action == "RELAY_ON":
                self.relay2_on = True
                print("  ** RELAY 2 switched -> ON **")
                self._ack_command(cmd_id, "ACKNOWLEDGED")
            elif action == "RELAY_OFF":
                self.relay2_on = False
                print("  ** RELAY 2 switched -> OFF **")
                self._ack_command(cmd_id, "ACKNOWLEDGED")
            else:
                print(f"  !! Unsupported command: {action}")
                self._ack_command(cmd_id, "FAILED", "Unsupported relay command.")

    def _ack_command(self, cmd_id: int, ack_status: str, error_message: str | None = None):
        payload = {"status": ack_status}
        if ack_status == "FAILED" and error_message:
            payload["error_message"] = error_message

        status, body = self._request(
            "POST",
            f"/iot/devices/{self.device_uid}/commands/{cmd_id}/ack",
            payload,
        )
        if status and 200 <= status < 300:
            print(f"  [ACK] Command #{cmd_id} -> {ack_status} (HTTP {status})")
        else:
            print(f"  [ACK FAILED] Command #{cmd_id} (HTTP {status}): {body}")

    def send_heartbeat(self):
        status, body = self._request("POST", "/iot/heartbeat")
        if status and 200 <= status < 300:
            print(f"[HEARTBEAT] HTTP {status}: {body.get('message', 'OK')}")
        else:
            print(f"[HEARTBEAT FAILED] HTTP {status}: {body}")

    def run(self, once: bool = False):
        print("================================================")
        print("      PANELIQ PICO W HARDWARE SIMULATOR")
        print("================================================")
        print(f"Backend   : {self.base_url}")
        print(f"Device UID: {self.device_uid}")
        print(f"Rated Pwr : {self.rated_power_w} W per channel")
        print(f"Scenario  : {self.scenario}")
        print(
            f"Intervals : poll={self.poll_interval}s | "
            f"telemetry={self.telemetry_interval}s | heartbeat={self.heartbeat_interval}s"
        )
        print("Press Ctrl+C to stop.\n")

        if once:
            self.send_heartbeat()
            self.poll_and_execute_commands()
            self.send_telemetry()
            return

        last_poll = -self.poll_interval
        last_telemetry = -self.telemetry_interval
        last_heartbeat = -self.heartbeat_interval

        while self._running:
            now = time.monotonic()

            if now - last_poll >= self.poll_interval:
                last_poll = now
                self.poll_and_execute_commands()

            if now - last_telemetry >= self.telemetry_interval:
                last_telemetry = now
                self.send_telemetry()

            if now - last_heartbeat >= self.heartbeat_interval:
                last_heartbeat = now
                self.send_heartbeat()

            time.sleep(min(0.5, self.poll_interval))


def parse_args():
    parser = argparse.ArgumentParser(description="Simulate a PanelIQ Raspberry Pi Pico W device.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"Backend API base URL (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--device-uid", default=DEFAULT_DEVICE_UID, help=f"Device UID (default: {DEFAULT_DEVICE_UID})")
    parser.add_argument("--token", default=DEFAULT_DEVICE_TOKEN, help="X-Device-Token for the device")
    parser.add_argument("--rated-power", type=float, default=50.0, help="Simulated panel rated power in Watts (default: 50.0)")
    parser.add_argument(
        "--scenario",
        choices=["healthy", "shading", "thermal", "underperforming", "fluctuating"],
        default="healthy",
        help="Telemetry scenario to simulate (default: healthy)",
    )
    parser.add_argument("--telemetry-interval", type=float, default=10.0, help="Seconds between telemetry uploads (default: 10)")
    parser.add_argument("--poll-interval", type=float, default=2.0, help="Seconds between command polls (default: 2)")
    parser.add_argument("--heartbeat-interval", type=float, default=30.0, help="Seconds between heartbeats (default: 30)")
    parser.add_argument("--relay2-off", action="store_true", help="Start with Relay 2 (CH2) turned OFF")
    parser.add_argument("--once", action="store_true", help="Send one heartbeat, command poll, and telemetry cycle then exit")
    return parser.parse_args()


def main():
    args = parse_args()
    sim = PicoWSimulator(
        base_url=args.base_url,
        device_uid=args.device_uid,
        device_token=args.token,
        rated_power_w=args.rated_power,
        scenario=args.scenario,
        telemetry_interval=args.telemetry_interval,
        poll_interval=args.poll_interval,
        heartbeat_interval=args.heartbeat_interval,
        relay2_initial_on=not args.relay2_off,
    )

    def handle_sigint(_sig, _frame):
        print("\nStopping Pico W simulator...")
        sim.stop()

    signal.signal(signal.SIGINT, handle_sigint)
    sim.run(once=args.once)


if __name__ == "__main__":
    main()
