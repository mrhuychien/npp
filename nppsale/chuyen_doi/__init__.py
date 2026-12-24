"""Chuyển dữ liệu nppsale (Supabase) → site này (P8, phương án H3: danh mục + số dư đầu kỳ + lưu trữ chỉ đọc).

	xuat.py       chạy ở máy có `psql` — chép các bảng ra tệp + chữ ký số liệu (đứng độc lập, không cần Frappe)
	ra_soat.py    rà dữ liệu trước khi nhập: chỗ nào phải xử lý xong mới cắt được (chặn), chỗ nào chỉ cần biết
	danh_muc.py   người dùng, quyền, NCC, hàng, giá, khách, tuyến, ảnh, nhân sự, HĐĐT…
	luu_tru.py    chứng từ cũ → `NPP LS *`
	dau_ky.py     nợ khách, nợ NCC, trả trước NCC, chi phí chưa trả, tồn theo lô, dãy số
	doi_chieu.py  so số sổ cũ ↔ site mới từng khách, từng NCC, từng lô, từng tháng
	nhap.py       chạy lần lượt các bước trên
Hướng dẫn từng bước: docs/chuyen-doi/cat_chuyen.md."""
