# Copyright (c) 2026, Huy Chien and contributors
# For license information, please see license.txt
"""Kỳ lương một tháng (= `payroll_runs` của nppsale — blueprint 02 §4.7). Nháp tính lại được; khoá = submit, không có mở khoá.
Dòng lương do `nppsale.rpc.luong.compute_payroll_run` ghi; thực nhận do validate tính trên MỌI lần lưu (mig 173)."""
import frappe
from frappe.model.document import Document
from frappe.utils import getdate, now_datetime

from nppsale.cong.loi import NppLoi
from nppsale.luat.luong import thuc_nhan


class NPPKyLuong(Document):
	def autoname(self):
		self.name = f"KL-{getdate(self.thang):%Y-%m}"

	def validate(self):
		self.thang = getdate(self.thang).replace(day=1)
		cu = self.get_doc_before_save()
		if cu and getdate(cu.thang) != self.thang:
			frappe.throw("Không đổi được tháng của kỳ lương đã lập.")
		self.trang_thai = "draft" if self.docstatus == 0 else "locked"
		nv = [x.nhan_vien for x in self.dong_luong]
		if len(nv) != len(set(nv)):
			frappe.throw("Mỗi nhân viên chỉ một dòng trong kỳ lương.")
		for x in self.dong_luong:
			x.thuc_nhan = thuc_nhan(x)

	def before_submit(self):
		self.trang_thai = "locked"
		self.khoa_luc = now_datetime()
		if frappe.db.exists("NPP Nhan Vien", frappe.session.user):
			self.nguoi_khoa = frappe.session.user

	def before_cancel(self):
		raise NppLoi("PAYROLL_RUN_LOCKED")

	def on_trash(self):
		if self.docstatus == 1:
			raise NppLoi("PAYROLL_RUN_LOCKED")
