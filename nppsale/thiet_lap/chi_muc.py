"""Khoá duy nhất nhiều cột cho DocType của app.

`frappe.db.add_unique` của lõi hỏi `information_schema.TABLE_CONSTRAINTS` theo tên bảng + tên khoá mà KHÔNG lọc `table_schema`: máy MariaDB có nhiều site và
tài khoản đọc được sổ của site khác thì thấy khoá của site kia, bỏ qua — site này không có khoá mà không báo gì (đo trên poc3: `NPP Cham Cong` ghi được hai
dòng cùng ngày). Ở đây hỏi đúng cơ sở dữ liệu đang dùng."""
from __future__ import annotations

import frappe


def khoa_duy_nhat(dt: str, truong: list[str], ten: str) -> None:
	bang = f"tab{dt}"
	if frappe.db.sql("""SELECT 1 FROM information_schema.statistics WHERE table_schema = DATABASE() AND table_name = %s AND index_name = %s
			AND non_unique = 0 LIMIT 1""", (bang, ten)):
		return
	frappe.db.commit()  # ALTER TABLE tự commit — chốt trước để không commit ngầm phần dở của nơi gọi
	frappe.db.sql_ddl(f"ALTER TABLE `{bang}` ADD UNIQUE `{ten}` ({', '.join(f'`{t}`' for t in truong)})")


def dung_lai() -> None:
	"""Dựng lại khoá duy nhất cho mọi DocType của app (patch: site tạo sau site khác trên cùng máy MariaDB từng bị bỏ sót)."""
	from frappe.model.base_document import get_controller

	for dt in frappe.get_all("DocType", filters={"module": ("like", "NPP%"), "issingle": 0}, pluck="name"):
		m = frappe.get_module(get_controller(dt).__module__)
		if hasattr(m, "on_doctype_update"):
			m.on_doctype_update()
