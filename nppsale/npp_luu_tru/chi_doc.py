"""Bảng lưu trữ `NPP LS *` (blueprint 02 §4.8): bản chép CHỈ ĐỌC chứng từ nppsale trước ngày cắt chuyển. Chỉ công cụ nhập (`nppsale.chuyen_doi.nhap_ls` —
chèn thẳng bằng `bulk_insert`) ghi; mọi đường lưu / xoá qua Document (Desk, method) bị từ chối."""

import frappe
from frappe.model.document import Document

LOI = "Chứng từ lưu trữ trước ngày cắt chuyển — chỉ xem, không tạo / sửa / xoá được."


class ChiDoc(Document):
	def validate(self):
		frappe.throw(LOI, frappe.PermissionError)

	def on_trash(self):
		frappe.throw(LOI, frappe.PermissionError)

	def before_rename(self, *a, **k):
		frappe.throw(LOI, frappe.PermissionError)
