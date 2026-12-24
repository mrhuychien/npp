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
from .bao_cao import HD_TRONG_KY, TRA_TRONG_KY, _can_nguon, _chay, _hoi, _ky, _la_nv, _ngay, _so, _ve

NGUON = ("expenses", "expense_categories", "payable_payments", "payables")
COT_PNL = ("revenue", "order_count", "cogs", *(f"exp_{n}" for n in NHOM), "total_expenses", "revenue_gross", "returns_value", "returns_cogs")
COT_DONG_TIEN = ("cash_from_customers", "cash_to_suppliers", "cash_to_expenses")
COT_CAN_DOI = ("cash", "accounts_receivable", "inventory", "accounts_payable", "unpaid_expenses", "supplier_prepayments")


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
	tham = {"tu": tu, "den": den}
	dt, don = d(0), 0
	for tien, n in _hoi(f"SELECT SUM(si.[total]), COUNT(DISTINCT NULLIF(si.[order_id], '')) FROM <sales_invoices si> WHERE {HD_TRONG_KY} AND <ve si>", nc, tham):
		dt, don = dt + d(tien), don + n
	tra = _tong(f"SELECT SUM(r.[credit_note_amount]) FROM <returns r> WHERE {TRA_TRONG_KY} AND <ve r>", nc, tham)
	ra.update({"revenue": _so(dt - tra), "order_count": int(don), "revenue_gross": _so(dt), "returns_value": _so(tra)})
	if xem_gia_von(nc):
		ban = _hoi(f"""SELECT ii.[product_id], ii.[unit_name], ii.[conversion_factor], SUM(ii.[quantity])
			FROM <sales_invoice_lines ii> JOIN <sales_invoices si> ON si.[id] = ii.[invoice_id]
			WHERE {HD_TRONG_KY} AND <ve si> AND NOT IFNULL(ii.[is_exchange], 0) GROUP BY 1, 2, 3""", nc, tham)
		tra_dong = [(h, dv, None, sl) for h, dv, sl in _hoi(f"""SELECT dt.[product_id], dt.[unit_name], SUM(dt.[quantity])
			FROM <return_lines dt> JOIN <returns r> ON r.[id] = dt.[return_id]
			WHERE {TRA_TRONG_KY} AND <ve r> AND NOT IFNULL(dt.[is_exchange], 0) GROUP BY 1, 2""", nc, tham)]
		dm = danh_muc_gia_nhap([x[0] for x in (*ban, *tra_dong)], nc)
		von_tra = gia_von_cac_dong(tra_dong, dm)
		ra.update({"cogs": _so(gia_von_cac_dong(ban, dm) - von_tra), "returns_cogs": _so(von_tra)})
	chi = dict.fromkeys(NHOM, d(0))
	for nhom, tien in _hoi("""SELECT COALESCE(dm.[bucket], 'other'), SUM(x.[amount]) FROM <expenses x>
			LEFT JOIN <expense_categories dm> ON dm.[id] = x.[category_id] AND <ve dm>
			WHERE x.[expense_date] BETWEEN %(tu)s AND %(den)s AND <ve x> GROUP BY 1""", nc, tham):
		chi[nhom] += d(tien)
	ra.update({f"exp_{n}": _so(v) for n, v in chi.items()})
	tong = sum(chi.values(), d(0))
	ra["total_expenses"] = _so(tong)
	return [ra]


# ================================================================================================ finance_cash_flow
# vế trên lúc tiền vào / ra (`{luc}`) do nơi gọi đặt. Không nối bảng công nợ: vế lọc của `payments` / `payable_payments` đã buộc khoản nợ người gọi thấy được
TIEN_KHACH = "SELECT SUM(p.[amount]) FROM <payments p> WHERE {dk} AND COALESCE(p.[method], '') NOT IN ('return_credit', 'credit_applied') AND <ve p>"
TIEN_NCC = "SELECT SUM(pp.[amount]) FROM <payable_payments pp> WHERE {dk} AND pp.[payable_id] IS NOT NULL AND <ve pp>"
CHI_PHI = "SELECT SUM(x.[amount]) FROM <expenses x> WHERE {dk} AND <ve x>"


def _tong(mau: str, nc, tham: dict):
	return sum((d(r[0]) for r in _hoi(mau, nc, tham)), d(0))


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
	dk, tham = "{luc} >= %(luc_tu)s AND {luc} < %(luc_den)s", {"luc_tu": ky[0], "luc_den": ky[1]}
	return [{"cash_from_customers": _so(_tong(TIEN_KHACH.format(dk=dk.format(luc="p.[collected_at]")), nc, tham)),
		"cash_to_suppliers": _so(_tong(TIEN_NCC.format(dk=dk.format(luc="pp.[paid_at]")), nc, tham)),
		"cash_to_expenses": _so(_tong(CHI_PHI.format(dk="x.[is_paid] = 1 AND " + dk.format(luc="x.[paid_at]")), nc, tham))}]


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
	tham = {"ngay": ngay, "luc_den": L.moc_ky(ngay, ngay)[1] if ngay else None}  # NULL → mọi vế so ngày sai (0), như Postgres
	thu = _tong(TIEN_KHACH.format(dk="p.[collected_at] < %(luc_den)s"), nc, tham)
	chi = _tong(TIEN_NCC.format(dk="pp.[paid_at] < %(luc_den)s"), nc, tham)
	cp_tra, cp_no = (_tong(CHI_PHI.format(dk=f"x.[is_paid] = {v} AND x.[expense_date] <= %(ngay)s"), nc, tham) for v in (1, 0))
	ts = BoThamSo()
	phai_thu = d(frappe.db.sql(f"""SELECT SUM(IFNULL(cn.`so_tien`, 0) - IFNULL(cn.`da_thu`, 0)) FROM `tabNPP Cong No` cn
		WHERE cn.`trang_thai` <> 'paid' AND {_ve('receivables', nc, 'cn', ts)}""", ts.gia_tri)[0][0])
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
