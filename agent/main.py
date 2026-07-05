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

# Load configuration
config_path = os.path.join(BASE_DIR, "config.yaml")
if not os.path.exists(config_path):
    raise FileNotFoundError(f"Configuration file not found at {config_path}")

with open(config_path, "r", encoding="utf-8") as f:
    config = yaml.safe_load(f)

# Instantiate core components
PROJECT_ROOT = os.path.dirname(BASE_DIR)
proxy_mgr = ProxyManager(PROJECT_ROOT)
network_ctrl = NetworkController(config)
watchdog = WatchdogDaemon(config, proxy_mgr, network_ctrl)

app = FastAPI(title="MobiProxy Agent", version="1.0.0")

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

# Dependency to check API Key
def verify_api_key(
    x_api_key: str = Header(None, alias="X-API-Key"),
    key: str = Query(None)
):
    expected_key = config.get("agent", {}).get("api_key", "mobi-secret-key-123")
    # Allow key in header or query parameter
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
    try:
        ip = network_ctrl.get_public_ip()
        device = network_ctrl.get_device_info()
        is_active = proxy_mgr.is_running()
        
        uptime = int(time.time() - agent_start_time)
        
        return {
            "status": "success",
            "proxy_active": is_active,
            "current_ip": ip or "Disconnected",
            "uptime_seconds": uptime,
            "device": device,
            "proxy_config": {
                "http_port": config.get("proxy", {}).get("http_port", 8080),
                "socks_port": config.get("proxy", {}).get("socks_port", 1080),
                "username": config.get("proxy", {}).get("username", "admin"),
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
        if success:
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
    try:
        success = proxy_mgr.restart(config)
        if success:
            return {"status": "success", "message": "3proxy restarted successfully"}
        else:
            raise HTTPException(status_code=500, detail="Failed to restart 3proxy")
    except Exception as e:
        logger.error(f"Error restarting proxy: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# HTML Dashboard Response
@app.get("/", response_class=HTMLResponse)
def serve_dashboard():
    # Load dashboard design. Premium Dark mode and Glassmorphism dashboard.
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
            flex-col: column;
            gap: 20px;
            flex-direction: column;
        }

        /* Glassmorphism Card styling */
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
            margin-bottom: 5px;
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

        /* IP Display styling */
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

        /* Grid metrics */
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

        /* Proxy Credentials block */
        .info-block {
            display: flex;
            flex-direction: column;
            gap: 12px;
            margin-top: 10px;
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

        /* Action Buttons */
        .actions {
            display: flex;
            flex-direction: column;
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

        .btn-primary:active {
            transform: translateY(0);
        }

        .btn-secondary {
            background: rgba(255, 255, 255, 0.03);
            border: 1px solid var(--border-color);
            color: var(--text-main);
        }

        .btn-secondary:hover {
            background: rgba(255, 255, 255, 0.06);
        }

        /* Logs Console */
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

        /* Password Auth screen overlay */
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
            transition: border-color 0.2s;
        }

        .auth-input:focus {
            border-color: var(--primary);
        }

        /* Spinning loader animation */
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

        <!-- IP Display -->
        <div class="card ip-section">
            <span class="ip-label">Mobile IP Address</span>
            <span id="ip-display" class="ip-address">Loading...</span>
        </div>

        <!-- Metrics Grid -->
        <div class="metrics-grid">
            <!-- Operator -->
            <div class="card metric-card">
                <div class="metric-icon">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2zm0 18a8 8 0 1 1 8-8 8 8 0 0 1-8 8z"/><path d="M12 6a6 6 0 1 0 6 6 6 6 0 0 0-6-6z"/></svg>
                </div>
                <div class="metric-info">
                    <span class="metric-label">Carrier</span>
                    <span id="operator-display" class="metric-value">...</span>
                </div>
            </div>
            <!-- Signal -->
            <div class="card metric-card">
                <div class="metric-icon">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 20h.01M7 20v-4M12 20V12M17 20V8M22 20V4"/></svg>
                </div>
                <div class="metric-info">
                    <span class="metric-label">Signal</span>
                    <span id="signal-display" class="metric-value">...</span>
                </div>
            </div>
            <!-- Battery -->
            <div class="card metric-card">
                <div class="metric-icon">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="1" y="6" width="18" height="12" rx="2" ry="2"/><path d="M23 11v2"/></svg>
                </div>
                <div class="metric-info">
                    <span class="metric-label">Battery</span>
                    <span id="battery-display" class="metric-value">...</span>
                </div>
            </div>
            <!-- Uptime -->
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

        <!-- Connection Settings -->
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
            <div class="info-row" id="auth-display-row">
                <span>Auth (User:Pass)</span>
                <span id="auth-display" onclick="copyText(this)">Loading...</span>
            </div>
        </div>

        <!-- Action Panel -->
        <div class="actions">
            <button id="btn-rotate" class="btn btn-primary" onclick="triggerRotate()">
                <div class="spinner"></div>
                <span>Rotate Mobile IP</span>
            </button>
            <button id="btn-restart" class="btn btn-secondary" onclick="triggerRestart()">
                <div class="spinner"></div>
                <span>Restart 3proxy</span>
            </button>
        </div>

        <!-- Console Log -->
        <div class="console" id="console-logs">
            <div class="log-entry"><span class="log-time">[System]</span>Console log initialized.</div>
        </div>
    </div>

    <script>
        let apiKey = '';
        let statusInterval = null;

        // Auto auth if key is in URL query parameters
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

        function handleAuth() {
            const inputVal = document.getElementById('api-key-input').value.trim();
            if (!inputVal) return;

            apiKey = inputVal;
            addLog("Authenticating with API key...");
            
            // Check status first to verify API Key
            fetchStatus().then(success => {
                if (success) {
                    document.getElementById('auth-overlay').style.display = 'none';
                    document.getElementById('dashboard-content').style.display = 'flex';
                    addLog("Access granted. Loading dashboard metrics...");
                    
                    // Periodically update status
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
                
                // Update UI elements
                document.getElementById('ip-display').innerText = data.current_ip;
                document.getElementById('operator-display').innerText = data.device.operator;
                document.getElementById('signal-display').innerText = data.device.signal_strength;
                
                const bat = data.device.battery_level + '%' + (data.device.battery_status !== 'Discharging' ? ` (${data.device.battery_status})` : '');
                document.getElementById('battery-display').innerText = bat;
                
                document.getElementById('uptime-display').innerText = formatUptime(data.uptime_seconds);
                
                // Active status badge
                const badge = document.getElementById('proxy-status-badge');
                const badgeText = document.getElementById('proxy-status-text');
                if (data.proxy_active) {
                    badge.className = "status-badge status-active";
                    badgeText.innerText = "ACTIVE";
                } else {
                    badge.className = "status-badge status-inactive";
                    badgeText.innerText = "INACTIVE";
                }
                
                // Ports & credentials
                const host = window.location.hostname;
                // Expose proxy IP/ports mapping. If opened via FRP tunnel, we display ports
                // User can copy paste. Note that we display how to connect.
                document.getElementById('http-port-display').innerText = `${host}:${data.proxy_config.http_port}`;
                document.getElementById('socks-port-display').innerText = `${host}:${data.proxy_config.socks_port}`;
                
                // Load auth details (since username/password are stored on server, we can retrieve them)
                // We don't fetch password via API for security, but we show user name.
                document.getElementById('auth-display').innerText = `${data.proxy_config.username}`;
                
                return true;
            } catch (err) {
                console.error(err);
                return false;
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

        async function triggerRestart() {
            const btn = document.getElementById('btn-restart');
            btn.classList.add('loading');
            addLog("Sending Restart Proxy request...");
            
            try {
                const response = await fetch(`/api/restart?key=${encodeURIComponent(apiKey)}`, { method: 'POST' });
                const data = await response.json();
                
                if (response.ok && data.status === 'success') {
                    addLog("3proxy restarted successfully.");
                } else {
                    addLog(`Restart failed: ${data.message || 'Unknown error'}`);
                }
            } catch (err) {
                addLog(`Network error during restart: ${err}`);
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
