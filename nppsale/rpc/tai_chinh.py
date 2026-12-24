"""Ba hàm TÀI CHÍNH của `/reports/finance`, Báo cáo tổng hợp (đặc tả báo cáo P6 §2.6–2.8): `finance_pnl` (mig 266), `finance_cash_flow` (mig 228),
`finance_balance_sheet` (mig 243). nppsale SECURITY INVOKER ⇒ mọi câu mang vế RLS BẢNG CỔNG của người gọi; `RETURNS TABLE` ⇒ list một dòng.

Giá vốn = SL × GIÁ NHẬP hiện tại (chủ nhà 10/12/2026 — nppsale.luat.gia_nhap), KHÔNG đọc sổ kho. Khác nppsale có chủ ý: số giá vốn / giá trị tồn là
null với người thiếu ô `inventory.cost` (nppsale chỉ che ở giao diện — ❓Q3); cấn trừ phiếu trả NCC (`offset`) ra hai dòng triệt tiêu ở
`payable_payments` nên không vào dòng tiền (❓Q4 — nppsale đếm cả vế trả)."""
from __future__ import annotations

from collections.abc import Iterable

import frappe

from nppsale.cong.dang_ky import NguCanh, lay
from nppsale.cong.ngu_canh import hien_tai, xem_gia_von
from nppsale.cong.sql import BoThamSo
from nppsale.luat import bao_cao as L
from nppsale.luat.gia_nhap import HangNhap, gia_von_cac_dong
from nppsale.luat.phieu_chi import NHOM
from nppsale.luat.so import d

from . import rpc
from .bao_cao import DK_HD, _can_nguon, _chay, _ky, _la_nv, _ngay, _so, _ve

NGUON = ("expenses", "expense_categories", "payable_payments", "payables")
COT_PNL = ("revenue", "order_count", "cogs", *(f"exp_{n}" for n in NHOM), "total_expenses", "revenue_gross", "returns_value", "returns_cogs")
COT_DONG_TIEN = ("cash_from_customers", "cash_to_suppliers", "cash_to_expenses")
COT_CAN_DOI = ("cash", "accounts_receivable", "inventory", "accounts_payable", "unpaid_expenses", "supplier_prepayments")
# cấn trừ không phải tiền vào két (mig 121)
KHONG_PHAI_TIEN = "COALESCE({m}, '') NOT IN ('return_credit', 'credit_applied')"


def _bang(ten: str, nc: NguCanh, bd: str, ts: BoThamSo) -> tuple[str, str]:
	"""(vế FROM của bảng cổng trên bí danh `bd`, vế RLS của người gọi)."""
	return f"{lay(ten).nguon} {bd}", _ve(ten, nc, bd, ts)


def _cot(bang: str, cot: str, bd: str) -> str:
	return lay(bang).cot_def(cot).sql.replace("{t}", bd)


def danh_muc_gia_nhap(hang: Iterable[str], nc: NguCanh | None = None) -> dict[str, HangNhap]:
	"""Danh mục tra giá nhập của các mặt hàng — đọc theo người gọi (`nc`): hàng / bảng giá nhập không thấy được thì như không có. `nc` None = đọc hết."""
	from nppsale.su_kien.san_pham import BANG_GIA_NHAP_SQL

	hang = sorted({h for h in hang if h})
	if not hang:
		return {}
	ts = BoThamSo()
	ve_sp = _ve("products", nc, "i", ts) if nc else "1=1"
	ve_gia = _ve("purchase_price_lists", nc, "g", ts) if nc else "1=1"
	tham = {**ts.gia_tri, "hang": tuple(hang)}
	ra = {ten: HangNhap(dv, d(gv)) for ten, dv, gv in frappe.db.sql(
		f"SELECT i.`name`, i.`stock_uom`, i.`valuation_rate` FROM `tabItem` i WHERE i.`name` IN %(hang)s AND {ve_sp}", tham)}
	for ten, dv, hs in frappe.db.sql("""SELECT u.`parent`, u.`uom`, u.`conversion_factor` FROM `tabUOM Conversion Detail` u
			WHERE u.`parenttype` = 'Item' AND u.`parent` IN %(hang)s""", tham):
		if ten in ra and dv != ra[ten].co_so:
			ra[ten].he_so[dv] = d(hs)
	for ten, dv, gia in frappe.db.sql(f"""SELECT g.`item_code`, g.`uom`, g.`price_list_rate` FROM `tabItem Price` g
			WHERE g.`price_list` = {BANG_GIA_NHAP_SQL} AND g.`item_code` IN %(hang)s AND {ve_gia} ORDER BY g.`uom`, g.`name`""", tham):
		if ten in ra:
			ra[ten].gia.append((dv or ra[ten].co_so, d(gia)))
	return ra


# ================================================================================================ finance_pnl
@rpc("finance_pnl", ghi=False)
def finance_pnl(p_from=None, p_to=None):
	"""Kết quả kinh doanh của kỳ: doanh thu thuần, số đơn, giá vốn thuần (bán − trả, theo giá nhập), chi phí theo nhóm (theo ngày chi)."""
	tu, den = _ngay(p_from), _ngay(p_to)
	_can_nguon("finance_pnl", *NGUON)
	return _chay(lambda: _pnl(tu, den), L.HET_GIO_NHANH)


def _pnl(tu, den) -> list[dict]:
	nc = hien_tai()
	ra = dict.fromkeys(COT_PNL, 0)
	if not xem_gia_von(nc):
		ra["cogs"] = ra["returns_cogs"] = None
	if not _la_nv(nc) or tu is None or den is None:
		return [ra]
	ts = BoThamSo()
	ve_hd, ve_pt = _ve("sales_invoices", nc, "si", ts), _ve("returns", nc, "r", ts)
	tu_cp, ve_cp = _bang("expenses", nc, "x", ts)
	ve_dm = _ve("expense_categories", nc, "dm", ts)
	tham = {**ts.gia_tri, "tu": tu, "den": den}
	dk_pt = f"r.`ngay_tru_doanh_so` BETWEEN %(tu)s AND %(den)s AND {ve_pt}"
	dt, don, tra = frappe.db.sql(f"""SELECT
		(SELECT COALESCE(SUM(si.`grand_total`), 0) FROM `tabSales Invoice` si WHERE {DK_HD} AND {ve_hd}),
		(SELECT COUNT(DISTINCT NULLIF(si.`npp_don_hang`, '')) FROM `tabSales Invoice` si WHERE {DK_HD} AND {ve_hd}),
		(SELECT COALESCE(SUM(r.`tien_tra`), 0) FROM `tabNPP Phieu Tra` r WHERE {dk_pt})""", tham)[0]
	ra.update({"revenue": _so(d(dt) - d(tra)), "order_count": int(don or 0), "revenue_gross": _so(dt), "returns_value": _so(tra)})
	if xem_gia_von(nc):
		c = {k: _cot("sales_invoice_lines", k, "ii") for k in ("product_id", "unit_name", "conversion_factor", "quantity", "is_exchange")}
		ban = frappe.db.sql(f"""SELECT {c['product_id']}, {c['unit_name']}, {c['conversion_factor']}, SUM({c['quantity']})
			FROM `tabSales Invoice Item` ii JOIN `tabSales Invoice` si ON si.`name` = ii.`parent`
			WHERE ii.`parenttype` = 'Sales Invoice' AND {DK_HD} AND {ve_hd} AND NOT IFNULL({c['is_exchange']}, 0) GROUP BY 1, 2, 3""", tham)
		c = {k: _cot("return_lines", k, "dt") for k in ("product_id", "unit_name", "quantity", "is_exchange")}
		tra_dong = [(h, dv, None, sl) for h, dv, sl in frappe.db.sql(f"""SELECT {c['product_id']}, {c['unit_name']}, SUM({c['quantity']})
			FROM `tabNPP Phieu Tra Dong` dt JOIN `tabNPP Phieu Tra` r ON r.`name` = dt.`parent`
			WHERE dt.`parenttype` = 'NPP Phieu Tra' AND {dk_pt} AND NOT IFNULL({c['is_exchange']}, 0) GROUP BY 1, 2""", tham)]
		dm = danh_muc_gia_nhap([x[0] for x in (*ban, *tra_dong)], nc)
		von_tra = gia_von_cac_dong(tra_dong, dm)
		ra.update({"cogs": _so(gia_von_cac_dong(ban, dm) - von_tra), "returns_cogs": _so(von_tra)})
	tong = d(0)
	for nhom, tien in frappe.db.sql(f"""SELECT COALESCE(dm.`nhom`, 'other'), SUM(x.`so_tien`) FROM {tu_cp}
			LEFT JOIN `tabNPP Danh Muc Chi Phi` dm ON dm.`name` = x.`danh_muc` AND {ve_dm}
			WHERE x.`ngay_chi` BETWEEN %(tu)s AND %(den)s AND {ve_cp} GROUP BY 1""", tham):
		ra[f"exp_{nhom}"] = _so(tien)
		tong += d(tien)
	ra["total_expenses"] = _so(tong)
	return [ra]


# ================================================================================================ finance_cash_flow
def _tien_khach(nc, ts: BoThamSo, dk: str) -> str:
	"""Câu con: Σ tiền THẬT khách trả (`payments` ⋈ `receivables` thấy được) — `dk` là vế trên giờ thu `{luc}`."""
	tu, ve = _bang("payments", nc, "p", ts)
	luc, tien, m = (_cot("payments", k, "p") for k in ("collected_at", "amount", "method"))
	return f"""(SELECT COALESCE(SUM({tien}), 0) FROM {tu} JOIN `tabNPP Cong No` cn ON cn.`name` = p.`cong_no`
		WHERE {dk.format(luc=luc)} AND {KHONG_PHAI_TIEN.format(m=m)} AND {ve} AND {_ve('receivables', nc, 'cn', ts)})"""


def _tien_ncc(nc, ts: BoThamSo, dk: str) -> str:
	tu, ve = _bang("payable_payments", nc, "pp", ts)
	return f"""(SELECT COALESCE(SUM(pp.`amount`), 0) FROM {tu} JOIN `tabNPP Cong No NCC` pa ON pa.`name` = pp.`payable_id`
		WHERE {dk.format(luc='pp.`paid_at`')} AND {ve} AND {_ve('payables', nc, 'pa', ts)})"""


@rpc("finance_cash_flow", ghi=False)
def finance_cash_flow(p_from=None, p_to=None):
	"""Dòng tiền của kỳ [từ 00:00, đến + 1 ngày 00:00) giờ VN: khách trả, trả NCC, chi phí ĐÃ trả (theo lúc trả)."""
	tu, den = _ngay(p_from), _ngay(p_to)
	_can_nguon("finance_cash_flow", *NGUON)
	return _chay(lambda: _dong_tien(tu, den), L.HET_GIO_NHANH)


def _dong_tien(tu, den) -> list[dict]:
	nc, ky = hien_tai(), _ky(tu, den)
	if not _la_nv(nc) or ky is None:
		return [dict.fromkeys(COT_DONG_TIEN, 0)]
	ts = BoThamSo()
	dk = "{luc} >= %(luc_tu)s AND {luc} < %(luc_den)s"
	tu_cp, ve_cp = _bang("expenses", nc, "x", ts)
	cau = f"""SELECT {_tien_khach(nc, ts, dk)}, {_tien_ncc(nc, ts, dk)},
		(SELECT COALESCE(SUM(x.`so_tien`), 0) FROM {tu_cp} WHERE x.`da_tra` = 1 AND {dk.format(luc='x.`tra_luc`')} AND {ve_cp})"""
	return [dict(zip(COT_DONG_TIEN, (_so(v) for v in frappe.db.sql(cau, {**ts.gia_tri, "luc_tu": ky[0], "luc_den": ky[1]})[0]), strict=True))]


# ================================================================================================ finance_balance_sheet
@rpc("finance_balance_sheet", ghi=False)
def finance_balance_sheet(p_as_of=None):
	"""Bảng cân đối kiểu nppsale: tiền LUỸ KẾ tới hết ngày `p_as_of`; phải thu / tồn kho / phải trả là số HIỆN TẠI (không theo ngày — như nppsale);
	nợ NCC ròng theo TỪNG NCC (dương = phải trả, âm = trả trước)."""
	ngay = _ngay(p_as_of)
	_can_nguon("finance_balance_sheet", *NGUON)
	return _chay(lambda: _can_doi(ngay), L.HET_GIO_NHANH)


def _can_doi(ngay) -> list[dict]:
	from nppsale.cong.bang.kho import NGUON_LO_CON_TON

	nc = hien_tai()
	ra = dict.fromkeys(COT_CAN_DOI, 0)
	xem = xem_gia_von(nc)
	if not xem:
		ra["inventory"] = None
	if not _la_nv(nc):
		return [ra]
	ts = BoThamSo()
	tham = {"ngay": ngay, "luc_den": L.moc_ky(ngay, ngay)[1] if ngay else None}  # NULL → mọi vế so ngày sai (0), như Postgres
	tu_cp, ve_cp = _bang("expenses", nc, "x", ts)
	dk = "{luc} < %(luc_den)s"
	cau = f"""SELECT {_tien_khach(nc, ts, dk)}, {_tien_ncc(nc, ts, dk)},
		(SELECT COALESCE(SUM(x.`so_tien`), 0) FROM {tu_cp} WHERE x.`da_tra` = 1 AND x.`ngay_chi` <= %(ngay)s AND {ve_cp}),
		(SELECT COALESCE(SUM(x.`so_tien`), 0) FROM {tu_cp} WHERE x.`da_tra` = 0 AND x.`ngay_chi` <= %(ngay)s AND {ve_cp}),
		(SELECT COALESCE(SUM(IFNULL(cn.`so_tien`, 0) - IFNULL(cn.`da_thu`, 0)), 0) FROM `tabNPP Cong No` cn
			WHERE cn.`trang_thai` <> 'paid' AND {_ve('receivables', nc, 'cn', ts)})"""
	thu, chi, cp_tra, cp_no, phai_thu = (d(v) for v in frappe.db.sql(cau, {**ts.gia_tri, **tham})[0])
	ts = BoThamSo()
	ve = _ve("payables", nc, "pa", ts)
	tra, truoc = frappe.db.sql(f"""SELECT COALESCE(SUM(GREATEST(n.`rong`, 0)), 0), COALESCE(SUM(GREATEST(-n.`rong`, 0)), 0) FROM
		(SELECT SUM(IFNULL(pa.`so_tien`, 0) - IFNULL(pa.`da_tra`, 0)) AS `rong` FROM `tabNPP Cong No NCC` pa
			WHERE pa.`trang_thai` <> 'paid' AND {ve} GROUP BY pa.`nha_cung_cap`) n""", ts.gia_tri)[0]
	ra.update({"cash": _so(thu - chi - cp_tra), "accounts_receivable": _so(phai_thu), "accounts_payable": _so(tra), "unpaid_expenses": _so(cp_no),
		"supplier_prepayments": _so(truoc)})
	if xem:
		ts = BoThamSo()
		ra["inventory"] = _so(frappe.db.sql(f"""SELECT COALESCE(SUM(x.`ton` * COALESCE(x.`gia_von`, 0)), 0) FROM {NGUON_LO_CON_TON} x
			WHERE COALESCE(x.`ton`, 0) > 0 AND {_ve('batches', nc, 'x', ts)}""", ts.gia_tri)[0][0])
	return [ra]
