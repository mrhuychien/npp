"""Chứng từ cũ → `NPP LS *`: chép nguyên cột (id UUID cũ làm tên), chỉ đổi id danh mục sang tên mới. Không chạy hook — bảng chỉ đọc."""
from __future__ import annotations

import re
from collections import Counter

import frappe

from nppsale.luat.tim import khoa_tim_ds

from .bo import Bo, chen_thang, gia_tri_truong

LS = {"sales_orders": "NPP LS Don Hang", "sales_order_lines": "NPP LS Don Hang Dong", "stock_entries": "NPP LS Phieu Kho",
	"stock_entry_lines": "NPP LS Phieu Kho Dong", "cash_receipts": "NPP LS Phieu Thu", "sales_invoices": "NPP LS Hoa Don",
	"sales_invoice_lines": "NPP LS Hoa Don Dong", "returns": "NPP LS Phieu Tra", "return_lines": "NPP LS Phieu Tra Dong", "receivables": "NPP LS Cong No",
	"payments": "NPP LS Khoan Thu", "cash_receipt_lines": "NPP LS Phieu Thu Dong", "payables": "NPP LS Cong No NCC",
	"purchase_invoices": "NPP LS Phieu Nhap", "purchase_invoice_lines": "NPP LS Phieu Nhap Dong", "supplier_returns": "NPP LS Tra NCC",
	"supplier_return_lines": "NPP LS Tra NCC Dong", "supplier_payments": "NPP LS Phieu Chi NCC", "payable_payments": "NPP LS Khoan Chi NCC",
	"expenses": "NPP LS Chi Phi"}
CHA_DONG = {"sales_order_lines": "order_id", "stock_entry_lines": "entry_id", "sales_invoice_lines": "invoice_id", "return_lines": "return_id",
	"cash_receipt_lines": "receipt_id", "purchase_invoice_lines": "invoice_id", "supplier_return_lines": "return_id"}
MA = {"sales_orders": "order_code", "sales_invoices": "invoice_code", "returns": "return_code", "cash_receipts": "receipt_code",
	"stock_entries": "entry_code", "purchase_invoices": "receipt_code", "supplier_returns": "return_code", "payables": "invoice_number"}


def _them_cot(bo: Bo, bang: str, x: dict) -> dict:
	"""Cột không có ở nppsale, suy lúc nhập (blueprint 02 §4.8)."""
	if bang in ("sales_order_lines", "return_lines"):
		return {"vat_rate_theo_sp": 1 if x.get("vat_rate") is None else 0}
	if bang in ("purchase_invoices", "supplier_returns"):
		return {"co_vat_override": 0 if x.get("vat_override") is None else 1}
	if bang == "stock_entries":
		ghi_chu = x.get("notes") or ""
		m = re.match(r"Nhập lại từ phiếu trả ([0-9a-f-]{36})", ghi_chu)
		return {"phieu_tra_nhap_lai": m[1] if m and m[1] in bo.theo_id("returns") else None, "la_dao_phieu_tra": ghi_chu.startswith("Đảo phiếu trả ")}
	if bang == "stock_entry_lines":
		return {"batch_code": (bo.theo_id("batches").get(x.get("batch_id")) or {}).get("batch_code")}
	return {}


def nhap(bo: Bo) -> dict[str, int]:
	ra = {}
	for bang, dt in LS.items():
		truong = {f.fieldname: f.fieldtype for f in frappe.get_meta(dt).fields if f.fieldtype not in frappe.model.no_value_fields}
		ds = bo(bang)
		if bang == "expenses":
			ds = [x for x in ds if x.get("is_paid")]  # chưa trả → phiếu chi thật (dau_ky)
		if bang in CHA_DONG and ds and "sort_order" in ds[0]:
			ds = sorted(ds, key=lambda x: (x[CHA_DONG[bang]], x.get("sort_order") or 0))
		dem, dong = Counter(), []
		for x in ds:
			x = {**x, **_them_cot(bo, bang, x)}
			d = {"name": x["id"], **{k: gia_tri_truong(bo, kieu, x.get(k)) for k, kieu in truong.items() if k in x}}
			if "tim_kd" in truong and not d.get("tim_kd"):
				d["tim_kd"] = khoa_tim_ds(x.get(MA[bang]) or "")
			if bang in CHA_DONG:
				dem[x[CHA_DONG[bang]]] += 1
				d["idx"] = dem[x[CHA_DONG[bang]]]
			luc = x.get("created_at") or x.get("collected_at") or x.get("paid_at") or x.get("attempt_at")
			if luc:
				d["creation"] = d["modified"] = bo.gio(luc)
			dong.append(d)
		ra[bang] = chen_thang(dt, dong)
	frappe.local._npp_co_luu_tru = None
	return ra


def mo_coi() -> dict[str, int]:
	"""Liên kết của bảng lưu trữ trỏ tới bản ghi không có: {`DocType.trường`: số dòng}."""
	ra = {}
	for dt in LS.values():
		for f in frappe.get_meta(dt).fields:
			if f.fieldtype == "Link":
				n = frappe.db.sql(f"SELECT COUNT(*) FROM `tab{dt}` t WHERE IFNULL(t.`{f.fieldname}`, '') <> '' AND NOT EXISTS (SELECT 1 FROM `tab{f.options}` d "
					f"WHERE d.`name` = t.`{f.fieldname}`)")[0][0]
				if n:
					ra[f"{dt}.{f.fieldname}"] = n
	return ra
