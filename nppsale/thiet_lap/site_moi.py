"""Dựng site mới của một nhà phân phối (site vừa cài erpnext + nppsale, chưa qua trình cài đặt của lõi):

	bench --site <site> execute nppsale.thiet_lap.site_moi.dung --kwargs "{'ten_cong_ty': 'NPP …', 'viet_tat': 'NPP'}"

Lập công ty (VND, hệ thống tài khoản chuẩn, năm tài chính), đặt cài đặt lõi đã chốt (bản bàn bạc 3.11), rồi chạy trọn phần thiết lập của app (kho, thuế, bảng
giá, dãy số…). Chạy lại nhiều lần vẫn an toàn."""
import frappe
from frappe.utils import getdate, nowdate


def dung(ten_cong_ty: str, viet_tat: str) -> None:
	from nppsale.thiet_lap import _chay_het

	cong_ty(ten_cong_ty, viet_tat)
	cai_dat_loi()
	tai_khoan_lam_tron(ten_cong_ty)
	frappe.db.commit()
	_chay_het()
	bat_lich()
	print(f"Đã dựng site cho {ten_cong_ty}.")


def bat_lich() -> None:
	"""`bench new-site` để lịch chạy nền TẮT (lõi chỉ bật ở trình cài đặt, ở đây không qua): không bật thì dọn khoá chứng từ, rà kho cận date, nhắc khách,
	đồng bộ HĐĐT, báo sao lưu hỏng đều im lặng không chạy."""
	from frappe.utils.scheduler import enable_scheduler

	enable_scheduler()
	frappe.db.commit()


def cong_ty(ten: str, viet_tat: str) -> None:
	if frappe.db.exists("Company", ten):
		return
	from erpnext.setup.setup_wizard.setup_wizard import setup_complete
	nam = getdate(nowdate()).year
	setup_complete(frappe._dict({
		"company_name": ten, "company_abbr": viet_tat, "currency": "VND", "country": "Vietnam",
		"chart_of_accounts": "Standard", "domain": "Distribution",
		"fy_start_date": f"{nam}-01-01", "fy_end_date": f"{nam}-12-31",
		"bank_account": "Ngan hang", "full_name": "Administrator", "email": "admin@example.com",
		"language": "english", "timezone": "Asia/Ho_Chi_Minh",
	}))
	# năm tài chính trước cho dữ liệu lùi ngày / đầu kỳ
	if not frappe.db.exists("Fiscal Year", str(nam - 1)):
		frappe.get_doc({"doctype": "Fiscal Year", "year": str(nam - 1), "year_start_date": f"{nam - 1}-01-01", "year_end_date": f"{nam - 1}-12-31"}).insert()
	frappe.db.set_single_value("System Settings", "setup_complete", 1)


def cai_dat_loi(currency_precision="0") -> None:
	ss = frappe.get_doc("System Settings")
	ss.time_zone = "Asia/Ho_Chi_Minh"
	ss.rounding_method = "Commercial Rounding"
	ss.currency_precision = currency_precision
	ss.number_format = "#.###"
	ss.float_precision = "3"
	ss.allow_login_using_mobile_number = 1
	ss.session_expiry = "720:00"
	ss.flags.ignore_mandatory = True
	ss.save()
	frappe.db.set_value("Currency", "VND", {"enabled": 1, "smallest_currency_fraction_value": 0, "number_format": "#.###"})

	st = frappe.get_doc("Stock Settings")
	st.enable_serial_and_batch_no_for_item = 1
	st.use_serial_batch_fields = 1
	st.pick_serial_and_batch_based_on = "FIFO"
	st.auto_create_serial_and_batch_bundle_for_outward = 1
	st.allow_negative_stock = 0
	st.valuation_method = "FIFO"
	st.stock_uom = "Lon" if frappe.db.exists("UOM", "Lon") else st.stock_uom
	st.role_allowed_to_over_deliver_receive = "System Manager"
	st.over_delivery_receipt_allowance = 100
	st.save()

	sel = frappe.get_doc("Selling Settings")
	sel.allow_multiple_items = 1
	sel.maintain_same_sales_rate = 0
	sel.save()
	buy = frappe.get_doc("Buying Settings")
	buy.allow_multiple_items = 1
	buy.save()

	acc = frappe.get_doc("Accounts Settings")
	acc.unlink_payment_on_cancellation_of_invoice = 1
	acc.over_billing_allowance = 100
	acc.role_allowed_to_over_bill = "System Manager"
	acc.add_taxes_from_item_tax_template = 1
	acc.enable_immutable_ledger = 0
	acc.save()


def tai_khoan_lam_tron(ten: str) -> None:
	cty = frappe.get_doc("Company", ten)
	tk = frappe.db.get_value("Account", {"company": ten, "account_name": "Round Off", "is_group": 0}) or \
		frappe.db.get_value("Account", {"company": ten, "account_name": "Miscellaneous Expenses", "is_group": 0})
	cc = frappe.db.get_value("Cost Center", {"company": ten, "is_group": 0})
	cty.round_off_account = tk
	cty.round_off_cost_center = cc
	cty.save()
