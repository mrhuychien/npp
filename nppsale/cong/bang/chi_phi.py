"""Bảng CHI PHÍ của nppsale trên cổng (mig 016; blueprint 02 §4.5, §6.1):

- expenses ← `NPP Phieu Chi`. RLS: đọc / thêm / sửa owner, manager, accountant; xoá owner, manager. Bút toán do controller lo
  (nppsale.su_kien.phieu_chi). `source_type` / `source_id` chỉ đọc (phiếu hao hụt do duyệt kiểm kê lập).
- expense_categories ← `NPP Danh Muc Chi Phi`: đọc mọi NV; ghi owner / manager / accountant. Khác nppsale có chủ ý: chính sách FOR ALL của nppsale
  chỉ có USING theo NPP cho DELETE nên NV nào cũng xoá được danh mục — ở đây xoá cùng ba vai.
"""
from __future__ import annotations

import frappe

from nppsale.luat.phieu_chi import HINH_THUC, NHOM

from ..dang_ky import Bang, NguCanh, QuanHe, dang_ky
from ..sql import LoiCong
from ._chung import VAI_VAN_PHONG, GhiDocType, bool_vao, c, co_cot, gio_vao, org, rls_moi_nv

DT_PC, DT_DM = "NPP Phieu Chi", "NPP Danh Muc Chi Phi"


def _rls(nc: NguCanh):
	return None if nc.bo_qua_rls or nc.vai in VAI_VAN_PHONG else False


def _tien(v):
	from decimal import Decimal, InvalidOperation

	if v is None:
		raise LoiCong("23502", 'null value in column "amount" of relation "expenses" violates not-null constraint', http=400)
	try:
		x = Decimal(str(v))
	except InvalidOperation:
		x = None
	if x is None or isinstance(v, bool) or not x.is_finite():
		raise LoiCong("22P02", f'invalid input syntax for type numeric: "{v}"', http=400)
	if x < 0:
		raise LoiCong("23514", 'new row for relation "expenses" violates check constraint "expenses_amount_check"', http=400)
	return float(x)


def _ngay(v):
	from nppsale.rpc.phieu_tra import _ngay_pg

	if v is None:
		raise LoiCong("23502", 'null value in column "expense_date" of relation "expenses" violates not-null constraint', http=400)
	return _ngay_pg(v)


def _danh_muc(v):
	if v is None:
		return None
	if not frappe.db.exists(DT_DM, v):
		raise LoiCong("23503", 'insert or update on table "expenses" violates foreign key constraint "expenses_category_id_fkey"', http=409)
	return v


def _hinh_thuc(v):
	if v is not None and v not in HINH_THUC:
		raise LoiCong("23514", 'new row for relation "expenses" violates check constraint "expenses_payment_method_check"', http=400)
	return v


def _nhom(v):
	if v not in NHOM:
		raise LoiCong("23514", 'new row for relation "expense_categories" violates check constraint "expense_categories_bucket_check"', http=400)
	return v


def _bat_buoc(cot: str):
	def ham(v):
		if v is None or not str(v).strip():
			raise LoiCong("23502", f'null value in column "{cot}" of relation "expense_categories" violates not-null constraint', http=400)
		return str(v).strip()
	return ham


def _ep_phieu(d, g, nc):
	if g.get("amount") is None:
		_tien(None)
	d.setdefault("ngay_chi", frappe.utils.nowdate())


def _ep_danh_muc(d, g, nc):
	for cot in ("code", "name"):
		_bat_buoc(cot)(g.get(cot))
	d.setdefault("nhom", "operating")
	d.setdefault("dang_dung", 1)


def _trung_ma(e):
	return LoiCong("23505", 'duplicate key value violates unique constraint "expense_categories_org_id_code_key"', http=409)


class GhiDanhMuc(GhiDocType):
	def xoa(self, ids, nc):
		if ids and frappe.db.exists(DT_PC, {"danh_muc": ("in", ids)}):
			raise LoiCong("23503", 'update or delete on table "expense_categories" violates foreign key constraint "expenses_category_id_fkey" '
				'on table "expenses"', http=409)
		return super().xoa(ids, nc)


class GhiPhieuChiPhi(GhiDocType):
	def xoa(self, ids, nc):
		"""Controller huỷ bút toán; `force`: bút toán đã huỷ vẫn trỏ về phiếu (kiểm liên kết khi xoá của Frappe tính cả tờ đã huỷ)."""
		if nc.vai not in self.vai_xoa and not nc.bo_qua_rls:
			return []
		from nppsale.day_so import xoa_giu_day_so

		for ten in ids:
			xoa_giu_day_so(DT_PC, ten, force=True)
		return list(ids)


def nap():
	if not co_cot(DT_PC, "ngay_chi") or not co_cot(DT_DM, "nhom"):
		return
	nguoi = "CASE WHEN {t}.`owner` IN ('Administrator', 'Guest') THEN NULL ELSE {t}.`owner` END"
	dang_ky(Bang(
		ten="expense_categories",
		nguon=f"`tab{DT_DM}`",
		cot={"id": c("{t}.`name`"), "org_id": org(), "code": c("ma"), "name": c("ten"), "bucket": c("nhom"), "is_active": c("dang_dung", "bool"),
			"created_at": c("creation", "gio")},
		quan_he=[QuanHe("expenses", "id", "category_id", True, ("expenses_category_id_fkey",))],
		rls=rls_moi_nv,
		ghi=GhiDanhMuc("expense_categories", DT_DM, {"code": ("ma", _bat_buoc("code")), "name": ("ten", _bat_buoc("name")), "bucket": ("nhom", _nhom),
			"is_active": ("dang_dung", bool_vao)}, vai_them=VAI_VAN_PHONG, vai_sua=VAI_VAN_PHONG, vai_xoa=VAI_VAN_PHONG, ep_them=_ep_danh_muc,
			bat_trung=_trung_ma),
	))
	dang_ky(Bang(
		ten="expenses",
		nguon=f"`tab{DT_PC}`",
		cot={"id": c("{t}.`name`"), "org_id": org(), "category_id": c("danh_muc"), "expense_date": c("ngay_chi", "ngay"), "amount": c("so_tien", "tien"),
			"description": c("dien_giai"), "reference_code": c("so_tham_chieu"), "source_type": c("nguon_loai"), "source_id": c("kiem_ke"),
			"is_paid": c("da_tra", "bool"), "paid_at": c("tra_luc", "gio"), "payment_method": c("hinh_thuc"), "created_by": c(nguoi),
			"created_at": c("creation", "gio"), "updated_at": c("modified", "gio")},
		quan_he=[QuanHe("expense_categories", "category_id", "id", False, ("expenses_category_id_fkey", "category_id")),
			QuanHe("users", "created_by", "id", False, ("expenses_created_by_fkey", "created_by"))],
		rls=_rls,
		ghi=GhiPhieuChiPhi("expenses", DT_PC, {"category_id": ("danh_muc", _danh_muc), "expense_date": ("ngay_chi", _ngay), "amount": ("so_tien", _tien),
			"description": "dien_giai", "reference_code": "so_tham_chieu", "is_paid": ("da_tra", bool_vao), "paid_at": ("tra_luc", gio_vao),
			"payment_method": ("hinh_thuc", _hinh_thuc)}, vai_them=VAI_VAN_PHONG, vai_sua=VAI_VAN_PHONG, vai_xoa=("owner", "manager"), ep_them=_ep_phieu),
	))


try:
	nap()
except Exception:  # noqa: BLE001 — nạp sổ ngoài request (không có DB) thì thôi
	pass
