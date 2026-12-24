"""Nhánh LƯU TRỮ của các bảng cổng (P8 — blueprint 02 §4.8, §7.1 điểm 2): chứng từ nppsale trước ngày cắt chuyển ở `NPP LS *`, đọc CHUNG với sổ thật qua đúng
tên bảng cũ — danh sách, chi tiết, link Zalo cũ (`id` = UUID cũ), "Giá bán gần nhất", "Hàng hay lấy", "Đặt lại đơn", báo cáo Đặt hàng chạy tiếp không sửa màn.

- Bảng có nhánh: sales_orders, sales_invoices, returns, cash_receipts, purchase_invoices, supplier_returns + bảng dòng của chúng; `v_hoa_don_con_lai`.
  Công nợ, khoản thu, phiếu kho, chi phí KHÔNG gộp ở cổng: nợ còn lại đã là tờ đầu kỳ, tồn đã là phiếu nhập đầu kỳ — gộp là đếm hai lần; phần cũ của chúng
  chỉ cho báo cáo (nppsale.rpc.bao_cao, tai_chinh).
- Tên trường `NPP LS *` = cột nppsale 1–1 nên nhánh dựng từ chính bảng cổng: cột nào LS có thì `{t}.`cột``, không có thì NULL.
- Vế lọc = RLS của bảng gốc viết trên cột LS (đơn theo mig 262: NVBH chỉ đơn đứng tên mình).
- Chỉ đọc: mọi lời ghi chạm dòng lưu trữ → `LUU_TRU` (nppsale.cong.ghi, nppsale.cong.api.rpc gọi `chan_ghi`).
"""
from __future__ import annotations

import re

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
}
# cột mà NULL của nppsale phải suy lại (Float / Currency của Frappe là NOT NULL)
RIENG = {
	"discount_pct": "NULLIF({t}.`discount_pct`, 0)", "gross_unit_price": "NULLIF({t}.`gross_unit_price`, 0)",
	("sales_order_lines", "vat_rate"): "CASE WHEN {t}.`vat_rate_theo_sp` = 1 THEN NULL ELSE {t}.`vat_rate` END",
	("purchase_invoices", "vat_override"): "CASE WHEN {t}.`co_vat_override` = 1 THEN {t}.`vat_override` END",
	("supplier_returns", "vat_override"): "CASE WHEN {t}.`co_vat_override` = 1 THEN {t}.`vat_override` END",
}
# khoản nợ / phiếu kho cũ không có dòng tương ứng ở bảng cổng → không trỏ (dòng nợ đầu kỳ mới có id khác)
BO = {"payable_id", "payable_credit_id", "receivable_id", "payment_id"}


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


def co_du_lieu() -> bool:
	"""Site có chứng từ lưu trữ chưa (hỏi một lần mỗi request — lưu trữ chỉ đổi lúc chạy công cụ nhập)."""
	co = getattr(frappe.local, "_npp_co_luu_tru", None)
	if co is None:
		try:
			co = co_cot("NPP LS Hoa Don", "invoice_code") and bool(frappe.db.sql("SELECT EXISTS (SELECT 1 FROM `tabNPP LS Don Hang`) "
				"OR EXISTS (SELECT 1 FROM `tabNPP LS Hoa Don`) OR EXISTS (SELECT 1 FROM `tabNPP LS Phieu Nhap`)")[0][0])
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
		elif k in BO or not co_cot(dt, k):
			e = "NULL"
		else:
			e = RIENG.get((ten_bang, k)) or (RIENG.get(k) if k in RIENG else "{t}.`" + k + "`")
		ra[k] = CotDef(e, cd.kieu)
	return ra


def _nhanh(bang: Bang, nc: NguCanh) -> Bang | None:
	if not co_du_lieu():
		return None
	dt, ve = NHANH[bang.ten]
	return Bang(ten=bang.ten, nguon=f"`tab{dt}`", cot=cot_ls(bang.ten, dt, bang.cot, nc), khoa=bang.khoa, rls=ve)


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


def chan_ghi(tham_so) -> None:
	"""Tham số của một lời ghi nhắc tới chứng từ lưu trữ → `LUU_TRU` (câu rõ hơn "không tìm thấy" của từng RPC)."""
	if la_luu_tru(_id_trong(tham_so)):
		raise NppLoi(CAU_LOI)
