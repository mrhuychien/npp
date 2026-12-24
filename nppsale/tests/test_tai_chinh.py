"""Phiếu chi chi phí (cổng `expenses` / `expense_categories` + bút toán `BTC-`) và ba hàm tài chính trên Sổ BC (P6-5).

Số của `finance_*` theo từng người / kỳ so ở bài vàng (VB-A16, E06–E08, E11); ở đây: đường GHI thật của phiếu chi, bút toán đi theo phiếu, quyền theo
vai, ngày / giờ của ba hàm, tham số NULL."""
from __future__ import annotations

import frappe

from .test_bao_cao import GIO_DOC, _TrenSoBC

T11 = {"p_from": "2026-11-01", "p_to": "2026-11-30"}
T12 = {"p_from": "2026-12-01", "p_to": "2026-12-31"}


class TestTaiChinh(_TrenSoBC):
	def _ghi(self, nguoi, bang, hanh_dong, gia_tri=None, ten=None):
		yc = {"bang": bang, "hanh_dong": hanh_dong, "select": "*"}
		if gia_tri is not None:
			yc["gia_tri"] = gia_tri
		if ten:
			yc["loc"] = [{"op": "eq", "cot": "id", "gt": ten}]
		return self._cong(self._email_cua(nguoi), yc, GIO_DOC)

	def _dm(self, ma, nhom):
		ket = self._ghi("CHU", "expense_categories", "insert", {"org_id": self.sd.ma["org"], "code": ma, "name": ma, "bucket": nhom})
		self.assertNotIn("error", ket, ket)
		return ket["data"][0]["id"]

	def _phieu(self, **k):
		ket = self._ghi("KT", "expenses", "insert", {"org_id": self.sd.ma["org"], "expense_date": "2026-11-05", "amount": 100000, **k})
		self.assertNotIn("error", ket, ket)
		return ket["data"][0]

	def _so(self, ham, nguoi="CHU", **ts):
		ket = self._rpc(nguoi, ham, ts)
		self.assertNotIn("error", ket, ket)
		self.assertEqual(len(ket["data"]), 1)
		return ket["data"][0]

	def _but_toan(self, ten, docstatus=1):
		"""{loại: (ngày, TK nợ, TK có, tiền)} của các bút toán đang ghi sổ — đọc từ SỔ CÁI."""
		ra = {}
		for je in frappe.get_all("Journal Entry", filters={"npp_phieu_chi": ten, "docstatus": docstatus}, fields=["name", "npp_loai"]):
			gl = frappe.get_all("GL Entry", filters={"voucher_no": je.name, "is_cancelled": 0}, fields=["account", "debit", "credit", "posting_date"])
			no, co = [g for g in gl if g.debit], [g for g in gl if g.credit]
			self.assertEqual((len(no), len(co)), (1, 1), gl)
			self.assertEqual(no[0].debit, co[0].credit)
			self.assertNotIn(je.npp_loai, ra)
			ra[je.npp_loai] = (str(no[0].posting_date), no[0].account, co[0].account, no[0].debit)
		return ra

	def _tk(self):
		from nppsale.rpc.cong_no_ncc import _tk_tien
		from nppsale.thiet_lap.kho_mua import cai_dat_kho

		cd = cai_dat_kho()
		return cd.tk_chi_phi_mac_dinh, cd.tk_chi_phi_phai_tra, _tk_tien("cash", cd), _tk_tien("transfer", cd)

	def test_vong_doi_phieu_chi(self):
		cp, pt, mat, bank = self._tk()
		dm = self._dm("T-THUE-KHO", "operating")
		p0, d0, b0 = self._so("finance_pnl", **T11), self._so("finance_cash_flow", **T11), self._so("finance_balance_sheet", p_as_of="2026-11-30")

		def chenh(ten, moi, cu):
			return {k: moi[k] - cu[k] for k in moi if moi[k] != cu[k]}

		def do(as_of="2026-11-30"):
			return (chenh("pnl", self._so("finance_pnl", **T11), p0), chenh("tien", self._so("finance_cash_flow", **T11), d0),
				chenh("cd", self._so("finance_balance_sheet", p_as_of=as_of), b0))

		# chưa trả: chi phí ghi nhận, nợ chi phí phải trả, không đụng tiền
		x = self._phieu(category_id=dm, is_paid=False, description="Thuê kho", payment_method=None)
		self.assertEqual((x["created_by"], x["is_paid"], x["amount"], x["source_type"]), (self._email_cua("KT"), False, 100000, None))
		self.assertEqual(self._but_toan(x["id"]), {"chi_phi": ("2026-11-05", cp, pt, 100000)})
		self.assertEqual(do(), ({"exp_operating": 100000, "total_expenses": 100000}, {}, {"unpaid_expenses": 100000}))

		# trả ngày khác (23:30 30/11 giờ VN — còn trong tháng 11): bút toán ghi nhận GIỮ NGUYÊN tờ, thêm bút toán trả
		je = frappe.db.get_value("NPP Phieu Chi", x["id"], "but_toan_ghi_nhan")
		self.assertEqual(len(self._ghi("KT", "expenses", "update", {"is_paid": True, "paid_at": "2026-11-30T16:30:00.000Z", "payment_method": "transfer"},
			x["id"])["data"]), 1)
		self.assertEqual(self._but_toan(x["id"]), {"chi_phi": ("2026-11-05", cp, pt, 100000), "tra_chi_phi": ("2026-11-30", pt, bank, 100000)})
		self.assertEqual(frappe.db.get_value("NPP Phieu Chi", x["id"], "but_toan_ghi_nhan"), je)
		self.assertEqual(do(), ({"exp_operating": 100000, "total_expenses": 100000}, {"cash_to_expenses": 100000}, {"cash": -100000}))

		# sửa diễn giải: không đụng sổ cái; sửa tiền + ngày: huỷ + amend, sổ cái chỉ còn số mới
		self._ghi("KT", "expenses", "update", {"description": "Thuê kho T11"}, x["id"])
		self.assertEqual(frappe.db.count("Journal Entry", {"npp_phieu_chi": x["id"], "docstatus": 2}), 0)
		self._ghi("KT", "expenses", "update", {"amount": 150000, "expense_date": "2026-11-06"}, x["id"])
		self.assertEqual(self._but_toan(x["id"]), {"chi_phi": ("2026-11-06", cp, pt, 150000), "tra_chi_phi": ("2026-11-30", pt, bank, 150000)})
		self.assertEqual(frappe.db.get_value("NPP Phieu Chi", x["id"], "but_toan_ghi_nhan"), f"{je}-1")

		# trả lại trạng thái chưa trả: bút toán trả bị huỷ; trả ngay trong ngày chi: một bút toán Nợ chi phí / Có tiền
		self._ghi("KT", "expenses", "update", {"is_paid": False, "paid_at": None}, x["id"])
		self.assertEqual(self._but_toan(x["id"]), {"chi_phi": ("2026-11-06", cp, pt, 150000)})
		self._ghi("KT", "expenses", "update", {"is_paid": True, "paid_at": "2026-11-06T03:00:00Z", "payment_method": "cash"}, x["id"])
		self.assertEqual(self._but_toan(x["id"]), {"chi_phi": ("2026-11-06", cp, mat, 150000)})

		# kế toán không xoá được (RLS), chủ xoá: sổ cái sạch, ba hàm về số cũ
		self.assertEqual(self._ghi("KT", "expenses", "delete", ten=x["id"]).get("data") or [], [])
		self.assertTrue(frappe.db.exists("NPP Phieu Chi", x["id"]))
		self.assertNotIn("error", self._ghi("CHU", "expenses", "delete", ten=x["id"]))
		self.assertFalse(frappe.db.exists("NPP Phieu Chi", x["id"]))
		self.assertEqual(self._but_toan(x["id"]), {})
		self.assertEqual(do(), ({}, {}, {}))

	def test_ngay_nhom_va_vai(self):
		"""pnl theo NGÀY CHI, dòng tiền theo LÚC TRẢ (nửa đêm giờ VN); phiếu không danh mục → `other`; vai không đọc `expenses` thì 0; NULL → 0."""
		p11, p12 = self._so("finance_pnl", **T11), self._so("finance_pnl", **T12)
		d11, d12 = self._so("finance_cash_flow", **T11), self._so("finance_cash_flow", **T12)
		nhom = {n: self._dm(f"T-{n}", n) for n in ("cogs", "operating", "hr", "financial", "tax")}
		for i, dm in enumerate(nhom.values(), 1):
			self._phieu(category_id=dm, amount=i * 1000, expense_date="2026-11-30", is_paid=False)
		self._phieu(amount=6000, expense_date="2026-11-30", is_paid=True, paid_at="2026-11-30T17:00:00Z", payment_method="cash")  # 00:00 01/12 VN
		self._phieu(amount=7000, expense_date="2026-12-01", is_paid=True, paid_at="2026-11-30T16:59:59Z", payment_method="cash")
		m11, m12 = self._so("finance_pnl", **T11), self._so("finance_pnl", **T12)
		self.assertEqual({k: m11[k] - p11[k] for k in m11 if m11[k] != p11[k]}, {"exp_cogs": 1000, "exp_operating": 2000, "exp_hr": 3000,
			"exp_financial": 4000, "exp_tax": 5000, "exp_other": 6000, "total_expenses": 21000})
		self.assertEqual({k: m12[k] - p12[k] for k in m12 if m12[k] != p12[k]}, {"exp_other": 7000, "total_expenses": 7000})
		self.assertEqual(self._so("finance_cash_flow", **T11)["cash_to_expenses"] - d11["cash_to_expenses"], 7000)
		self.assertEqual(self._so("finance_cash_flow", **T12)["cash_to_expenses"] - d12["cash_to_expenses"], 6000)
		for ai in ("QL", "KT"):
			self.assertEqual(self._so("finance_pnl", ai, **T11), m11, ai)
		for ai in ("TK", "NV_AN"):
			self.assertEqual(self._so("finance_pnl", ai, **T11)["total_expenses"], 0, ai)
			self.assertEqual(self._so("finance_cash_flow", ai, **T11)["cash_to_expenses"], 0, ai)
			self.assertEqual(self._so("finance_balance_sheet", ai, p_as_of="2026-12-31")["unpaid_expenses"], 0, ai)
			ket = self._cong(self._email_cua(ai), {"bang": "expenses", "select": "id"}, GIO_DOC)
			self.assertEqual(ket["data"], [], ai)
			loi = self._ghi(ai, "expenses", "insert", {"org_id": self.sd.ma["org"], "expense_date": "2026-11-05", "amount": 1})
			self.assertEqual(loi["error"]["code"], "42501", (ai, loi))
		self.assertIsNone(self._so("finance_pnl", "NV_AN", **T11)["cogs"])
		self.assertIsNone(self._so("finance_balance_sheet", "NV_AN", p_as_of="2026-11-30")["inventory"])
		for ts in ({}, {"p_from": "2026-11-01", "p_to": None}, {"p_from": "2026-12-01", "p_to": "2026-11-01"}):
			self.assertEqual(set(self._so("finance_pnl", **ts).values()), {0}, ts)
			self.assertEqual(set(self._so("finance_cash_flow", **ts).values()), {0}, ts)
		khong, co = self._so("finance_balance_sheet"), self._so("finance_balance_sheet", p_as_of="2026-12-31")
		self.assertEqual((khong["cash"], khong["unpaid_expenses"]), (0, 0))
		self.assertEqual((khong["accounts_receivable"], khong["inventory"]), (co["accounts_receivable"], co["inventory"]))

	def test_danh_muc_va_rang_buoc(self):
		org = self.sd.ma["org"]
		dm = self._dm("T-DM", "other")
		self.assertEqual(self._ghi("CHU", "expense_categories", "insert", {"org_id": org, "code": "T-DM", "name": "x", "bucket": "other"})["error"]["code"],
			"23505")
		self.assertEqual(self._ghi("CHU", "expense_categories", "insert", {"org_id": org, "code": "T-2", "name": "x", "bucket": "la"})["error"]["code"],
			"23514")
		self.assertEqual(self._ghi("NV_AN", "expense_categories", "delete", ten=dm).get("data") or [], [])
		self._phieu(category_id=dm)
		self.assertEqual(self._ghi("CHU", "expense_categories", "delete", ten=dm)["error"]["code"], "23503")
		for gt, ma in (({"amount": -1}, "23514"), ({"amount": None}, "23502"), ({"category_id": "khong-co"}, "23503"), ({"payment_method": "la"}, "23514")):
			ket = self._ghi("KT", "expenses", "insert", {"org_id": org, "expense_date": "2026-11-05", "amount": 1, **gt})
			self.assertEqual(ket["error"]["code"], ma, (gt, ket))
		self.assertEqual(self._phieu(amount=0)["amount"], 0)  # phiếu 0 đ: hợp lệ, không bút toán
