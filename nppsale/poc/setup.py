"""PoC P0 — dựng site thử theo mục 3.11 của bản bàn bạc và dữ liệu mẫu để đo.

Chạy:  bench --site poc.local execute nppsale.poc.setup.run
Idempotent: chạy lại không tạo trùng.
"""
import frappe
from frappe.utils import nowdate, add_days, getdate

CTY = "NPP Thu"
ABBR = "NPP"
KHO_BAN = f"Kho ban - {ABBR}"
KHO_DATE = f"Kho can date - {ABBR}"


def run(currency_precision="0"):
	from nppsale.thiet_lap import site_moi

	site_moi.cong_ty(CTY, ABBR)
	site_moi.cai_dat_loi(currency_precision)
	site_moi.tai_khoan_lam_tron(CTY)
	_kho()
	_don_vi()
	_thue()
	_dieu_khoan_tt()
	_hinh_thuc_tt()
	_bang_gia()
	_hang_hoa()
	_khach_ncc()
	frappe.db.commit()
	print("SETUP XONG")


def _kho():
	parent = frappe.db.get_value("Warehouse", {"company": CTY, "is_group": 1, "parent_warehouse": ""})
	for ten in ("Kho ban", "Kho can date"):
		if not frappe.db.exists("Warehouse", f"{ten} - {ABBR}"):
			frappe.get_doc({"doctype": "Warehouse", "warehouse_name": ten, "company": CTY, "parent_warehouse": parent}).insert()


def _don_vi():
	for u in ("Lon", "Chai", "Hop", "Loc", "Thung"):
		if not frappe.db.exists("UOM", u):
			frappe.get_doc({"doctype": "UOM", "uom_name": u, "must_be_whole_number": 0}).insert()


def _tai_khoan_vat():
	ten = f"Thue GTGT dau ra - {ABBR}"
	if not frappe.db.exists("Account", ten):
		nhom = frappe.db.get_value("Account", {"company": CTY, "account_name": "Duties and Taxes", "is_group": 1})
		frappe.get_doc({"doctype": "Account", "account_name": "Thue GTGT dau ra", "parent_account": nhom, "company": CTY, "account_type": "Tax", "is_group": 0}).insert()
	return ten


def _thue():
	tk = _tai_khoan_vat()
	# Template thuế của mặt hàng phải có CẢ tài khoản đầu ra lẫn đầu vào: thiếu đầu vào thì phiếu nhập NCC tính VAT = 0
	# mà không báo gì (PoC 05/11/2026, điểm 3).
	tkv = frappe.db.get_value("Account", {"company": CTY, "account_name": "Thue GTGT dau vao"}) or _tai_khoan_vat_vao()
	for r in (0, 5, 8, 10):
		ten = f"VAT {r}% - {ABBR}"
		if not frappe.db.exists("Item Tax Template", ten):
			frappe.get_doc({"doctype": "Item Tax Template", "title": f"VAT {r}%", "company": CTY,
				"taxes": [{"tax_type": tk, "tax_rate": r}, {"tax_type": tkv, "tax_rate": r}]}).insert()
		else:
			t = frappe.get_doc("Item Tax Template", ten)
			if not any(x.tax_type == tkv for x in t.taxes):
				t.append("taxes", {"tax_type": tkv, "tax_rate": r}); t.save()
	ten = f"VAT theo mat hang - {ABBR}"
	if not frappe.db.exists("Sales Taxes and Charges Template", ten):
		frappe.get_doc({"doctype": "Sales Taxes and Charges Template", "title": "VAT theo mat hang", "company": CTY, "is_default": 1,
			"taxes": [{"charge_type": "On Net Total", "account_head": tk, "description": "VAT", "rate": 0}]}).insert()
	ten = f"VAT mua theo mat hang - {ABBR}"
	if not frappe.db.exists("Purchase Taxes and Charges Template", ten):
		frappe.get_doc({"doctype": "Purchase Taxes and Charges Template", "title": "VAT mua theo mat hang", "company": CTY, "is_default": 1,
			"taxes": [{"charge_type": "On Net Total", "account_head": tkv, "description": "VAT", "rate": 0, "category": "Total", "add_deduct_tax": "Add"}]}).insert()


def _tai_khoan_vat_vao():
	nhom = frappe.db.get_value("Account", {"company": CTY, "account_name": "Duties and Taxes", "is_group": 1})
	d = frappe.get_doc({"doctype": "Account", "account_name": "Thue GTGT dau vao", "parent_account": nhom, "company": CTY, "account_type": "Tax", "is_group": 0}).insert()
	return d.name


def _dieu_khoan_tt():
	for ma, ngay in (("COD", 0), ("NET7", 7), ("NET15", 15), ("NET30", 30), ("NET45", 45), ("NET60", 60)):
		if not frappe.db.exists("Payment Term", ma):
			frappe.get_doc({"doctype": "Payment Term", "payment_term_name": ma, "invoice_portion": 100,
				"due_date_based_on": "Day(s) after invoice date", "credit_days": ngay}).insert()
		if not frappe.db.exists("Payment Terms Template", ma):
			frappe.get_doc({"doctype": "Payment Terms Template", "template_name": ma,
				"terms": [{"payment_term": ma, "invoice_portion": 100, "due_date_based_on": "Day(s) after invoice date", "credit_days": ngay}]}).insert()


def _hinh_thuc_tt():
	cash = frappe.db.get_value("Account", {"company": CTY, "account_type": "Cash", "is_group": 0})
	bank = frappe.db.get_value("Account", {"company": CTY, "account_type": "Bank", "is_group": 0})
	for ten, loai, tk in (("Tien mat", "Cash", cash), ("Chuyen khoan", "Bank", bank), ("Vi dien tu", "General", bank)):
		if not frappe.db.exists("Mode of Payment", ten):
			frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": ten, "type": loai, "enabled": 1,
				"accounts": [{"company": CTY, "default_account": tk}]}).insert()


def _bang_gia():
	for ten, selling in (("Gia chuan", 1), ("Gia nhom VIP", 1), ("Gia nhap", 0)):
		if not frappe.db.exists("Price List", ten):
			frappe.get_doc({"doctype": "Price List", "price_list_name": ten, "currency": "VND", "enabled": 1,
				"selling": selling, "buying": 0 if selling else 1}).insert()
	for g in ("Thuong", "VIP"):
		if not frappe.db.exists("Customer Group", g):
			frappe.get_doc({"doctype": "Customer Group", "customer_group_name": g, "parent_customer_group": "All Customer Groups",
				"default_price_list": "Gia nhom VIP" if g == "VIP" else "Gia chuan"}).insert()


def _hang_hoa():
	if not frappe.db.exists("Item Group", "Hang NPP"):
		frappe.get_doc({"doctype": "Item Group", "item_group_name": "Hang NPP", "parent_item_group": "All Item Groups"}).insert()
	vat_tpl = lambda r: f"VAT {r}% - {ABBR}"
	for i in range(1, 41):
		ma = f"SP{i:03d}"
		if frappe.db.exists("Item", ma):
			continue
		theo_lo = i <= 30  # 30 mặt hàng theo lô, 10 không lô (được bán âm) — CFD-05 B
		d = frappe.get_doc({
			"doctype": "Item", "item_code": ma, "item_name": f"Mat hang {i}", "item_group": "Hang NPP",
			"stock_uom": "Lon", "is_stock_item": 1,
			"has_batch_no": 1 if theo_lo else 0, "create_new_batch": 0,
			"has_expiry_date": 1 if (theo_lo and i % 3 != 0) else 0,
			"shelf_life_in_days": 365 if (theo_lo and i % 3 != 0) else 0,
			"allow_negative_stock": 0 if theo_lo else 1,
			"valuation_method": "FIFO",
			"uoms": [{"uom": "Lon", "conversion_factor": 1}, {"uom": "Loc", "conversion_factor": 6}, {"uom": "Thung", "conversion_factor": 24}],
			"item_defaults": [{"company": CTY, "default_warehouse": KHO_BAN}],
			"barcodes": [{"barcode": f"893{i:010d}"}],
		})
		d.insert()
		gia_lon = 10_000 + i * 137  # giá lẻ để thử làm tròn
		for uom, cf in (("Lon", 1), ("Loc", 6), ("Thung", 24)):
			frappe.get_doc({"doctype": "Item Price", "item_code": ma, "price_list": "Gia chuan", "uom": uom, "price_list_rate": gia_lon * cf - (cf > 1 and 500 or 0)}).insert()
			frappe.get_doc({"doctype": "Item Price", "item_code": ma, "price_list": "Gia nhap", "uom": uom, "price_list_rate": int(gia_lon * cf * 0.8)}).insert()


def _khach_ncc():
	for i in range(1, 11):
		ten = f"Tap hoa so {i}"
		if not frappe.db.exists("Customer", {"customer_name": ten}):
			frappe.get_doc({"doctype": "Customer", "customer_name": ten, "customer_group": "VIP" if i % 4 == 0 else "Thuong",
				"territory": "All Territories", "customer_type": "Individual", "mobile_no": f"09{i:08d}",
				"payment_terms": "NET30" if i % 2 else "COD"}).insert()
	# nhóm LÁ: ERPNext từ 16.6x từ chối nhóm cha ("Cannot select a Group type Supplier Group")
	nhom = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
	for i in range(1, 4):
		ten = f"NCC {i}"
		if not frappe.db.exists("Supplier", {"supplier_name": ten}):
			frappe.get_doc({"doctype": "Supplier", "supplier_name": ten, "supplier_group": nhom, "supplier_type": "Company"}).insert()
