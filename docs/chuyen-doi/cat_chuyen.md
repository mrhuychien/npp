# Cắt chuyển từ npp.sale sang app Frappe

Tài liệu cho người chạy máy chủ. Mọi lệnh chạy bằng người dùng cài bench; khoá / mật khẩu chỉ nằm trong tệp trên máy chủ, không gửi qua chat.

Cách làm: site mới **trống** → xuất sổ cũ → rà → nhập một lần (sai là lui hết) → đối chiếu → chốt. Làm **thử trước ít nhất một lần** trên site thử với
dữ liệu thật, so số ba ngày liền không lệch rồi mới chọn ngày thật. Nên cắt vào **ngày 01** đầu tháng.

## 0. Chuẩn bị máy chủ

Đã diễn tập ngày 24/12/2026 trên Ubuntu 24.04, lấy mã từ GitHub: từ bench trống tới app chạy sau nginx + gunicorn. Chưa thử trên máy có tên miền và HTTPS thật.

- Ubuntu 24.04; MariaDB 10.11 (bộ mã utf8mb4), Redis, Node 24, Python 3.14, `git`, `cron`, `nginx`, `supervisor`, và `postgresql-client` ≥ 14 để xuất sổ cũ.
- Một người dùng Linux thường (ví dụ `frappe`) — bench từ chối chạy bằng root.
- Máy build phải ra được `github.com`, `registry.npmjs.org`, `pypi.org`: giao diện tự lấy nguồn từ repo `nppsale` lúc cài. Repo ấy chuyển sang riêng tư thì
  máy build cần quyền đọc nó, hoặc đặt `NPPSALE_SRC=<bản clone có sẵn>`.

```bash
pip install frappe-bench
bench init frappe-bench --frappe-branch version-16 --python python3.14
cd frappe-bench
```

Dựng xong site (mục 1) thì cho chạy thật. nginx của Ubuntu không có sẵn định dạng nhật ký `main` mà bench dùng, thiếu là nginx không khởi động được:

```bash
echo 'log_format main '"'"'$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"'"'"';' | sudo tee /etc/nginx/conf.d/00-log-main.conf
```

```bash
bench config dns_multitenant on
sudo env "PATH=$PATH" bench setup production <người dùng>
sudo env "PATH=$PATH" bench setup lets-encrypt <site>
```

Kiểm: `bench doctor` phải thấy worker và "Scheduler" đang bật; mở `https://<site>/nppsale` ra trang đăng nhập.
**Bắt buộc HTTPS**: thiếu nó thì điện thoại không cho quét mã vạch, lấy vị trí, cài app ra màn hình chính.

Phần đã chạy thật trong buổi diễn tập: cài mã, dựng site, build, nginx + gunicorn + worker + lịch nền, khôi phục bản sao lưu lúc trống rồi nhập lại
2.700 hoá đơn giả lập (hơn 4 phút, số khớp), gửi đơn → xuất hàng → in từ POS. nginx và supervisor được dựng từng bước (`bench setup nginx`,
`bench setup supervisor`); lệnh gộp `bench setup production` và `bench setup lets-encrypt` thì chưa chạy.

## 1. Dựng site

```bash
bench get-app https://github.com/frappe/erpnext --branch version-16
bench get-app https://github.com/mrhuychien/npp
bench new-site <site>
bench --site <site> install-app erpnext
bench --site <site> install-app nppsale
bench --site <site> execute nppsale.thiet_lap.site_moi.dung --kwargs "{'ten_cong_ty': 'NPP …', 'viet_tat': 'NPP'}"
bench build --app nppsale
```

Lệnh `site_moi.dung` lập công ty, đặt cài đặt lõi, dựng kho / thuế / bảng giá và **bật lịch chạy nền** (`bench new-site` để tắt).

Sao lưu site lúc còn trống (`bench --site <site> backup`): **nhập lại = khôi phục bản này** (`bench --site <site> restore <tệp>-database.sql.gz`) rồi chạy lại từ bước 3. Không có lệnh xoá sạch.

## 2. Xuất sổ cũ (chỉ đọc)

Cần `psql` ≥ 14 và kết nối khai ở `~/.pg_service.conf` + `~/.pgpass` (cách khai ở đầu tệp `nppsale/chuyen_doi/xuat.py`).

```bash
export PGSERVICE=nppsale_cu
python3 apps/nppsale/nppsale/chuyen_doi/xuat.py /duong/dan/so
python3 apps/nppsale/nppsale/chuyen_doi/anh.py /duong/dan/so /duong/dan/anh
```

Lệnh thứ hai tải ảnh điểm bán, chạy lại được. Thư mục xuất chứa dữ liệu khách hàng và mã QR đăng nhập: `chmod 700`, chuyển xong thì xoá.

## 3. Rà, nhập, đối chiếu

```bash
bench --site <site> execute nppsale.chuyen_doi.nhap.ra_soat --kwargs "{'thu_muc': '/duong/dan/so'}"
bench --site <site> execute nppsale.chuyen_doi.nhap.chay --kwargs "{'thu_muc': '/duong/dan/so', 'ngay': '2027-01-01'}"
bench --site <site> execute nppsale.chuyen_doi.anh.nap --kwargs "{'thu_muc': '/duong/dan/so', 'thu_muc_anh': '/duong/dan/anh'}"
bench --site <site> execute nppsale.chuyen_doi.nhap.so_sanh --kwargs "{'thu_muc': '/duong/dan/so'}"
```

- Sổ cũ có nhiều đơn vị thì thêm `'org': '<uuid>'`.
- `ra_soat` in hai danh sách. **"Phải xử lý xong"**: đơn chưa xuất, phiếu trả Chờ xử lý, phiếu nháp, lô âm, trùng SKU / SĐT / mã lô… — xử lý ở app cũ rồi xuất
  lại. "Cần biết": công cụ tự xử lý (mã vạch trùng giữ ở hàng tạo trước, đơn vị viết nhiều kiểu gộp làm một…).
- `chay` mất khoảng 7 phút với sổ cỡ 1.800 mặt hàng, 600 khách, 2.700 hoá đơn; chạy trong một giao dịch, tự đối chiếu cuối lượt; lệch một dòng là bỏ hết, site vẫn trống. `'bo_qua_chan': 1` chỉ dùng khi chạy thử: chứng từ dở
  dang sẽ nằm trong lưu trữ, không làm tiếp được.
- `so_sanh` so tổng **và từng ô** của mọi bảng, đọc qua đúng đường các màn hình đọc. Chỉ có nghĩa khi site chưa phát sinh chứng từ mới.

Cái gì đi đâu:

| Sổ cũ | Site mới |
|---|---|
| Khách, hàng, giá, NCC, nhân viên, quyền, tuyến, phân công, cấu hình, lương, HĐĐT | bản ghi thật |
| Đơn, hoá đơn, phiếu trả, phiếu thu, phiếu nhập, phiếu chi, phiếu kho trước ngày cắt | bảng lưu trữ chỉ đọc; mọi danh sách và báo cáo vẫn hiện như cũ |
| Khoản nợ khách / NCC **còn mở**, dư có, trả trước NCC | tờ đầu kỳ mang mã cũ, thu / trả / cấn trừ tiếp được; màn vẫn hiện số gốc và phần đã thu |
| Tồn kho | phiếu `TDK-…` ngày cắt, đúng mã lô, hạn, giá vốn, vùng kho |
| Chi phí chưa trả | phiếu chi thật |
| Số chứng từ | chạy tiếp sau số lớn nhất của sổ cũ |

Chứng từ ở bảng lưu trữ **chỉ để xem**: màn chi tiết có dải nhắc, không có nút Sửa / Huỷ / Trả hàng; mở thẳng đường dẫn sửa cũ thì báo và dẫn về màn xem. Còn dùng
được: In, Xuất Excel, Đặt lại đơn, Thu tiền (nợ còn mở), Phát hành HĐĐT. Khách trả hàng mua trước ngày cắt → lập phiếu trả **không gắn hoá đơn**.

**Không chuyển**: mật khẩu đăng nhập, tài khoản MISA (nhập lại ở Cài đặt), số dư quỹ tiền mặt / ngân hàng (kế toán lập bút toán đầu kỳ), ảnh giao hàng cũ,
bảng của luồng đã bỏ (chuyến giao, bàn giao tài xế).

## 4. Ngày cắt

1. Tối hôm trước: báo nhân viên mở app cũ khi **có mạng** để đơn lưu tạm trên máy gửi hết. Đơn còn nằm trên điện thoại sau khi khoá là mất.
2. Khoá app cũ (không cho ghi), chạy bước 2 và 3 trên site thật.
3. Kế toán nhập số dư quỹ đầu kỳ, tài khoản MISA; mở vài khách, vài tờ còn nợ, tồn vài lô để soát mắt.
4. Chốt — từ đây không nhập lại được:

```bash
bench --site <site> execute nppsale.chuyen_doi.nhap.chot
```

5. Nhân viên đăng nhập bằng **mã QR** (mã cũ vẫn dùng được) hoặc mật khẩu mới; gỡ biểu tượng app cũ, thêm lại app mới vào màn hình chính.
6. Bật sao lưu hằng ngày (mục 6), rồi mới bán tờ đầu tiên.

**Đường lùi**: trước khi chốt và chưa bán tờ nào trên app mới thì mở khoá app cũ là xong. Đã bán rồi thì các tờ mới phải nhập tay lại vào app cũ.

## 5. Tên miền cũ, link Zalo, mã QR đã in

Trỏ tên miền cũ vào máy chủ mới và thêm nó làm tên phụ của site:

```bash
bench setup add-domain <tên miền cũ> --site <site>
bench setup nginx
sudo systemctl reload nginx
```

App tự đổi `/<đường dẫn cũ>` → `/nppsale/<đường dẫn>`, link khách / hàng / NCC / nhân viên mang id cũ → mã mới, và nhận mã QR cũ. Chứng từ cũ mở bằng
đúng link cũ. Riêng `/orders`, `/invoices`, `/products`, `/home`, `/dashboard`, `/login` trùng đường dẫn của ERPNext nên trên tên miền cũ cần thêm vào nginx:

```nginx
location ~ ^/(orders|invoices|products|home|dashboard|login)(/.*)?$ { return 302 /nppsale$request_uri; }
```

Chỉ thêm ở khối `server` của tên miền cũ: đặt ở tên miền chính là mất trang đăng nhập Desk.

## 6. Sao lưu và khôi phục

Cài `age` và `rclone` trên máy chủ, tạo khoá `age-keygen` ở **máy khác** rồi chỉ chép khoá công khai lên máy chủ. Tệp cấu hình và dòng cron ở đầu
`trien_khai/sao_luu.sh`. Có `SITE_THU` thì mỗi lượt khôi phục thử vào site ấy — **site ấy bị ghi đè**. Quá 26 giờ không có bản thành công, chủ NPP nhận thông báo.

Khôi phục:

```bash
age -d -i khoa.txt -o csdl.sql.gz <bản>-database.sql.gz.age
age -d -i khoa.txt -o files.tar <bản>-files.tar.age
age -d -i khoa.txt -o private.tar <bản>-private-files.tar.age
age -d -i khoa.txt -o site_config.json <bản>-site_config_backup.json.age
bench --site <site> restore csdl.sql.gz --with-public-files files.tar --with-private-files private.tar
bench --site <site> migrate
```

Chép lại `encryption_key` từ `site_config.json` đã giải mã vào `site_config.json` của site mới — thiếu nó thì mật khẩu MISA lưu trong site không đọc được.
