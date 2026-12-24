"""Sao lưu (blueprint 02 §4.1.8): script của hệ điều hành (`trien_khai/sao_luu.sh`) chạy `bench backup`, mã hoá age, đẩy ra ngoài máy rồi báo kết quả qua
`bench --site <site> execute nppsale.lich.sao_luu.ghi_ket_qua --kwargs '{…}'`; việc hằng ngày `kiem` nhắc chủ NPP khi quá 26 giờ không có lượt thành công.
Không có method web nào: kết quả chỉ ghi được từ máy chủ."""
from __future__ import annotations

import socket

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime

DT = "NPP Sao Luu"
QUA_HAN_GIO = 26
COT = ("loai", "tep_csdl", "tep_files", "co_site_config", "ma_hoa", "kich_thuoc_mb", "dich", "thu_khoi_phuc", "loi")


def ghi_ket_qua(ket_qua: str = "dang_chay", luot: str | None = None, **ts) -> str:
	"""Mở lượt (`dang_chay`, không `luot`) → in ra tên lượt; đóng lượt: gọi lại với `luot` + `thanh_cong` / `that_bai`. Lượt đã đóng không mở lại được."""
	la = sorted(set(ts) - set(COT))
	if la:
		frappe.throw(f"ghi_ket_qua: không có cột {', '.join(la)}")
	if luot:
		d = frappe.get_doc(DT, luot)
		if d.ket_qua != "dang_chay":
			frappe.throw(f"Lượt sao lưu {luot} đã xong ({d.ket_qua})")
	else:
		d = frappe.new_doc(DT)
		d.update({"bat_dau": now_datetime(), "loai": "hang_ngay", "thu_khoi_phuc": "chua", "may_chu": socket.gethostname()[:140]})
	d.update(ts)
	d.ket_qua = ket_qua
	if ket_qua != "dang_chay":
		d.ket_thuc = now_datetime()
	d.save(ignore_permissions=True)
	frappe.db.commit()
	return d.name


def kiem(commit: bool = True) -> dict:
	"""Hằng ngày sau giờ sao lưu: 26 giờ qua không có lượt `thanh_cong` → một thông báo cho mỗi chủ NPP đang làm. Site chưa từng sao lưu cũng nhắc."""
	from nppsale.npp_he_thong.doctype.npp_thong_bao.npp_thong_bao import gui_thong_bao

	cuoi = frappe.db.sql(f"SELECT MAX(`ket_thuc`) FROM `tab{DT}` WHERE `ket_qua` = 'thanh_cong'")[0][0]
	if cuoi and get_datetime(cuoi) >= add_to_date(now_datetime(), hours=-QUA_HAN_GIO):
		return {"on": True, "nhac": 0}
	hong = frappe.db.get_value(DT, {"ket_qua": "that_bai", **({"bat_dau": (">", cuoi)} if cuoi else {})}, "loi", order_by="bat_dau desc")
	khi = f"Bản gần nhất: {get_datetime(cuoi):%d/%m/%Y %H:%M}." if cuoi else "Chưa có bản sao lưu nào."
	chu = frappe.get_all("NPP Nhan Vien", filters={"vai": "owner", "dang_hoat_dong": 1, "nghi_viec_luc": ("is", "not set")}, pluck="name",
		order_by="name")
	for nv in chu:
		gui_thong_bao(nv, "info", "Chưa có bản sao lưu mới trong 26 giờ", khi + (f" Lỗi lần gần nhất: {hong[:200]}" if hong else ""))
	if commit:
		frappe.db.commit()
	return {"on": False, "nhac": len(chu)}


def dem_kiem() -> dict:
	"""Số dòng các bảng chính — `trien_khai/sao_luu.sh` so bản khôi phục thử với sổ thật."""
	return {dt: frappe.db.count(dt) for dt in ("Customer", "Item", "Sales Invoice", "NPP Phieu Tra", "NPP Phieu Thu", "Purchase Invoice", "GL Entry",
		"NPP LS Hoa Don")}
