"""RPC bảng lương (nppsale mig 050 / 096 / 126 / 173 / 192 / 201): `compute_payroll_run`, `lock_payroll_run`, `my_payslips`. Công thức ở nppsale.luat.luong.

Khác nppsale có chủ ý (câu 7 đã chốt): thưởng số đơn đếm HOÁ ĐƠN ghi sổ theo ngày HĐ, so ngưỡng với tiền HĐ gốc (chưa trừ hàng trả)."""
from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal

import frappe
from frappe.utils import getdate, now_datetime

from nppsale.cong.dang_ky import NguCanh
from nppsale.cong.loi import NppLoi
from nppsale.cong.ngu_canh import hien_tai
from nppsale.cong.truy_van import doc
from nppsale.luat import luong as L

from . import rpc

DT_KY = "NPP Ky Luong"
VAI = ("owner", "manager", "accountant")
DON_CO_DOANH_THU = ("completed", "partially_invoiced", "closed")  # is_revenue_status (hai trạng thái sau: chỉ ở dữ liệu cũ)


def _doc(bang: str, chon: str, *loc) -> list[dict]:
	"""Đọc cả NPP (nppsale SECURITY DEFINER) qua khai báo cổng — cùng định nghĩa HĐ / phiếu trả với mọi màn khác."""
	return doc({"bang": bang, "select": chon, "loc": [{"op": op, "cot": cot, "gt": gt} for cot, op, gt in loc]},
		NguCanh(user="Administrator", vai=None, bo_qua_rls=True))["data"] or []


def _ky(run_id, khoa: bool):
	if not run_id or not frappe.db.get_value(DT_KY, run_id, "name", for_update=khoa):
		raise NppLoi("PAYROLL_RUN_NOT_FOUND")
	return frappe.get_doc(DT_KY, run_id)


def _kiem_vai():
	if hien_tai().vai not in VAI:
		raise NppLoi("FORBIDDEN_ROLE")


# ------------------------------------------------------------------------------------------------ nguồn số
def cau_hinh() -> L.CauHinh:
	r = next((x for x in _doc("hr_salary_config", "*") if x["is_active"]), None)
	if r is None:
		return L.CauHinh()
	return L.CauHinh(L.d(r["base_salary"]), L.d(r["gas_allowance"]), L.d(r["phone_allowance"]), L.d(r["working_days_per_month"]), L.d(r["kpi_target_revenue"]),
		r["target_tiers"] or [], L.d(r["over_target_percent"]), L.d(r["under_60_percent"]))


def hoa_don_theo_nv(tu, den) -> dict[str, list]:
	ra = defaultdict(list)
	for r in _doc("sales_invoices", "sales_user_id, invoice_date, total", ("status", "eq", "posted"), ("invoice_date", "gte", str(tu)), ("invoice_date", "lte", str(den))):
		ra[r["sales_user_id"]].append((getdate(r["invoice_date"]), L.d(r["total"])))
	return ra


def hang_tra_theo_nv(tu, den) -> dict[str, Decimal]:
	"""= `payroll_returns_for` (mig 192): NV phiếu trả ∥ NV HĐ ∥ NV đơn ∥ NV đơn gần nhất của khách tới ngày trừ; phiếu gắn đơn chưa hoàn thành mà không
	có HĐ thì không trừ."""
	ra: dict[str, Decimal] = defaultdict(Decimal)
	for r in _doc("returns", "sales_user_id, customer_id, order_id, invoice_id, credit_note_amount, revenue_date, "
			"don:sales_orders(sales_user_id, status), hd:sales_invoices(sales_user_id)", ("revenue_date", "gte", str(tu)), ("revenue_date", "lte", str(den))):
		don, hd = r["don"] or {}, r["hd"] or {}
		if r["order_id"] and not r["invoice_id"] and don.get("status") not in DON_CO_DOANH_THU:
			continue
		nv = r["sales_user_id"] or hd.get("sales_user_id") or don.get("sales_user_id") or _nv_don_gan_nhat(r["customer_id"], r["revenue_date"])
		ra[nv] += L.d(r["credit_note_amount"])
	return ra


def _nv_don_gan_nhat(khach, ngay):
	ds = doc({"bang": "sales_orders", "select": "sales_user_id", "limit": 1, "loc": [{"op": "eq", "cot": "customer_id", "gt": khach},
		{"op": "in", "cot": "status", "gt": list(DON_CO_DOANH_THU)}, {"op": "lte", "cot": "order_date", "gt": str(ngay)}],
		"thu_tu": [{"cot": "order_date", "tang": False}, {"cot": "created_at", "tang": False}]}, NguCanh(user="Administrator", vai=None, bo_qua_rls=True))["data"]
	return ds[0]["sales_user_id"] if ds else None


def _gom(ds, gia_tri) -> dict[str, list]:
	ra = defaultdict(list)
	for r in ds:
		ra[r.nhan_vien].append(gia_tri(r))
	return ra


def _so_json(v):
	"""Decimal → số JSON (int khi chẵn)."""
	if isinstance(v, dict):
		return {k: _so_json(x) for k, x in v.items()}
	if isinstance(v, list):
		return [_so_json(x) for x in v]
	if isinstance(v, Decimal):
		return int(v) if v == v.to_integral_value() else float(v)
	return v


def tinh_cac_dong(thang) -> dict[str, dict]:
	"""{NV vai NVBH đang làm: các trường máy tính của dòng lương}."""
	thang = getdate(thang)
	den = L.cuoi_thang(thang)
	cf, hd, tra = cau_hinh(), hoa_don_theo_nv(thang, den), hang_tra_theo_nv(thang, den)
	cong = _gom(frappe.get_all("NPP Cham Cong", filters={"ngay": ("between", [thang, den])}, fields=["nhan_vien", "trang_thai"]), lambda r: r.trang_thai)
	bac = _gom(frappe.get_all("NPP Bac KPI", filters={"thang": thang}, fields=["nhan_vien", "doanh_so_toi_thieu", "kieu_thuong", "gia_tri_thuong"]),
		lambda r: (r.doanh_so_toi_thieu, r.kieu_thuong, r.gia_tri_thuong))
	oc = _gom(frappe.get_all("NPP Thuong So Don", filters={"hieu_luc_tu": ("<=", den)}, or_filters=[["hieu_luc_den", "is", "not set"], ["hieu_luc_den", ">=", thang]],
		fields=["nhan_vien", "chu_ky", "so_hd_toi_thieu", "gia_tri_hd_toi_thieu", "thuong_moi_hd"], order_by="hieu_luc_tu desc, creation desc"),
		lambda r: L.ThuongSoHd(r.chu_ky, r.so_hd_toi_thieu, L.d(r.gia_tri_hd_toi_thieu), L.d(r.thuong_moi_hd)))
	hoat_dong = _gom(frappe.get_all("NPP Thuong Hoat Dong", filters={"thang": thang}, fields=["nhan_vien", "so_tien"]), lambda r: L.d(r.so_tien))
	ra = {}
	for nv in frappe.get_all("NPP Nhan Vien", filters={"vai": "sales", "dang_hoat_dong": 1}, pluck="name", order_by="ho_ten, name"):
		ra[nv] = L.tinh_dong(cf, L.DauVao(thang, L.ngay_cong_thuc(cong[nv]), hd[nv], tra[nv], bac[nv], next(iter(oc[nv]), None), sum(hoat_dong[nv], L.O)))
	return ra


# ------------------------------------------------------------------------------------------------ RPC
@rpc("compute_payroll_run")
def compute_payroll_run(p_run_id=None):
	"""Tính (lại) kỳ lương nháp → số NV. Giữ tăng ca / khấu trừ / điều chỉnh / ghi chú người đã nhập; bỏ dòng NV đã nghỉ hoặc đổi vai."""
	ky = _ky(p_run_id, khoa=True)
	if ky.docstatus:
		raise NppLoi("PAYROLL_RUN_LOCKED")
	_kiem_vai()
	dong = tinh_cac_dong(ky.thang)
	cu = {x.nhan_vien: x for x in ky.dong_luong}
	ky.set("dong_luong", [x for nv, x in cu.items() if nv in dong])
	for nv, gt in dong.items():
		x = cu.get(nv) or ky.append("dong_luong", {"nhan_vien": nv})
		chi_tiet = {**_so_json(gt["chi_tiet_tinh"]), "oc_nguon": "hoa_don"}
		x.update({**{k: v for k, v in gt.items() if k != "chi_tiet_tinh"}, "chi_tiet_tinh": json.dumps(chi_tiet, ensure_ascii=False)})
	for i, x in enumerate(ky.dong_luong, 1):
		x.idx = i
	ky.tinh_luc = now_datetime()
	ky.save(ignore_permissions=True)
	return len(dong)


@rpc("lock_payroll_run")
def lock_payroll_run(p_run_id=None):
	"""Khoá kỳ (submit) — không mở lại được. Kỳ đã khoá thì thôi, không lỗi (như nppsale)."""
	ky = _ky(p_run_id, khoa=True)
	_kiem_vai()
	if ky.docstatus == 0:
		ky.flags.ignore_permissions = True
		ky.submit()
	return None


COT_PHIEU = ("base_salary", "standard_workdays", "actual_workdays", "prorated_base", "allowances", "kpi_bonus", "order_count_bonus", "activity_bonus", "overtime",
	"deductions", "social_insurance", "manual_adjustment", "net_salary", "computed_breakdown", "notes")


@rpc("my_payslips", ghi=False)
def my_payslips():
	"""Phiếu lương CỦA MÌNH ở các kỳ đã khoá (mig 201), tháng mới trước."""
	nc = hien_tai()
	if not nc.vai:
		return []
	ds = _doc("payroll_run_items", f"payroll_run_id, {', '.join(COT_PHIEU)}, ky:payroll_runs!inner(month, locked_at, status)", ("user_id", "eq", nc.user),
		("ky.status", "eq", "locked"))
	ds.sort(key=lambda r: r["ky"]["month"], reverse=True)
	return [{"payroll_run_id": r["payroll_run_id"], "month": r["ky"]["month"], "locked_at": r["ky"]["locked_at"], **{k: r[k] for k in COT_PHIEU}} for r in ds]
