"""Luật giá nhập / bút toán phiếu chi (thuần — không cần bench): so TỪNG ca với `_gia_nhap_don_vi` của nppsale (tools/vang_gia_nhap.py).

	python3 -m unittest nppsale.tests.test_luat_gia_nhap
"""
import json
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from nppsale.luat.gia_nhap import HangNhap, gia_nhap_don_vi, gia_von_cac_dong
from nppsale.luat.phieu_chi import but_toan_can

MAU = Path(__file__).parent / "du_lieu/gia_nhap_mau.json"


def _d(v):
	return None if v is None else Decimal(str(v))


class TestLuatGiaNhap(unittest.TestCase):
	def test_so_postgres(self):
		m = json.loads(MAU.read_text())
		hang = [HangNhap(h["co_so"], _d(h["gia_von"]), [(u, _d(g)) for u, g in h["gia"].items()], {u: _d(c) for u, c in h["he_so"].items()}) for h in m["hang"]]
		sai = [(i, u, hs, mong, co) for i, u, hs, mong in m["ca"] if (co := gia_nhap_don_vi(hang[i], u, hs)) != mong]
		self.assertEqual(sai, [])
		self.assertGreater(len(m["ca"]), 1000)

	def test_vi_du(self):
		h = HangNhap("chai", Decimal(9000), [("Lốc", Decimal(100001)), ("thùng", Decimal(160000))], {"Lốc": Decimal(6), "thùng": Decimal(24)})
		self.assertEqual(gia_nhap_don_vi(h, "thùng", 24), 160000)
		self.assertEqual(gia_nhap_don_vi(h, "chai"), 16667)  # 100.001 / 6 = 16.666,83
		self.assertEqual(gia_von_cac_dong([("A", "thùng", 24, 2), ("KHONG", "chai", 1, 5)], {"A": h}), 320000)
		self.assertEqual(gia_nhap_don_vi(None, "chai"), 0)

	def test_but_toan_phieu_chi(self):
		a, b = date(2026, 11, 1), date(2026, 11, 5)
		t = Decimal(100)
		f = lambda *x: [(j.vai, j.ngay, j.no, j.co) for j in but_toan_can(*x, "CP", "PT", "TM")]  # noqa: E731
		self.assertEqual(f(t, a, True, a), [("ghi_nhan", a, "CP", "TM")])
		self.assertEqual(f(t, a, True, None), [("ghi_nhan", a, "CP", "TM")])
		self.assertEqual(f(t, a, False, None), [("ghi_nhan", a, "CP", "PT")])
		self.assertEqual(f(t, a, True, b), [("ghi_nhan", a, "CP", "PT"), ("tra", b, "PT", "TM")])
		self.assertEqual(f(Decimal(0), a, True, a), [])
