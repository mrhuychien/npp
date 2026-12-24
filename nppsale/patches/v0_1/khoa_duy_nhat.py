"""Khoá duy nhất nhiều cột bị `frappe.db.add_unique` của lõi bỏ sót khi máy MariaDB có nhiều site (nppsale.thiet_lap.chi_muc)."""


def execute():
	from nppsale.thiet_lap.chi_muc import dung_lai

	dung_lai()
