"""Lưu trữ chứng từ trước ngày cắt (P8): bảng `NPP LS *` chỉ đọc, cổng gộp sổ thật + lưu trữ (nppsale.cong.sql — nguồn gộp), RLS, chặn ghi, sao lưu.

	bench --site poc.local run-tests --module nppsale.tests.test_luu_tru
"""
from __future__ import annotations

import json
import uuid

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from nppsale.cong import api
from nppsale.cong import bang as B
from nppsale.cong.bang import _luu_tru as LT
from nppsale.lich import sao_luu as SL
from nppsale.tests import test_phieu_thu as PT
from nppsale.tests import test_xuat_hang as XH
from nppsale.tests.test_tao_don import dung_nen


def chen(dt: str, cot: dict, ten: str | None = None) -> str:
	"""Chèn thẳng một dòng lưu trữ như công cụ nhập (id = UUID cũ)."""
	ten = ten or str(uuid.uuid4())
	gio = cot.get("created_at") or now_datetime()
	d = {"name": ten, "owner": "Administrator", "modified_by": "Administrator", "creation": gio, "modified": gio, "docstatus": 0, "idx": 0, **cot}
	frappe.db.bulk_insert(dt, list(d), [tuple(d.values())])
	return ten


class TestLuuTru(IntegrationTestCase):
	_goi, _ok, _loi, _hd = (getattr(PT.TestPhieuThu, k) for k in ("_goi", "_ok", "_loi", "_hd"))

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		B.nap()
		with open(XH.VANG, encoding="utf-8") as f:
			cls.vang = json.load(f)

	def setUp(self):
		frappe.db.savepoint("npp_test")
		frappe.local._npp_cai_dat_ban = frappe.local._npp_co_luu_tru = None
		self.ma = dung_nen(self.vang["nen"])
		XH.dung_kho(self.vang["nen"], self.ma)
		self.moi = self._hd()  # một tờ trên sổ thật
		self.khach = frappe.db.get_value("Sales Invoice", self.moi, "customer")
		self.sp = frappe.db.get_value("Sales Invoice Item", {"parent": self.moi}, "item_code")
		self.a, self.b = self.ma["u:sales_a"], next(v for k, v in self.ma.items() if k.startswith("u:sales") and k != "u:sales_a")
		self._so_cu()

	def tearDown(self):
		frappe.db.rollback(save_point="npp_test")
		frappe.set_user("Administrator")
		frappe.local._npp_ngu_canh = frappe.local._npp_co_luu_tru = frappe.local._npp_cai_dat_ban = None

	def _so_cu(self):
		"""Ba đơn + ba HĐ cũ (A, B, A), HĐ đầu có một phiếu trả tự sinh 30.000 và một phiếu thu."""
		self.don, self.hd, self.dong = [], [], []
		for i, nv in enumerate((self.a, self.b, self.a)):
			luc = f"2025-0{i + 1}-10 03:00:00"
			o = chen("NPP LS Don Hang", {"order_code": f"DH-CU-{i}", "tim_kd": f"dh-cu-{i}", "customer_id": self.khach, "sales_user_id": nv,
				"order_date": f"2025-0{i + 1}-10", "status": "completed", "subtotal": 100000, "total": 100000 * (i + 1), "created_at": luc})
			chen("NPP LS Don Hang Dong", {"order_id": o, "product_id": self.sp, "unit_name": "chai", "quantity": 10, "unit_price": 10000,
				"line_total": 100000, "conversion_factor": 1, "vat_rate_theo_sp": 1, "discount_pct": 0})
			h = chen("NPP LS Hoa Don", {"invoice_code": f"HD-CU-{i}", "tim_kd": f"hd-cu-{i}", "order_id": o, "customer_id": self.khach, "sales_user_id": nv,
				"invoice_date": f"2025-0{i + 1}-10", "status": "posted", "subtotal": 100000, "total": 100000 * (i + 1), "created_at": luc, "discount_pct": 5})
			self.dong.append(chen("NPP LS Hoa Don Dong", {"invoice_id": h, "product_id": self.sp, "unit_name": "chai", "quantity": 10, "unit_price": 10000,
				"line_total": 100000, "conversion_factor": 1, "vat_rate": 0}))
			self.don.append(o)
			self.hd.append(h)
		self.tra = chen("NPP LS Phieu Tra", {"return_code": "PT-CU-0", "customer_id": self.khach, "order_id": self.don[0], "invoice_id": self.hd[0],
			"credit_with_invoice": 1, "status": "submitted", "credit_note_amount": 30000, "requested_by": self.a, "sales_user_id": self.a,
			"return_date": "2025-01-10", "revenue_date": "2025-01-10"})
		self.thu = chen("NPP LS Phieu Thu", {"receipt_code": "PTH-CU-0", "receipt_date": "2025-01-11", "collected_by": self.b, "status": "posted",
			"submitted_amount": 70000, "created_at": "2025-01-11 03:00:00"})
		chen("NPP LS Phieu Thu Dong", {"receipt_id": self.thu, "invoice_id": self.hd[0], "amount": 70000, "kind": "receivable"})
		frappe.local._npp_co_luu_tru = None  # cờ nhớ theo request — bài chèn dữ liệu lưu trữ giữa chừng

	def _doc(self, nguoi: str, **yc):
		frappe.set_user(self.ma["u:" + nguoi])
		frappe.local._npp_ngu_canh = None
		try:
			kq = api.truy_van(yeu_cau=json.dumps(yc))
		finally:
			frappe.set_user("Administrator")
			frappe.local._npp_ngu_canh = None
		self.assertNotIn("error", kq, kq)
		return kq

	# ------------------------------------------------------------------------------------------------ đọc gộp
	def test_danh_sach_sap_phan_trang_dem(self):
		loc = [{"op": "eq", "cot": "customer_id", "gt": self.khach}]
		tt = [{"cot": "invoice_date", "tang": False}, {"cot": "id", "tang": True}]
		het = self._doc("owner", bang="sales_invoices", select="id,invoice_code,total,luu_tru", loc=loc, thu_tu=tt, count="exact")
		self.assertEqual([d["id"] for d in het["data"]], [self.moi, *self.hd[::-1]])
		self.assertEqual([d["luu_tru"] for d in het["data"]], [False, True, True, True])
		self.assertEqual(het["count"], 4)
		# trang 2 (bỏ 1 lấy 2) vắt qua cả hai nguồn — giới hạn đẩy vào từng nhánh phải là 1 + 2
		trang = self._doc("owner", bang="sales_invoices", select="id", loc=loc, thu_tu=tt, range=[1, 2], count="exact")
		self.assertEqual(([d["id"] for d in trang["data"]], trang["count"]), (self.hd[:0:-1], 4))
		self.assertEqual([d["id"] for d in self._doc("owner", bang="sales_invoices", select="id", loc=loc, thu_tu=tt, range=[3, 9])["data"]], [self.hd[0]])
		# chi tiết theo UUID cũ (link Zalo): dòng, khách, đơn lồng
		ct = self._doc("owner", bang="sales_invoices", select="*,sales_invoice_lines(*),customer:customers(store_name),order:sales_orders(order_code)",
			loc=[{"op": "eq", "cot": "id", "gt": self.hd[1]}], mot="one")["data"]
		self.assertEqual((ct["invoice_code"], len(ct["sales_invoice_lines"]), ct["order"]["order_code"], ct["discount_pct"]), ("HD-CU-1", 1, "DH-CU-1", 5))
		self.assertIsNotNone(ct["customer"]["store_name"])
		dong = self._doc("owner", bang="sales_order_lines", select="vat_rate,discount_pct", loc=[{"op": "eq", "cot": "order_id", "gt": self.don[0]}])
		self.assertEqual(dong["data"], [{"vat_rate": None, "discount_pct": None}])

	def test_gop_nhom_inner_va_con_lai(self):
		loc = [{"op": "eq", "cot": "customer_id", "gt": self.khach}, {"op": "lt", "cot": "invoice_date", "gt": "2025-12-31"}]
		self.assertEqual(self._doc("owner", bang="sales_invoices", select="status,total.sum(),count()", loc=loc)["data"],
			[{"status": "posted", "sum": 600000, "count": 3}])
		# còn lại = tổng − phiếu trả đã trừ
		self.assertEqual(self._doc("owner", bang="v_hoa_don_con_lai", select="con_lai.sum()", loc=loc)["data"][0]["sum"], 570000)
		# lọc theo sản phẩm: bảng dòng nhúng !inner
		sp = [*loc, {"op": "eq", "cot": "loc_sp.product_id", "gt": self.sp}]
		self.assertEqual(self._doc("owner", bang="sales_invoices", select="id,loc_sp:sales_invoice_lines!inner(product_id)", loc=sp, count="exact")["count"], 3)
		gop = self._doc("owner", bang="sales_invoices", select="count(),customer:customers!inner(channel)", loc=loc)["data"]
		self.assertEqual(sum(d["count"] for d in gop), 3)

	def test_rls_nvbh(self):
		tt = [{"cot": "invoice_date", "tang": True}]
		loc = [{"op": "lt", "cot": "invoice_date", "gt": "2025-12-31"}]
		self.assertEqual([d["id"] for d in self._doc("sales_a", bang="sales_invoices", select="id", loc=loc, thu_tu=tt)["data"]], [self.hd[0], self.hd[2]])
		don = [{"op": "in", "cot": "id", "gt": self.don}]
		self.assertEqual({d["id"] for d in self._doc("sales_a", bang="sales_orders", select="id", loc=don)["data"]}, {self.don[0], self.don[2]})
		self.assertEqual(self._doc("sales_a", bang="sales_order_lines", select="id", loc=[{"op": "eq", "cot": "order_id", "gt": self.don[1]}])["data"], [])
		self.assertEqual(self._doc("sales_a", bang="cash_receipts", select="id", loc=[{"op": "eq", "cot": "id", "gt": self.thu}])["data"], [])
		self.assertEqual(len(self._doc("owner", bang="cash_receipts", select="id", loc=[{"op": "eq", "cot": "id", "gt": self.thu}])["data"]), 1)
		self.assertEqual(len(self._doc("sales_a", bang="returns", select="id", loc=[{"op": "eq", "cot": "id", "gt": self.tra}])["data"]), 1)
		# nháp cũ của người khác: kể cả chủ NPP cũng không thấy (mig 161)
		frappe.db.sql("UPDATE `tabNPP LS Don Hang` SET `status` = 'draft' WHERE `name` = %s", self.don[1])
		self.assertEqual({d["id"] for d in self._doc("owner", bang="sales_orders", select="id", loc=don)["data"]}, {self.don[0], self.don[2]})

	def test_chua_co_luu_tru_thi_nhu_cu(self):
		for dt in ("Don Hang", "Hoa Don"):
			frappe.db.sql(f"DELETE FROM `tabNPP LS {dt}`")
		frappe.local._npp_co_luu_tru = None
		if LT.co_du_lieu():
			self.skipTest("site đã có dữ liệu lưu trữ khác")
		d = self._doc("owner", bang="sales_invoices", select="*", loc=[{"op": "eq", "cot": "id", "gt": self.moi}], mot="one")["data"]
		self.assertNotIn("luu_tru", d)

	# ------------------------------------------------------------------------------------------------ chặn ghi
	def test_chan_ghi(self):
		for ten, ts in (("cancel_invoice", {"p_invoice_id": self.hd[0]}), ("post_invoice", {"p": {"order_id": self.don[0], "lines": []}})):
			self.assertIn("LUU_TRU", self._loi("owner", ten, ts)["message"], ten)
		frappe.set_user(self.ma["u:owner"])
		frappe.local._npp_ngu_canh = None
		try:
			kq = api.truy_van(yeu_cau=json.dumps({"bang": "sales_orders", "hanh_dong": "update", "gia_tri": {"notes": "x"},
				"loc": [{"op": "eq", "cot": "id", "gt": self.don[0]}]}))
		finally:
			frappe.set_user("Administrator")
			frappe.local._npp_ngu_canh = None
		self.assertIn("LUU_TRU", kq["error"]["message"])
		self.assertFalse(LT.la_luu_tru([self.moi, "x", None, 5, str(uuid.uuid4())]))

	def test_doctype_chi_doc(self):
		d = frappe.get_doc("NPP LS Hoa Don", self.hd[0])
		d.total = 1
		self.assertRaises(frappe.PermissionError, d.save, ignore_permissions=True)
		self.assertRaises(frappe.PermissionError, frappe.delete_doc, "NPP LS Hoa Don", self.hd[0], ignore_permissions=True, force=True)
		self.assertRaises(frappe.PermissionError, frappe.get_doc({"doctype": "NPP LS Hoa Don", "name": str(uuid.uuid4())}).insert, ignore_permissions=True)

	# ------------------------------------------------------------------------------------------------ sao lưu
	def test_sao_luu(self):
		commit, frappe.db.commit = frappe.db.commit, lambda *a, **k: None
		try:
			frappe.db.delete("NPP Sao Luu")
			dem = lambda: frappe.db.count("NPP Thong Bao", {"tieu_de": "Chưa có bản sao lưu mới trong 26 giờ"})  # noqa: E731
			n0 = dem()
			kq = SL.kiem()
			self.assertEqual((kq["on"], dem() - n0), (False, kq["nhac"]))
			self.assertGreaterEqual(kq["nhac"], 1)
			luot = SL.ghi_ket_qua(loai="tay")
			self.assertFalse(SL.kiem()["on"])  # đang chạy chưa phải thành công
			SL.ghi_ket_qua("thanh_cong", luot=luot, kich_thuoc_mb=12, dich="x:y")
			self.assertTrue(SL.kiem()["on"])
			self.assertRaises(frappe.ValidationError, SL.ghi_ket_qua, "that_bai", luot)
			self.assertRaises(frappe.ValidationError, SL.ghi_ket_qua, "thanh_cong", la="x")
			frappe.db.set_value("NPP Sao Luu", luot, "ket_thuc", add_to_date(now_datetime(), hours=-27))
			self.assertFalse(SL.kiem()["on"])
		finally:
			frappe.db.commit = commit

