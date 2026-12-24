"""Luật lương (thuần): so từng dòng với `compute_payroll_run` của nppsale (tools/vang_luong.py).

	python3 -m unittest nppsale.tests.test_luat_luong
"""
import json
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from nppsale.luat import luong as L

MAU = Path(__file__).parent / "du_lieu/luong_mau.json"
COT = {"base_salary": "luong_co_ban", "standard_workdays": "ngay_cong_chuan", "actual_workdays": "ngay_cong_thuc", "prorated_base": "luong_cb_hieu_luc",
	"allowances": "phu_cap", "kpi_bonus": "thuong_kpi", "order_count_bonus": "thuong_so_hd", "activity_bonus": "thuong_hoat_dong", "social_insurance": "bhxh",
	"overtime": "tang_ca", "deductions": "khau_tru", "manual_adjustment": "dieu_chinh_tay"}


def so(v):
	"""Số → Decimal chuẩn hoá để so (giữ None / bool / chữ)."""
	if isinstance(v, dict):
		return {k: so(x) for k, x in v.items()}
	if isinstance(v, list):
		return [so(x) for x in v]
	return Decimal(str(v)).normalize() if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) else v


class TestLuatLuong(unittest.TestCase):
	def test_so_postgres(self):
		dem = 0
		for b in json.loads(MAU.read_text())["bo"]:
			c = b["cau_hinh"] if (b["cau_hinh"] or {}).get("is_active") else None
			cf = L.CauHinh(*(L.d(c[k]) for k in ("base_salary", "gas_allowance", "phone_allowance", "working_days_per_month", "kpi_target_revenue")),
				c["target_tiers"], L.d(c["over_target_percent"]), L.d(c["under_60_percent"])) if c else L.CauHinh()
			for n in b["nv"]:
				oc = n["oc"] and L.ThuongSoHd(n["oc"]["period"], n["oc"]["min_order_count"], L.d(n["oc"]["min_order_value"]), L.d(n["oc"]["bonus_per_order"]))
				ra = L.tinh_dong(cf, L.DauVao(date.fromisoformat(b["thang"]), L.ngay_cong_thuc(n["cong"]), [(date.fromisoformat(x), t) for x, t in n["hd"]], L.d(n["tra"]),
					n["bac"], oc, L.d(n["hoat_dong"])))
				tay = n["tay"] or {}
				ra |= {COT[k]: L.d(tay.get(k)) for k in ("overtime", "deductions", "manual_adjustment")}
				mong = dict(n["mong"])
				self.assertEqual(so(ra["chi_tiet_tinh"]), so(mong.pop("computed_breakdown")))
				self.assertEqual(so(L.thuc_nhan(ra)), so(mong.pop("net_salary")))
				mong.pop("notes")
				self.assertEqual({k: so(ra[v]) for k, v in COT.items()}, so(mong))
				dem += 1
		self.assertEqual(dem, 360)

	def test_tuan(self):
		"""Tuần thứ Hai – Chủ nhật: Chủ nhật 08/11 và thứ Hai 09/11/2026 là hai tuần."""
		cf = L.ThuongSoHd("week", 2, L.O, Decimal(1))
		self.assertEqual(L.dem_thuong([(date(2026, 11, 8), 1), (date(2026, 11, 9), 1)], cf), (2, 0))
		self.assertEqual(L.dem_thuong([(date(2026, 11, 9), 1), (date(2026, 11, 15), 1), (date(2026, 11, 16), 1)], cf), (3, 2))
