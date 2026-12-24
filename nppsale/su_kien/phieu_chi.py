"""Bút toán của PHIẾU CHI chi phí (blueprint 02 §4.5 — `luu_phieu_chi` / `xoa_phieu_chi`): gọi từ controller `NPP Phieu Chi` nên mọi đường lưu
(cổng `expenses`, Desk, công cụ nhập) ra cùng một bút toán. Phiếu nguồn kiểm kê không có JE (chi phí đã nằm trong phiếu xuất `DCK-`).

Mỗi lần lưu so bút toán CẦN có (nppsale.luat.phieu_chi.but_toan_can) với bút toán ĐANG ghi sổ: giống hệt thì để yên (sửa diễn giải không đụng sổ
cái), khác thì huỷ + lập lại — amend giữ số (`BTC-0012` → `BTC-0012-1`)."""
from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.utils import flt, getdate

from nppsale.luat import kiem_ke as KK
from nppsale.luat.phieu_chi import ButToan, but_toan_can
from nppsale.luat.so import d

LOAI = {"ghi_nhan": "chi_phi", "tra": "tra_chi_phi"}  # Journal Entry.npp_loai
TRUONG = {"ghi_nhan": "but_toan_ghi_nhan", "tra": "but_toan_tra"}


def _tk(doc) -> tuple[str, str, str | None, object]:
	from nppsale.rpc.cong_no_ncc import _tk_tien
	from nppsale.thiet_lap.kho_mua import cai_dat_kho

	cd = cai_dat_kho()
	cp = (frappe.db.get_value("NPP Danh Muc Chi Phi", doc.danh_muc, "tai_khoan") if doc.danh_muc else None) or cd.get("tk_chi_phi_mac_dinh")
	pt = cd.get("tk_chi_phi_phai_tra")
	if not cp or not pt:
		from nppsale.cong.loi import NppLoi

		thieu = "tk_chi_phi_mac_dinh" if not cp else "tk_chi_phi_phai_tra"
		raise NppLoi(f"CAI_DAT_THIEU: NPP Cai Dat chưa có {thieu} — chưa lập được bút toán phiếu chi")
	return cp, pt, _tk_tien(doc.hinh_thuc or "cash", cd) if doc.da_tra else None, cd


def _dang_ghi(ten: str | None) -> ButToan | None:
	"""Bút toán đang ghi sổ của phiếu (None = không có / đã huỷ)."""
	if not ten or frappe.db.get_value("Journal Entry", ten, "docstatus") != 1:
		return None
	ds = frappe.get_all("Journal Entry Account", filters={"parent": ten, "parenttype": "Journal Entry"}, fields=["account", "debit", "credit"], order_by="idx")
	no = [x for x in ds if flt(x.debit) > 0]
	co = [x for x in ds if flt(x.credit) > 0]
	if len(no) != 1 or len(co) != 1:
		return ButToan("", None, "", "", Decimal(0))  # người sửa tay trên Desk → coi như khác, lập lại
	return ButToan("", getdate(frappe.db.get_value("Journal Entry", ten, "posting_date")), no[0].account, co[0].account, d(no[0].debit))


def _huy(ten: str) -> None:
	je = frappe.get_doc("Journal Entry", ten)
	if je.docstatus == 1:
		je.flags.ignore_permissions = True
		je.cancel()


def _lap(doc, b: ButToan, thay: str | None, cd) -> str:
	je = frappe.new_doc("Journal Entry")
	je.update({"voucher_type": "Journal Entry", "naming_series": "BTC-.####", "company": cd.cong_ty, "posting_date": b.ngay, "npp_loai": LOAI[b.vai],
		"npp_phieu_chi": doc.name, "user_remark": doc.dien_giai or doc.name, "amended_from": thay})
	cc = frappe.get_cached_value("Company", cd.cong_ty, "cost_center")
	ngan_hang = frappe.get_cached_value("Account", b.co, "account_type") == "Bank"
	if ngan_hang:
		je.update({"cheque_no": doc.so_tham_chieu or doc.name, "cheque_date": b.ngay})
	je.append("accounts", {"account": b.no, "debit_in_account_currency": flt(b.tien), "cost_center": cc})
	je.append("accounts", {"account": b.co, "credit_in_account_currency": flt(b.tien), "cost_center": cc})
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	frappe.local.message_log = []
	return je.name


def dong_bo(doc) -> None:
	"""on_update: bút toán của phiếu khớp phiếu."""
	if doc.nguon_loai == KK.NGUON_KIEM_KE or doc.flags.get("npp_khong_but_toan"):
		return
	cp, pt, tien_tk, cd = _tk(doc)
	can = {b.vai: b for b in but_toan_can(d(doc.so_tien), getdate(doc.ngay_chi), bool(doc.da_tra), getdate(doc.tra_luc) if doc.tra_luc else None,
		cp, pt, tien_tk)}
	moi = {}
	for vai, truong in TRUONG.items():
		cu, b = doc.get(truong), can.get(vai)
		dang = _dang_ghi(cu)
		if b and dang and (dang.ngay, dang.no, dang.co, dang.tien) == (b.ngay, b.no, b.co, b.tien):
			continue
		if dang:
			_huy(cu)
		# tờ cuối cùng của phiếu ở vai này (đã huỷ) → amend giữ số; chưa từng có → số mới
		moi[truong] = _lap(doc, b, cu if cu and frappe.db.exists("Journal Entry", cu) else None, cd) if b else (cu if cu and not dang else None)
		if not b and dang:
			moi[truong] = cu  # giữ liên kết tới tờ đã huỷ: trả lại lần sau thì amend tiếp, không mở số mới
	doi = {k: v for k, v in moi.items() if v != doc.get(k)}
	if doi:
		doc.db_set(doi, update_modified=False)


def huy_het(doc) -> None:
	"""on_trash: huỷ bút toán (giữ làm vết — `npp_phieu_chi` vẫn trỏ về tên phiếu)."""
	for ten in frappe.get_all("Journal Entry", filters={"npp_phieu_chi": doc.name, "docstatus": 1}, pluck="name"):
		_huy(ten)
