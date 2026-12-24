"""Khoá duy nhất nhiều cột có đủ trên CHÍNH site này (lõi dò theo tên bảng ở mọi cơ sở dữ liệu đọc được — site thứ hai từng bị bỏ sót)."""
import frappe
from frappe.tests import IntegrationTestCase

KHOA = (("NPP Cham Cong", "uq_cham_cong_nv_ngay"), ("NPP Thuong Hoat Dong", "uq_thuong_hoat_dong_nv_thang"), ("NPP HDDT", "uq_hddt_ky_hieu_so"),
	("NPP Anh Diem Ban", "uq_anh_diem_ban_o"), ("NPP Phan Cong Khach", "uq_phan_cong_khach_nv"), ("NPP Lich Tuyen", "uq_lich_tuyen"))


class TestChiMuc(IntegrationTestCase):
	def test_khoa_duy_nhat_du(self):
		from nppsale.thiet_lap.chi_muc import dung_lai

		dung_lai()  # chạy lại không lỗi
		co = set(frappe.db.sql("""SELECT table_name, index_name FROM information_schema.statistics
			WHERE table_schema = DATABASE() AND non_unique = 0 AND table_name LIKE 'tabNPP%%'"""))
		self.assertEqual([k for k in KHOA if (f"tab{k[0]}", k[1]) not in co], [])

	def test_chi_hoi_so_cua_site_nay(self):
		"""Khoá cùng tên ở site khác trên cùng máy không được tính là đã có (tài khoản của site không tạo được sổ thứ hai nên soát câu hỏi + nhánh dựng)."""
		from unittest.mock import patch

		from nppsale.thiet_lap import chi_muc

		with patch.object(frappe.db, "sql", return_value=[]) as hoi, patch.object(frappe.db, "commit"), patch.object(frappe.db, "sql_ddl") as dung:
			chi_muc.khoa_duy_nhat("NPP Cham Cong", ["nhan_vien", "ngay"], "uq_x")
		self.assertIn("table_schema = DATABASE()", hoi.call_args[0][0])
		self.assertEqual(dung.call_args[0][0], "ALTER TABLE `tabNPP Cham Cong` ADD UNIQUE `uq_x` (`nhan_vien`, `ngay`)")
