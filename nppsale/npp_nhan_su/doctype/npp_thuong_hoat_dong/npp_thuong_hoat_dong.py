# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
import frappe
from frappe.model.document import Document

from nppsale.thiet_lap.chi_muc import khoa_duy_nhat


class NPPThuongHoatDong(Document):
	pass


def on_doctype_update():
	khoa_duy_nhat("NPP Thuong Hoat Dong", ["nhan_vien", "thang"], "uq_thuong_hoat_dong_nv_thang")
