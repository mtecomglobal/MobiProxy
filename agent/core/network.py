import subprocess
import time
import urllib.request
import urllib.error
import logging
import re

logger = logging.getLogger("MobiProxy.Network")

class NetworkController:
    def __init__(self, config_data):
        self.config = config_data
        self.rotation_cfg = config_data.get("rotation", {})
        self.method = self.rotation_cfg.get("method", "svc_data")
        self.delay = self.rotation_cfg.get("delay", 3)
        self.check_url = self.rotation_cfg.get("check_ip_url", "https://ifconfig.me")

    def run_root_cmd(self, cmd_string):
        """Runs a command via su (root) on Android and returns output."""
        try:
            # Wrap the command in su -c
            full_cmd = ["su", "-c", cmd_string]
            result = subprocess.run(full_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=10)
            if result.returncode == 0:
                return True, result.stdout.strip()
            else:
                return False, result.stderr.strip()
        except subprocess.TimeoutExpired:
            logger.error(f"Command '{cmd_string}' timed out.")
            return False, "Timeout"
        except Exception as e:
            logger.error(f"Error running root command '{cmd_string}': {e}")
            return False, str(e)

    def get_public_ip(self):
        """Fetches current public IP. Returns None on failure."""
        try:
            req = urllib.request.Request(
                self.check_url, 
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            )
            # Short timeout to avoid hanging the API
            with urllib.request.urlopen(req, timeout=5) as response:
                ip = response.read().decode('utf-8').strip()
                # Simple validation for IPv4 or IPv6
                if re.match(r'^[0-9a-fA-F\.\:]+$', ip):
                    return ip
        except Exception as e:
            logger.warning(f"Failed to fetch public IP from {self.check_url}: {e}")
            
        # Fallback to an alternative service if first fails
        fallback_urls = ["https://api.ipify.org", "https://ipinfo.io/ip", "https://icanhazip.com"]
        for url in fallback_urls:
            if url == self.check_url:
                continue
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'curl/7.81.0'})
                with urllib.request.urlopen(req, timeout=5) as response:
                    ip = response.read().decode('utf-8').strip()
                    if re.match(r'^[0-9a-fA-F\.\:]+$', ip):
                        return ip
            except Exception:
                pass
        return None

    def rotate_ip(self):
        """Triggers IP rotation using the configured method. Returns (success, old_ip, new_ip)."""
        old_ip = self.get_public_ip()
        logger.info(f"Initiating IP rotation. Current IP: {old_ip}")
        
        success = False
        if self.method == "svc_data":
            success = self._rotate_svc_data()
        elif self.method == "airplane_mode":
            success = self._rotate_airplane_mode()
        elif self.method == "cmd_connectivity":
            success = self._rotate_cmd_connectivity()
        else:
            logger.error(f"Unknown rotation method: {self.method}")
            return False, old_ip, old_ip

        if not success:
            logger.error("Failed to execute rotation network commands.")
            return False, old_ip, old_ip

        # Wait for network connection to re-establish and fetch new IP
        logger.info("Waiting for internet connection to re-establish...")
        new_ip = None
        # Try checking IP for up to 15 seconds
        for _ in range(15):
            time.sleep(1)
            new_ip = self.get_public_ip()
            if new_ip:
                break
                
        if new_ip:
            if new_ip != old_ip:
                logger.info(f"IP successfully rotated! New IP: {new_ip}")
                return True, old_ip, new_ip
            else:
                logger.warning(f"Rotation commands ran but IP remained the same: {old_ip}")
                return False, old_ip, new_ip
        else:
            logger.error("Network commands ran but failed to regain internet connection.")
            return False, old_ip, None

    def _rotate_svc_data(self):
        """Rotates IP by toggling mobile data via 'svc data'."""
        logger.info("Toggling mobile data via 'svc data'...")
        ok1, err1 = self.run_root_cmd("svc data disable")
        if not ok1:
            logger.warning(f"svc data disable failed: {err1}")
            return False
            
        time.sleep(self.delay)
        
        ok2, err2 = self.run_root_cmd("svc data enable")
        if not ok2:
            logger.warning(f"svc data enable failed: {err2}")
            return False
            
        return True

    def _rotate_airplane_mode(self):
        """Rotates IP by toggling Airplane Mode."""
        logger.info("Toggling Airplane Mode...")
        # Enable Airplane Mode
        cmd_on = "settings put global airplane_mode_on 1 && am broadcast -a android.intent.action.AIRPLANE_MODE --ez state true"
        ok1, err1 = self.run_root_cmd(cmd_on)
        if not ok1:
            logger.warning(f"Enabling airplane mode failed: {err1}")
            return False
            
        time.sleep(self.delay)
        
        # Disable Airplane Mode
        cmd_off = "settings put global airplane_mode_on 0 && am broadcast -a android.intent.action.AIRPLANE_MODE --ez state false"
        ok2, err2 = self.run_root_cmd(cmd_off)
        if not ok2:
            logger.warning(f"Disabling airplane mode failed: {err2}")
            return False
            
        return True

    def _rotate_cmd_connectivity(self):
        """Rotates IP by toggling mobile data via 'cmd connectivity'."""
        logger.info("Toggling mobile data via 'cmd connectivity'...")
        ok1, err1 = self.run_root_cmd("cmd connectivity mobile-data disable")
        if not ok1:
            logger.warning(f"cmd connectivity mobile-data disable failed: {err1}")
            return False
            
        time.sleep(self.delay)
        
        ok2, err2 = self.run_root_cmd("cmd connectivity mobile-data enable")
        if not ok2:
            logger.warning(f"cmd connectivity mobile-data enable failed: {err2}")
            return False
            
        return True

    def get_device_info(self):
        """Collects network operator, type, battery, and signal details."""
        info = {
            "operator": "Unknown",
            "network_type": "Unknown",
            "battery_level": "Unknown",
            "battery_status": "Unknown",
            "signal_strength": "Unknown"
        }
        
        # 1. Read operator (does not require root)
        try:
            res = subprocess.run(["getprop", "gsm.operator.alpha"], stdout=subprocess.PIPE, text=True)
            operator = res.stdout.strip()
            if operator:
                # Can be comma separated e.g. "Viettel,Viettel"
                info["operator"] = operator.split(",")[0]
        except Exception:
            pass
            
        # 2. Read network type (e.g. LTE, UMTS)
        try:
            res = subprocess.run(["getprop", "gsm.network.type"], stdout=subprocess.PIPE, text=True)
            net_type = res.stdout.strip()
            if net_type:
                info["network_type"] = net_type.split(",")[0]
        except Exception:
            pass

        # 3. Read battery details (does not require root)
        try:
            res = subprocess.run(["dumpsys", "battery"], stdout=subprocess.PIPE, text=True)
            output = res.stdout
            
            level_match = re.search(r'level:\s*(\d+)', output)
            if level_match:
                info["battery_level"] = int(level_match.group(1))
                
            status_match = re.search(r'status:\s*(\d+)', output)
            if status_match:
                status_code = int(status_match.group(1))
                # Android battery status codes: 1=unknown, 2=charging, 3=discharging, 4=not charging, 5=full
                status_map = {1: "Unknown", 2: "Charging", 3: "Discharging", 4: "Not Charging", 5: "Full"}
                info["battery_status"] = status_map.get(status_code, "Unknown")
        except Exception:
            # Fallback for systems where dumpsys battery is restricted
            # Under Termux, we can read /sys/class/power_supply/battery/
            try:
                if os.path.exists("/sys/class/power_supply/battery/capacity"):
                    with open("/sys/class/power_supply/battery/capacity", "r") as f:
                        info["battery_level"] = int(f.read().strip())
                if os.path.exists("/sys/class/power_supply/battery/status"):
                    with open("/sys/class/power_supply/battery/status", "r") as f:
                        info["battery_status"] = f.read().strip()
            except Exception:
                pass

        # 4. Read signal strength (requires root on newer Androids)
        ok, out = self.run_root_cmd("dumpsys telephony.registry | grep mSignalStrength")
        if ok and out:
            # Parse output, e.g. "mSignalStrength=SignalStrength: cell=CellSignalStrengthLte: rssi=-71 rsrp=-103"
            # Let's extract rssi or rsrp
            rssi_match = re.search(r'rssi=(-?\d+)', out)
            rsrp_match = re.search(r'rsrp=(-?\d+)', out)
            dbm_match = re.search(r'ss=(-?\d+)', out) # for generic signal strength dbm
            
            if rssi_match and int(rssi_match.group(1)) != -1:
                info["signal_strength"] = f"{rssi_match.group(1)} dBm (RSSI)"
            elif rsrp_match and int(rsrp_match.group(1)) != -1 and int(rsrp_match.group(1)) != 2147483647:
                info["signal_strength"] = f"{rsrp_match.group(1)} dBm (RSRP)"
            elif dbm_match:
                info["signal_strength"] = f"{dbm_match.group(1)} dBm"
                
        return info
