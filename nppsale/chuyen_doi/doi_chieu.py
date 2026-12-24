"""Đối chiếu sổ cũ (tệp xuất) với site sau khi nhập: từng bảng lưu trữ, từng khách, từng NCC, từng lô, từng tháng, sổ cái, liên kết mồ côi.
Trả danh sách câu LỆCH — rỗng là khớp."""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from decimal import Decimal

import frappe

from .bo import Bo, so as D
from .luu_tru import LS, mo_coi

SAI_SO = Decimal("0.01")
TONG = {"sales_orders": ("total",), "sales_order_lines": ("quantity", "line_total"), "sales_invoices": ("total",), "sales_invoice_lines": ("quantity", "line_total"),
	"returns": ("credit_note_amount",), "return_lines": ("quantity", "line_total"), "receivables": ("amount", "paid"), "payments": ("amount",),
	"cash_receipts": ("submitted_amount",), "cash_receipt_lines": ("amount",), "purchase_invoices": ("total",), "purchase_invoice_lines": ("quantity", "line_total"),
	"supplier_returns": ("total",), "supplier_return_lines": ("quantity", "line_total"), "payables": ("amount", "paid"), "payable_payments": ("amount",),
	"supplier_payments": ("amount",), "stock_entry_lines": ("quantity",), "expenses": ("amount",)}


def _so_bang(ten: str, cu: dict, moi: dict, ra: list, toi_da: int = 20) -> None:
	lech = [(k, D(cu.get(k)), D(moi.get(k))) for k in sorted(set(cu) | set(moi), key=str) if abs(D(cu.get(k)) - D(moi.get(k))) > SAI_SO]
	ra += [f"{ten} {k}: sổ cũ {a:f}, site {b:f}" for k, a, b in lech[:toi_da]]
	if len(lech) > toi_da:
		ra.append(f"{ten}: còn {len(lech) - toi_da} dòng lệch nữa")


def nap_id(bo: Bo) -> None:
	"""Dựng lại bảng id cũ → tên mới từ dấu `npp_id_cu` / `id_cu` (khi chạy đối chiếu ở lượt khác lượt nhập)."""
	for dt, cot in (("Customer", "npp_id_cu"), ("Supplier", "npp_id_cu"), ("Item", "npp_id_cu"), ("Customer Group", "npp_id_cu"), ("NPP Nhan Vien", "id_cu")):
		if frappe.get_meta(dt).has_field(cot):
			bo.id.update({a: b for a, b in frappe.db.sql(f"SELECT `{cot}`, `name` FROM `tab{dt}` WHERE IFNULL(`{cot}`, '') <> ''")})
	bo.id.update({x["id"]: x["name"].strip() for x in bo("customer_groups")})
	bo.id.update({x["id"]: f"KL-{x['month'][:7]}" for x in bo("payroll_runs")})


def so(bo: Bo) -> list[str]:
	ra: list[str] = []
	bo.doc_het()
	ra += [f"chữ ký: {x}" for x in bo.lech_chu_ky]
	_danh_muc(bo, ra)
	_luu_tru(bo, ra)
	_no(bo, ra)
	_ton(bo, ra)
	_doanh_thu(bo, ra)
	ra += [f"liên kết mồ côi {k}: {n} dòng" for k, n in mo_coi().items()]
	return ra


def _danh_muc(bo: Bo, ra: list) -> None:
	for bang, dt in (("users", "NPP Nhan Vien"), ("customers", "Customer"), ("suppliers", "Supplier"), ("products", "Item"), ("batches", "Batch"),
			("customer_assignments", "NPP Phan Cong Khach"), ("customer_photos", "NPP Anh Diem Ban")):
		a, b = len(bo(bang)), frappe.db.count(dt)
		if a != b:
			ra.append(f"{dt}: sổ cũ {a}, site {b}")


def _luu_tru(bo: Bo, ra: list) -> None:
	for bang, dt in LS.items():
		ds = [x for x in bo(bang) if bang != "expenses" or x.get("is_paid")]
		cot = TONG.get(bang, ())
		x = frappe.db.sql(f"SELECT COUNT(*){''.join(f', IFNULL(SUM(`{c}`), 0)' for c in cot)} FROM `tab{dt}`")[0]
		if x[0] != len(ds):
			ra.append(f"{dt}: sổ cũ {len(ds)} dòng, site {x[0]}")
		_so_bang(dt, {c: sum((D(y.get(c)) for y in ds), Decimal(0)) for c in cot}, dict(zip(cot, x[1:], strict=True)), ra)


def _cong(ds, khoa, gia_tri) -> dict:
	ra: dict = defaultdict(Decimal)
	for x in ds:
		ra[khoa(x)] += gia_tri(x)
	return ra


def _no(bo: Bo, ra: list) -> None:
	for ten, bang, cot, dt, doi_tac, loai in (("nợ khách", "receivables", "customer_id", "NPP Cong No", "khach_hang", "Customer"),
			("nợ NCC", "payables", "supplier_id", "NPP Cong No NCC", "nha_cung_cap", "Supplier")):
		cu = _cong((x for x in bo(bang) if x["status"] != "paid"), lambda x, c=cot: bo.id.get(x[c], x[c]), lambda x: D(x["amount"]) - D(x["paid"]))
		_so_bang(ten, cu, dict(frappe.db.sql(f"SELECT `{doi_tac}`, SUM(`con_no`) FROM `tab{dt}` GROUP BY 1")), ra)
		dau = 1 if loai == "Customer" else -1
		_so_bang(f"sổ cái {ten}", cu, dict(frappe.db.sql("SELECT `party`, SUM(`debit` - `credit`) * %s FROM `tabGL Entry` WHERE `party_type` = %s AND `is_cancelled` = 0 "
			"GROUP BY 1", (dau, loai))), ra)


def _ton(bo: Bo, ra: list) -> None:
	cu = _cong((x for x in bo("batches") if D(x["qty_on_hand"]) > 0), lambda x: x["batch_code"], lambda x: D(x["qty_on_hand"]))
	_so_bang("tồn lô", cu, dict(frappe.db.sql("""SELECT e.`batch_no`, SUM(e.`qty`) FROM `tabSerial and Batch Entry` e JOIN `tabSerial and Batch Bundle` b
		ON b.`name` = e.`parent` AND b.`docstatus` = 1 AND b.`is_cancelled` = 0 GROUP BY 1""")), ra)
	# làm tròn giá trị tồn: mỗi lô lệch tối đa nửa đồng
	gia_tri = sum((D(x["qty_on_hand"]) * D(x.get("unit_cost")) for x in bo("batches") if D(x["qty_on_hand"]) > 0), Decimal(0))
	moi = D(frappe.db.sql("SELECT IFNULL(SUM(`stock_value`), 0) FROM `tabBin`")[0][0])
	if abs(gia_tri - moi) > max(1, len(cu)):
		ra.append(f"giá trị tồn kho: sổ cũ {gia_tri:.0f}, site {moi:.0f}")


def _doanh_thu(bo: Bo, ra: list) -> None:
	cu = _cong((x for x in bo("sales_invoices") if x["status"] == "posted"), lambda x: str(x["invoice_date"])[:7], lambda x: D(x["total"]))
	_so_bang("doanh thu tháng", cu, dict(frappe.db.sql("SELECT DATE_FORMAT(`invoice_date`, '%Y-%m'), SUM(`total`) FROM `tabNPP LS Hoa Don` WHERE `status` = 'posted' GROUP BY 1")), ra)


# ------------------------------------------------------------------------------------------------ từng ô, đọc qua cổng
# cột tính lại ở site mới, hoặc đổi nghĩa có chủ ý — không so
BO_QUA = {"org_id", "tim_kd", "updated_at", "updated_by", "seq", "return_seq", "return_code_cu", "qty_initial", "current_workflow_stage"}
# `bảng.cột` khác có chủ ý: bản ghi Single / bảng con không giữ lúc lập; NCC chưa chấm điểm 0 → trống
O_BO = {"approval_rules.created_at", "company_einvoice_config.created_at", "hr_salary_config.created_at", "user_suppliers.created_at", "suppliers.rating",
	"customer_groups.description"}
BANG_BO = {"organizations"}  # cài đặt NPP: màn Cấu hình tổ chức, soát mắt
KHOA_RIENG = {
	"role_permissions": ("role", "module", "action"), "user_permission_overrides": ("user_id", "permission_key"), "user_suppliers": ("user_id", "supplier_id"),
	"commission_wallets": ("user_id", "period"), "hr_monthly_bonus": ("period",), "payroll_runs": ("month",), "payroll_run_items": ("user_id", "net_salary"),
	"product_units": ("product_id", "unit_name"), "price_lists": ("product_id", "unit_name", "group_id", "effective_from"),
	"purchase_price_lists": ("product_id", "unit_name"), "batches": ("batch_code",), "expenses": ("created_at", "amount"),
	"payable_payments": ("paid_at", "amount"), "approval_rules": (), "company_einvoice_config": (), "hr_salary_config": (), "pricing_rules": (),
}


KHO_ANH = re.compile(r"^https?://[^/]+(?=/storage/v1/)")


def _chuan(v):
	"""Một dạng cho số / giờ / rỗng của hai phía."""
	if v is None or v == "" or v == {} or v == []:
		return None
	if isinstance(v, bool):
		return v
	if isinstance(v, (int, float, Decimal)):
		return round(float(v), 4)
	if isinstance(v, dict):
		return {k: _chuan(x) for k, x in sorted(v.items())}
	if isinstance(v, list):
		return [_chuan(x) for x in v]
	v = KHO_ANH.sub("", str(v))
	if len(v) >= 19 and v[4] == v[7] == "-" and v[10] in "T ":
		try:
			d = dt.datetime.fromisoformat(v)
			return (d if d.tzinfo else d.replace(tzinfo=dt.UTC)).astimezone(dt.UTC).isoformat(timespec="seconds")
		except ValueError:
			return v
	return v.strip()


def tung_o(bo: Bo, bo_qua=()) -> dict[str, list]:
	"""Đọc mọi bảng QUA CỔNG (đúng thứ các màn sẽ nhận) rồi so từng ô với sổ cũ: {`bảng.cột`: [số dòng lệch, ví dụ]}."""
	from nppsale.cong.truy_van import doc
	from nppsale.cong.dang_ky import SO_DANG_KY

	from .danh_muc import NC

	sang = {a: b for x in ("NPP LS Cong No", "NPP LS Cong No NCC") for a, b in frappe.db.sql(f"SELECT `name`, `cong_no_moi` FROM `tab{x}` WHERE IFNULL(`cong_no_moi`, '') <> ''")}
	thay = {**bo.id, **sang}
	ra: dict = {}

	def ghi(k, vd):
		ra.setdefault(k, [0, vd])[0] += 1

	for bang in bo.chu_ky["bang"]:
		if bang not in SO_DANG_KY or bang in BANG_BO or bang in bo_qua:
			continue
		b = SO_DANG_KY[bang]
		khoa = KHOA_RIENG.get(bang, (b.khoa,))
		moi = {tuple(_chuan(y.get(k)) for k in khoa): y for y in doc({"bang": bang, "select": "*"}, NC)["data"]}
		for x in bo(bang):
			x = {k: thay[v] if isinstance(v, str) and v in thay else bo.moi(v) for k, v in x.items()}
			y = moi.pop(tuple(_chuan(x.get(k)) for k in khoa), None)
			if y is None:
				ghi(f"{bang} (thiếu dòng)", {k: x.get(k) for k in khoa})
				continue
			for c, v in x.items():
				if c in BO_QUA or f"{bang}.{c}" in O_BO or (c == "credit_limit" and not v) or (c == "id" and c not in khoa):
					continue
				if c not in y:
					if _chuan(v) is not None:
						ghi(f"{bang}.{c} (cổng không có cột)", v)
				elif _chuan(v) != _chuan(y[c]):
					ghi(f"{bang}.{c}", [v, y[c]])
		for k in moi:
			ghi(f"{bang} (thừa dòng)", k)
	return ra
