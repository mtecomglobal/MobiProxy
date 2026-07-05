import os
import yaml
import time
import logging
from fastapi import FastAPI, HTTPException, Header, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

from core.proxy_mgr import ProxyManager
from core.network import NetworkController
from core.watchdog import WatchdogDaemon
from core.ip_history import IPHistoryManager

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("MobiProxy.Agent")

# Find base directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Global configuration reference
config_path = os.path.join(BASE_DIR, "config.yaml")

def load_config():
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Configuration file not found at {config_path}")
    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def save_config(new_config):
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(new_config, f, default_flow_style=False)

# Load config initial
config = load_config()

# Instantiate core components
PROJECT_ROOT = os.path.dirname(BASE_DIR)
proxy_mgr = ProxyManager(PROJECT_ROOT)
network_ctrl = NetworkController(config)
watchdog = WatchdogDaemon(config, proxy_mgr, network_ctrl)
ip_history = IPHistoryManager(PROJECT_ROOT)

app = FastAPI(title="MobiProxy Agent", version="1.2.0")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Start time tracking
agent_start_time = time.time()

# Request model for updating settings
class ProxySettingsUpdate(BaseModel):
    http_port: int
    socks_port: int
    username: str
    password: str
    rotation_method: str
    rotation_delay: int
    watchdog_enabled: bool

# Dependency to check API Key
def verify_api_key(
    x_api_key: str = Header(None, alias="X-API-Key"),
    key: str = Query(None)
):
    expected_key = config.get("agent", {}).get("api_key", "mobi-secret-key-123")
    provided_key = x_api_key or key
    if provided_key != expected_key:
        raise HTTPException(status_code=401, detail="Invalid API Key. Unauthorized access.")
    return provided_key

@app.on_event("startup")
def startup_event():
    logger.info("MobiProxy Agent starting up...")
    # Start 3proxy
    if proxy_mgr.start(config):
        logger.info("3proxy initialized successfully on startup.")
    else:
        logger.error("Failed to initialize 3proxy on startup.")
        
    # Start Watchdog
    if config.get("watchdog", {}).get("enabled", True):
        watchdog.start()
        logger.info("Watchdog daemon initialized on startup.")

@app.on_event("shutdown")
def shutdown_event():
    logger.info("MobiProxy Agent shutting down...")
    watchdog.stop()
    proxy_mgr.stop()
    logger.info("MobiProxy Agent stopped successfully.")

@app.get("/api/status")
def get_status(api_key: str = Depends(verify_api_key)):
    """Returns proxy status, connection stats, and device diagnostics."""
    global config
    try:
        # Reload configuration in case it was updated
        config = load_config()
        
        ip = network_ctrl.get_public_ip()
        device = network_ctrl.get_device_info()
        is_active = proxy_mgr.is_running()
        
        uptime = int(time.time() - agent_start_time)
        
        # Log to history if it's a valid IP and has changed
        if ip and ip != "Disconnected":
            ip_history.add_entry(ip, device.get("operator", "Unknown"), "System")
            
        return {
            "status": "success",
            "proxy_active": is_active,
            "current_ip": ip or "Disconnected",
            "uptime_seconds": uptime,
            "device": device,
            "ip_history": ip_history.get_history()[:10], # Return last 10 entries
            "proxy_config": {
                "http_port": config.get("proxy", {}).get("http_port", 8080),
                "socks_port": config.get("proxy", {}).get("socks_port", 1080),
                "username": config.get("proxy", {}).get("username", "admin"),
                "password": config.get("proxy", {}).get("password", "ChangeMe123"),
                "rotation_method": config.get("rotation", {}).get("method", "svc_data"),
                "rotation_delay": config.get("rotation", {}).get("delay", 3),
                "watchdog_enabled": config.get("watchdog", {}).get("enabled", True)
            }
        }
    except Exception as e:
        logger.error(f"Error getting status: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/rotate")
def rotate_ip(api_key: str = Depends(verify_api_key)):
    """Triggers IP rotation via root commands."""
    try:
        success, old_ip, new_ip = network_ctrl.rotate_ip()
        device = network_ctrl.get_device_info()
        if success:
            ip_history.add_entry(new_ip, device.get("operator", "Unknown"), "Manual")
            return {
                "status": "success",
                "message": "IP rotated successfully",
                "old_ip": old_ip,
                "new_ip": new_ip
            }
        else:
            return JSONResponse(
                status_code=500,
                content={
                    "status": "error",
                    "message": "IP rotation failed or IP did not change",
                    "old_ip": old_ip,
                    "new_ip": new_ip
                }
            )
    except Exception as e:
        logger.error(f"Error rotating IP: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/restart")
def restart_proxy(api_key: str = Depends(verify_api_key)):
    """Restarts the 3proxy service."""
    global config
    try:
        config = load_config()
        success = proxy_mgr.restart(config)
        if success:
            return {"status": "success", "message": "3proxy restarted successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to restart 3proxy")
    except Exception as e:
        logger.error(f"Error restarting proxy: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/settings")
def update_settings(settings: ProxySettingsUpdate, api_key: str = Depends(verify_api_key)):
    """Saves new settings to config.yaml and restarts 3proxy and watchdog dynamically."""
    global config
    try:
        # Load current config
        current_config = load_config()
        
        # Update settings values
        current_config["proxy"]["http_port"] = settings.http_port
        current_config["proxy"]["socks_port"] = settings.socks_port
        current_config["proxy"]["username"] = settings.username
        current_config["proxy"]["password"] = settings.password
        
        current_config["rotation"]["method"] = settings.rotation_method
        current_config["rotation"]["delay"] = settings.rotation_delay
        
        current_config["watchdog"]["enabled"] = settings.watchdog_enabled
        
        # Save back to file
        save_config(current_config)
        
        # Update references in controllers
        config = current_config
        network_ctrl.config = config
        network_ctrl.rotation_cfg = config.get("rotation", {})
        network_ctrl.method = settings.rotation_method
        network_ctrl.delay = settings.rotation_delay
        
        # Stop/Start watchdog as needed
        watchdog.stop()
        if settings.watchdog_enabled:
            watchdog.config = config
            watchdog.watchdog_cfg = config.get("watchdog", {})
            watchdog.start()
            
        # Restart 3proxy to apply new ports and auth
        proxy_success = proxy_mgr.restart(config)
        
        if proxy_success:
            return {"status": "success", "message": "Settings updated and proxy restarted successfully"}
        else:
            return {"status": "warning", "message": "Settings saved, but failed to restart 3proxy with new configurations"}
            
    except Exception as e:
        logger.error(f"Error updating settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# HTML Dashboard Response
@app.get("/", response_class=HTMLResponse)
def serve_dashboard():
    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MobiProxy Dashboard</title>
    <link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-color: #0b0f19;
            --card-bg: rgba(17, 24, 39, 0.7);
            --border-color: rgba(255, 255, 255, 0.08);
            --primary: #6366f1;
            --primary-glow: rgba(99, 102, 241, 0.15);
            --success: #10b981;
            --danger: #ef4444;
            --text-main: #f3f4f6;
            --text-muted: #9ca3af;
        }

        * {
            box-sizing: border-box;
            margin: 0;
            padding: 0;
            font-family: 'Outfit', sans-serif;
            -webkit-tap-highlight-color: transparent;
        }

        body {
            background-color: var(--bg-color);
            color: var(--text-main);
            min-height: 100vh;
            display: flex;
            justify-content: center;
            align-items: center;
            padding: 20px;
            overflow-x: hidden;
            background-image: radial-gradient(circle at 10% 20%, rgba(99, 102, 241, 0.05) 0%, transparent 40%),
                              radial-gradient(circle at 90% 80%, rgba(16, 185, 129, 0.03) 0%, transparent 45%);
        }

        .container {
            width: 100%;
            max-width: 480px;
            display: flex;
            flex-direction: column;
            gap: 20px;
        }

        .card {
            background: var(--card-bg);
            backdrop-filter: blur(12px);
            border: 1px solid var(--border-color);
            border-radius: 24px;
            padding: 24px;
            box-shadow: 0 10px 30px -10px rgba(0, 0, 0, 0.5);
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        }

        .header {
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .brand-title {
            font-size: 24px;
            font-weight: 700;
            background: linear-gradient(135deg, #a5b4fc 0%, #6366f1 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            letter-spacing: -0.5px;
        }

        .status-badge {
            display: flex;
            align-items: center;
            gap: 6px;
            padding: 6px 12px;
            border-radius: 50px;
            font-size: 13px;
            font-weight: 600;
            background: rgba(255, 255, 255, 0.04);
            border: 1px solid var(--border-color);
        }

        .status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background-color: var(--text-muted);
        }

        .status-active .status-dot {
            background-color: var(--success);
            box-shadow: 0 0 10px var(--success);
        }

        .status-inactive .status-dot {
            background-color: var(--danger);
            box-shadow: 0 0 10px var(--danger);
        }

        .ip-section {
            text-align: center;
            padding: 24px 10px;
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 8px;
        }

        .ip-label {
            font-size: 13px;
            color: var(--text-muted);
            text-transform: uppercase;
            letter-spacing: 1.5px;
            font-weight: 500;
        }

        .ip-address {
            font-size: 32px;
            font-weight: 700;
            color: #ffffff;
            letter-spacing: -0.5px;
            word-break: break-all;
        }

        .metrics-grid {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 16px;
        }

        .metric-card {
            background: rgba(255, 255, 255, 0.02);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            padding: 16px;
            display: flex;
            align-items: center;
            gap: 12px;
        }

        .metric-icon {
            display: flex;
            align-items: center;
            justify-content: center;
            width: 40px;
            height: 40px;
            border-radius: 12px;
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
        }

        .metric-info {
            display: flex;
            flex-direction: column;
        }

        .metric-label {
            font-size: 12px;
            color: var(--text-muted);
        }

        .metric-value {
            font-size: 15px;
            font-weight: 600;
        }

        .info-block {
            display: flex;
            flex-direction: column;
            gap: 12px;
        }

        .info-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 12px 16px;
            background: rgba(255, 255, 255, 0.01);
            border: 1px solid var(--border-color);
            border-radius: 14px;
        }

        .info-row span:first-child {
            font-size: 13px;
            color: var(--text-muted);
        }

        .info-row span:last-child {
            font-size: 14px;
            font-weight: 600;
            cursor: pointer;
            transition: color 0.2s;
        }

        .info-row span:last-child:hover {
            color: var(--primary);
        }

        .form-group {
            display: flex;
            flex-direction: column;
            gap: 6px;
        }

        .form-label {
            font-size: 12px;
            color: var(--text-muted);
            font-weight: 500;
        }

        .form-control {
            width: 100%;
            padding: 12px 14px;
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            border-radius: 12px;
            color: #ffffff;
            font-size: 14px;
            outline: none;
            transition: border-color 0.2s;
        }

        .form-control:focus {
            border-color: var(--primary);
        }

        .form-row {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 12px;
        }

        .btn {
            width: 100%;
            padding: 16px;
            border-radius: 16px;
            border: none;
            font-size: 16px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 10px;
            outline: none;
        }

        .btn-primary {
            background: linear-gradient(135deg, #818cf8 0%, #6366f1 100%);
            color: #ffffff;
            box-shadow: 0 4px 15px var(--primary-glow);
        }

        .btn-primary:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(99, 102, 241, 0.3);
        }

        .btn-success {
            background: linear-gradient(135deg, #34d399 0%, #10b981 100%);
            color: #ffffff;
            box-shadow: 0 4px 15px rgba(16, 185, 129, 0.15);
        }

        .btn-success:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(16, 185, 129, 0.3);
        }

        .btn-secondary {
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            color: var(--text-main);
        }

        .btn-secondary:hover {
            background: rgba(255, 255, 255, 0.06);
        }

        .console {
            background: rgba(0, 0, 0, 0.3);
            border: 1px solid var(--border-color);
            border-radius: 16px;
            padding: 16px;
            font-family: monospace;
            font-size: 12px;
            color: var(--text-muted);
            height: 120px;
            overflow-y: auto;
            display: flex;
            flex-direction: column;
            gap: 4px;
        }

        .log-entry {
            line-height: 1.4;
        }

        .log-time {
            color: var(--primary);
            margin-right: 6px;
        }

        #auth-overlay {
            position: fixed;
            top: 0;
            left: 0;
            width: 100vw;
            height: 100vh;
            background: var(--bg-color);
            z-index: 1000;
            display: flex;
            justify-content: center;
            align-items: center;
            padding: 20px;
        }

        .auth-card {
            width: 100%;
            max-width: 360px;
            text-align: center;
            display: flex;
            flex-direction: column;
            gap: 16px;
        }

        .auth-input {
            width: 100%;
            padding: 14px;
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            border-radius: 14px;
            color: #ffffff;
            font-size: 16px;
            outline: none;
            text-align: center;
        }

        .auth-input:focus {
            border-color: var(--primary);
        }

        .spinner {
            width: 20px;
            height: 20px;
            border: 3px solid rgba(255, 255, 255, 0.3);
            border-radius: 50%;
            border-top-color: #ffffff;
            animation: spin 0.8s linear infinite;
            display: none;
        }

        @keyframes spin {
            to { transform: rotate(360deg); }
        }

        .loading .spinner {
            display: block;
        }
        .loading span {
            display: none;
        }
        .loading {
            pointer-events: none;
            opacity: 0.8;
        }

        .tabs {
            display: flex;
            gap: 8px;
            margin-bottom: 5px;
        }

        .tab-btn {
            flex: 1;
            padding: 12px;
            border-radius: 12px;
            background: rgba(255, 255, 255, 0.02);
            border: 1px solid var(--border-color);
            color: var(--text-muted);
            cursor: pointer;
            font-weight: 500;
            transition: all 0.2s;
            text-align: center;
        }

        .tab-btn.active {
            background: rgba(99, 102, 241, 0.1);
            border-color: var(--primary);
            color: #ffffff;
        }
    </style>
</head>
<body>

    <!-- Auth screen overlay -->
    <div id="auth-overlay">
        <div class="card auth-card">
            <h2 class="brand-title">MobiProxy Auth</h2>
            <p style="font-size: 13px; color: var(--text-muted)">Please enter your API key to access the dashboard</p>
            <input type="password" id="api-key-input" class="auth-input" placeholder="API Key" onkeydown="if(event.key === 'Enter') handleAuth()">
            <button class="btn btn-primary" onclick="handleAuth()">Access Dashboard</button>
        </div>
    </div>

    <!-- Main Container -->
    <div class="container" id="dashboard-content" style="display: none;">
        <!-- Header -->
        <div class="card header">
            <h1 class="brand-title">MobiProxy</h1>
            <div id="proxy-status-badge" class="status-badge status-inactive">
                <div class="status-dot"></div>
                <span id="proxy-status-text">OFFLINE</span>
            </div>
        </div>

        <!-- Tabs -->
        <div class="tabs">
            <div id="tab-status" class="tab-btn active" onclick="switchTab('status')">Status</div>
            <div id="tab-settings" class="tab-btn" onclick="switchTab('settings')">Settings</div>
        </div>

        <!-- TAB STATUS CONTENT -->
        <div id="content-status" class="tab-content" style="display: flex; flex-direction: column; gap: 20px;">
            <!-- IP Display -->
            <div class="card ip-section">
                <span class="ip-label">Mobile IP Address</span>
                <span id="ip-display" class="ip-address">Loading...</span>
            </div>

            <!-- Metrics Grid -->
            <div class="metrics-grid">
                <div class="card metric-card">
                    <div class="metric-icon">
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2zm0 18a8 8 0 1 1 8-8 8 8 0 0 1-8 8z"/><path d="M12 6a6 6 0 1 0 6 6 6 6 0 0 0-6-6z"/></svg>
                    </div>
                    <div class="metric-info">
                        <span class="metric-label">Carrier</span>
                        <span id="operator-display" class="metric-value">...</span>
                    </div>
                </div>
                <div class="card metric-card">
                    <div class="metric-icon">
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 20h.01M7 20v-4M12 20V12M17 20V8M22 20V4"/></svg>
                    </div>
                    <div class="metric-info">
                        <span class="metric-label">Signal</span>
                        <span id="signal-display" class="metric-value">...</span>
                    </div>
                </div>
                <div class="card metric-card">
                    <div class="metric-icon">
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="1" y="6" width="18" height="12" rx="2" ry="2"/><path d="M23 11v2"/></svg>
                    </div>
                    <div class="metric-info">
                        <span class="metric-label">Battery</span>
                        <span id="battery-display" class="metric-value">...</span>
                    </div>
                </div>
                <div class="card metric-card">
                    <div class="metric-icon">
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
                    </div>
                    <div class="metric-info">
                        <span class="metric-label">Uptime</span>
                        <span id="uptime-display" class="metric-value">...</span>
                    </div>
                </div>
            </div>

            <!-- Credentials -->
            <div class="card info-block">
                <h3 style="font-size: 15px; font-weight: 600; margin-bottom: 4px;">Proxy Credentials</h3>
                <div class="info-row">
                    <span>HTTP Proxy</span>
                    <span id="http-port-display" onclick="copyText(this)">Loading...</span>
                </div>
                <div class="info-row">
                    <span>SOCKS5 Proxy</span>
                    <span id="socks-port-display" onclick="copyText(this)">Loading...</span>
                </div>
                <div class="info-row">
                    <span>Auth (User:Pass)</span>
                    <span id="auth-display" onclick="copyText(this)">Loading...</span>
                </div>
            </div>

            <!-- IP History Log -->
            <div class="card info-block">
                <h3 style="font-size: 15px; font-weight: 600; margin-bottom: 4px; display: flex; align-items: center; gap: 6px;">
                    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 8v4l3 3"/><circle cx="12" cy="12" r="10"/></svg>
                    IP Rotation History
                </h3>
                <div id="ip-history-list" style="display: flex; flex-direction: column; gap: 8px; max-height: 220px; overflow-y: auto;">
                    <div style="font-size: 13px; color: var(--text-muted); text-align: center; padding: 10px;">No rotation history yet.</div>
                </div>
            </div>

            <!-- Action Panel -->
            <div class="actions">
                <button id="btn-rotate" class="btn btn-primary" onclick="triggerRotate()">
                    <div class="spinner"></div>
                    <span>Rotate Mobile IP</span>
                </button>
            </div>
        </div>

        <!-- TAB SETTINGS CONTENT -->
        <div id="content-settings" class="tab-content" style="display: none; flex-direction: column; gap: 20px;">
            <div class="card info-block" style="gap: 16px;">
                <h3 style="font-size: 16px; font-weight: 600; margin-bottom: 4px; color: var(--primary)">Proxy Config</h3>
                
                <div class="form-row">
                    <div class="form-group">
                        <label class="form-label">HTTP Port</label>
                        <input type="number" id="cfg-http-port" class="form-control">
                    </div>
                    <div class="form-group">
                        <label class="form-label">SOCKS5 Port</label>
                        <input type="number" id="cfg-socks-port" class="form-control">
                    </div>
                </div>

                <div class="form-row">
                    <div class="form-group">
                        <label class="form-label">Proxy Username</label>
                        <input type="text" id="cfg-username" class="form-control">
                    </div>
                    <div class="form-group">
                        <label class="form-label">Proxy Password</label>
                        <input type="text" id="cfg-password" class="form-control">
                    </div>
                </div>

                <h3 style="font-size: 16px; font-weight: 600; margin-bottom: 4px; color: var(--primary); margin-top: 10px;">Network & Control</h3>

                <div class="form-row">
                    <div class="form-group">
                        <label class="form-label">Rotate Method</label>
                        <select id="cfg-rotate-method" class="form-control" style="background-color:#1c2536; border:1px solid var(--border-color); color:white;">
                            <option value="svc_data">svc_data (Default)</option>
                            <option value="cmd_connectivity">cmd_connectivity</option>
                            <option value="airplane_mode">airplane_mode</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label class="form-label">Rotate Delay (sec)</label>
                        <input type="number" id="cfg-rotate-delay" class="form-control">
                    </div>
                </div>

                <div class="form-group" style="flex-direction: row; justify-content: space-between; align-items: center; padding: 10px 0;">
                    <label class="form-label" style="font-size: 14px;">Enable Internet Watchdog</label>
                    <input type="checkbox" id="cfg-watchdog-enabled" style="width: 20px; height: 20px; cursor: pointer; accent-color: var(--primary);">
                </div>

                <button id="btn-save-settings" class="btn btn-success" onclick="saveSettings()">
                    <div class="spinner"></div>
                    <span>Save Config & Restart Proxy</span>
                </button>
            </div>
        </div>

        <!-- Console Log -->
        <div class="card console" id="console-logs" style="margin-top: -5px;">
            <div class="log-entry"><span class="log-time">[System]</span>Console log initialized.</div>
        </div>
    </div>

    <script>
        let apiKey = '';
        let statusInterval = null;
        let configDataGlobal = {};

        window.addEventListener('DOMContentLoaded', () => {
            const urlParams = new URLSearchParams(window.location.search);
            const keyParam = urlParams.get('key');
            if (keyParam) {
                apiKey = keyParam;
                document.getElementById('api-key-input').value = keyParam;
                handleAuth();
            }
        });

        function addLog(message) {
            const consoleBox = document.getElementById('console-logs');
            const timeStr = new Date().toLocaleTimeString();
            const entry = document.createElement('div');
            entry.className = 'log-entry';
            entry.innerHTML = `<span class="log-time">[${timeStr}]</span>${message}`;
            consoleBox.appendChild(entry);
            consoleBox.scrollTop = consoleBox.scrollHeight;
        }

        function switchTab(tab) {
            const tabStatus = document.getElementById('tab-status');
            const tabSettings = document.getElementById('tab-settings');
            const contentStatus = document.getElementById('content-status');
            const contentSettings = document.getElementById('content-settings');

            if (tab === 'status') {
                tabStatus.classList.add('active');
                tabSettings.classList.remove('active');
                contentStatus.style.display = 'flex';
                contentSettings.style.display = 'none';
                fetchStatus();
            } else {
                tabStatus.classList.remove('active');
                tabSettings.classList.add('active');
                contentStatus.style.display = 'none';
                contentSettings.style.display = 'flex';
                loadSettingsToForm();
            }
        }

        function handleAuth() {
            const inputVal = document.getElementById('api-key-input').value.trim();
            if (!inputVal) return;

            apiKey = inputVal;
            addLog("Authenticating with API key...");
            
            fetchStatus().then(success => {
                if (success) {
                    document.getElementById('auth-overlay').style.display = 'none';
                    document.getElementById('dashboard-content').style.display = 'flex';
                    addLog("Access granted. Loading dashboard metrics...");
                    
                    if (statusInterval) clearInterval(statusInterval);
                    statusInterval = setInterval(fetchStatus, 5000);
                } else {
                    addLog("Authentication failed. Invalid API Key.");
                    alert("Unauthorized: The provided API key is invalid.");
                }
            });
        }

        async function fetchStatus() {
            try {
                const response = await fetch(`/api/status?key=${encodeURIComponent(apiKey)}`);
                if (!response.ok) throw new Error("Status API returned failure");
                const data = await response.json();
                configDataGlobal = data.proxy_config; // cache config data
                
                // Update UI elements
                document.getElementById('ip-display').innerText = data.current_ip;
                document.getElementById('operator-display').innerText = data.device.operator;
                document.getElementById('signal-display').innerText = data.device.signal_strength;
                
                const bat = data.device.battery_level + '%' + (data.device.battery_status !== 'Discharging' && data.device.battery_status !== 'Unknown' ? ` (${data.device.battery_status})` : '');
                document.getElementById('battery-display').innerText = bat;
                
                document.getElementById('uptime-display').innerText = formatUptime(data.uptime_seconds);
                
                const badge = document.getElementById('proxy-status-badge');
                const badgeText = document.getElementById('proxy-status-text');
                if (data.proxy_active) {
                    badge.className = "status-badge status-active";
                    badgeText.innerText = "ACTIVE";
                } else {
                    badge.className = "status-badge status-inactive";
                    badgeText.innerText = "INACTIVE";
                }
                
                const host = window.location.hostname;
                document.getElementById('http-port-display').innerText = `${host}:${data.proxy_config.http_port}`;
                document.getElementById('socks-port-display').innerText = `${host}:${data.proxy_config.socks_port}`;
                document.getElementById('auth-display').innerText = `${data.proxy_config.username}:${data.proxy_config.password}`;
                
                // Update IP history list
                const historyContainer = document.getElementById('ip-history-list');
                if (data.ip_history && data.ip_history.length > 0) {
                    historyContainer.innerHTML = data.ip_history.map(item => `
                        <div class="info-row" style="padding: 10px 14px; background: rgba(255, 255, 255, 0.015); border-radius: 12px; margin-bottom: 2px;">
                            <div style="display: flex; flex-direction: column; gap: 2px; text-align: left;">
                                <span style="font-size: 14px; font-weight: 600; color: #ffffff;" onclick="copyText(this)">${item.ip}</span>
                                <span style="font-size: 11px; color: var(--text-muted);">${item.timestamp}</span>
                            </div>
                            <div style="display: flex; flex-direction: column; align-items: flex-end; gap: 2px;">
                                <span style="font-size: 12px; font-weight: 600; color: var(--primary);">${item.source}</span>
                                <span style="font-size: 11px; color: var(--text-muted);">${item.operator}</span>
                            </div>
                        </div>
                    `).join('');
                } else {
                    historyContainer.innerHTML = '<div style="font-size: 13px; color: var(--text-muted); text-align: center; padding: 10px;">No rotation history yet.</div>';
                }
                
                return true;
            } catch (err) {
                console.error(err);
                return false;
            }
        }

        function loadSettingsToForm() {
            if (!configDataGlobal.http_port) return;
            document.getElementById('cfg-http-port').value = configDataGlobal.http_port;
            document.getElementById('cfg-socks-port').value = configDataGlobal.socks_port;
            document.getElementById('cfg-username').value = configDataGlobal.username;
            document.getElementById('cfg-password').value = configDataGlobal.password;
            document.getElementById('cfg-rotate-method').value = configDataGlobal.rotation_method;
            document.getElementById('cfg-rotate-delay').value = configDataGlobal.rotation_delay;
            document.getElementById('cfg-watchdog-enabled').checked = configDataGlobal.watchdog_enabled;
        }

        async function saveSettings() {
            const btn = document.getElementById('btn-save-settings');
            btn.classList.add('loading');
            addLog("Saving new configuration to config.yaml...");

            const payload = {
                http_port: parseInt(document.getElementById('cfg-http-port').value),
                socks_port: parseInt(document.getElementById('cfg-socks-port').value),
                username: document.getElementById('cfg-username').value,
                password: document.getElementById('cfg-password').value,
                rotation_method: document.getElementById('cfg-rotate-method').value,
                rotation_delay: parseInt(document.getElementById('cfg-rotate-delay').value),
                watchdog_enabled: document.getElementById('cfg-watchdog-enabled').checked
            };

            try {
                const response = await fetch(`/api/settings?key=${encodeURIComponent(apiKey)}`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await response.json();
                
                if (response.ok && data.status === 'success') {
                    addLog("Success: " + data.message);
                    alert("Configuration saved and proxy restarted successfully!");
                    setTimeout(() => switchTab('status'), 1000);
                } else {
                    addLog("Warning: " + (data.message || 'Unknown response'));
                    alert("Alert: " + (data.message || 'Failed to update settings'));
                }
            } catch (err) {
                addLog("Error saving settings: " + err);
                alert("Error connecting to Agent API.");
            } finally {
                btn.classList.remove('loading');
            }
        }

        async function triggerRotate() {
            const btn = document.getElementById('btn-rotate');
            btn.classList.add('loading');
            addLog("Sending Rotate IP request...");
            
            try {
                const response = await fetch(`/api/rotate?key=${encodeURIComponent(apiKey)}`, { method: 'POST' });
                const data = await response.json();
                
                if (response.ok && data.status === 'success') {
                    addLog(`Success! IP changed: ${data.old_ip} ➜ ${data.new_ip}`);
                    document.getElementById('ip-display').innerText = data.new_ip;
                } else {
                    addLog(`Rotate failed: ${data.message || 'Unknown error'}`);
                }
            } catch (err) {
                addLog(`Network error during rotation: ${err}`);
            } finally {
                btn.classList.remove('loading');
                fetchStatus();
            }
        }

        function formatUptime(sec) {
            const h = Math.floor(sec / 3600);
            const m = Math.floor((sec % 3600) / 60);
            const s = sec % 60;
            return `${h}h ${m}m ${s}s`;
        }

        function copyText(element) {
            const text = element.innerText;
            navigator.clipboard.writeText(text).then(() => {
                const originalText = element.innerText;
                element.innerText = "Copied!";
                element.style.color = "var(--success)";
                setTimeout(() => {
                    element.innerText = originalText;
                    element.style.color = "";
                }, 1000);
            });
        }
    </script>
</body>
</html>
"""
    return html_content

if __name__ == "__main__":
    port = config.get("agent", {}).get("port", 8000)
    logger.info(f"Starting FastAPI server on port {port}...")
    uvicorn.run(app, host="0.0.0.0", port=port)
