# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
import frappe
from frappe.model.document import Document


class NPPChamCong(Document):
	pass


def on_doctype_update():
	frappe.db.add_unique("NPP Cham Cong", ["nhan_vien", "ngay"], "uq_cham_cong_nv_ngay")
	frappe.db.add_index("NPP Cham Cong", ["ngay"], "idx_cham_cong_ngay")
