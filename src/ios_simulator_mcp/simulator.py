"""
iOS Simulator Controller

Provides low-level control of iOS Simulator via xcrun simctl and idb.
"""

import subprocess
import json
import base64
import tempfile
import os
import time
import signal
import re
from typing import Optional, Dict, Any, List, Tuple
from PIL import Image
import io


class SimulatorController:
    """Controls an iOS Simulator instance."""

    def __init__(self, udid: Optional[str] = None):
        self.udid = udid
        self._recording_process: Optional[subprocess.Popen] = None
        self._recording_path: Optional[str] = None

    def _run_simctl(self, args: List[str], timeout: int = 30) -> subprocess.CompletedProcess:
        """Run an xcrun simctl command."""
        cmd = ["xcrun", "simctl"] + args
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    def _run_idb(self, args: List[str], timeout: int = 30) -> subprocess.CompletedProcess:
        """Run an idb command with UDID targeting."""
        cmd = ["idb"] + args

        # Commands that don't need UDID
        commands_without_udid = ["list-targets", "connect", "boot", "create", "delete", "delete-all"]

        # Add --udid parameter if we have a UDID and command needs it
        if self.udid and len(args) > 0:
            command_name = args[0]

            if command_name not in commands_without_udid:
                if command_name == "ui" and len(args) > 1:
                    # For UI commands: ['ui', 'tap'] -> ['ui', 'tap', '--udid', 'UDID']
                    cmd = ["idb"] + args[:2] + ["--udid", self.udid] + args[2:]
                else:
                    # For other commands: ['screenshot'] -> ['screenshot', '--udid', 'UDID']
                    cmd = ["idb"] + args[:1] + ["--udid", self.udid] + args[1:]

        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

    # -------------------------------------------------------------------------
    # Simulator Management
    # -------------------------------------------------------------------------

    def list_simulators(self) -> List[Dict[str, Any]]:
        """List all available simulators."""
        result = self._run_simctl(["list", "devices", "-j"])
        if result.returncode != 0:
            return []

        try:
            data = json.loads(result.stdout)
            devices = []
            for runtime, device_list in data.get("devices", {}).items():
                # Extract iOS version from runtime string
                ios_version = runtime.split(".")[-1] if "iOS" in runtime else runtime
                for device in device_list:
                    device["runtime"] = ios_version
                    devices.append(device)
            return devices
        except json.JSONDecodeError:
            return []

    def list_booted_simulators(self) -> List[Dict[str, Any]]:
        """List only booted simulators."""
        all_devices = self.list_simulators()
        return [d for d in all_devices if d.get("state") == "Booted"]

    def get_device_info(self) -> Optional[Dict[str, Any]]:
        """Get info about the current simulator."""
        if not self.udid:
            return None

        all_devices = self.list_simulators()
        for device in all_devices:
            if device.get("udid") == self.udid:
                return device
        return None

    def boot_simulator(self, udid: Optional[str] = None) -> Tuple[bool, str]:
        """Boot a simulator by UDID.

        The target is never inferred: without udid the call fails instead of
        booting a previously used or default device.
        """
        if not udid:
            return False, self.no_target_message()

        known_udids = {d.get("udid") for d in self.list_simulators()}
        if udid not in known_udids:
            return False, (
                f"Unknown simulator UDID: {udid}. "
                "Use list_device_udids to inspect."
            )

        result = self._run_simctl(["boot", udid])
        if result.returncode == 0:
            self.udid = udid
            # Connect idb to the booted simulator
            self._run_idb(["connect", udid])
            return True, f"Booted simulator {udid}"
        else:
            # Check if already booted
            if "current state: Booted" in result.stderr:
                self.udid = udid
                self._run_idb(["connect", udid])
                return True, f"Simulator {udid} already booted"
            return False, result.stderr

    @staticmethod
    def _match_device_by_name(query: str, devices: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Return devices matching query, preferring exact name equality.

        Exact matches win so "iPhone 17" never selects "iPhone 17e" or
        "iPhone 17 Pro". Without an exact hit, a bounded substring match is
        allowed (the character after the match must not be alphanumeric).
        Callers must reject ambiguous results instead of picking one.
        """
        needle = query.lower().strip()
        if not needle:
            return []

        exact = [d for d in devices if d.get("name", "").lower().strip() == needle]
        if exact:
            return exact

        bounded: List[Dict[str, Any]] = []
        for device in devices:
            name = device.get("name", "").lower()
            idx = name.find(needle)
            if idx < 0:
                continue
            end = idx + len(needle)
            if end < len(name) and name[end].isalnum():
                # "iphone 17" must not match "iphone 17e"
                continue
            bounded.append(device)
        return bounded

    def find_and_boot_simulator(self, device_name: Optional[str] = None) -> Tuple[bool, str]:
        """Boot the simulator matching device_name.

        Ambiguous names are rejected instead of picking one, so a run cannot
        land on an unintended device.
        """
        if not device_name:
            return False, self.no_target_message()

        available = [d for d in self.list_simulators() if d.get("isAvailable", False)]
        if not available:
            return False, "No available simulators found"

        matches = self._match_device_by_name(device_name, available)
        if not matches:
            return False, (
                f"No simulator matches device_name '{device_name}'. "
                "Use list_device_udids to inspect."
            )
        if len(matches) > 1:
            names = ", ".join(
                f"{d.get('name', 'Unknown')} ({d.get('udid', '')})" for d in matches
            )
            return False, (
                f"device_name '{device_name}' matches multiple simulators: "
                f"{names}. Pass udid instead."
            )

        return self.boot_simulator(matches[0]["udid"])

    def list_device_udids(self) -> Dict[str, Any]:
        """Return all and booted simulator summaries with UDIDs."""
        def summarize(device: Dict[str, Any]) -> Dict[str, Any]:
            return {
                "name": device.get("name", "Unknown"),
                "udid": device.get("udid", ""),
                "state": device.get("state", "Unknown"),
                "runtime": device.get("runtime", ""),
            }

        all_devices = [summarize(d) for d in self.list_simulators() if d.get("udid")]
        booted = [d for d in all_devices if d.get("state") == "Booted"]
        return {
            "all": all_devices,
            "booted": booted,
            "booted_count": len(booted),
            "all_count": len(all_devices),
        }

    def no_target_message(self) -> str:
        """Explain how to choose a simulator when none was specified."""
        booted = self.list_booted_simulators()
        if booted:
            names = ", ".join(
                f"{d.get('name', 'Unknown')} ({d.get('udid', '')})" for d in booted
            )
            return (
                "No simulator specified. Pass udid to choose a device; "
                f"Booted: {names}."
            )
        return (
            "No simulator specified. Pass udid to choose a device. "
            "Use list_device_udids to inspect available simulators."
        )

    def ensure_ready(
        self,
        auto_boot: bool = True,
        udid: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """Bind to the simulator named by udid.

        The target is never inferred: without udid the call fails so an
        operation cannot land on a simulator the caller did not choose.
        Optionally boot the requested device when it is not running.
        """
        if not udid:
            return False, self.no_target_message()

        device = next(
            (d for d in self.list_simulators() if d.get("udid") == udid), None
        )
        if not device:
            return False, (
                f"Unknown simulator UDID: {udid}. "
                "Use list_device_udids to inspect."
            )

        if device.get("state") != "Booted":
            if not auto_boot:
                return False, (
                    f"Simulator {device.get('name', udid)} ({udid}) is "
                    f"{device.get('state', 'Unknown')}, not Booted. "
                    "Boot it with boot_simulator first."
                )
            success, message = self.boot_simulator(udid)
            if not success:
                return False, message

        self.udid = udid
        self._run_idb(["connect", udid])
        return True, f"Using simulator: {device.get('name', udid)}"

    def connect(self, udid: str) -> Tuple[bool, str]:
        """Connect to a specific simulator by UDID."""
        self.udid = udid
        result = self._run_idb(["connect", udid])
        if result.returncode == 0:
            return True, f"Connected to {udid}"
        return False, result.stderr

    def shutdown_simulator(
        self,
        udid: Optional[str] = None,
        device_name: Optional[str] = None,
        shutdown_all: bool = False,
        force: bool = True,
    ) -> Tuple[bool, str]:
        """Shut down a simulator. With force=True, also kills the Simulator app.

        Unless shutdown_all is set, the target must be given by udid or by a
        device name that matches exactly one simulator; nothing is inferred.
        """
        if self._recording_process is not None:
            self.stop_screen_recording()

        messages: List[str] = []

        if shutdown_all:
            result = self._run_simctl(["shutdown", "all"], timeout=60)
            if result.returncode == 0 or "No devices are booted" in (result.stderr or ""):
                messages.append("Shut down all simulators")
            else:
                messages.append(f"simctl shutdown all: {result.stderr.strip() or result.stdout.strip()}")
            self.udid = None
        else:
            if udid:
                target = next(
                    (d for d in self.list_simulators() if d.get("udid") == udid),
                    None,
                )
                if not target:
                    return False, (
                        f"Unknown simulator UDID: {udid}. "
                        "Use list_device_udids to inspect."
                    )
            elif device_name:
                matches = self._match_device_by_name(device_name, self.list_simulators())
                if not matches:
                    return False, (
                        f"No simulator matches device_name '{device_name}'. "
                        "Use list_device_udids to inspect."
                    )
                if len(matches) > 1:
                    names = ", ".join(
                        f"{d.get('name', 'Unknown')} ({d.get('udid', '')})"
                        for d in matches
                    )
                    return False, (
                        f"device_name '{device_name}' matches multiple simulators: "
                        f"{names}. Pass udid instead."
                    )
                target = matches[0]
            else:
                return False, self.no_target_message()

            target_udid = target.get("udid")
            target_name = target.get("name", target_udid)

            result = self._run_simctl(["shutdown", target_udid], timeout=60)
            if result.returncode == 0 or "current state: Shutdown" in (result.stderr or ""):
                messages.append(f"Shut down simulator: {target_name}")
            else:
                messages.append(
                    f"simctl shutdown failed for {target_name}: "
                    f"{result.stderr.strip() or result.stdout.strip()}"
                )
            if self.udid == target_udid:
                self.udid = None

        if force:
            messages.append(self._force_kill_simulator_app())

        return True, "; ".join(messages)

    def _force_kill_simulator_app(self) -> str:
        """Force-kill Simulator.app processes."""
        result = subprocess.run(
            ["killall", "-9", "Simulator"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            return "Force-killed Simulator.app"
        # killall returns 1 when no matching process
        if "No matching processes" in (result.stderr or "") or result.returncode == 1:
            return "Simulator.app was not running"
        return f"killall Simulator: {result.stderr.strip() or 'failed'}"

    # -------------------------------------------------------------------------
    # Screenshots and UI Hierarchy
    # -------------------------------------------------------------------------

    def screenshot(self, output_path: Optional[str] = None) -> Tuple[bool, str]:
        """Capture a screenshot and save to file."""
        if not self.udid:
            return False, "No simulator connected"

        if not output_path:
            output_path = tempfile.mktemp(suffix=".png")

        result = self._run_simctl(["io", self.udid, "screenshot", output_path])
        if result.returncode == 0 and os.path.exists(output_path):
            return True, output_path
        return False, result.stderr

    def screenshot_base64(self, max_size_mb: float = 2, quality: int = 85) -> Tuple[bool, str]:
        """Capture screenshot and return as base64 string.

        Compresses to JPEG and ensures size is under max_size_mb.
        """
        if not self.udid:
            return False, "No simulator connected"

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as temp_file:
            temp_path = temp_file.name

        try:
            result = self._run_simctl(["io", self.udid, "screenshot", temp_path])
            if result.returncode != 0:
                return False, f"Screenshot failed: {result.stderr}"

            if not os.path.exists(temp_path):
                return False, "Screenshot file not created"

            # Process and compress the image
            with Image.open(temp_path) as img:
                # Convert RGBA to RGB (JPEG doesn't support transparency)
                if img.mode == "RGBA":
                    rgb_img = Image.new("RGB", img.size, (255, 255, 255))
                    rgb_img.paste(img, mask=img.split()[3])
                    img = rgb_img
                elif img.mode != "RGB":
                    img = img.convert("RGB")

                max_size_bytes = max_size_mb * 1024 * 1024
                current_quality = quality

                # Compress to JPEG
                output = io.BytesIO()
                img.save(output, format="JPEG", quality=current_quality, optimize=True)

                # Reduce quality if too large
                while output.tell() > max_size_bytes and current_quality > 20:
                    output = io.BytesIO()
                    current_quality -= 10
                    img.save(output, format="JPEG", quality=current_quality, optimize=True)

                # Resize if still too large
                if output.tell() > max_size_bytes:
                    scale_factor = (max_size_bytes / output.tell()) ** 0.5
                    new_size = (int(img.width * scale_factor), int(img.height * scale_factor))
                    img = img.resize(new_size, Image.Resampling.LANCZOS)
                    output = io.BytesIO()
                    img.save(output, format="JPEG", quality=current_quality, optimize=True)

                screenshot_data = output.getvalue()
                return True, base64.b64encode(screenshot_data).decode("utf-8")

        except Exception as e:
            return False, f"Error processing screenshot: {e}"
        finally:
            if os.path.exists(temp_path):
                os.unlink(temp_path)

    def get_ui_hierarchy(self) -> Tuple[bool, Any]:
        """Get the UI element hierarchy via idb describe-all."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_idb(["ui", "describe-all"])
        if result.returncode == 0:
            try:
                return True, json.loads(result.stdout)
            except json.JSONDecodeError:
                return True, result.stdout
        return False, result.stderr

    # -------------------------------------------------------------------------
    # User Interactions
    # -------------------------------------------------------------------------

    def tap(self, x: float, y: float) -> Tuple[bool, str]:
        """Tap at specific coordinates."""
        if not self.udid:
            return False, "No simulator connected"

        x_int = int(round(x))
        y_int = int(round(y))
        result = self._run_idb(["ui", "tap", str(x_int), str(y_int)])
        if result.returncode == 0:
            return True, f"Tapped at ({x_int}, {y_int})"
        return False, result.stderr

    def long_press(self, x: float, y: float, duration: float = 1.0) -> Tuple[bool, str]:
        """Long press at specific coordinates."""
        if not self.udid:
            return False, "No simulator connected"

        x_int = int(round(x))
        y_int = int(round(y))
        # idb doesn't have native long press, simulate with tap + hold
        result = self._run_idb(["ui", "tap", str(x_int), str(y_int), "--duration", str(duration)])
        if result.returncode == 0:
            return True, f"Long pressed at ({x_int}, {y_int}) for {duration}s"
        return False, result.stderr

    def swipe(self, x_start: float, y_start: float, x_end: float, y_end: float, duration: float = 0.5) -> Tuple[bool, str]:
        """Swipe from one point to another."""
        if not self.udid:
            return False, "No simulator connected"

        x1 = int(round(x_start))
        y1 = int(round(y_start))
        x2 = int(round(x_end))
        y2 = int(round(y_end))

        result = self._run_idb(["ui", "swipe", str(x1), str(y1), str(x2), str(y2), "--duration", str(duration)])
        if result.returncode == 0:
            return True, f"Swiped from ({x1}, {y1}) to ({x2}, {y2})"
        return False, result.stderr

    def type_text(self, text: str) -> Tuple[bool, str]:
        """Type text into the currently focused field."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_idb(["ui", "text", text])
        if result.returncode == 0:
            return True, f"Typed: {text}"
        return False, result.stderr

    def tap_and_type(self, x: float, y: float, text: str) -> Tuple[bool, str]:
        """Tap on a field and type text."""
        tap_success, tap_msg = self.tap(x, y)
        if not tap_success:
            return False, f"Tap failed: {tap_msg}"

        time.sleep(0.3)  # Brief delay to ensure field is focused

        return self.type_text(text)

    def press_button(self, button: str) -> Tuple[bool, str]:
        """Press a hardware button.

        Supported buttons: home, lock, siri, volume_up, volume_down
        """
        if not self.udid:
            return False, "No simulator connected"

        button_map = {
            "home": ["ui", "button", "HOME"],
            "lock": ["ui", "button", "LOCK"],
            "siri": ["ui", "button", "SIRI"],
            "volume_up": ["ui", "button", "VOLUME_UP"],
            "volume_down": ["ui", "button", "VOLUME_DOWN"],
            "apple_pay": ["ui", "button", "APPLE_PAY"],
        }

        if button.lower() not in button_map:
            return False, f"Unknown button: {button}. Supported: {list(button_map.keys())}"

        result = self._run_idb(button_map[button.lower()])
        if result.returncode == 0:
            return True, f"Pressed {button} button"
        return False, result.stderr

    def shake(self) -> Tuple[bool, str]:
        """Trigger shake gesture."""
        if not self.udid:
            return False, "No simulator connected"

        # Use simctl for shake
        result = self._run_simctl(["notify_post", self.udid, "com.apple.UIKit.shake"])
        if result.returncode == 0:
            return True, "Shake gesture triggered"
        return False, result.stderr

    # -------------------------------------------------------------------------
    # App Management
    # -------------------------------------------------------------------------

    def launch_app(self, bundle_id: str) -> Tuple[bool, str]:
        """Launch an app by bundle ID."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_idb(["launch", bundle_id])
        if result.returncode == 0:
            return True, f"Launched {bundle_id}"
        return False, result.stderr

    def terminate_app(self, bundle_id: str) -> Tuple[bool, str]:
        """Terminate a running app."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_idb(["terminate", bundle_id])
        if result.returncode == 0:
            return True, f"Terminated {bundle_id}"
        return False, result.stderr

    def install_app(self, app_path: str) -> Tuple[bool, str]:
        """Install an app from .app bundle path."""
        if not self.udid:
            return False, "No simulator connected"

        if not os.path.exists(app_path):
            return False, f"App not found at: {app_path}"

        result = self._run_idb(["install", app_path])
        if result.returncode == 0:
            return True, f"Installed {app_path}"
        return False, result.stderr

    def uninstall_app(self, bundle_id: str) -> Tuple[bool, str]:
        """Uninstall an app by bundle ID."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_idb(["uninstall", bundle_id])
        if result.returncode == 0:
            return True, f"Uninstalled {bundle_id}"
        return False, result.stderr

    def open_url(self, url: str) -> Tuple[bool, str]:
        """Open a URL (useful for deep links)."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_simctl(["openurl", self.udid, url])
        if result.returncode == 0:
            return True, f"Opened URL: {url}"
        return False, result.stderr

    # -------------------------------------------------------------------------
    # Location
    # -------------------------------------------------------------------------

    def set_location(self, latitude: float, longitude: float) -> Tuple[bool, str]:
        """Set the simulator's GPS location."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_simctl(["location", self.udid, "set", str(latitude) + "," + str(longitude)])
        if result.returncode == 0:
            return True, f"Location set to ({latitude}, {longitude})"
        return False, result.stderr

    def clear_location(self) -> Tuple[bool, str]:
        """Clear the simulated location."""
        if not self.udid:
            return False, "No simulator connected"

        result = self._run_simctl(["location", self.udid, "clear"])
        if result.returncode == 0:
            return True, "Location cleared"
        return False, result.stderr

    # -------------------------------------------------------------------------
    # Screen Recording
    # -------------------------------------------------------------------------

    def start_screen_recording(
        self,
        output_path: Optional[str] = None,
        force: bool = True,
    ) -> Tuple[bool, str]:
        """Start recording the simulator display via simctl io recordVideo.

        Recording continues until stop_screen_recording() is called (SIGINT).
        """
        if not self.udid:
            return False, "No simulator connected"

        if self._recording_process is not None and self._recording_process.poll() is None:
            return False, f"Already recording to {self._recording_path}"

        if not output_path:
            output_path = tempfile.mktemp(suffix=".mp4")
        else:
            output_dir = os.path.dirname(output_path)
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)

        cmd = ["xcrun", "simctl", "io", self.udid, "recordVideo"]
        if force:
            cmd.append("--force")
        cmd.append(output_path)

        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except OSError as e:
            return False, f"Failed to start recording: {e}"

        # Give simctl a moment to fail fast if the device is unavailable
        time.sleep(0.4)
        if process.poll() is not None:
            stderr = (process.stderr.read() if process.stderr else "") or ""
            stdout = (process.stdout.read() if process.stdout else "") or ""
            return False, f"Recording exited immediately: {stderr.strip() or stdout.strip() or process.returncode}"

        self._recording_process = process
        self._recording_path = output_path
        return True, f"Recording started: {output_path}"

    def stop_screen_recording(self) -> Tuple[bool, str]:
        """Stop an in-progress screen recording and finalize the video file."""
        process = self._recording_process
        path = self._recording_path

        if process is None:
            return False, "No active screen recording"

        self._recording_process = None
        self._recording_path = None

        if process.poll() is not None:
            if path and os.path.exists(path) and os.path.getsize(path) > 0:
                return True, f"Recording already finished: {path}"
            stderr = ""
            try:
                stderr = process.stderr.read() if process.stderr else ""
            except Exception:
                pass
            return False, f"Recording process ended unexpectedly: {stderr.strip() or process.returncode}"

        try:
            process.send_signal(signal.SIGINT)
            process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
            return False, f"Timed out stopping recording; process killed. Partial file may exist at: {path}"
        except Exception as e:
            process.kill()
            return False, f"Error stopping recording: {e}"

        if path and os.path.exists(path) and os.path.getsize(path) > 0:
            return True, f"Recording saved: {path}"
        return False, f"Recording stopped but output missing or empty: {path}"

    def record_screen(
        self,
        duration: float = 5.0,
        output_path: Optional[str] = None,
        force: bool = True,
    ) -> Tuple[bool, str]:
        """Record the simulator screen for a fixed duration, then stop."""
        if duration <= 0:
            return False, "duration must be > 0"

        success, message = self.start_screen_recording(output_path=output_path, force=force)
        if not success:
            return False, message

        try:
            time.sleep(duration)
        except Exception:
            self.stop_screen_recording()
            raise

        return self.stop_screen_recording()

    # -------------------------------------------------------------------------
    # Utilities
    # -------------------------------------------------------------------------

    def wait(self, seconds: float = 1.0) -> Tuple[bool, str]:
        """Wait for specified seconds."""
        time.sleep(seconds)
        return True, f"Waited {seconds} seconds"
