"""Chuyển sổ npp.sale → site trống (P8): nhập trọn một sổ mẫu (mọi bảng đều có dữ liệu — xuất từ Postgres chạy đúng migration của nppsale) rồi so từng ô,
từng báo cáo với sổ cũ, và làm nghiệp vụ TIẾP trên số dư đầu kỳ.

	bench --site <site trống> run-tests --module nppsale.tests.test_chuyen_so      (site khác: bỏ qua — chỉ nhập được vào site trống)

`du_lieu/so_cu_mau.zip`: `so/` = kết quả `chuyen_doi/xuat.py`, `bao_cao.json` = các hàm báo cáo hỏi thẳng Postgres dưới từng vai, 30/11/2026."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
import uuid
import zipfile

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import flt
from PIL import Image

from nppsale.chuyen_doi import anh, doi_chieu, nhap
from nppsale.chuyen_doi import ra_soat as RS
from nppsale.chuyen_doi.bo import Bo
from nppsale.cong import api
from nppsale.cong import bang as B

ORG, NGAY = "a0000000-0000-4000-8000-00000000000a", "2026-12-01"
KH = "20000000-0000-4000-8000-00000000000"
TU, DEN = "2026-09-01", "2026-12-31"
THAM_SO = {"finance_cash_flow": {"p_from": TU, "p_to": DEN}, "finance_pnl": {"p_from": TU, "p_to": DEN}, "finance_balance_sheet": {"p_as_of": DEN},
	"dashboard_summary": {"p_period_start": "2026-11-30"}, "dashboard_channel_revenue": {"p_period_start": "2026-11-30"},
	"dashboard_top_customers": {"p_period_start": "2026-11-30", "p_limit": 5}, "bao_cao_so_ban": {"p_tu": TU, "p_den": DEN},
	"bao_cao_cong_no": {"p_tu_thu": "2026-11-01", "p_tu_90": "2026-11-30"}, "bao_cao_ton_kho": {"p_tu": "2026-11-01", "p_den": DEN}}
# vai không đọc được bảng giá nhập / giá lô thì cổng trả rỗng thay vì con số (Q10) — hai khoá này chỉ so ở vai văn phòng
GIA_VON = {"cogs", "returns_cogs", "unit_cost", "inventory"}


def _chuan(v, bo_khoa=()):
	if isinstance(v, dict):
		return {k: _chuan(x, bo_khoa) for k, x in sorted(v.items()) if x not in (None, "", []) and k not in bo_khoa}
	if isinstance(v, list):
		return sorted((_chuan(x, bo_khoa) for x in v), key=lambda x: json.dumps(x, sort_keys=True, default=str))
	return doi_chieu._chuan(v)


def setUpModule():
	co = [dt for dt in nhap.PHAI_TRONG if frappe.db.count(dt)]
	if co:
		raise unittest.SkipTest(f"site đang có dữ liệu ({', '.join(co[:3])}…) — bài này chỉ chạy trên site trống")


class TestChuyenSo(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		B.nap()
		cls.tm = tempfile.mkdtemp(prefix="npp_so_cu_")
		with zipfile.ZipFile(os.path.join(os.path.dirname(__file__), "du_lieu", "so_cu_mau.zip")) as z:
			z.extractall(cls.tm)
		cls.so = os.path.join(cls.tm, "so")
		with open(os.path.join(cls.tm, "bao_cao.json"), encoding="utf-8") as f:
			cls.vang = json.load(f)
		cls._commit, frappe.db.commit = frappe.db.commit, lambda *a, **k: None  # cả bài nằm trong một giao dịch, xong là site lại trống
		try:
			nhap.chay(cls.so, ORG, NGAY, bo_qua_chan=1)
		except BaseException as e:
			frappe.db.commit = cls._commit
			raise AssertionError(f"nhập không xong: {e}") from e  # SystemExit để lọt là bộ chạy test thoát luôn, không báo đỏ
		cls.bo = Bo(cls.so, ORG)
		doi_chieu.nap_id(cls.bo)
		cls.nv = {x["full_name"]: cls.bo.id[x["id"]] for x in cls.bo("users")}

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()
		frappe.db.commit = cls._commit
		frappe.clear_cache()
		shutil.rmtree(cls.tm, ignore_errors=True)
		super().tearDownClass()

	def setUp(self):
		frappe.db.savepoint("npp_chuyen")
		frappe.local._npp_co_luu_tru = None

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="npp_chuyen")
		frappe.local._npp_ngu_canh = None

	def _nhu(self, nguoi: str, ham, **k):
		frappe.set_user(self.nv[nguoi])
		frappe.local._npp_ngu_canh = None
		try:
			kq = ham(**k)
		finally:
			frappe.set_user("Administrator")
			frappe.local._npp_ngu_canh = None
		self.assertFalse(kq.get("error"), kq.get("error"))
		return kq["data"]

	def _rpc(self, nguoi, ten, **ts):
		return self._nhu(nguoi, api.rpc, ten=ten, tham_so=json.dumps(ts))

	def _doc(self, nguoi, bang, select="*", **loc):
		return self._nhu(nguoi, api.truy_van, yeu_cau=json.dumps({"bang": bang, "select": select,
			"loc": [{"op": "eq", "cot": k, "gt": v} for k, v in loc.items()]}))

	def _no(self, khach, **k):
		return self._doc("Chủ A", "receivables", customer_id=self.bo.id[KH + khach], **k)

	# ------------------------------------------------------------------------------------------------ khớp sổ cũ
	def test_khop_tung_o(self):
		self.assertEqual(doi_chieu.so(self.bo), [])
		# còn lại: dữ liệu mẫu đặt chuỗi vô nghĩa (số HĐĐT có khoảng trắng, id khách nhét vào JSON cấu hình lương)
		mau = {"misa_invoice_snapshots.inv_no_norm", "hr_salary_config.target_tiers", "hr_salary_config.bypass_attendance_roles", "hr_salary_config (thiếu dòng)"}
		self.assertEqual({k: v for k, v in doi_chieu.tung_o(self.bo).items() if k not in mau}, {})

	def test_bao_cao_theo_tung_vai(self):
		"""Báo cáo của site mới (sổ thật + lưu trữ) = hàm Postgres của sổ cũ, dưới từng vai — không mất, không đếm hai lần."""
		doi = {**self.bo.id, **{x["id"]: x["batch_code"] for x in self.bo("batches")}}
		for dt in ("NPP LS Cong No", "NPP LS Cong No NCC"):
			doi.update(frappe.get_all(dt, filters={"cong_no_moi": ("is", "set")}, fields=["name", "cong_no_moi"], as_list=True))

		def moi(v):
			if isinstance(v, dict):
				return {doi.get(k, k): moi(x) for k, x in v.items()}
			return [moi(x) for x in v] if isinstance(v, list) else doi.get(v, v) if isinstance(v, str) else v

		n = 0
		for khoa, cu in self.vang.items():
			nguoi, ham = khoa.split("|")
			if isinstance(cu, dict) and "loi" in cu:
				continue
			ds = self._rpc(nguoi, ham, **THAM_SO.get(ham, {}))
			if len(cu) == 1 and list(cu[0]) == [ham]:
				cu = cu[0][ham]
			elif not isinstance(ds, list):
				cu = cu[0] if cu else None
			# `dso` chia theo số ngày tới HÔM NAY; id lô mang thêm vùng kho; `tinh_lai_gia_von` chỉ có ở cổng
			bo = {"dso", "tinh_lai_gia_von"} | ({"id"} if ham == "bao_cao_ton_kho" else set()) | (GIA_VON if nguoi.startswith("NV") else set())
			with self.subTest(khoa):
				self.assertEqual(_chuan(ds, bo), _chuan(moi(cu), bo))
				n += 1
		self.assertGreater(n, 60)

	def test_khong_chan_thi_khong_nhap(self):
		kq = RS.soat(Bo(self.so, ORG))
		self.assertTrue(any("phiếu trả Nháp / Chờ xử lý" in x for x in kq["chan"]), kq)
		with self.assertRaisesRegex(SystemExit, "Chỉ nhập vào site trống"):
			nhap.chay(self.so, ORG, NGAY, bo_qua_chan=1)

	def test_thu_muc_sai_bao_mot_cau(self):
		"""Lỗi hay gặp lúc gõ lệnh phải ra một câu: SystemExit, vì `bench execute` che lỗi khác bằng "name 'nppsale' is not defined"."""
		from nppsale.chuyen_doi.bo import Bo

		with self.assertRaisesRegex(SystemExit, "nhiều đơn vị.*NPP A.*NPP B"):
			Bo(self.so)
		with self.assertRaisesRegex(SystemExit, "không phải thư mục xuat.py"):
			Bo("/khong/co")

	def test_doi_chieu_bat_duoc_lech(self):
		no = frappe.db.get_value("NPP Cong No", {"con_no": (">", 0)}, "name")
		frappe.db.sql("UPDATE `tabNPP Cong No` SET `con_no` = `con_no` + 1000, `so_tien` = `so_tien` + 1000 WHERE `name` = %s", no)
		self.assertTrue(doi_chieu.so(self.bo))
		self.assertIn("receivables.amount", doi_chieu.tung_o(self.bo))

	# ------------------------------------------------------------------------------------------------ làm tiếp trên số dư đầu kỳ
	def test_thu_no_cu(self):
		no = next(x for x in self._no("1") if flt(x["amount"]) == 2988500)
		self.assertEqual((flt(no["paid"]), no["status"]), (1000000, "partial"))
		pt = self._rpc("Kế toán A", "create_cash_receipt", p={"customer_id": self.bo.id[KH + "1"], "lines": [{"receivable_id": no["id"], "amount": 988500}]})
		sau = next(x for x in self._no("1") if x["id"] == no["id"])
		self.assertEqual((flt(sau["amount"]), flt(sau["paid"]), sau["status"]), (2988500, 1988500, "partial"))
		self._rpc("Chủ A", "void_cash_receipt", p_receipt_id=pt, p_reason="nhầm")
		self.assertEqual(flt(next(x for x in self._no("1") if x["id"] == no["id"])["paid"]), 1000000)
		# trả hết → Đã thu; lần thu cũ + mới cùng trỏ về một khoản
		self._rpc("Kế toán A", "create_cash_receipt", p={"customer_id": self.bo.id[KH + "1"], "lines": [{"receivable_id": no["id"], "amount": 1988500}]})
		sau = next(x for x in self._no("1") if x["id"] == no["id"])
		self.assertEqual((flt(sau["paid"]), sau["status"]), (2988500, "paid"))
		self.assertEqual(sum(flt(x["amount"]) for x in self._doc("Chủ A", "payments", receivable_id=no["id"])), 2988500)

	def test_du_co_cu_tru_vao_no(self):
		"""Khách 2: dư có 150.000 từ phiếu trả cũ, nợ 1.700.000 — cấn trừ ở phiếu thu."""
		ds = self._no("2")
		am = next(x for x in ds if flt(x["amount"]) < 0)
		no = next(x for x in ds if flt(x["amount"]) == 1800000)
		self.assertEqual((flt(am["amount"]), flt(am["paid"])), (-250000, -100000))
		self._rpc("Kế toán A", "create_cash_receipt", p={"customer_id": self.bo.id[KH + "2"], "use_credit": 150000, "method": "cash",
			"lines": [{"receivable_id": no["id"], "amount": 150000}]})
		ds = {x["id"]: x for x in self._no("2")}
		self.assertEqual((flt(ds[am["id"]]["paid"]), ds[am["id"]]["status"], flt(ds[no["id"]]["paid"])), (-250000, "paid", 250000))

	def test_ban_tiep_tu_ton_dau_ky(self):
		sp = self.bo.id["30000000-0000-4000-8000-000000000001"]
		ton = flt(self._rpc("Chủ A", "ton_ban_theo_hang")[sp])
		dv = frappe.db.get_value("Item", sp, "stock_uom")
		don = self._rpc("Chủ A", "create_order_with_lines", p={"client_request_id": str(uuid.uuid4()),
			"order": {"customer_id": self.bo.id[KH + "1"], "payment_terms": "COD", "status": "submitted", "subtotal": 50000, "vat": 0, "total": 50000},
			"lines": [{"product_id": sp, "unit_name": dv, "quantity": 5, "unit_price": 10000, "line_discount": 0, "line_total": 50000,
				"vat_rate": 0, "conversion_factor": 1}]})[0]
		self.assertEqual(don["order_code"], "DH-0007")  # sổ cũ tới DH-0006
		dong = self._rpc("Chủ A", "get_invoiceable_lines", p_order_id=don["order_id"])[0]
		hd = self._rpc("Chủ A", "post_invoice", p={"order_id": don["order_id"], "lines": [{"order_line_id": dong["order_line_id"], "product_id": sp,
			"unit_name": dv, "quantity": 5, "unit_price": 10000, "line_discount": 0, "vat_rate": 0, "conversion_factor": 1}]})[0]
		self.assertEqual(flt(self._rpc("Chủ A", "ton_ban_theo_hang")[sp]), ton - 5)
		self.assertEqual({flt(x["amount"]) for x in self._no("1", invoice_id=hd["invoice_id"])}, {50000})

	def test_nvbh_chi_thay_cua_minh(self):
		ds = self._doc("NV Một", "sales_orders", "order_code,sales_user_id")
		self.assertEqual({x["order_code"] for x in ds}, {"DH-0002", "DH-0003", "DH-0004"})
		don = {x["id"] for x in self._doc("NV Một", "sales_orders", "id")}
		for bang in ("order_status_history", "order_activity_log"):
			nk = {x["order_id"] for x in self._doc("NV Một", bang, "order_id")}
			self.assertTrue(nk and nk <= don, (bang, nk))
			self.assertGreater(len(self._doc("Chủ A", bang, "id")), len(self._doc("NV Một", bang, "id")))

	def test_link_cu(self):
		"""Link Zalo cũ: danh mục đổi id thì 302 sang mã mới, chứng từ cũ mở thẳng bằng UUID."""
		from frappe.utils import set_request
		from frappe.website.serve import get_response

		cu = getattr(frappe.local, "request", None)
		self.addCleanup(lambda: setattr(frappe.local, "request", cu))

		def mo(duong, hoi=""):
			set_request(method="GET", path=duong, query_string=hoi)
			return get_response()

		moi = self.bo.id[KH + "1"]
		r = mo(f"/nppsale/customers/{KH}1", "tab=no")
		self.assertEqual((r.status_code, r.headers["Location"]), (302, f"/nppsale/customers/{moi}?tab=no"))
		nv = self.bo("users")[0]["id"]
		self.assertIn("/nppsale/settings/users/", mo(f"/nppsale/settings/users/{nv}").headers["Location"])
		hd = next(x["id"] for x in self.bo("sales_invoices"))
		for duong in (f"/nppsale/customers/{moi}", f"/nppsale/customers/{uuid.uuid4()}", f"/nppsale/sales-invoices/{hd}"):
			self.assertEqual(mo(duong).status_code, 200, duong)
		self.assertEqual(len(self._doc("Chủ A", "sales_invoices", "id", id=hd)), 1)

	# ------------------------------------------------------------------------------------------------ ảnh
	def test_nap_anh(self):
		cu = sorted({anh.duong_cu(x["photo_url"]) for b in anh.BANG_ANH for x in self.bo(b)})
		kho = os.path.join(self.tm, "anh")
		thieu = anh.nap(self.so, kho, ORG)
		self.assertEqual((thieu["nap_moi"], thieu["thieu_tep"]), (0, cu))
		for i, x in enumerate(cu):
			os.makedirs(os.path.dirname(os.path.join(kho, x)), exist_ok=True)
			Image.new("RGB", (8, 8), (i * 40, 0, 0)).save(os.path.join(kho, x), "JPEG")
		with open(os.path.join(kho, cu[0]), "rb+") as f:
			f.truncate(20)  # một ảnh hỏng không được làm hỏng cả lượt
		kq = anh.nap(self.so, kho, ORG)
		self.assertEqual((kq["nap_moi"], len(kq["hong"])), (len(cu) - 1, 1))
		Image.new("RGB", (8, 8)).save(os.path.join(kho, cu[0]), "JPEG")
		self.assertEqual(anh.nap(self.so, kho, ORG)["nap_moi"], 1)
		self.assertEqual(anh.nap(self.so, kho, ORG)["nap_moi"], 0)
		a = self._doc("Chủ A", "customer_photos", "photo_url,customer_id")[0]
		ten = frappe.db.get_value("File", {"npp_duong_dan": a["photo_url"].removeprefix("/storage/v1/object/public/")}, ["name", "attached_to_name", "is_private"])
		self.assertEqual(ten[1:], (a["customer_id"], 1))

	def test_duong_anh_cu(self):
		goc = f"https://x.supabase.co/storage/v1/object/public/customer-photos/{ORG}/{KH}1/2-17.jpg"
		self.assertEqual(anh.duong_cu(goc + "?t=1"), f"customer-photos/{ORG}/{KH}1/2-17.jpg")
		for sai in (None, "", "data:image/png;base64,xx", goc.replace("https", "file"), goc.replace("/2-17", "/../2-17"), goc.replace("customer-photos", "pod-photos")):
			self.assertIsNone(anh.duong_cu(sai), sai)
