"""Nhánh LƯU TRỮ của các bảng cổng (P8 — blueprint 02 §4.8, §7.1 điểm 2): chứng từ nppsale trước ngày cắt chuyển ở `NPP LS *`, đọc CHUNG với sổ thật qua đúng
tên bảng cũ — danh sách, chi tiết, link Zalo cũ (`id` = UUID cũ), "Giá bán gần nhất", "Hàng hay lấy", "Đặt lại đơn", báo cáo Đặt hàng chạy tiếp không sửa màn.

- Bảng có nhánh: sales_orders, sales_invoices, returns, cash_receipts, purchase_invoices, supplier_returns + bảng dòng của chúng; `v_hoa_don_con_lai`.
- Công nợ khách / NCC + tiền thu / chi, phiếu kho, chi phí cũng gộp, không đếm hai lần:
  · khoản ĐÃ tất toán đọc từ lưu trữ; khoản còn nợ đã sang sổ thật (tờ đầu kỳ) mang tên ở `cong_no_moi` → lưu trữ giấu dòng ấy, sổ thật hiện lại đủ số gốc
    (bản chiếu công nợ cộng `da_thu_truoc`), nối về hoá đơn / đơn / phiếu trả cũ; lần thu cũ (`payments`, `payable_payments`) trỏ sang khoản mới;
  · trả trước NCC chưa dùng: Payment Entry mang MÃ phiếu chi cũ → phiếu chi đọc từ lưu trữ, dòng tiền phần chưa dùng đọc từ sổ thật (`phieu_chi_moi`);
  · tồn đầu kỳ của công cụ nhập (`TDK-…`) không hiện thành phiếu kho — phiếu kho cũ đã kể đủ;
  · chi phí chưa trả chuyển thành phiếu chi thật, lưu trữ chỉ giữ khoản đã trả.
- Tên trường `NPP LS *` = cột nppsale 1–1 nên nhánh dựng từ chính bảng cổng: cột nào LS có thì `{t}.`cột``, không có thì NULL.
- Vế lọc = RLS của bảng gốc viết trên cột LS (đơn theo mig 262: NVBH chỉ đơn đứng tên mình).
- Chỉ đọc: mọi lời ghi chạm dòng lưu trữ → `LUU_TRU` (nppsale.cong.ghi, nppsale.cong.api.rpc gọi `chan_ghi`).
"""
from __future__ import annotations

import re
from dataclasses import replace

import frappe

from ..dang_ky import SO_DANG_KY, Bang, CotDef, NguCanh
from ..loi import NppLoi
from ._chung import co_cot, la_nv, org

VAN_PHONG_KHO = ("owner", "manager", "accountant", "warehouse")
VAN_PHONG = ("owner", "manager", "accountant")
CAU_LOI = "LUU_TRU: chứng từ trước ngày chuyển sổ chỉ để xem — không sửa, huỷ hay xuất được"
RE_UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)


# ------------------------------------------------------------------------------------------------ vế lọc (RLS bảng gốc trên cột LS)
def ve_don(nc: NguCanh, bd: str = "{t}"):
	if nc.bo_qua_rls:
		return None
	if not la_nv(nc):
		return False
	if nc.vai in VAN_PHONG_KHO:
		return (f"({bd}.`status` <> 'draft' OR {bd}.`sales_user_id` = %(u)s)", {"u": nc.user})
	return (f"{bd}.`sales_user_id` = %(u)s", {"u": nc.user})


def ve_hoa_don(nc: NguCanh, bd: str = "{t}"):
	if nc.bo_qua_rls or nc.vai in VAN_PHONG_KHO:
		return None
	if not la_nv(nc):
		return False
	return (f"({bd}.`sales_user_id` = %(u)s OR {bd}.`order_id` IN (SELECT lo.`name` FROM `tabNPP LS Don Hang` lo WHERE lo.`sales_user_id` = %(u)s))",
		{"u": nc.user})


def ve_phieu_tra(nc: NguCanh, bd: str = "{t}"):
	if nc.bo_qua_rls or nc.vai in VAN_PHONG_KHO:
		return None
	if nc.vai != "sales":
		return False
	return (f"({bd}.`requested_by` = %(u)s OR {bd}.`sales_user_id` = %(u)s"
		f" OR {bd}.`invoice_id` IN (SELECT li.`name` FROM `tabNPP LS Hoa Don` li WHERE li.`sales_user_id` = %(u)s)"
		f" OR {bd}.`order_id` IN (SELECT lo.`name` FROM `tabNPP LS Don Hang` lo WHERE lo.`sales_user_id` = %(u)s))", {"u": nc.user})


def ve_phieu_thu(nc: NguCanh, bd: str = "{t}"):
	if nc.bo_qua_rls or nc.vai in VAN_PHONG:
		return None
	if nc.vai in ("sales", "warehouse"):
		return (f"{bd}.`collected_by` = %(u)s", {"u": nc.user})
	return False


def ve_cong_no(nc: NguCanh, bd: str = "{t}"):
	if nc.bo_qua_rls or nc.vai in VAN_PHONG:
		return None
	if nc.vai == "sales":
		return (f"{bd}.`sales_user_id` = %(u)s", {"u": nc.user})
	return False


def ve_khoan_thu(nc: NguCanh, bd: str = "{t}"):
	"""payments: chủ / QL / KT mọi khoản; NVBH khoản của nợ + đơn đứng tên mình (như `_ve_khoan` của sổ thật)."""
	if nc.bo_qua_rls or nc.vai in VAN_PHONG:
		return None
	if nc.vai == "sales":
		return (f"{bd}.`receivable_id` IN (SELECT ln.`name` FROM `tabNPP LS Cong No` ln JOIN `tabNPP LS Don Hang` lo ON lo.`name` = ln.`order_id` "
			"WHERE ln.`sales_user_id` = %(u)s AND lo.`sales_user_id` = %(u)s)", {"u": nc.user})
	return False


def ve_mua(nc: NguCanh, bd: str = "{t}"):
	return None if nc.bo_qua_rls or nc.vai in VAN_PHONG_KHO else False


def ve_van_phong(nc: NguCanh, bd: str = "{t}"):
	return None if nc.bo_qua_rls or nc.vai in VAN_PHONG else False


def ve_moi_nv(nc: NguCanh, bd: str = "{t}"):
	return None if nc.bo_qua_rls or la_nv(nc) else False


def _theo_cha(ve, dt_cha: str, cot: str):
	def f(nc, bd="{t}"):
		v = ve(nc, "lc")
		if v is None or v is False:
			return v
		return (f"{bd}.`{cot}` IN (SELECT lc.`name` FROM `tab{dt_cha}` lc WHERE {v[0]})", v[1])

	return f


# bảng cổng → (DocType lưu trữ, vế lọc)
NHANH = {
	"sales_orders": ("NPP LS Don Hang", ve_don),
	"sales_order_lines": ("NPP LS Don Hang Dong", _theo_cha(ve_don, "NPP LS Don Hang", "order_id")),
	"sales_invoices": ("NPP LS Hoa Don", ve_hoa_don),
	"v_hoa_don_con_lai": ("NPP LS Hoa Don", ve_hoa_don),
	"sales_invoice_lines": ("NPP LS Hoa Don Dong", _theo_cha(ve_hoa_don, "NPP LS Hoa Don", "invoice_id")),
	"returns": ("NPP LS Phieu Tra", ve_phieu_tra),
	"return_lines": ("NPP LS Phieu Tra Dong", _theo_cha(ve_phieu_tra, "NPP LS Phieu Tra", "return_id")),
	"cash_receipts": ("NPP LS Phieu Thu", ve_phieu_thu),
	"cash_receipt_lines": ("NPP LS Phieu Thu Dong", _theo_cha(ve_phieu_thu, "NPP LS Phieu Thu", "receipt_id")),
	"purchase_invoices": ("NPP LS Phieu Nhap", ve_mua),
	"purchase_invoice_lines": ("NPP LS Phieu Nhap Dong", ve_mua),
	"supplier_returns": ("NPP LS Tra NCC", ve_moi_nv),
	"supplier_return_lines": ("NPP LS Tra NCC Dong", ve_moi_nv),
	"receivables": ("NPP LS Cong No", ve_cong_no),
	"payments": ("NPP LS Khoan Thu", ve_khoan_thu),
	"payables": ("NPP LS Cong No NCC", ve_van_phong),
	"payable_payments": ("NPP LS Khoan Chi NCC", ve_van_phong),
	"supplier_payments": ("NPP LS Phieu Chi NCC", ve_van_phong),
	"stock_entries": ("NPP LS Phieu Kho", ve_moi_nv),
	"stock_entry_lines": ("NPP LS Phieu Kho Dong", ve_moi_nv),
	"v_stock_movements": ("NPP LS Phieu Kho Dong", ve_moi_nv),
	"expenses": ("NPP LS Chi Phi", ve_van_phong),
}
# dòng lưu trữ bị giấu: phần đã chuyển sang sổ thật
GIAU = {"receivables": "`cong_no_moi`", "payables": "`cong_no_moi`", "payable_payments": "`phieu_chi_moi`"}
TIEN_TO_TON = "TDK-"  # phiếu tồn đầu kỳ của công cụ nhập (nppsale.chuyen_doi)
# SL cơ sở của dòng kho cũ (soLuongCoSoDongKho): cột mới trước, dòng cũ thì SL × hệ số chụp
SL_CO_SO = ("COALESCE(NULLIF({t}.`qty_in_base_uom`, 0), {t}.`quantity` * CASE WHEN {t}.`conversion_factor_snapshot` > 0 "
	"THEN {t}.`conversion_factor_snapshot` ELSE 1 END)")
# cột mà NULL của nppsale phải suy lại (Float / Currency của Frappe là NOT NULL)
RIENG = {
	"discount_pct": "NULLIF({t}.`discount_pct`, 0)", "gross_unit_price": "NULLIF({t}.`gross_unit_price`, 0)",
	("sales_order_lines", "vat_rate"): "CASE WHEN {t}.`vat_rate_theo_sp` = 1 THEN NULL ELSE {t}.`vat_rate` END",
	("purchase_invoices", "vat_override"): "CASE WHEN {t}.`co_vat_override` = 1 THEN {t}.`vat_override` END",
	("supplier_returns", "vat_override"): "CASE WHEN {t}.`co_vat_override` = 1 THEN {t}.`vat_override` END",
	("receivables", "status"): "'paid'", ("payables", "status"): "'paid'",  # còn nợ thì đã sang sổ thật
	("stock_entry_lines", "qty_in_base_uom"): SL_CO_SO,
}


def _sang(dt: str, cot: str) -> str:
	"""Khoản nợ cũ → id người dùng thấy: dòng sổ thật nếu đã chuyển sang, không thì chính nó."""
	return f"COALESCE((SELECT NULLIF(ln.`cong_no_moi`, '') FROM `tab{dt}` ln WHERE ln.`name` = {{t}}.`{cot}`), {{t}}.`{cot}`)"


for _b in ("payments", "cash_receipt_lines"):
	RIENG[(_b, "receivable_id")] = _sang("NPP LS Cong No", "receivable_id")
for _b, _k in (("payable_payments", "payable_id"), ("purchase_invoices", "payable_id"), ("supplier_returns", "payable_credit_id"),
		("supplier_payments", "prepay_payable_id")):
	RIENG[(_b, _k)] = _sang("NPP LS Cong No NCC", _k)


def con_lai(nc: NguCanh, bd: str = "{t}") -> str:
	"""`v_hoa_don_con_lai.con_lai` (mig 257, security_invoker) của HĐ lưu trữ: total − phiếu trả lưu trữ đã trừ mà người gọi thấy được."""
	v = ve_phieu_tra(nc, "lp")
	them = ""
	if v is False:
		them = " AND 1 = 0"
	elif v is not None:
		sql = v[0]
		for k, x in v[1].items():
			sql = sql.replace(f"%({k})s", frappe.db.escape(x))
		them = f" AND {sql}"
	return (f"({bd}.`total` - IFNULL((SELECT SUM(GREATEST(0, lp.`credit_note_amount`)) FROM `tabNPP LS Phieu Tra` lp WHERE lp.`invoice_id` = {bd}.`name` "
		"AND ((lp.`credit_with_invoice` = 1 AND lp.`status` IN ('submitted', 'completed')) OR (lp.`credit_with_invoice` = 0 AND lp.`status` = 'completed'))"
		f"{them}), 0))")


_DT_DAU = ("NPP LS Don Hang", "NPP LS Hoa Don", "NPP LS Phieu Nhap", "NPP LS Cong No", "NPP LS Cong No NCC", "NPP LS Phieu Kho", "NPP LS Chi Phi")


def co_du_lieu() -> bool:
	"""Site có chứng từ lưu trữ chưa (hỏi một lần mỗi request — lưu trữ chỉ đổi lúc chạy công cụ nhập)."""
	co = getattr(frappe.local, "_npp_co_luu_tru", None)
	if co is None:
		try:
			co = co_cot("NPP LS Hoa Don", "invoice_code") and bool(frappe.db.sql("SELECT " + " OR ".join(
				f"EXISTS (SELECT 1 FROM `tab{dt}`)" for dt in _DT_DAU))[0][0])
		except frappe.db.TableMissingError:
			co = False
		frappe.local._npp_co_luu_tru = co
	return co


def cot_ls(ten_bang: str, dt: str, cot: dict, nc: NguCanh) -> dict:
	ra = {}
	for k, cd in cot.items():
		if k == "id":
			e = "{t}.`name`"
		elif k == "org_id":
			ra[k] = org()
			continue
		elif k == "con_lai" and ten_bang == "v_hoa_don_con_lai":
			e = con_lai(nc)
		elif (ten_bang, k) in RIENG:
			e = RIENG[(ten_bang, k)]
		elif not co_cot(dt, k) or cd.sql == "NULL":  # cột không lưu, hoặc người gọi không được xem (`an_cot`)
			e = "NULL"
		else:
			e = RIENG.get(k) or "{t}.`" + k + "`"
		ra[k] = CotDef(e, cd.kieu)
	return ra


def _bien_dong(bang: Bang, nc: NguCanh) -> Bang:
	"""v_stock_movements của phiếu kho cũ đã ghi sổ: nhập +, xuất −, kiểm kê có dấu; chuyển kho tách hai dòng (nguồn −, đích +) như sổ kho lõi."""
	dong = ("SELECT d.*, e.`entry_code` AS `_ma`, e.`posted_at` AS `_luc`, e.`created_at` AS `_tao`, e.`type` AS `_loai`, e.`ref_order_ids` AS `_don`, "
		"{vung} AS `_vung`, {dau} AS `_dau`, {ten} AS `_ten` FROM `tabNPP LS Phieu Kho Dong` d JOIN `tabNPP LS Phieu Kho` e ON e.`name` = d.`entry_id` "
		"WHERE e.`status` = 'posted'{loc}")
	nguon = "(" + dong.format(vung="e.`warehouse_zone`", dau="CASE WHEN e.`type` IN ('export', 'transfer') THEN -1 ELSE 1 END", ten="d.`name`", loc="") \
		+ " UNION ALL " + dong.format(vung="e.`dest_warehouse_zone`", dau="1", ten="CONCAT(d.`name`, '::den')", loc=" AND e.`type` = 'transfer'") + ")"
	bieu = {"id": "{t}.`_ten`", "product_id": "{t}.`product_id`", "warehouse_zone": "{t}.`_vung`", "posted_at": "{t}.`_luc`", "created_at": "{t}.`_tao`",
		"entry_type": "{t}.`_loai`", "entry_status": "'posted'", "entry_code": "{t}.`_ma`", "entry_id": "{t}.`entry_id`",
		"transaction_uom": "COALESCE(NULLIF({t}.`transaction_uom`, ''), {t}.`unit_name`)", "qty_in_transaction_uom": "{t}.`quantity`",
		"qty_in_base_uom": SL_CO_SO, "conversion_factor": "{t}.`conversion_factor_snapshot`", "unit_cost": "{t}.`unit_cost`",
		"signed_qty_in_base_uom": "({t}.`_dau` * " + SL_CO_SO + ")", "ref_order_ids": "{t}.`_don`"}
	cot = {k: org() if k == "org_id" else CotDef("NULL" if cd.sql == "NULL" else bieu.get(k, "NULL"), cd.kieu) for k, cd in bang.cot.items()}
	return Bang(ten=bang.ten, nguon=nguon, cot=cot, khoa=bang.khoa, rls=ve_moi_nv)


def _so_that(bang: Bang, nc: NguCanh) -> Bang:
	"""Sổ thật khi site có lưu trữ: khoản nợ chuyển sang hiện số gốc và nối về chứng từ cũ; tờ đầu kỳ của công cụ nhập không hiện thành chứng từ mới."""
	cot, nguon, rls = dict(bang.cot), bang.nguon, bang.rls
	if bang.ten in ("receivables", "payables"):
		dt = NHANH[bang.ten][0]
		tu = f"FROM `tab{dt}` ln WHERE ln.`cong_no_moi` = {{t}}.`name`"
		for k in ("invoice_id", "order_id", "return_id", "stock_entry_id"):
			if k in cot:
				cot[k] = CotDef(f"CASE WHEN EXISTS (SELECT 1 {tu}) THEN (SELECT MAX(NULLIF(ln.`{k}`, '')) {tu}) ELSE {cot[k].sql} END", cot[k].kieu)
	elif bang.ten == "cash_receipt_lines":
		for k in ("invoice_id", "order_id"):
			tu = "FROM `tabNPP LS Cong No` ln WHERE ln.`cong_no_moi` = {t}.`cong_no` AND IFNULL({t}.`cong_no`, '') <> ''"
			cot[k] = CotDef(f"CASE WHEN EXISTS (SELECT 1 {tu}) THEN (SELECT MAX(NULLIF(ln.`{k}`, '')) {tu}) ELSE {cot[k].sql} END", cot[k].kieu)
	elif bang.ten == "payments" and nc.vai == "sales" and not nc.bo_qua_rls:
		goc = rls(nc)
		rls = lambda _nc: (f"({goc[0]} OR {{t}}.`cong_no` IN (SELECT ln.`cong_no_moi` FROM `tabNPP LS Cong No` ln JOIN `tabNPP Cong No` r "  # noqa: E731
			"ON r.`name` = ln.`cong_no_moi` JOIN `tabNPP LS Don Hang` lo ON lo.`name` = ln.`order_id` WHERE r.`nhan_vien` = %(u)s "
			"AND lo.`sales_user_id` = %(u)s))", goc[1])
	elif bang.ten == "payable_payments":
		cot["supplier_payment_id"] = CotDef("COALESCE((SELECT lp.`name` FROM `tabNPP LS Phieu Chi NCC` lp WHERE lp.`code` = {t}.`supplier_payment_id`), "
			"{t}.`supplier_payment_id`)", cot["supplier_payment_id"].kieu)
	elif bang.ten == "supplier_payments":
		nguon = f"(SELECT s0.* FROM {nguon} s0 WHERE s0.`name` NOT IN (SELECT lp.`code` FROM `tabNPP LS Phieu Chi NCC` lp WHERE lp.`code` IS NOT NULL))"
	elif bang.ten in ("stock_entries", "stock_entry_lines", "v_stock_movements"):
		k = {"stock_entries": "name", "stock_entry_lines": "phieu", "v_stock_movements": "ma"}[bang.ten]
		nguon = f"(SELECT s0.* FROM {nguon} s0 WHERE s0.`{k}` NOT LIKE '{TIEN_TO_TON}%%')"
	else:
		return bang
	return replace(bang, cot=cot, nguon=nguon, rls=rls)


def _nhanh(bang: Bang, nc: NguCanh) -> tuple[Bang, Bang] | None:
	if not co_du_lieu():
		return None
	dt, ve = NHANH[bang.ten]
	if bang.ten == "v_stock_movements":
		return _so_that(bang, nc), _bien_dong(bang, nc)
	nguon = f"`tab{dt}`"
	if bang.ten in GIAU:
		nguon = f"(SELECT * FROM {nguon} WHERE IFNULL({GIAU[bang.ten]}, '') = '')"
	return _so_that(bang, nc), Bang(ten=bang.ten, nguon=nguon, cot=cot_ls(bang.ten, dt, bang.cot, nc), khoa=bang.khoa, rls=ve)


def gan() -> None:
	for ten in NHANH:
		if ten in SO_DANG_KY:
			SO_DANG_KY[ten].luu_tru = _nhanh


# ------------------------------------------------------------------------------------------------ chặn ghi
_DT_CO_ID = tuple(dict.fromkeys(dt for dt, _ in NHANH.values()))


def la_luu_tru(ids) -> bool:
	"""Có id nào là chứng từ / dòng lưu trữ không (id cũ luôn là UUID — mã chứng từ mới không bao giờ khớp nên không hỏi sổ)."""
	ds = tuple({x for x in ids if isinstance(x, str) and RE_UUID.fullmatch(x)})
	if not ds or not co_du_lieu():
		return False
	return any(frappe.db.sql(f"SELECT 1 FROM `tab{dt}` WHERE `name` IN %(d)s LIMIT 1", {"d": ds}) for dt in _DT_CO_ID)


def _id_trong(x, sau: int = 0):
	if isinstance(x, str):
		yield x
	elif sau < 4 and isinstance(x, dict):
		for v in x.values():
			yield from _id_trong(v, sau + 1)
	elif sau < 4 and isinstance(x, (list, tuple)):
		for v in x:
			yield from _id_trong(v, sau + 1)


def chan_ghi(tham_so, them: str = "") -> None:
	"""Tham số của một lời ghi nhắc tới chứng từ lưu trữ → `LUU_TRU` (câu rõ hơn "không tìm thấy" của từng RPC)."""
	if la_luu_tru(_id_trong(tham_so)):
		raise NppLoi(CAU_LOI + them)
