"""Điểm bán cần cập nhật: lọc + đếm theo nhân viên (mig 264), Chờ duyệt + Đã duyệt mọi vai (mig 267) — sổ mẫu 13 điểm bán và kết quả
mong đợi chép từ bộ thử nppsale `scripts/sql/thu-267-diem-ban-da-duyet.sql`.

	bench --site poc.local run-tests --module nppsale.tests.test_diem_ban_theo_nv
"""
import datetime
import uuid

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime

from nppsale.cong import bang as B
from nppsale.tests.test_anh_diem_ban import _nv, _rpc

DAU = "Thử267 "
CO_VI_TRI = (3, 4, 6, 7, 9, 10, 11, 12, 13)
PHAN_CONG = ((1, "A"), (2, "A"), (3, "A"), (4, "B"), (4, "A", "secondary"), (6, "A", "primary", "inactive"), (7, "A"), (8, "A"), (8, "B"), (9, "A"),
	(10, "A"), (11, "C"), (12, "D"))
CO_ANH = (2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13)
DUYET_GIO = {4: 120, 6: 144, 7: 240, 8: 72, 9: 48, 10: 24, 12: 1, 13: 1}  # đã duyệt cách đây mấy giờ (13: người duyệt đã xoá)


class TestDiemBanTheoNv(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		B.nap()

	def setUp(self):
		frappe.db.savepoint("npp_test")
		self.addCleanup(self._don_dep)
		self.chu = _nv("0917000821", "owner").user
		self.nv = {}
		for i, k in enumerate("ABCD"):
			self.nv[k] = _nv(f"091700083{i}", "sales").user
		self.kh = {}
		luc = now_datetime().replace(microsecond=0)
		for i in range(1, 14):
			d = frappe.get_doc({"doctype": "Customer", "customer_name": f"{DAU}{i:02d}", "customer_type": "Company",
				"npp_sdt": f"09126700{i:02d}", "npp_trang_thai": "suspended" if i == 7 else "active"})
			d.insert(ignore_permissions=True)
			self.kh[i] = d.name
			gt = {"npp_vi_do": 20.85, "npp_kinh_do": 106.68} if i in CO_VI_TRI else {"npp_vi_do": 0, "npp_kinh_do": 0}
			if i in DUYET_GIO:
				gt |= {"npp_duyet_anh_luc": luc - datetime.timedelta(hours=DUYET_GIO[i]), "npp_duyet_anh_boi": None if i == 13 else self.chu}
			frappe.db.set_value("Customer", d.name, gt)
			frappe.db.delete("NPP Phan Cong Khach", {"khach": d.name})
		for i, k, *them in PHAN_CONG:
			vai, tt = [*them, *("primary", "active")[len(them):]]
			d = frappe.get_doc({"doctype": "NPP Phan Cong Khach", "khach": self.kh[i], "nhan_vien": self.nv[k], "vai_tro": vai, "trang_thai": tt})
			d.name = str(uuid.uuid4())
			d.db_insert()  # chèn thẳng: hai NV chính của một khách (08) là dữ liệu lệch cố ý
		for i in CO_ANH:
			d = frappe.get_doc({"doctype": "NPP Anh Diem Ban", "khach": self.kh[i], "o_anh": 1, "anh_url": f"/x/267-{i}.jpg", "chup_luc": luc})
			d.name = str(uuid.uuid4())
			d.db_insert()
		d = frappe.get_doc({"doctype": "NPP Yeu Cau Anh Diem Ban", "khach": self.kh[9], "loai": "pin_set", "vi_do_ghim": 20.86,
			"kinh_do_ghim": 106.69, "trang_thai": "pending", "nguoi_xin": self.nv["A"], "xin_luc": luc})
		d.name = str(uuid.uuid4())
		d.db_insert()

	def _don_dep(self):
		frappe.db.rollback(save_point="npp_test")
		frappe.set_user("Administrator")

	def _so(self, nguoi, ten, **ts):
		"""Hai số cuối tên điểm bán của sổ mẫu theo ĐÚNG thứ tự hàm trả."""
		return ",".join(r["store_name"][-2:] for r in _rpc(nguoi, ten, p_limit=200, **ts) if r["store_name"].startswith(DAU))

	def test_da_duyet(self):
		self.assertEqual(self._so(self.chu, "khach_da_duyet_anh"), "12,13,10,09,08,04,06")  # mới duyệt trước, cùng lúc thì theo tên
		ds = {r["store_name"][-2:]: r for r in _rpc(self.chu, "khach_da_duyet_anh", p_limit=200) if r["store_name"].startswith(DAU)}
		self.assertEqual([(k, ds[k]["photo_count"], ds[k]["so_yeu_cau"], ds[k]["nguoi_duyet"], ds[k]["gps_lat"]) for k in ("08", "09", "13")],
			[("08", 1, 0, "NV owner", None), ("09", 1, 1, "NV owner", 20.85), ("13", 1, 0, None, 20.85)])
		luc = datetime.datetime.fromisoformat(ds["10"]["duyet_luc"])
		self.assertLess(abs(datetime.datetime.now(datetime.UTC) - luc - datetime.timedelta(hours=24)), datetime.timedelta(hours=1))
		self.assertIn("09", self._so(self.chu, "khach_cho_duyet_anh"))  # đã duyệt mà đang xin đổi: ở CẢ hai tab

	def test_loc_va_phan_trang(self):
		self.assertEqual(self._so(self.chu, "khach_da_duyet_anh", p_nv="_none"), "13,06")
		self.assertEqual(self._so(self.chu, "khach_da_duyet_anh", p_nv=self.nv["B"]), "08,04")
		t1 = _rpc(self.chu, "khach_da_duyet_anh", p_offset=0, p_limit=2, p_nv=self.nv["A"])
		t2 = _rpc(self.chu, "khach_da_duyet_anh", p_offset=2, p_limit=2, p_nv=self.nv["A"])
		self.assertEqual([r["store_name"][-2:] for r in t1 + t2], ["10", "09", "08"])
		self.assertEqual({r["total_count"] for r in t1 + t2}, {3})
		self.assertEqual(_rpc(self.chu, "khach_da_duyet_anh", p_nv="abc"), [])
		self.assertEqual(self._so(self.chu, "khach_thieu_anh", p_nv=self.nv["A"]), "01,02,08")
		self.assertEqual(self._so(self.chu, "khach_thieu_anh", p_tab="no_photo", p_nv=self.nv["A"]), "01")

	def test_nvbh_chi_khach_minh(self):
		a = self.nv["A"]
		self.assertEqual(self._so(a, "khach_da_duyet_anh"), "10,09,08,04")  # kể cả 04 làm phụ
		self.assertEqual(self._so(a, "khach_cho_duyet_anh"), "02,03,09")

	def test_dem_bang_danh_sach(self):
		"""Mọi số đếm theo NV (kể cả chưa phân công) BẰNG tổng của danh sách lọc cùng NV."""
		da = {r["nv_id"]: r["so_da_duyet"] for r in _rpc(self.chu, "khach_da_duyet_theo_nv")}
		self.assertEqual([da.get(self.nv[k]) for k in "ABCD"], [3, 2, None, 1])
		thieu = {r["nv_id"]: r for r in _rpc(self.chu, "khach_thieu_anh_theo_nv")}
		self.assertEqual([thieu[self.nv["A"]][k] for k in ("so_thieu", "so_chua_anh", "so_chua_vi_tri", "so_cho_duyet")], [3, 1, 3, 3])

		def tong(ten, nv, **ts):
			ds = _rpc(self.chu, ten, p_limit=1, p_nv=nv or "_none", **ts)
			return ds[0]["total_count"] if ds else 0

		for nv, n in da.items():
			self.assertEqual(tong("khach_da_duyet_anh", nv), n, nv)
		for nv, r in thieu.items():
			self.assertEqual((tong("khach_thieu_anh", nv), tong("khach_thieu_anh", nv, p_tab="no_photo"), tong("khach_thieu_anh", nv, p_tab="no_gps"),
				tong("khach_cho_duyet_anh", nv)), (r["so_thieu"], r["so_chua_anh"], r["so_chua_vi_tri"], r["so_cho_duyet"]), nv)
