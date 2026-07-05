import threading
import time
import logging
import subprocess

logger = logging.getLogger("MobiProxy.Watchdog")

class WatchdogDaemon:
    def __init__(self, config_data, proxy_mgr, network_ctrl):
        self.config = config_data
        self.proxy_mgr = proxy_mgr
        self.network_ctrl = network_ctrl
        self.watchdog_cfg = config_data.get("watchdog", {})
        self.enabled = self.watchdog_cfg.get("enabled", True)
        self.interval = self.watchdog_cfg.get("interval", 15)
        self.ping_target = self.watchdog_cfg.get("ping_target", "1.1.1.1")
        
        self.running = False
        self.thread = None
        self.consecutive_failures = 0
        self.max_failures = 3 # Triggers rotation after 3 failures

    def check_internet(self):
        """Performs a quick ping test to check internet connectivity."""
        try:
            # -c 1: send 1 packet, -W 2: timeout 2 seconds
            # In Android/Linux, ping command works this way
            cmd = ["ping", "-c", "1", "-W", "2", self.ping_target]
            result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return result.returncode == 0
        except Exception as e:
            logger.warning(f"Error executing ping: {e}")
            return False

    def start(self):
        """Starts the watchdog loop in a background thread."""
        if self.running:
            return
            
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True, name="MobiProxyWatchdog")
        self.thread.start()
        logger.info("Watchdog daemon started.")

    def stop(self):
        """Stops the watchdog loop."""
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        logger.info("Watchdog daemon stopped.")

    def _loop(self):
        """Main watchdog monitoring loop."""
        # Wait a bit on startup for services to initialize
        time.sleep(10)
        
        while self.running:
            try:
                # Reload configuration settings dynamically in case they changed
                self.enabled = self.config.get("watchdog", {}).get("enabled", True)
                self.interval = self.config.get("watchdog", {}).get("interval", 15)
                self.ping_target = self.config.get("watchdog", {}).get("ping_target", "1.1.1.1")

                if not self.enabled:
                    time.sleep(5)
                    continue

                # Check 1: Is 3proxy running?
                if not self.proxy_mgr.is_running():
                    logger.warning("Watchdog detected 3proxy is DEAD! Attempting restart...")
                    success = self.proxy_mgr.start(self.config)
                    if success:
                        logger.info("Watchdog successfully recovered 3proxy process.")
                    else:
                        logger.error("Watchdog failed to start 3proxy.")

                # Check 2: Is internet connection healthy?
                else:
                    internet_ok = self.check_internet()
                    if internet_ok:
                        if self.consecutive_failures > 0:
                            logger.info("Internet connection restored.")
                        self.consecutive_failures = 0
                    else:
                        self.consecutive_failures += 1
                        logger.warning(f"Internet connection check failed ({self.consecutive_failures}/{self.max_failures})")
                        
                        if self.consecutive_failures >= self.max_failures:
                            logger.error("Internet connection down for consecutive checks. Triggering automatic IP rotation for recovery...")
                            # Trigger rotate
                            success, old_ip, new_ip = self.network_ctrl.rotate_ip()
                            if success:
                                logger.info(f"Auto-recovery rotate successful. New IP: {new_ip}")
                                self.consecutive_failures = 0
                            else:
                                logger.error("Auto-recovery rotate failed or did not change IP. Will retry next check.")
                                # Reset counter slightly to not spam rotation constantly, e.g., wait another cycle
                                self.consecutive_failures = 1 

            except Exception as e:
                logger.error(f"Error in watchdog loop: {e}")

            # Sleep in small increments to be responsive to shutdown commands
            for _ in range(int(self.interval)):
                if not self.running:
                    break
                time.sleep(1)
