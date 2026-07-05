#!/data/data/com.termux/files/usr/bin/bash

# MobiProxy Installer for Termux (Android 12/13/14)
# Run this inside Termux on your Android device.

# Exit immediately if a command exits with a non-zero status
set -e

# Define colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${BLUE}===============================================${NC}"
echo -e "${GREEN}          MobiProxy System Installer           ${NC}"
echo -e "${BLUE}===============================================${NC}"

# Step 1: Check root permission
echo -e "\n${YELLOW}[1/6] Checking Root Access (Magisk)...${NC}"
if su -c "id" >/dev/null 2>&1; then
    echo -e "${GREEN}✔ Root access verified!${NC}"
else
    echo -e "${RED}✘ Root access denied. Please root your device with Magisk before running this installer.${NC}"
    exit 1
fi

# Step 2: Install Termux dependencies
echo -e "\n${YELLOW}[2/6] Installing Package Dependencies...${NC}"
pkg update -y
pkg upgrade -y
pkg install -y git python clang make ndk-sysroot wget tar tmux termux-api

# Step 3: Install Python libraries
echo -e "\n${YELLOW}[3/6] Installing Python Libraries...${NC}"
pip install --upgrade pip
pip install fastapi uvicorn pyyaml pydantic

# Step 4: Clone and compile 3proxy
echo -e "\n${YELLOW}[4/6] Downloading & Compiling 3proxy...${NC}"
BASE_DIR=$(pwd)
PROXY_DIR="$BASE_DIR/proxy"
mkdir -p "$PROXY_DIR"

if [ -f "$PROXY_DIR/3proxy" ]; then
    echo -e "${GREEN}✔ 3proxy binary already exists. Skipping compilation.${NC}"
else
    echo "Cloning 3proxy repository..."
    TEMP_DIR=$(mktemp -d)
    git clone https://github.com/3proxy/3proxy.git "$TEMP_DIR/3proxy"
    cd "$TEMP_DIR/3proxy"
    
    echo "Compiling 3proxy..."
    # Makefile.Linux is standard for Termux compilation
    make -f Makefile.Linux
    
    # Check where the binary was built
    if [ -f "bin/3proxy" ]; then
        cp bin/3proxy "$PROXY_DIR/3proxy"
    elif [ -f "src/3proxy" ]; then
        cp src/3proxy "$PROXY_DIR/3proxy"
    else
        echo -e "${RED}✘ Failed to locate compiled 3proxy binary.${NC}"
        exit 1
    fi
    chmod +x "$PROXY_DIR/3proxy"
    echo -e "${GREEN}✔ 3proxy compiled and installed successfully!${NC}"
    
    # Clean up temp
    cd "$BASE_DIR"
    rm -rf "$TEMP_DIR"
fi

# Step 5: Download FRP Client (frpc)
echo -e "\n${YELLOW}[5/6] Downloading FRP Client (frpc)...${NC}"
TUNNEL_DIR="$BASE_DIR/tunnel"
mkdir -p "$TUNNEL_DIR"

if [ -f "$TUNNEL_DIR/frpc" ]; then
    echo -e "${GREEN}✔ frpc binary already exists.${NC}"
else
    FRP_VERSION="0.61.0"
    FRP_TAR="frp_${FRP_VERSION}_linux_arm64.tar.gz"
    FRP_URL="https://github.com/fatedier/frp/releases/download/v${FRP_VERSION}/${FRP_TAR}"
    
    echo "Downloading FRP v${FRP_VERSION} for Linux ARM64..."
    wget -q --show-progress "$FRP_URL" -O "$TUNNEL_DIR/$FRP_TAR"
    
    echo "Extracting FRP..."
    tar -xzf "$TUNNEL_DIR/$FRP_TAR" -C "$TUNNEL_DIR"
    
    # Copy frpc and cleanup
    cp "$TUNNEL_DIR/frp_${FRP_VERSION}_linux_arm64/frpc" "$TUNNEL_DIR/frpc"
    chmod +x "$TUNNEL_DIR/frpc"
    
    rm -rf "$TUNNEL_DIR/frp_${FRP_VERSION}_linux_arm64"
    rm -f "$TUNNEL_DIR/$FRP_TAR"
    echo -e "${GREEN}✔ frpc downloaded and installed successfully!${NC}"
fi

# Step 6: Setup Termux:Boot (Auto-start on boot)
echo -e "\n${YELLOW}[6/6] Setting up Termux:Boot Auto-Start...${NC}"
BOOT_DIR="$HOME/.termux/boot"
mkdir -p "$BOOT_DIR"

BOOT_SCRIPT="$BOOT_DIR/start-mobiproxy.sh"
cat << 'EOF' > "$BOOT_SCRIPT"
#!/data/data/com.termux/files/usr/bin/sh

# Wait for system to settle
sleep 15

# Start tmux session for MobiProxy
# Window 1: FastAPI Python Agent
# Window 2: FRP Client Tunnel
tmux new-session -d -s mobiproxy -n agent "python $HOME/mobileproxy/agent/main.py"
tmux new-window -t mobiproxy:2 -n tunnel "$HOME/mobileproxy/tunnel/frpc -c $HOME/mobileproxy/tunnel/frpc.toml"
EOF

chmod +x "$BOOT_SCRIPT"
echo -e "${GREEN}✔ Auto-start script created at $BOOT_SCRIPT${NC}"

echo -e "\n${GREEN}===============================================${NC}"
echo -e "${GREEN}       Installation Completed Successfully!    ${NC}"
echo -e "${GREEN}===============================================${NC}"
echo -e "To start the proxy system manually, run:"
echo -e "  ${YELLOW}tmux new-session -d -s mobiproxy -n agent \"python $(pwd)/agent/main.py\"${NC}"
echo -e "  ${YELLOW}tmux new-window -t mobiproxy:2 -n tunnel \"$(pwd)/tunnel/frpc -c $(pwd)/tunnel/frpc.toml\"${NC}"
echo -e "\nYou can check status by running: ${YELLOW}tmux attach -t mobiproxy${NC}"
echo -e "==============================================="
