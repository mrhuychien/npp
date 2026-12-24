"""Số dư đầu kỳ: nợ khách, dư có, nợ NCC, trả trước NCC, chi phí chưa trả, tồn theo lô, dãy số.

Mỗi khoản CÒN NỢ của sổ cũ thành một tờ mở đầu (`is_opening`, đối ứng TK tạm đầu kỳ) mang MÃ chứng từ cũ, số = phần còn lại; dòng lưu trữ ghi `cong_no_moi` để
cổng hiện một khoản duy nhất với số gốc (`da_thu_truoc` = phần đã thu trước ngày chuyển). Khoản đã xong chỉ nằm ở lưu trữ."""
from __future__ import annotations

import re
from collections import Counter

import frappe
from frappe.utils import cint, flt

from nppsale.cong.dang_ky import SO_DANG_KY

from .bo import Bo, so
from .danh_muc import NC

TIEN_TO_TON = "TDK-"
DONG_MOI_PHIEU = 100
DAY_SO = (("DH-", "sales_orders", "order_code"), ("HD-", "sales_invoices", "invoice_code"), ("PT-", "returns", "return_code"),
	("PN-", "purchase_invoices", "receipt_code"),
	("PTNCC-", "supplier_returns", "return_code"), ("PCNCC-", "supplier_payments", "code"))


def con_lai(x: dict):
	return so(x["amount"]) - so(x["paid"])


def con_no(x: dict) -> bool:
	return x["status"] != "paid" and abs(con_lai(x)) >= so("0.01")


def nam_tai_chinh(bo: Bo, ngay) -> None:
	"""Lõi chỉ ghi sổ vào ngày có năm tài chính — tờ đầu kỳ giữ ngày chứng từ gốc."""
	nam = {int(str(x["created_at"])[:4]) for b in ("receivables", "payables", "expenses", "supplier_payments") for x in bo(b) if x.get("created_at")}
	nam |= {int(str(x["invoice_date"])[:4]) for x in bo("sales_invoices")} | {int(str(x["expense_date"])[:4]) for x in bo("expenses")}
	nam |= {int(str(x["paid_date"])[:4]) for x in bo("supplier_payments") if x.get("paid_date")} | {int(str(ngay)[:4])}
	for n in range(min(nam), max(nam) + 1):
		if not frappe.db.sql("SELECT 1 FROM `tabFiscal Year` WHERE %s BETWEEN `year_start_date` AND `year_end_date`", f"{n}-06-30"):
			frappe.get_doc({"doctype": "Fiscal Year", "year": str(n), "year_start_date": f"{n}-01-01", "year_end_date": f"{n}-12-31"}).insert(ignore_permissions=True)
	frappe.clear_cache()


def _ten_trong(dt: str, ten: str | None) -> str | None:
	"""Mã cũ dùng làm tên tờ; đã có tờ mang mã ấy (sổ cũ trùng mã) thì thêm đuôi."""
	if not ten:
		return None
	goc, i = ten, 1
	while frappe.db.exists(dt, ten):
		i += 1
		ten = f"{goc}~{i}"
	return ten


def no_khach(bo: Bo) -> int:
	from nppsale.rpc.no_dau_ky import _ghi_so, _lap_dk
	from nppsale.su_kien.cong_no import chieu_hoa_don
	from nppsale.thiet_lap.ban_hang import cai_dat_ban

	cd, n = cai_dat_ban(), 0
	hd, don, tra = bo.theo_id("sales_invoices"), bo.theo_id("sales_orders"), bo.theo_id("returns")
	for x in sorted(filter(con_no, bo("receivables")), key=lambda x: (x["created_at"], x["id"])):
		goc = hd.get(x.get("invoice_id")) or {}
		ma = goc.get("invoice_code") or (tra.get(x.get("return_id")) or {}).get("return_code") or (don.get(x.get("order_id")) or {}).get("order_code")
		luc, dau_ky = bo.gio(x["created_at"]), bool(x["opening_balance"])
		nv = bo.id.get(x.get("sales_user_id"))
		giu = frappe._dict(nv=nv, ve_npp=bo.gio(x.get("ve_npp_luc")), giao=bo.id.get(x.get("giao_tu_nv")))
		ten = _lap_dk(bo.id[x["customer_id"]], con_lai(x), x.get("due_date"), x.get("note"), bo.id.get(goc.get("sales_user_id")) or nv, giu,
			x["status"] == "overdue", cd, posting=goc.get("invoice_date") or luc.date(), ten=None if dau_ky else _ten_trong("Sales Invoice", ma))
		_ghi_so(ten)
		frappe.db.set_value("Sales Invoice", ten, "creation", luc, update_modified=False)
		dong = chieu_hoa_don(ten)
		frappe.db.set_value("NPP Cong No", dong, "creation", luc, update_modified=False)
		frappe.db.set_value("NPP LS Cong No", x["id"], {"cong_no_moi": dong, "da_thu_truoc": x["paid"]}, update_modified=False)
		chieu_hoa_don(ten)  # lần nữa: số gốc = còn lại + đã thu trước
		n += 1
	return n


def no_ncc(bo: Bo) -> int:
	from nppsale.rpc.cong_no_ncc import _ghi_so, lap_no, lap_pe
	from nppsale.su_kien import cong_no_ncc as N
	from nppsale.thiet_lap.kho_mua import cai_dat_kho

	cd, n = cai_dat_kho(), 0
	chi = {x["prepay_payable_id"]: x for x in bo("supplier_payments") if x.get("prepay_payable_id")}
	ngay_nhap = {x["payable_id"]: x["invoice_date"] for x in bo("purchase_invoices") if x.get("payable_id")}
	ngay_nhap.update({x["payable_credit_id"]: x["return_date"] for x in bo("supplier_returns") if x.get("payable_credit_id")})
	for x in sorted(filter(con_no, bo("payables")), key=lambda x: (x["created_at"], x["id"])):
		ncc, luc, dau_ky = bo.id[x["supplier_id"]], bo.gio(x["created_at"]), bool(x["opening_balance"])
		pc = chi.get(x["id"])
		if pc and con_lai(x) < 0:
			_tra_truoc(bo, pc, x, ncc, cd, lap_pe)
			dong = frappe.db.get_value(N.DT, {"phieu_chi": pc["code"]}, "name")
			truoc = 0
		else:
			ten = lap_no("dau_ky" if dau_ky else "lap_tay", ncc, con_lai(x), x.get("invoice_number"), x.get("due_date"), x.get("notes") or "", x["status"] == "overdue",
				None, cd, posting=ngay_nhap.get(x["id"]) or luc.date(), luc=luc, chuyen_so=True)
			_ghi_so(ten)
			dong = frappe.db.get_value(N.DT, {"khoa_nguon": f"Purchase Invoice:{ten}"}, "name")
			truoc = x["paid"]
		frappe.db.set_value("NPP LS Cong No NCC", x["id"], {"cong_no_moi": dong, "da_thu_truoc": truoc}, update_modified=False)
		if truoc:
			N.chieu_phieu_nhap(ten)
		n += 1
	return n


def _tra_truoc(bo: Bo, pc: dict, x: dict, ncc: str, cd, lap_pe) -> None:
	"""Tiền trả trước NCC chưa dùng: phiếu chi mang mã cũ với phần còn lại. Tiền đã ra khỏi quỹ TRƯỚC ngày chuyển nên bù lại quỹ bằng bút toán đầu kỳ —
	số dư quỹ đầu kỳ kế toán nhập là số sau khi đã chi."""
	from nppsale.su_kien.cong_no_ncc import chieu_tra_truoc

	tien, luc = -con_lai(x), bo.gio(pc["created_at"])
	ten = lap_pe("phieu_chi_ncc", ncc, tien, pc["paid_date"], pc.get("method") or "cash", [], pc.get("notes"), None, cd, ten=pc["code"])
	pe = frappe.db.get_value("Payment Entry", ten, ["paid_from", "company", "posting_date"], as_dict=True)
	cc = frappe.get_cached_value("Company", pe.company, "cost_center")
	loai_tk = frappe.get_cached_value("Account", pe.paid_from, "account_type")
	je = frappe.get_doc({"doctype": "Journal Entry", "voucher_type": "Opening Entry", "is_opening": "Yes", "company": pe.company, "posting_date": pe.posting_date,
		"cheque_no": ten if loai_tk == "Bank" else None, "cheque_date": pe.posting_date if loai_tk == "Bank" else None, "user_remark": f"Bù quỹ phần trả trước đã chi — {ten}",
		"accounts": [{"account": pe.paid_from, "debit_in_account_currency": flt(tien), "cost_center": cc},
			{"account": cd.tk_tam_dau_ky, "credit_in_account_currency": flt(tien), "cost_center": cc}]})
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	frappe.db.set_value("Payment Entry", ten, {"creation": luc, "owner": bo.id.get(pc.get("created_by"), "Administrator")}, update_modified=False)
	chieu_tra_truoc(ten)
	frappe.db.sql("UPDATE `tabNPP LS Khoan Chi NCC` SET `phieu_chi_moi` = %s WHERE `payable_id` = %s", (ten, x["id"]))


def chi_phi(bo: Bo) -> int:
	"""Chi phí CHƯA trả thành phiếu chi thật (còn phải bấm trả ở app mới); đã trả nằm ở lưu trữ."""
	n = 0
	for x in sorted((x for x in bo("expenses") if not x.get("is_paid")), key=lambda x: (x["created_at"], x["id"])):
		g = {k: x.get(k) for k in ("category_id", "expense_date", "amount", "description", "reference_code", "payment_method") if x.get(k) is not None}
		ten = SO_DANG_KY["expenses"].ghi.them([{**g, "is_paid": False}], NC)[0]
		frappe.db.set_value("NPP Phieu Chi", ten, {"creation": bo.gio(x["created_at"]), "owner": bo.id.get(x.get("created_by"), "Administrator"),
			"nguon_loai": x.get("source_type")}, update_modified=False)
		n += 1
	return n


def ton_kho(bo: Bo, ngay) -> int:
	"""Lập MỌI lô theo thứ tự nhập (FIFO xếp theo đó), rồi phiếu tồn đầu kỳ `TDK-…` cho lô còn hàng: đúng mã lô, hạn, giá vốn, vùng kho."""
	from nppsale.luat.kho_tay import HAN_KHONG
	from nppsale.luat.tim import khoa_tim_ds
	from nppsale.rpc.goi_lo import gan_goi_lo, kho_cua_vung, lap_goi_lo
	from nppsale.thiet_lap.kho_mua import cai_dat_kho

	cd, con = cai_dat_kho(), []
	for x in sorted(bo("batches"), key=lambda x: (x.get("received_at") or x["created_at"], x["created_at"], x["id"])):
		hang, kho = bo.id[x["product_id"]], kho_cua_vung(x["warehouse_zone"], cd)
		han = None if str(x.get("expires_at") or HAN_KHONG)[:10] == HAN_KHONG else x["expires_at"]
		luc = bo.gio(x.get("received_at") or x["created_at"])
		b = frappe.get_doc({"doctype": "Batch", "batch_id": x["batch_code"], "item": hang, "manufacturing_date": x.get("manufactured_at"), "expiry_date": han,
			"npp_vi_tri": x.get("location"), "npp_ngay_nhap": luc, "npp_kho_tao": kho, "npp_gia_von_lo_rong": float(so(x.get("unit_cost"))),
			"npp_tim_kd": khoa_tim_ds(x["batch_code"])}).insert(ignore_permissions=True)
		bo.id[x["id"]] = b.name
		frappe.db.set_value("Batch", b.name, {"manufacturing_date": x.get("manufactured_at"), "creation": luc}, update_modified=False)
		if so(x["qty_on_hand"]) > 0:
			con.append((b.name, hang, kho, so(x["qty_on_hand"]), so(x.get("unit_cost")), x["status"]))
	for i in range(0, len(con), DONG_MOI_PHIEU):
		se = frappe.new_doc("Stock Entry")
		se.update({"stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": cd.cong_ty, "posting_date": ngay, "posting_time": "00:00:01",
			"set_posting_time": 1, "npp_loai": "ton_dau_ky", "is_opening": "Yes", "npp_ghi_chu": "Tồn đầu kỳ chuyển từ sổ cũ"})
		for lo, hang, kho, sl, gia, _tt in con[i:i + DONG_MOI_PHIEU]:
			dv = frappe.get_cached_value("Item", hang, "stock_uom")
			r = se.append("items", {"item_code": hang, "qty": float(sl), "uom": dv, "conversion_factor": 1, "t_warehouse": kho, "basic_rate": float(gia),
				"set_basic_rate_manually": 1, "allow_zero_valuation_rate": 1 if gia == 0 else 0, "expense_account": cd.tk_tam_dau_ky})
			gan_goi_lo(r, lap_goi_lo("Inward", "Stock Entry", hang, kho, {lo: sl}, ngay, "00:00:01", cd.cong_ty))
		se.flags.ignore_permissions = True
		se.insert(set_name=f"{TIEN_TO_TON}{i // DONG_MOI_PHIEU + 1:04d}")
		se.submit()
		frappe.local.message_log = []
	for lo, *_x, tt in con:
		if tt != "available":
			frappe.db.set_value("Batch", lo, "disabled", 1, update_modified=False)
	return len(con)


def day_so(bo: Bo) -> dict[str, int]:
	"""Số chứng từ mới chạy tiếp sau số lớn nhất của sổ cũ — không bao giờ có hai tờ cùng mã."""
	cao: Counter = Counter()
	for tt, bang, cot in DAY_SO:
		for x in bo(bang):
			m = re.match(rf"{tt}(\d{{1,9}})(?:-\d+)?$", x.get(cot) or "")
			if m:
				cao[tt] = max(cao[tt], int(m[1]))
	for tt, n in cao.items():
		cu = frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = %s", tt)
		if not cu:
			frappe.db.sql("INSERT INTO `tabSeries` (`name`, `current`) VALUES (%s, %s)", (tt, n))
		elif cint(cu[0][0]) < n:
			frappe.db.sql("UPDATE `tabSeries` SET `current` = %s WHERE `name` = %s", (n, tt))
	return dict(cao)


def nhap(bo: Bo, ngay) -> dict:
	nam_tai_chinh(bo, ngay)
	ra = {"no_khach": no_khach(bo), "no_ncc": no_ncc(bo), "chi_phi_chua_tra": chi_phi(bo), "lo_con_hang": ton_kho(bo, ngay)}
	return {**ra, "day_so": day_so(bo)}
