"""Bộ vàng báo cáo — NỀN N (nhóm D: tài chính, công nợ phải thu / phải trả, tồn kho): phát lại 63 bước của nppsale (01/08 → 16/11/2026) qua RPC + cổng
thật dưới đúng người, đúng giờ, rồi so mọi lời gọi VB-D01…D20 với số của nppsale. NPP B không dựng (một site = một NPP — R16)."""
from __future__ import annotations

import copy
import os

import frappe

from . import test_bao_cao_vang as V
from .test_bao_cao_vang import DongHo, SoDoi, _cho_lech, _sap, dung_nen_bc, gio_vn, luc, so

MUOI_GIO = "2026-11-01T08:00:00+07:00"


class TestNenN(V.TestBaoCaoVang):
	test_kich_ban_vang = None

	# ------------------------------------------------------------------------------------------------ dựng
	def _nen(self) -> SoDoi:
		nen = copy.deepcopy(self.vang["nen"]["N"])
		for nhom in ("nguoi", "khach"):
			nen[nhom] = {k: v for k, v in nen[nhom].items() if v.get("npp") != "B"}
		nen["hang"] = {k: v for k, v in nen["hang"].items() if not k.startswith("B:")}
		DongHo.dat(nen["gio_hat_giong"])
		sd = SoDoi(dung_nen_bc("N", nen, 80))
		for ten, x in nen["ncc"].items():
			frappe.db.set_value("Supplier", sd.ma["ncc:" + ten], "npp_ma", x["ma"], update_modified=False)
		for ma, dm in nen["danh_muc_chi_phi"].items():
			ten = frappe.db.get_value("NPP Danh Muc Chi Phi", {"ma": ma}, "name") or frappe.get_doc({"doctype": "NPP Danh Muc Chi Phi", "ma": ma,
				"ten": dm["ten"], "nhom": dm["nhom"], "dang_dung": 1}).insert(ignore_permissions=True).name
			frappe.db.set_value("NPP Danh Muc Chi Phi", ten, "nhom", dm["nhom"], update_modified=False)
			sd.ma["dm:" + ma] = ten
		return sd

	def _thay(self, v, sd, b=None):
		if isinstance(v, str) and v.startswith("@"):
			loai, _, k = v[1:].partition(":")
			if loai == "dm":
				return sd.ma["dm:" + k]
			if loai == "no_ncc":
				if k.startswith("dk:"):
					return frappe.db.get_value("NPP Cong No NCC", {"nha_cung_cap": sd.ma["ncc:" + k[3:]], "loai": "dau_ky"}, "name")
				return frappe.db.get_value("NPP Cong No NCC", {"so_hd_ncc": k}, "name")
		return super()._thay(v, sd, b)

	def _buoc(self, b, sd):
		if b["nguoi"] == "CHU_B":
			return {"data": None}
		if b["loai"] == "ghi_may_chu":  # PM7: khoản thu 'return_credit' kiểu cũ — dữ liệu chuyển, không phải tiền
			DongHo.dat(b["gio"])
			ten = frappe.db.get_value("NPP Cong No", {"khach_hang": sd.ma["kh:0900000003"], "loai": "dau_ky"}, "name")
			frappe.db.set_value("NPP Cong No", ten, {"da_thu": 50000, "con_no": 650000, "trang_thai": "partial"}, update_modified=False)
			return {"data": None}
		if b.get("rpc") == "record_payable_payment" and b["tham_so"]["p_method"] == "offset":
			return {"data": None}  # bản Frappe chặn bù trừ khi NCC không còn khoản giảm (bảng quyết định M3) — số đã trả ghi ở bước 40
		if b.get("bang") == "expenses" and b["hanh_dong"] == "insert":
			b = {**b, "gia_tri": {k: v for k, v in b["gia_tri"].items() if k not in ("id", "source_type", "created_by")}}
		ket = super()._buoc(b, sd)
		if b.get("bang") == "payables" and b["hanh_dong"] == "update":  # khoản bù trừ 200.000 kiểu cũ của NCC Hai: dữ liệu chuyển, không phải tiền
			ten = self._thay(b["loc"]["id"], sd)
			frappe.db.set_value("NPP Cong No NCC", ten, {"da_tra": 200000, "con_no": 1800000}, update_modified=False)
		if b.get("rpc") == "post_stock_import" and "error" not in ket:
			r = ket["data"][0] if isinstance(ket["data"], list) else ket["data"]
			sd.gan(b["nhan"], r["entry_id"] if isinstance(r, dict) else r)
		return ket

	def _bien_the(self, ma: str, sd: SoDoi) -> None:
		no = "NPP Cong No"
		if ma == "KB10":
			frappe.db.sql("DELETE FROM `tabNPP Cong No`")
			for tien, thu, han, tt in ((1000, 0, "2026-11-16", "open"), (2000, 0, "2026-11-15", "open"), (4000, 0, "2026-10-17", "open"),
					(8000, 0, "2026-10-16", "open"), (16000, 0, "2026-09-17", "open"), (32000, 0, "2026-09-16", "open"), (64000, 0, None, "open"),
					(128000, 0, "2026-12-31", "overdue"), (256000, 256000, "2026-01-01", "paid")):
				frappe.get_doc({"doctype": no, "loai": "dau_ky", "khach_hang": sd.ma["kh:0900000003"], "nhan_vien": sd.ma["k:NV_HAI"], "so_tien": tien,
					"da_thu": thu, "con_no": tien - thu, "han_thanh_toan": han, "trang_thai": tt, "tao_luc": gio_vn(MUOI_GIO),
					"khoa_nguon": f"kb10-{tien}"}).db_insert()
		elif ma == "KB14":
			frappe.db.set_value(no, {"hoa_don": sd.nhan["HD-0005"]}, {"nhan_vien": sd.ma["k:NV_MOT"], "giao_tu_nv": sd.ma["k:NV_HAI"]}, update_modified=False)
		elif ma == "KB15":
			frappe.db.set_value(no, {"khach_hang": sd.ma["kh:0900000003"], "loai": "dau_ky"}, "nhan_vien", sd.ma["k:NV_MOT"], update_modified=False)
		elif ma == "KB21":
			ten = frappe.db.get_value("NPP Cong No NCC", {"nha_cung_cap": sd.ma["ncc:NCC Ba"], "loai": "tra_truoc"}, "name")
			self.assertTrue(ten)
			frappe.db.set_value("NPP Cong No NCC", ten, "nha_cung_cap", sd.ma["ncc:NCC Một"], update_modified=False)
		else:
			raise AssertionError(f"biến thể lạ {ma}")

	# ------------------------------------------------------------------------------------------------ chuẩn hoá
	def _goi_kb(self, t, i, c, sd, tho):
		if c.get("nguoi") == "KHOA":  # người bị khoá: hàm trả 0 thật, không có phần của site để trừ
			moc, self.svs_nen = self.svs_nen, (0, 0)
			try:
				kq, ly_do = super()._goi_kb(t, i, c, sd, tho)
			finally:
				self.svs_nen = moc
			return kq, ly_do
		kq, ly_do = super()._goi_kb(t, i, c, sd, tho)
		if c["ham"] == "payables_by_supplier" and isinstance(kq, list):
			kq = [{**r, "supplier_id": sd.ncc.get(r["supplier_id"], r["supplier_id"])} for r in kq]
		return kq, ly_do

	def _so_anh(self, sd: SoDoi) -> list[str]:
		mong, co, sai = self.vang["bo"]["N"]["anh_chup"], self._anh_chup(sd), []
		for k in ("hd", "don", "cong_no", "phieu_tra", "lo"):
			m = _sap([x for x in mong[k] if not x["id"].startswith("B:")])
			if co[k] != m:
				sai.append(f"N: ảnh chụp sổ `{k}` lệch — {'; '.join(_cho_lech(co[k], m, k))[:2500]}")
		return sai

	# ------------------------------------------------------------------------------------------------ bài
	def test_nen_n(self):
		chi = os.environ.get("NPP_VANG_CHI")
		self.svs_nen = self._svs()
		sd = self._nen()
		sai = self._phat_lai("N", sd) or self._so_anh(sd)
		self.assertFalse(sai, "\n".join(sai))
		frappe.db.set_value("NPP Nhan Vien", sd.ma["k:KHOA"], "dang_hoat_dong", 0, update_modified=False)
		# phiếu chi của bộ (cổng đặt id) — `_chi_so_cua_bo` giữ lại theo nhãn '@cp:'
		self._chi_so_cua_bo(sd)
		so_goi = 0
		for t in self.vang["tinh_huong"]:
			if t["bo"] != "N" or (chi and not any(t["ma"].startswith(x) for x in chi.split(","))):
				continue
			tho: dict = {}
			for i, c in enumerate(t["goi"]):
				if c.get("chi_nppsale"):
					continue
				frappe.db.savepoint("npp_goi_n")
				try:
					if c.get("bien_the"):
						self._bien_the(c["bien_the"]["ma"], sd)
					ra, ly_do = self._goi_kb(t, i, c, sd, tho)
					self.assertIsNone(ly_do, (t["ma"], i, ly_do))
					sai += self._so_goi(t, i, self._mong(t["ma"], i, c), ra, sd)
					so_goi += 1
				finally:
					frappe.db.rollback(save_point="npp_goi_n")
					self._nguoi(None)
		print(f"\n[nen_n] so {so_goi} lời gọi")
		self.assertFalse(sai, "\n".join(sai))
		self.assertTrue(chi or so_goi >= 75, so_goi)

	@staticmethod
	def _bo_bu_tru(r: dict, c: dict) -> None:
		"""Q4: bù trừ NCC 200.000 (09/11) không phải tiền ra — nppsale đếm vào tiền trả NCC và trừ khỏi tiền mặt. Vai không đọc được sổ NCC: vốn 0."""
		ts = c.get("tham_so") or {}
		if c["nguoi"] not in ("CHU", "QL", "KT"):
			return
		if c["ham"] == "finance_cash_flow" and ts.get("p_from") and ts.get("p_to") and ts["p_from"] <= "2026-11-09" <= ts["p_to"]:
			r["cash_to_suppliers"] -= 200000
		if c["ham"] == "finance_balance_sheet" and ts.get("p_as_of") and ts["p_as_of"] >= "2026-11-09":
			r["cash"] += 200000

	def _mong(self, ma: str, i: int, c: dict) -> dict:
		"""Kỳ vọng của lời gọi — khác nppsale có chủ ý thì sửa ở đây, kèm lý do."""
		c = copy.deepcopy(c)
		m = c.get("mong_frappe") or c["mong"]
		if c["ham"] in ("finance_cash_flow", "finance_balance_sheet") and m["ok"]:
			self._bo_bu_tru(m["kq"][0], c)
		if c["ham"] == "bao_cao_cong_no":
			for k, v in m["kq"].items():
				if isinstance(v, list):
					# khoản 'return_credit' 50.000 kiểu cũ là dữ liệu chuyển (chỉ nằm ở `da_thu`), bản Frappe không có dòng thu
					m["kq"][k] = _sap([r for r in v if r["id"] != "thu:dk:50000"])
		if c["nguoi"] == "KHOA" and m["ok"] and isinstance(m["kq"], list):  # Q3: không có quyền xem giá vốn → null thay 0
			for r in m["kq"]:
				for k in ("cogs", "returns_cogs", "inventory"):
					if k in r:
						r[k] = None
		return c


del V  # bộ nạp bài của Frappe gom cả lớp cha nhập vào module
