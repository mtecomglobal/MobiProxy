import os
import json
import time
from datetime import datetime
import logging

logger = logging.getLogger("MobiProxy.IPHistory")

class IPHistoryManager:
    def __init__(self, project_root, max_entries=50):
        self.logs_dir = os.path.join(project_root, "logs")
        self.history_file = os.path.join(self.logs_dir, "ip_history.json")
        self.max_entries = max_entries
        self._ensure_dir()
        self.history = self._load_history()

    def _ensure_dir(self):
        if not os.path.exists(self.logs_dir):
            os.makedirs(self.logs_dir, exist_ok=True)

    def _load_history(self):
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return data
            except Exception as e:
                logger.error(f"Error loading IP history: {e}")
        return []

    def _save_history(self):
        try:
            with open(self.history_file, "w", encoding="utf-8") as f:
                json.dump(self.history, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Error saving IP history: {e}")

    def add_entry(self, ip, operator="Unknown", source="Manual"):
        """Adds a new IP history entry if it differs from the last logged IP."""
        if not ip or ip == "Disconnected":
            return False

        # Avoid duplicate logs if the IP hasn't actually changed
        if self.history and self.history[0].get("ip") == ip:
            return False

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry = {
            "timestamp": timestamp,
            "ip": ip,
            "operator": operator,
            "source": source
        }

        # Insert at the beginning of the list (newest first)
        self.history.insert(0, entry)
        
        # Trim list if exceeding max limit
        if len(self.history) > self.max_entries:
            self.history = self.history[:self.max_entries]

        self._save_history()
        logger.info(f"Logged new IP: {ip} via {source}")
        return True

    def get_history(self):
        return self.history
