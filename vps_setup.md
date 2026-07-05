# Hướng Dẫn Thiết Lập FRP Server (frps) Trên VPS Linux

Để thiết lập kết nối từ xa đến Mobile Proxy thông qua VPS, bạn cần cấu hình và chạy **FRP Server (`frps`)** trên VPS. Dưới đây là hướng dẫn chi tiết từng bước (chỉ mất khoảng 3 phút).

---

## Bước 1: Mở Port Trên Firewall Của VPS
FRP hoạt động bằng cách mở các cổng kết nối công khai trên VPS. Bạn cần truy cập vào trang quản trị VPS (như AWS, Google Cloud, DigitalOcean, Vultr...) và mở các cổng sau trong mục **Security Groups / Firewall**:
* **7000 (TCP):** Cổng kết nối giữa điện thoại (client) và VPS (server).
* **8080 (TCP):** Cổng HTTP Proxy (để bạn kết nối sử dụng proxy từ máy tính).
* **1080 (TCP):** Cổng SOCKS5 Proxy.
* **8000 (TCP):** Cổng Dashboard / API (để bạn quản lý, đổi IP từ xa).
* **7500 (TCP) - Tùy chọn:** Cổng giao diện giám sát FRP Server.

Nếu VPS sử dụng firewall nội bộ (UFW), hãy chạy lệnh:
```bash
sudo ufw allow 7000/tcp
sudo ufw allow 8080/tcp
sudo ufw allow 1080/tcp
sudo ufw allow 8000/tcp
sudo ufw allow 7500/tcp
sudo ufw reload
```

---

## Bước 2: Tải Và Cài Đặt FRP Trên VPS
SSH vào VPS của bạn và chạy chuỗi lệnh sau để tải phiên bản FRP mới nhất về thư mục `/opt/frp`:

```bash
# Tạo thư mục và di chuyển vào
sudo mkdir -p /opt/frp
cd /opt/frp

# Tải bản phát hành FRP cho Linux AMD64 (hầu hết các VPS đều dùng chip Intel/AMD 64-bit)
sudo wget https://github.com/fatedier/frp/releases/download/v0.61.0/frp_0.61.0_linux_amd64.tar.gz

# Giải nén
sudo tar -xzf frp_0.61.0_linux_amd64.tar.gz

# Di chuyển các file cần thiết ra ngoài và dọn dẹp
sudo cp frp_0.61.0_linux_amd64/frps /opt/frp/
sudo cp frp_0.61.0_linux_amd64/frps.toml /opt/frp/
sudo chmod +x /opt/frp/frps
sudo rm -rf frp_0.61.0_linux_amd64*
```

---

## Bước 3: Cấu Hình File `frps.toml`
Mở file cấu hình bằng trình soạn thảo Nano:
```bash
sudo nano /opt/frp/frps.toml
```

Xóa toàn bộ nội dung cũ và dán nội dung cấu hình dưới đây:
```toml
# Port nhận kết nối từ Client (Điện thoại)
bindPort = 7000

# Token bảo mật xác thực (Trùng khớp với token cấu hình trên điện thoại)
auth.token = "vps-frp-token-123"

# Trang quản trị theo dõi trạng thái FRP (Tùy chọn - truy cập qua http://IP_VPS:7500)
webServer.addr = "0.0.0.0"
webServer.port = 7500
webServer.user = "admin"
webServer.password = "AdminFRP@123"
```
*Nhấn `Ctrl + O` -> `Enter` để lưu và `Ctrl + X` để thoát.*

---

## Bước 4: Tạo Service Chạy Ngầm (Systemd)
Để đảm bảo FRP Server luôn chạy ngầm và tự khởi động lại khi VPS bị reboot, hãy cấu hình systemd service:

1. Mở file cấu hình service mới:
```bash
sudo nano /etc/systemd/system/frps.service
```

2. Dán nội dung sau vào file:
```ini
[Unit]
Description=FRP Server Service
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/frp
ExecStart=/opt/frp/frps -c /opt/frp/frps.toml
Restart=on-failure
RestartSec=5s

[Install]
WantedBy=multi-user.target
```
*Nhấn `Ctrl + O` -> `Enter` để lưu và `Ctrl + X` để thoát.*

3. Kích hoạt và khởi chạy service:
```bash
# Reload systemd daemon
sudo systemctl daemon-reload

# Kích hoạt khởi động cùng hệ thống
sudo systemctl enable frps

# Bắt đầu chạy service
sudo systemctl start frps

# Kiểm tra trạng thái hoạt động
sudo systemctl status frps
```
Nếu màn hình hiển thị trạng thái `active (running)` màu xanh lá, chúc mừng bạn đã cấu hình thành công!

---

## Bước 5: Cấu Hình Trên Điện Thoại Android
Sau khi VPS đã sẵn sàng, bạn chỉ cần sửa file cấu hình `agent/config.yaml` hoặc `tunnel/frpc.toml` trên điện thoại Android:
* Thay thế `"YOUR_VPS_PUBLIC_IP"` bằng **IP ngoại mạng của VPS**.
* Thay thế token `"vps-frp-token-123"` nếu bạn đã đổi ở Bước 3.

Khởi chạy hệ thống trên điện thoại, và bạn sẽ có thể kết nối Proxy từ bất kỳ đâu qua cổng `8080` (HTTP) hoặc `1080` (SOCKS5) của VPS!
