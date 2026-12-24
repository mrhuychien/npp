# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
"""Lượt sao lưu (blueprint 02 §4.1.8) — ghi bởi script sao lưu của hệ điều hành qua `nppsale.lich.sao_luu.ghi_ket_qua`; Log Settings của lõi dọn dòng cũ hơn
365 ngày (`default_log_clearing_doctypes` trong hooks.py gọi `clear_old_logs`)."""

import frappe
from frappe.model.document import Document


class NPPSaoLuu(Document):
	@staticmethod
	def clear_old_logs(days=365):
		from frappe.query_builder import Interval
		from frappe.query_builder.functions import Now

		t = frappe.qb.DocType("NPP Sao Luu")
		frappe.db.delete(t, filters=(t.creation < (Now() - Interval(days=days))))
