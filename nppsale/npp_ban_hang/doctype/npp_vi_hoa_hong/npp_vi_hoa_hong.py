# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
from frappe.model.document import Document
from frappe.utils import flt


class NPPViHoaHong(Document):
	def validate(self):
		self.so_du = flt(self.da_dat) - flt(self.da_chi)
