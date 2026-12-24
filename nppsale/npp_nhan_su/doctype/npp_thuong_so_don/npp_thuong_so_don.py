# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
import frappe
from frappe.model.document import Document


class NPPThuongSoDon(Document):
	pass


def on_doctype_update():
	frappe.db.add_index("NPP Thuong So Don", ["nhan_vien", "hieu_luc_tu", "hieu_luc_den"], "idx_thuong_so_don_nv_hl")
