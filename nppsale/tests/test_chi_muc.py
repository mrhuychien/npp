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
