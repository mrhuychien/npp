# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
import frappe
from frappe.model.document import Document


class NPPBacKPI(Document):
	pass


def on_doctype_update():
	frappe.db.add_index("NPP Bac KPI", ["nhan_vien", "thang"], "idx_bac_kpi_nv_thang")
