"""Nhập trọn sổ cũ vào site TRỐNG (đã dựng bằng `nppsale.thiet_lap.site_moi.dung`):

	bench --site <site> execute nppsale.chuyen_doi.nhap.ra_soat --kwargs "{'thu_muc': '…'}"
	bench --site <site> execute nppsale.chuyen_doi.nhap.chay    --kwargs "{'thu_muc': '…', 'ngay': '2027-01-01'}"
	bench --site <site> execute nppsale.chuyen_doi.nhap.so_sanh --kwargs "{'thu_muc': '…'}"
	bench --site <site> execute nppsale.chuyen_doi.nhap.chot

Một giao dịch: lỗi ở đâu thì site vẫn trống như trước khi chạy. Nhập lại = dựng site mới (hoặc khôi phục bản sao lưu lúc còn trống) rồi chạy lại — không có
đường xoá sạch trên site đang có dữ liệu."""
from __future__ import annotations

import time

import frappe
from frappe.utils import cint, getdate, nowdate

from . import danh_muc, dau_ky, doi_chieu, luu_tru
from . import ra_soat as RS
from .bo import Bo

PHAI_TRONG = ("Customer", "Item", "Supplier", "Sales Invoice", "Purchase Invoice", "Stock Entry", "Payment Entry", "NPP LS Hoa Don", "NPP LS Don Hang", "NPP Nhan Vien")


def _dung(cau: str) -> None:
	"""Dừng lệnh bench với đúng câu báo. (Ném lỗi thường thì `bench execute` chạy lại bằng eval và báo "name 'nppsale' is not defined" — che mất lỗi thật.)"""
	raise SystemExit(f"DỪNG: {cau}")


def _in(tieu_de: str, ds) -> None:
	print(f"\n{tieu_de}: {len(ds)}")
	for x in ds:
		print("  -", x)


def ra_soat(thu_muc: str, org: str | None = None) -> None:
	bo = Bo(thu_muc, org)
	kq = RS.soat(bo)
	_in("PHẢI XỬ LÝ XONG MỚI NHẬP ĐƯỢC", kq["chan"])
	_in("Cần biết", kq["biet"])


def chay(thu_muc: str, org: str | None = None, ngay: str | None = None, bo_qua_chan: int = 0) -> None:
	"""`ngay` = ngày cắt chuyển (ngày đầu tiên bán trên app mới; trống → hôm nay): tồn đầu kỳ ghi sổ 00:00:01 của ngày ấy."""
	if cint(frappe.db.get_single_value("NPP Cai Dat", "da_chot_chuyen")):
		_dung("Site đã chốt chuyển sổ — không nhập đè.")
	co = [dt for dt in PHAI_TRONG if frappe.db.count(dt)]
	if co:
		_dung("Chỉ nhập vào site trống. Đang có dữ liệu ở: " + ", ".join(co))
	bo, ngay = Bo(thu_muc, org), getdate(ngay or nowdate())
	chan = RS.soat(bo)["chan"]
	if chan and not cint(bo_qua_chan):
		_in("PHẢI XỬ LÝ XONG MỚI NHẬP ĐƯỢC", chan)
		_dung(f"Còn {len(chan)} chỗ phải xử lý ở sổ cũ trước (danh sách ở trên).")
	co_cu = {k: frappe.flags.get(k) for k in ("mute_emails",)}
	frappe.flags.mute_emails = True
	try:
		kq = {}
		for ten, buoc in (("danh mục", danh_muc.nhap), ("lưu trữ", luu_tru.nhap), ("số dư đầu kỳ", lambda b: dau_ky.nhap(b, ngay))):
			t = time.time()
			kq[ten] = buoc(bo)
			print(f"{ten}: {time.time() - t:.1f} giây — {kq[ten]}", flush=True)
		frappe.db.set_single_value("NPP Cai Dat", "ngay_cat_chuyen", ngay)
		kq["lech"] = doi_chieu.so(bo)
		_in("LỆCH SAU KHI NHẬP", kq["lech"])
		if kq["lech"]:
			_dung("Số không khớp sổ cũ — đã bỏ toàn bộ lượt nhập, site vẫn trống.")
	except BaseException:
		frappe.db.rollback()
		raise
	finally:
		frappe.flags.update(co_cu)
	frappe.db.commit()
	frappe.clear_cache()
	print("\nNhập xong, số khớp sổ cũ.")


def so_sanh(thu_muc: str, org: str | None = None) -> None:
	"""Đối chiếu lại bất cứ lúc nào TRƯỚC khi phát sinh chứng từ mới."""
	from nppsale.cong import bang

	bang.nap()
	bo = Bo(thu_muc, org)
	doi_chieu.nap_id(bo)
	_in("LỆCH TỔNG", doi_chieu.so(bo))
	_in("LỆCH TỪNG Ô (số dòng — [sổ cũ, site])", [f"{k}: {n} dòng — {str(vd)[:200]}" for k, (n, vd) in doi_chieu.tung_o(bo).items()])


def chot() -> None:
	"""Chốt chuyển sổ: từ đây không nhập lại được."""
	if not frappe.db.get_single_value("NPP Cai Dat", "ngay_cat_chuyen"):
		_dung("Chưa nhập sổ cũ.")
	frappe.db.set_single_value("NPP Cai Dat", "da_chot_chuyen", 1)
	frappe.db.commit()
	print("Đã chốt.")
