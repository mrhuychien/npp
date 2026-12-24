"""Bảng NHÂN SỰ / LƯƠNG + khuyến mãi, hoa hồng của nppsale trên cổng (blueprint 02 §4.3, §4.7, §6.1; RLS mig 043 / 163 / 173 / 197).

- hr_attendance, monthly_activity_bonuses: upsert theo khoá đôi (NV + ngày / tháng).
- hr_salary_config ← Single `NPP Cau Hinh Luong`: chưa lưu lần nào → 0 dòng; insert = lưu lần đầu; không xoá.
- payroll_runs ← `NPP Ky Luong`: chỉ thêm kỳ nháp; tính / khoá qua RPC (nppsale.rpc.luong). payroll_run_items: chỉ sửa điều chỉnh tay, ghi chú, BHXH,
  tăng ca, khấu trừ khi kỳ còn nháp — lưu qua kỳ cha nên thực nhận luôn do máy chủ tính (mig 173).
- promotions, commission_policies, commission_wallets: danh mục, không áp vào chứng từ (nppsale cũng vậy).
"""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

import frappe
from frappe.utils import getdate

from ..dang_ky import Bang, NguCanh, QuanHe, dang_ky
from ..loi import NppLoi
from ..sql import LoiCong
from ._chung import (VAI_VAN_PHONG, GhiDocType, bool_vao, c, co_cot, kiem_org, la_nv, org, pivot_single, rls_moi_nv, tu_choi)

CHU, CHU_QL, CHU_KT = ("owner",), ("owner", "manager"), ("owner", "accountant")
DT_KY, DT_CH = "NPP Ky Luong", "NPP Cau Hinh Luong"


# ------------------------------------------------------------------------------------------------ RLS
def _vai(*vai):
	return lambda nc: None if nc.bo_qua_rls or nc.vai in vai else False


def _vai_hoac_toi(*vai):
	def ve(nc: NguCanh):
		if nc.bo_qua_rls or nc.vai in vai:
			return None
		return ("{t}.`nhan_vien` = %(u)s", {"u": nc.user}) if la_nv(nc) else False
	return ve


# ------------------------------------------------------------------------------------------------ đổi giá trị vào
def _thieu(bang, cot):
	return LoiCong("23502", f'null value in column "{cot}" of relation "{bang}" violates not-null constraint', http=400)


def bat_buoc(bang, cot, ham=lambda v: v):
	def f(v):
		if v is None:
			raise _thieu(bang, cot)
		return ham(v)
	return f


def so_vao(v):
	if v is None:
		return None
	try:
		x = Decimal(str(v).strip())
	except InvalidOperation:
		x = None
	if x is None or isinstance(v, bool) or not x.is_finite():
		raise LoiCong("22P02", f'invalid input syntax for type numeric: "{v}"', http=400)
	return float(x)


def nguyen_vao(v):
	x = so_vao(v)
	if x is not None and x != int(x):
		raise LoiCong("22P02", f'invalid input syntax for type integer: "{v}"', http=400)
	return None if x is None else int(x)


def ngay_vao(v):
	from nppsale.rpc.phieu_tra import _ngay_pg

	return None if v is None else _ngay_pg(v)


def json_vao(v):
	return None if v is None else json.dumps(v, ensure_ascii=False)


def trong_bo(bang, cot, bo):
	def f(v):
		if v not in bo:
			raise LoiCong("23514", f'new row for relation "{bang}" violates check constraint "{bang}_{cot}_check"', http=400)
		return v
	return f


def nv_vao(bang):
	def f(v):
		if v is not None and not frappe.db.exists("NPP Nhan Vien", v):
			raise LoiCong("23503", f'insert or update on table "{bang}" violates foreign key constraint "{bang}_user_id_fkey"', http=409)
		return v
	return f


# ------------------------------------------------------------------------------------------------ bộ ghi
class GhiBang(GhiDocType):
	"""GhiDocType + cột NOT NULL khi thêm + upsert theo khoá đôi (`khoa` = {cột nppsale: trường})."""

	def __init__(self, *a, can=(), khoa=None, **k):
		super().__init__(*a, **k)
		self.can, self.khoa = can, khoa

	def them(self, ds, nc):
		if nc.vai in self.vai_them or nc.bo_qua_rls:
			for g in ds:
				for cot in self.can:
					if g.get(cot) is None:
						raise _thieu(self.bang, cot)
		return super().them(ds, nc)

	def them_hoac_sua(self, ds, on_conflict, bo_qua_trung, nc):
		if not self.khoa or {x.strip() for x in (on_conflict or "").split(",")} != set(self.khoa):
			raise LoiCong("42P10", "there is no unique or exclusion constraint matching the ON CONFLICT specification", http=400)
		if nc.vai not in self.vai_them and not nc.bo_qua_rls:
			tu_choi(self.bang)
		ra = []
		for g in ds:
			dich = {}
			self._gan(dich, {k: g.get(k) for k in self.khoa})
			ten = frappe.db.get_value(self.doctype, dich, "name")
			if not ten:
				ra += self.them([g], nc)
			elif not bo_qua_trung:
				ra += self.sua(g, [ten], nc)
		return ra


class GhiKhuyenMai(GhiBang):
	"""`target_groups` (mảng nhóm khách) → bảng con."""

	def _gan(self, dich, gia_tri):
		g = dict(gia_tri)
		if "target_groups" in g:
			nhom = g.pop("target_groups") or []
			la = [x for x in nhom if not frappe.db.exists("Customer Group", x)]
			if la:
				raise LoiCong("23503", f"Nhóm khách không tồn tại: {', '.join(map(str, la))}", http=409)
			dich["nhom_khach"] = [{"nhom_khach": x} for x in nhom]
		super()._gan(dich, g)


class GhiCauHinhLuong(GhiDocType):
	def _luu(self, g, nc):
		kiem_org(g, self.bang)
		doc = frappe.get_doc(DT_CH)
		moi = {}
		self._gan(moi, g)
		doc.update(moi)
		doc.save(ignore_permissions=True)
		return [DT_CH]

	def them(self, ds, nc):
		if nc.vai not in CHU and not nc.bo_qua_rls:
			tu_choi(self.bang)
		return self._luu(ds[-1], nc) if ds else []

	def sua(self, gia_tri, ids, nc):
		return self._luu(gia_tri, nc) if ids and (nc.vai in CHU or nc.bo_qua_rls) else []

	def xoa(self, ids, nc):
		return tu_choi(self.bang) if ids else []


class GhiKyLuong:
	def them(self, ds, nc):
		if nc.vai not in VAI_VAN_PHONG and not nc.bo_qua_rls:
			tu_choi("payroll_runs")
		ra = []
		for g in ds:
			kiem_org(g, "payroll_runs")
			if g.get("month") is None:
				raise _thieu("payroll_runs", "month")
			if g.get("status") not in (None, "draft"):
				tu_choi("payroll_runs")  # khoá chỉ qua lock_payroll_run
			thang = getdate(ngay_vao(g["month"])).replace(day=1)
			if frappe.db.exists(DT_KY, {"thang": thang}):
				raise LoiCong("23505", 'duplicate key value violates unique constraint "payroll_runs_org_id_month_key"', http=409)
			ra.append(frappe.get_doc({"doctype": DT_KY, "thang": thang}).insert(ignore_permissions=True).name)
		return ra

	def sua(self, gia_tri, ids, nc):
		return tu_choi("payroll_runs") if ids else []

	xoa = lambda self, ids, nc: self.sua(None, ids, nc)  # noqa: E731


class GhiDongLuong:
	SUA = {"manual_adjustment": "dieu_chinh_tay", "social_insurance": "bhxh", "overtime": "tang_ca", "deductions": "khau_tru"}
	BO = {"updated_at", "net_salary"}  # thực nhận: máy chủ tính, gửi gì cũng bị đè

	def them(self, ds, nc):
		return tu_choi("payroll_run_items")

	def sua(self, gia_tri, ids, nc):
		if nc.vai not in VAI_VAN_PHONG and not nc.bo_qua_rls:
			return []
		if set(gia_tri) - set(self.SUA) - self.BO - {"notes"}:
			tu_choi("payroll_run_items")
		moi = {self.SUA[k]: bat_buoc("payroll_run_items", k, so_vao)(v) for k, v in gia_tri.items() if k in self.SUA}
		if "notes" in gia_tri:
			moi["ghi_chu"] = gia_tri["notes"]
		for cha in dict(frappe.get_all("NPP Ky Luong Dong", filters={"name": ("in", ids)}, fields=["parent", "parent as p"], as_list=True)):
			frappe.db.get_value(DT_KY, cha, "name", for_update=True)
			ky = frappe.get_doc(DT_KY, cha)
			if ky.docstatus:
				raise NppLoi("PAYROLL_RUN_LOCKED")
			for x in ky.dong_luong:
				if x.name in ids:
					x.update(moi)
			ky.save(ignore_permissions=True)
		return list(ids)

	def xoa(self, ids, nc):
		return tu_choi("payroll_run_items") if ids else []


# ------------------------------------------------------------------------------------------------ đăng ký
def _nguoi(bang):
	return [QuanHe("users", "user_id", "id", False, (f"{bang}_user_id_fkey", "user_id"))]


def _dien(**mac_dinh):
	"""Giá trị mặc định của cột nppsale khi thêm mà không gửi."""
	def ep(dich, g, nc):
		for k, v in mac_dinh.items():
			if dich.get(k) is None:
				dich[k] = v
	return ep


def nap():
	if not co_cot("NPP Ky Luong Dong", "thuc_nhan"):
		return
	chung = {"id": c("{t}.`name`"), "org_id": org(), "created_at": c("creation", "gio")}
	b = "promotions"
	dang_ky(Bang(ten=b, nguon="`tabNPP Khuyen Mai`", cot={**chung, "name": c("ten"), "type": c("loai"), "rules": c("COALESCE({t}.`quy_tac`, '{{}}')", "json"),
			"priority": c("uu_tien", "so"), "starts_at": c("tu_ngay", "ngay"), "ends_at": c("den_ngay", "ngay"), "is_active": c("dang_dung", "bool"),
			"target_groups": c("(SELECT JSON_ARRAYAGG(k.`nhom_khach` ORDER BY k.`idx`) FROM `tabNPP Khuyen Mai Nhom Khach` k WHERE k.`parent` = {t}.`name`)", "json")},
		rls=rls_moi_nv,
		ghi=GhiKhuyenMai(b, "NPP Khuyen Mai", {"name": ("ten", bat_buoc(b, "name")), "rules": ("quy_tac", bat_buoc(b, "rules", json_vao)), "priority": ("uu_tien", nguyen_vao),
			"type": ("loai", trong_bo(b, "type", ("trade_discount", "buy_x_get_y", "payment_discount", "cumulative", "display"))),
			"starts_at": ("tu_ngay", ngay_vao), "ends_at": ("den_ngay", ngay_vao), "is_active": ("dang_dung", bool_vao)},
			vai_them=CHU_QL, vai_sua=CHU_QL, vai_xoa=CHU_QL, can=("name", "type"))))
	b = "commission_policies"
	dang_ky(Bang(ten=b, nguon="`tabNPP Chinh Sach Hoa Hong`", cot={**chung, "name": c("ten"), "type": c("loai"), "tiers": c("bac", "json"), "applies_to": c("ap_dung"),
			"effective_from": c("tu_ngay", "ngay"), "effective_to": c("den_ngay", "ngay"), "is_active": c("dang_dung", "bool")},
		rls=rls_moi_nv,
		ghi=GhiBang(b, "NPP Chinh Sach Hoa Hong", {"name": ("ten", bat_buoc(b, "name")), "type": ("loai", trong_bo(b, "type", ("percentage", "fixed", "tiered"))),
			"tiers": ("bac", json_vao), "applies_to": "ap_dung", "effective_from": ("tu_ngay", ngay_vao), "effective_to": ("den_ngay", ngay_vao),
			"is_active": ("dang_dung", bool_vao)}, vai_them=CHU, vai_sua=CHU, vai_xoa=CHU, can=("name", "type"))))
	b = "commission_wallets"
	dang_ky(Bang(ten=b, nguon="`tabNPP Vi Hoa Hong`", cot={"id": chung["id"], "org_id": org(), "user_id": c("nhan_vien"), "period": c("ky"), "earned": c("da_dat", "tien"),
			"paid": c("da_chi", "tien"), "balance": c("so_du", "tien")},
		quan_he=_nguoi(b), rls=_vai_hoac_toi(*CHU_KT),
		ghi=GhiBang(b, "NPP Vi Hoa Hong", {"user_id": ("nhan_vien", nv_vao(b)), "period": "ky", "earned": ("da_dat", so_vao), "paid": ("da_chi", so_vao)},
			vai_them=CHU_KT, vai_sua=CHU_KT, vai_xoa=CHU_KT, can=("user_id", "period"),
			bat_trung=lambda e: LoiCong("23505", 'duplicate key value violates unique constraint "commission_wallets_user_id_period_key"', http=409))))
	b = "hr_attendance"
	dang_ky(Bang(ten=b, nguon="`tabNPP Cham Cong`", cot={**chung, "user_id": c("nhan_vien"), "work_date": c("ngay", "ngay"), "status": c("trang_thai"),
			"check_in": c("LEFT(CAST({t}.`gio_vao` AS CHAR), 8)"), "check_out": c("LEFT(CAST({t}.`gio_ra` AS CHAR), 8)"), "notes": c("ghi_chu")},
		quan_he=_nguoi(b), rls=_vai_hoac_toi(*VAI_VAN_PHONG),
		ghi=GhiBang(b, "NPP Cham Cong", {"user_id": ("nhan_vien", nv_vao(b)), "work_date": ("ngay", ngay_vao), "check_in": "gio_vao", "check_out": "gio_ra", "notes": "ghi_chu",
			"status": ("trang_thai", trong_bo(b, "status", ("present", "absent", "half_day", "leave", "holiday")))},
			vai_them=CHU_QL, vai_sua=CHU_QL, vai_xoa=CHU_QL, can=("user_id", "work_date"), khoa=("user_id", "work_date"), ep_them=_dien(trang_thai="present"),
			bat_trung=lambda e: LoiCong("23505", 'duplicate key value violates unique constraint "hr_attendance_user_id_work_date_key"', http=409))))
	b = "hr_monthly_bonus"
	mang = {"tiers": "bac_doanh_so", "per_unit_bonuses": "thuong_dau_thung", "order_milestone_tiers": "thuong_moc_so_don", "kpi_metrics": "thuong_kpi"}
	dang_ky(Bang(ten=b, nguon="`tabNPP Thuong Thang`", cot={**chung, "period": c("ky"), "notes": c("ghi_chu"),
			**{k: c(f"COALESCE({{t}}.`{v}`, '[]')", "json") for k, v in mang.items()}},
		rls=_vai(*VAI_VAN_PHONG),
		ghi=GhiThuongThang(b, "NPP Thuong Thang", {"period": "ky", "notes": "ghi_chu", **{k: (v, bat_buoc(b, k, json_vao)) for k, v in mang.items()}},
			vai_them=CHU, vai_sua=CHU, vai_xoa=CHU, can=("period",),
			bat_trung=lambda e: LoiCong("23505", 'duplicate key value violates unique constraint "hr_monthly_bonus_org_id_period_key"', http=409))))
	# bậc KPI + thưởng số đơn riêng từng người: người khác không xem được (chủ nhà 24/12/2026 — nppsale mig 043 mở cho mọi vai)
	b = "salary_kpi_tiers"
	dang_ky(Bang(ten=b, nguon="`tabNPP Bac KPI`", cot={**chung, "user_id": c("nhan_vien"), "month": c("thang", "ngay"), "min_revenue": c("doanh_so_toi_thieu", "tien"),
			"bonus_type": c("kieu_thuong"), "bonus_value": c("gia_tri_thuong", "so"), "order_index": c("thu_tu", "so")},
		quan_he=_nguoi(b), rls=_vai_hoac_toi(*VAI_VAN_PHONG),
		ghi=GhiBang(b, "NPP Bac KPI", {"user_id": ("nhan_vien", nv_vao(b)), "month": ("thang", ngay_vao), "min_revenue": ("doanh_so_toi_thieu", so_vao),
			"bonus_type": ("kieu_thuong", trong_bo(b, "bonus_type", ("percent", "fixed"))), "bonus_value": ("gia_tri_thuong", so_vao), "order_index": ("thu_tu", nguyen_vao)},
			vai_them=CHU_KT, vai_sua=CHU_KT, vai_xoa=CHU_KT, can=("month", "min_revenue", "bonus_type", "bonus_value"))))
	b = "salary_order_count_bonus_configs"
	dang_ky(Bang(ten=b, nguon="`tabNPP Thuong So Don`", cot={**chung, "user_id": c("nhan_vien"), "period": c("chu_ky"), "min_order_count": c("so_hd_toi_thieu", "so"),
			"min_order_value": c("gia_tri_hd_toi_thieu", "tien"), "bonus_per_order": c("thuong_moi_hd", "tien"), "effective_from": c("hieu_luc_tu", "ngay"),
			"effective_to": c("hieu_luc_den", "ngay")},
		quan_he=_nguoi(b), rls=_vai_hoac_toi(*VAI_VAN_PHONG),
		ghi=GhiBang(b, "NPP Thuong So Don", {"user_id": ("nhan_vien", nv_vao(b)), "period": ("chu_ky", trong_bo(b, "period", ("week", "month"))),
			"min_order_count": ("so_hd_toi_thieu", nguyen_vao), "min_order_value": ("gia_tri_hd_toi_thieu", so_vao), "bonus_per_order": ("thuong_moi_hd", so_vao),
			"effective_from": ("hieu_luc_tu", ngay_vao), "effective_to": ("hieu_luc_den", ngay_vao)}, vai_them=CHU_KT, vai_sua=CHU_KT, vai_xoa=CHU_KT,
			can=("period", "min_order_count", "min_order_value", "bonus_per_order", "effective_from"))))
	b = "monthly_activity_bonuses"
	dang_ky(Bang(ten=b, nguon="`tabNPP Thuong Hoat Dong`", cot={**chung, "user_id": c("nhan_vien"), "month": c("thang", "ngay"), "amount": c("so_tien", "tien"),
			"note": c("ghi_chu"), "created_by": c("owner")},
		quan_he=[*_nguoi(b), QuanHe("users", "created_by", "id", False, (f"{b}_created_by_fkey", "created_by"))], rls=_vai_hoac_toi(*VAI_VAN_PHONG),
		ghi=GhiBang(b, "NPP Thuong Hoat Dong", {"user_id": ("nhan_vien", nv_vao(b)), "month": ("thang", ngay_vao), "amount": ("so_tien", so_vao), "note": "ghi_chu"},
			vai_them=CHU_KT, vai_sua=CHU_KT, vai_xoa=CHU_KT, can=("user_id", "month", "amount"), khoa=("user_id", "month"),
			bat_trung=lambda e: LoiCong("23505", 'duplicate key value violates unique constraint "monthly_activity_bonuses_user_id_month_key"', http=409))))

	b = "hr_salary_config"
	truong = {"name": ("ten_cau_hinh", "chuoi"), "base_salary": ("luong_co_ban", "so"), "gas_allowance": ("phu_cap_xang", "so"), "phone_allowance": ("phu_cap_dien_thoai", "so"),
		"working_days_per_month": ("ngay_cong_chuan", "so"), "target_tiers": ("bac_thuong_pct_a", "json"), "over_target_percent": ("pct_vuot_100", "so"),
		"under_70_rule": ("luat_duoi_70", "chuoi"), "under_60_percent": ("pct_duoi_60", "so"), "is_active": ("dang_dung", "bool"),
		"bypass_attendance_roles": ("vai_bo_cham_cong", "json"), "kpi_target_revenue": ("muc_doanh_so_a", "so")}
	vao = {"chuoi": lambda v: v, "so": so_vao, "json": json_vao, "bool": bool_vao}
	dang_ky(Bang(ten=b, nguon=f"(SELECT * FROM {pivot_single(DT_CH, {**{f: k for f, k in truong.values()}, 'creation': 'gio'})} x WHERE x.`luong_co_ban` IS NOT NULL)",
		cot={"id": c(f"'{DT_CH}'"), "org_id": org(), "created_at": c("creation", "gio"),
			**{k: c(f"COALESCE({{t}}.`{f}`, '[]')" if kieu == "json" else f, kieu) for k, (f, kieu) in truong.items()}},
		rls=_vai(*VAI_VAN_PHONG), ghi=GhiCauHinhLuong(b, DT_CH, {k: (f, vao[kieu]) for k, (f, kieu) in truong.items()})))

	dang_ky(Bang(ten="payroll_runs", nguon=f"`tab{DT_KY}`", cot={**chung, "month": c("thang", "ngay"), "status": c("trang_thai"), "computed_at": c("tinh_luc", "gio"),
			"locked_at": c("khoa_luc", "gio"), "locked_by": c("nguoi_khoa"), "created_by": c("owner")},
		quan_he=[QuanHe("payroll_run_items", "id", "payroll_run_id", True, ("payroll_run_items_payroll_run_id_fkey",)),
			QuanHe("users", "locked_by", "id", False, ("payroll_runs_locked_by_fkey", "locked_by")),
			QuanHe("users", "created_by", "id", False, ("payroll_runs_created_by_fkey", "created_by"))],
		rls=_vai(*VAI_VAN_PHONG), ghi=GhiKyLuong()))
	tien = {"base_salary": "luong_co_ban", "prorated_base": "luong_cb_hieu_luc", "allowances": "phu_cap", "kpi_bonus": "thuong_kpi", "order_count_bonus": "thuong_so_hd",
		"activity_bonus": "thuong_hoat_dong", "overtime": "tang_ca", "deductions": "khau_tru", "social_insurance": "bhxh", "manual_adjustment": "dieu_chinh_tay",
		"net_salary": "thuc_nhan"}
	dang_ky(Bang(ten="payroll_run_items", nguon="`tabNPP Ky Luong Dong`", cot={"id": c("{t}.`name`"), "payroll_run_id": c("parent"), "user_id": c("nhan_vien"),
			**{k: c(v, "tien") for k, v in tien.items()}, "standard_workdays": c("ngay_cong_chuan", "so"), "actual_workdays": c("ngay_cong_thuc", "so"),
			"notes": c("ghi_chu"), "computed_breakdown": c("COALESCE({t}.`chi_tiet_tinh`, '{{}}')", "json"),
			# lõi chép mốc của kỳ xuống mọi dòng → cộng idx phần triệu giây để `.order("created_at")` ra đúng thứ tự dòng
			"created_at": c("{t}.`creation` + INTERVAL {t}.`idx` MICROSECOND", "gio"), "updated_at": c("modified", "gio")},
		quan_he=[*_nguoi("payroll_run_items"), QuanHe("payroll_runs", "payroll_run_id", "id", False, ("payroll_run_items_payroll_run_id_fkey", "payroll_run_id"))],
		rls=_vai(*VAI_VAN_PHONG), ghi=GhiDongLuong(), thu_tu_mac_dinh=[{"cot": "created_at"}]))


class GhiThuongThang(GhiBang):
	def sua(self, gia_tri, ids, nc):
		if "period" in gia_tri and any(gia_tri["period"] != x for x in ids):
			raise LoiCong("42501", "Không đổi được kỳ của cấu hình thưởng đã lưu", http=403)
		return super().sua({k: v for k, v in gia_tri.items() if k != "period"}, ids, nc)


try:
	nap()
except Exception:  # noqa: BLE001 — nạp sổ ngoài request (không có DB) thì thôi
	pass
