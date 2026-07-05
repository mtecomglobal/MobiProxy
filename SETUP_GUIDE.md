# Hướng Dẫn Cài Đặt Hệ Thống MobiProxy Android (1-Click Setup)

Tài liệu này hướng dẫn chi tiết cách triển khai hệ thống **MobiProxy** lên các thiết bị Android mới (yêu cầu thiết bị đã được Root bằng Magisk và cài đặt Termux). 

Hệ thống sử dụng **Tailscale** để kết nối bảo mật trực tiếp giữa PC và Điện thoại mà không cần thuê VPS, đồng thời tích hợp giao diện Web Dashboard để bạn cấu hình và xoay IP dễ dàng từ xa.

---

## 1. Yêu Cầu Chuẩn Bị Trên Điện Thoại Mới
Trước khi cài đặt, hãy đảm bảo điện thoại mới đã được thiết lập các bước sau:
1. **Root thiết bị:** Đã cài đặt **Magisk** và cấp quyền Superuser thành công.
2. **Cài đặt Termux:** Tải và cài đặt Termux phiên bản mới nhất từ **F-Droid** (Không dùng bản Google Play).
3. **Cài đặt Termux:Boot:** Tải từ F-Droid (dùng để tự động chạy proxy khi khởi động lại điện thoại).
4. **Tắt tối ưu hóa Pin:** Vào *Cài đặt Android* -> *Ứng dụng* -> *Termux* -> *Pin* -> Chọn **Không giới hạn (Unrestricted)** để tránh Android tự động tắt dịch vụ chạy ngầm.
5. **Cài đặt Tailscale:** Tải app Tailscale từ Google Play hoặc F-Droid, đăng nhập chung tài khoản với máy tính của bạn và bật kết nối (**Connected**).

---

## 2. Các Bước Cài Đặt (Chỉ 1 Dòng Lệnh)

Mở ứng dụng **Termux** trên điện thoại mới và thực hiện theo 3 bước sau:

### Bước 1: Cấp quyền truy cập bộ nhớ cho Termux
Gõ lệnh sau và nhấn **Cho phép** trên màn hình điện thoại:
```bash
termux-setup-storage
```

### Bước 2: Tải mã nguồn MobiProxy về máy
Nếu bạn đã lưu mã nguồn trên Github của mình, hãy chạy lệnh clone (thay URL bằng repo của bạn):
```bash
git clone https://github.com/DarkSpider-LA/MobiProxy.git ~/mobileproxy
```
*(Nếu chưa đưa lên Github, bạn có thể copy thư mục `MobiProxy` từ PC vào bộ nhớ điện thoại, rồi chạy lệnh: `cp -r /sdcard/MobiProxy ~/mobileproxy`)*

### Bước 3: Chạy kịch bản cài đặt tự động
Di chuyển vào thư mục dự án và khởi chạy installer:
```bash
cd ~/mobileproxy
bash installer/install.sh
```

**Quá trình tự động của installer (Mất khoảng 2-3 phút):**
* Tự động cài đặt các công cụ biên dịch (`clang`, `make`, `golang`, `tmux`...).
* Tự động cài đặt thư viện Python (`FastAPI`, `Uvicorn`, `PyYAML`, `Pydantic v1` tránh lỗi biên dịch).
* Tự động tải mã nguồn và biên dịch **3proxy** tương thích với thiết bị.
* Tự động tải mã nguồn và biên dịch **frpc** dạng PIE tương thích hệ điều hành Android.
* Tự động yêu cầu cấp quyền **Root (Magisk)** để thực hiện các lệnh bật/tắt mạng di động.
* Tự động đăng ký dịch vụ khởi động cùng thiết bị thông qua **Termux:Boot**.

---

## 3. Hướng Dẫn Sử Dụng & Quản Lý

Sau khi cài đặt thành công, hệ thống đã sẵn sàng hoạt động.

### A. Khởi chạy hệ thống Proxy
1. **Khởi chạy thủ công (Chạy ngầm trong tmux):**
   ```bash
   tmux new-session -d -s mobiproxy -n agent "python ~/mobileproxy/agent/main.py"
   ```
2. **Xem trạng thái và log hoạt động:**
   ```bash
   tmux attach -t mobiproxy
   ```
   *(Nhấn phím `Ctrl + B` rồi nhấn `D` để thoát màn hình xem log mà không làm tắt dịch vụ).*
3. **Dừng hoàn toàn hệ thống:**
   ```bash
   tmux kill-session -t mobiproxy
   ```

---

## 4. Cách Sử Dụng Trên Máy Tính (PC)

### Bước 1: Đăng nhập Tailscale trên PC
Hãy đảm bảo PC của bạn cũng đã cài đặt và kết nối **Tailscale** (đăng nhập cùng tài khoản với điện thoại).

### Bước 2: Xem IP Tailscale của điện thoại
* Trên điện thoại, mở ứng dụng Tailscale để xem IP (Ví dụ: `100.115.24.89`).
* Hoặc bạn cũng có thể mở danh sách thiết bị trên ứng dụng Tailscale của PC để copy IP của điện thoại.

### Bước 3: Truy cập Web Dashboard quản lý
Mở trình duyệt trên máy tính và truy cập theo đường dẫn:
```text
http://IP_TAILSCALE_ĐIỆN_THOẠI:8000/?key=mobi-secret-key-123
```
* **Đổi IP mạng 4G:** Nhấn nút **"Rotate Mobile IP"** trên giao diện chính, IP mạng di động trên điện thoại sẽ tự động thay đổi sau 3 giây.
* **Thay đổi thông số cấu hình:** Chuyển sang thẻ **Settings** trên Dashboard để đổi *Tài khoản Proxy, Mật khẩu Proxy, Cổng HTTP/SOCKS5, Thời gian chờ đổi mạng...* trực tiếp từ máy tính. Sau khi lưu, hệ thống sẽ tự động khởi động lại proxy để áp dụng cổng mới!

### Bước 4: Cấu hình Proxy vào trình duyệt hoặc Antidetect Browser
Cài đặt Proxy vào trình duyệt (như SwitchyOmega) hoặc các công cụ nuôi tài khoản với thông tin:
* **IP:** `IP_TAILSCALE_ĐIỆN_THOẠI` (Ví dụ: `100.115.24.89`)
* **Port HTTP:** `8080` (hoặc cổng mới bạn đã đổi trong Settings)
* **Port SOCKS5:** `1080`
* **Username / Password:** Xem và đổi trực tiếp trong thẻ Settings trên Dashboard.
