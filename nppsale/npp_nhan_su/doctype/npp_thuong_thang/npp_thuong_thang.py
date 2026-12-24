# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
import re

import frappe
from frappe.model.document import Document


class NPPThuongThang(Document):
	def validate(self):
		if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", self.ky or ""):
			frappe.throw("Kỳ phải theo dạng NĂM-THÁNG, ví dụ 2026-11.")
