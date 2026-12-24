"""Danh mục nppsale → site: cài đặt, người dùng (+ mã QR), quyền, NCC, hàng (đơn vị, giá bán, giá nhập), nhóm khách, khách, phân công, tuyến, ghé thăm,
ảnh điểm bán, thông báo, nhật ký đơn, chi phí, HĐĐT, nhân sự, khuyến mãi.

Bảng lõi (User, Supplier, Item, Item Price, Customer…) đi qua bộ ghi của cổng — cùng luật với người dùng tự tạo. DocType riêng một–một với bảng cũ thì chèn
thẳng (giữ UUID cũ), ánh xạ cột lấy ngược từ chính sổ đăng ký cổng để không khai hai lần."""
from __future__ import annotations

import json
import re
from collections import Counter

import frappe
from frappe.utils import cint

from nppsale.cong.dang_ky import SO_DANG_KY, NguCanh
from nppsale.luat.hddt import chuan_so, ky_hieu_chat
from nppsale.luat.sdt import email_ky_thuat, sdt_hop_le

from .bo import Bo, chen_thang, gap, gia_tri_truong

NC = NguCanh(user="Administrator", vai="owner", bo_qua_rls=True)
VAI_CU = "driver"  # vai Tài xế đã ngưng: không gán mới được — nhập ở trạng thái khoá
KHO_ANH = re.compile(r"^https?://[^/]+(?=/storage/v1/)")
_COT_THANG = re.compile(r"(?:NULLIF\(|COALESCE\()?\{t\}\.`(\w+)`(?:, (?:0|''|'\[\]'|'\{\{\}\}')\))?")


def _bo(x: dict, *cot) -> dict:
	return {k: v for k, v in x.items() if k not in cot}


def _dau_vet(bo: Bo, dt: str, ten: str, x: dict, nguoi: str = "created_by") -> None:
	gt = {"creation": bo.gio(x["created_at"])} if x.get("created_at") else {}
	if frappe.get_meta(dt).has_field("npp_id_cu"):
		gt["npp_id_cu"] = x["id"]
	if x.get(nguoi) and bo.id.get(x[nguoi]):
		gt["owner"] = bo.id[x[nguoi]]
	if gt:
		frappe.db.set_value(dt, ten, gt, update_modified=False)


# ------------------------------------------------------------------------------------------------ cài đặt + người dùng
def cai_dat(bo: Bo) -> None:
	o = bo.org
	frappe.db.set_single_value("NPP Cai Dat", "org_id", o["id"])
	SO_DANG_KY["organizations"].ghi.sua({k: o.get(k) for k in ("name", "slug", "settings", "allow_oversell")}, [o["id"]], NC)
	for bang in ("pricing_rules", "approval_rules"):
		for x in bo(bang)[:1]:
			SO_DANG_KY[bang].ghi.them([{k: v if v is not None else 0 for k, v in x.items()}], NC)
	so = o.get("settings") or {}
	if so.get("setup_completed_at"):
		frappe.db.set_single_value("NPP Cai Dat", "setup_xong_luc", bo.gio(so["setup_completed_at"]))


def email(x: dict) -> str:
	return email_ky_thuat(x["phone"]) if sdt_hop_le(x.get("phone")) else f"nv-{x['id'].replace('-', '')}@nppsale.local"


def nguoi_dung(bo: Bo) -> None:
	from nppsale.api.qr import bam

	qr = {x["user_id"]: x for x in bo("qr_login_tokens")}
	ds = sorted(bo("users"), key=lambda x: x.get("created_at") or "")
	for x in ds:
		ten = bo.id[x["id"]] = email(x)
		if not frappe.db.exists("User", ten):
			frappe.flags.in_import = True  # lõi chặn tạo quá nhiều tài khoản trong một giờ; cờ này cũng tắt điền mặc định nên chỉ bật đúng chỗ này
			try:
				frappe.get_doc({"doctype": "User", "email": ten, "first_name": x["full_name"], "send_welcome_email": 0, "enabled": 1}).insert(
					ignore_permissions=True)
			finally:
				frappe.flags.in_import = False
		cu = x["role"] == VAI_CU
		nv = frappe.get_doc({"doctype": "NPP Nhan Vien", "user": ten, "id_cu": x["id"], "ho_ten": x["full_name"], "vai": "sales" if cu else x["role"],
			"sdt": x["phone"] if sdt_hop_le(x.get("phone")) else None, "dang_hoat_dong": 0 if cu else cint(x.get("is_active", True) is not False),
			"cho_sua_gia": cint(x["allow_price_edit"]), "tran_tang_gia": x["price_edit_max_increase_pct"], "cho_giam_gia": cint(x["allow_discount"]),
			"kieu_tran_giam": x["discount_max_type"], "co_tran_giam": 0 if x.get("discount_max_value") is None else 1,
			"tran_giam": x.get("discount_max_value") or 0})
		q = qr.get(x["id"])
		if q:
			nv.update({"qr_token": q["token"], "qr_token_bam": bam(q["token"]), "qr_cap_luc": bo.gio(q["issued_at"])})
		nv.insert(ignore_permissions=True)
		gt = {"creation": bo.gio(x.get("created_at")), "nghi_viec_luc": bo.gio(x.get("left_at"))}
		if cu:
			gt["vai"] = VAI_CU
		frappe.db.set_value("NPP Nhan Vien", ten, {k: v for k, v in gt.items() if v}, update_modified=False)
	for x in ds:
		if x.get("left_by"):
			frappe.db.set_value("NPP Nhan Vien", bo.id[x["id"]], "nghi_viec_boi", bo.id.get(x["left_by"]), update_modified=False)


def cong_ty_cua_nv(bo: Bo) -> None:
	SO_DANG_KY["user_suppliers"].ghi.them([{"user_id": bo.id[x["user_id"]], "supplier_id": bo.id[x["supplier_id"]]} for x in bo("user_suppliers")
		if x["user_id"] in bo.id and x["supplier_id"] in bo.id], NC)


# ------------------------------------------------------------------------------------------------ NCC, hàng, giá
def dieu_khoan(ma) -> str | None:
	"""Mã điều khoản cũ → mẫu của lõi; `NETn` lạ thì lập, chữ khác → để trống (bộ rà đã báo)."""
	ma = str(ma or "").strip()
	if not ma or frappe.db.exists("Payment Terms Template", ma):
		return ma or None
	m = re.fullmatch(r"NET(\d{1,3})", ma)
	if not m:
		return None
	dong = {"invoice_portion": 100, "due_date_based_on": "Day(s) after invoice date", "credit_days": int(m[1])}
	if not frappe.db.exists("Payment Term", ma):
		frappe.get_doc({"doctype": "Payment Term", "payment_term_name": ma, **dong}).insert(ignore_permissions=True)
	return frappe.get_doc({"doctype": "Payment Terms Template", "template_name": ma, "terms": [{"payment_term": ma, **dong}]}).insert(ignore_permissions=True).name


def nha_cung_cap(bo: Bo) -> None:
	for x in sorted(bo("suppliers"), key=lambda x: x.get("created_at") or ""):
		g = {k: v for k, v in _bo(x, "id", "org_id", "tim_kd").items() if v is not None}
		g["payment_terms"] = dieu_khoan(x.get("payment_terms"))
		ten = bo.id[x["id"]] = SO_DANG_KY["suppliers"].ghi.them([g], NC)[0]
		_dau_vet(bo, "Supplier", ten, x)


def don_vi_tinh(bo: Bo) -> None:
	"""UOM lập theo cách viết HAY DÙNG nhất: sổ mới không phân biệt hoa / thường / dấu nên "hộp" và "Hộp" là một."""
	dem = Counter(str(x["base_unit"]).strip() for x in bo("products") if x.get("base_unit"))
	dem.update(str(x["unit_name"]).strip() for x in bo("product_units"))
	for ten, _n in dem.most_common():
		if not frappe.db.exists("UOM", ten):
			frappe.get_doc({"doctype": "UOM", "uom_name": ten, "must_be_whole_number": 0}).insert(ignore_permissions=True)


def san_pham(bo: Bo) -> None:
	don_vi_tinh(bo)
	don_vi: dict[str, list] = {}
	for u in bo("product_units"):
		don_vi.setdefault(u["product_id"], []).append(u)
	ghi, ma_vach = SO_DANG_KY["products"].ghi, set()
	for x in sorted(bo("products"), key=lambda x: x.get("created_at") or ""):
		g = _bo(x, "id", "org_id", "tim_kd", "created_at", "category")
		g["primary_supplier_id"] = bo.id.get(x.get("primary_supplier_id"))
		g["images"] = [KHO_ANH.sub("", u) for u in x.get("images") or []]
		mv = (x.get("barcode") or "").strip()
		if mv.lower() in ma_vach:
			g["barcode"] = None  # lõi không nhận một mã vạch cho hai mặt hàng — hàng tạo trước giữ mã (bộ rà đã báo)
		ma_vach.add(mv.lower())
		ten = bo.id[x["id"]] = ghi.them([{k: v for k, v in g.items() if v is not None}], NC)[0]
		co_so = gap(x["base_unit"])
		them = [u for u in don_vi.get(x["id"], []) if gap(u["unit_name"]) != co_so]
		if them:
			doc = frappe.get_doc("Item", ten)
			for u in them:
				doc.append("uoms", {"uom": u["unit_name"].strip(), "conversion_factor": u["conversion"]})
			doc.save(ignore_permissions=True)
		nhom = (x.get("category") or "").strip()
		if nhom:
			if not frappe.db.exists("Item Group", nhom):
				frappe.get_doc({"doctype": "Item Group", "item_group_name": nhom, "is_group": 0,
					"parent_item_group": frappe.db.get_value("Item Group", {"is_group": 1, "parent_item_group": ("in", ("", None))})}).insert(ignore_permissions=True)
			frappe.db.set_value("Item", ten, "item_group", nhom, update_modified=False)
		_dau_vet(bo, "Item", ten, x)


def don_vi_cua(bo: Bo, sp: str) -> set[str]:
	if not hasattr(bo, "_don_vi"):
		bo._don_vi = {x["id"]: {gap(x["base_unit"])} for x in bo("products")}
		for u in bo("product_units"):
			bo._don_vi[u["product_id"]].add(gap(u["unit_name"]))
	return bo._don_vi[sp]


def gia(bo: Bo) -> None:
	from nppsale.cong.bang.san_pham import _bang_cua_nhom
	from nppsale.su_kien.san_pham import bang_gia_nhap

	bang_nhap, thay = bang_gia_nhap(), set()
	viec = [(x, _bang_cua_nhom(bo.id.get(x.get("group_id"))), x.get("effective_from"), x.get("effective_to")) for x in bo("price_lists")]
	viec += [(x, bang_nhap, x["effective_date"], None) for x in bo("purchase_price_lists")]
	for x, bang, tu, den in viec:
		khoa = (bang, x["product_id"], gap(x["unit_name"]), tu, den)
		if khoa in thay or gap(x["unit_name"]) not in don_vi_cua(bo, x["product_id"]):
			continue  # giá của đơn vị mặt hàng không còn (bộ rà đã báo) — màn bán không bao giờ dùng; trùng hệt khoá: lõi từ chối; dòng đầu là dòng app cũ đang lấy
		thay.add(khoa)
		doc = frappe.get_doc({"doctype": "Item Price", "price_list": bang, "item_code": bo.id[x["product_id"]], "uom": x["unit_name"].strip(),
			"price_list_rate": float(x["price"]), "valid_from": tu, "valid_upto": den}).insert(ignore_permissions=True)
		gt = {"valid_from": tu, "npp_id_cu": x["id"]}  # lõi tự điền "từ hôm nay" khi trống
		if bang == bang_nhap:
			gt.update({"reference": x.get("source_invoice_id"), "modified": bo.gio(x.get("updated_at")), "modified_by": bo.id.get(x.get("updated_by"), "Administrator")})
		co = {f.fieldname for f in doc.meta.fields} | {"modified", "modified_by"}
		frappe.db.set_value("Item Price", doc.name, {k: v for k, v in gt.items() if k in co}, update_modified=False)


# ------------------------------------------------------------------------------------------------ khách
def nhom_khach(bo: Bo) -> None:
	giu = {x["name"].strip().lower() for x in bo("customer_groups")}
	goc = frappe.db.get_value("Customer Group", {"is_group": 1, "parent_customer_group": ("in", ("", None))})
	for ten in frappe.get_all("Customer Group", filters={"is_group": 0}, pluck="name"):  # nhóm lõi gieo sẵn (Individual, Commercial…) hiện lẫn trong danh sách
		if ten.lower() not in giu and not frappe.db.exists("Customer", {"customer_group": ten}):
			try:
				frappe.delete_doc("Customer Group", ten, ignore_permissions=True)
			except frappe.LinkExistsError:
				pass
	for x in bo("customer_groups"):
		ten = x["name"].strip()
		if not frappe.db.exists("Customer Group", ten):
			ten = frappe.get_doc({"doctype": "Customer Group", "customer_group_name": ten, "parent_customer_group": goc, "is_group": 0}).insert(ignore_permissions=True).name
		bo.id[x["id"]] = ten
		_dau_vet(bo, "Customer Group", ten, x)


def khach_hang(bo: Bo) -> None:
	for x in sorted(bo("customers"), key=lambda x: x.get("created_at") or ""):
		g = _bo(x, "id", "org_id", "tim_kd", "created_by", "created_at")
		g.update(group_id=bo.id.get(x.get("group_id")), photo_approved_by=bo.id.get(x.get("photo_approved_by")), payment_terms=dieu_khoan(x.get("payment_terms")))
		ten = bo.id[x["id"]] = SO_DANG_KY["customers"].ghi.them([{k: v for k, v in g.items() if v is not None}], NC)[0]
		_dau_vet(bo, "Customer", ten, x)
		nhac = {f: bo.gio(x.get(k)) for f, k in (("npp_nhac_anh_luc", "photo_reminder_sent_at"), ("npp_nhac_tuyen_luc", "route_reminder_sent_at")) if x.get(k)}
		if nhac:
			frappe.db.set_value("Customer", ten, nhac, update_modified=False)


# ------------------------------------------------------------------------------------------------ DocType riêng: chép một–một
def _cot(bang: str) -> dict[str, str]:
	return {k: m[1] for k, cd in SO_DANG_KY[bang].cot.items() if (m := _COT_THANG.fullmatch(cd.sql))}


def chep(bo: Bo, bang: str, ten=None, them=None, ds=None) -> int:
	"""Chèn thẳng một bảng: `ten(x)` = tên bản ghi (mặc định UUID cũ), `them(x)` = trường không nằm ở sổ đăng ký dạng cột thẳng."""
	dt = re.search(r"`tab([^`]+)`", SO_DANG_KY[bang].nguon)[1]
	meta, anh = frappe.get_meta(dt), _cot(bang)
	ra = []
	for x in bo(bang) if ds is None else ds:
		d = {"name": ten(x) if ten else x["id"]}
		for k, f in anh.items():
			if k in x and f != "name":
				tr = meta.get_field(f)
				d[f] = gia_tri_truong(bo, tr.fieldtype if tr else "Datetime" if f in ("creation", "modified") else "Data", x[k])
		if them:
			d.update(them(x))
		if x.get("updated_at"):
			d["modified"] = bo.gio(x["updated_at"])
		ra.append(d)
	return chen_thang(dt, ra)


def rieng(bo: Bo) -> dict[str, int]:
	ra = {b: chep(bo, b) for b in ("sales_routes", "customer_assignments", "pjp_routes", "ban_giao_khach_log", "salary_kpi_tiers",
		"salary_order_count_bonus_configs", "monthly_activity_bonuses", "commission_policies", "notifications")}
	ra["hr_attendance"] = chep(bo, "hr_attendance", them=lambda x: {"gio_vao": x.get("check_in"), "gio_ra": x.get("check_out")})
	for b in ("customer_photos", "customer_photo_requests", "visit_logs"):
		ra[b] = chep(bo, b, them=lambda x, cot=_cot(b)["photo_url"]: {cot: bo.moi(KHO_ANH.sub("", x["photo_url"])) if x.get("photo_url") else None})
	frappe.db.delete(re.search(r"`tab([^`]+)`", SO_DANG_KY["role_permissions"].nguon)[1])  # bảng quyền của sổ cũ thay trọn các dòng app gieo sẵn
	ra["role_permissions"] = chep(bo, "role_permissions", ten=lambda x: f"{x['role']}:{x['module']}:{x['action']}")
	ra["user_permission_overrides"] = chep(bo, "user_permission_overrides", ten=lambda x: f"{bo.id[x['user_id']]}:{x['permission_key']}",
		ds=[x for x in bo("user_permission_overrides") if x["user_id"] in bo.id])
	ra["commission_wallets"] = chep(bo, "commission_wallets", ten=lambda x: f"{x['period']}:{bo.id[x['user_id']]}")
	ra["hr_monthly_bonus"] = chep(bo, "hr_monthly_bonus", ten=lambda x: x["period"])
	ra["promotions"] = chep(bo, "promotions")
	ra["promotions_nhom"] = chen_thang("NPP Khuyen Mai Nhom Khach", [{"name": frappe.generate_hash(length=10), "parent": x["id"], "parenttype": "NPP Khuyen Mai",
		"parentfield": "nhom_khach", "idx": i, "nhom_khach": bo.id[g]} for x in bo("promotions") for i, g in enumerate(x.get("target_groups") or [], 1) if g in bo.id])
	# chi phí: tám danh mục gieo sẵn trùng mã thì thay bằng bản của sổ cũ, giữ tài khoản đã gán
	tk = dict(frappe.get_all("NPP Danh Muc Chi Phi", fields=["ma", "tai_khoan"], as_list=True)) if frappe.get_meta("NPP Danh Muc Chi Phi").has_field("tai_khoan") else {}
	if bo("expense_categories"):
		frappe.db.delete("NPP Danh Muc Chi Phi")
		ra["expense_categories"] = chep(bo, "expense_categories", them=lambda x: {"tai_khoan": tk.get(x["code"])} if tk else {})
	# nhật ký đơn: đơn cũ nằm ở lưu trữ, `don` giữ UUID cũ
	ra["order_status_history"] = chep(bo, "order_status_history", them=lambda x: {"loai": "trang_thai"})
	ra["order_activity_log"] = chep(bo, "order_activity_log", them=lambda x: {"loai": "dong"})
	ra.update(hddt(bo), luong=luong(bo))
	for x in bo("hr_salary_config"):
		if x.get("is_active") is not False:
			SO_DANG_KY["hr_salary_config"].ghi.them([{k: v for k, v in x.items() if v is not None}], NC)
	return ra


def hddt(bo: Bo) -> dict[str, int]:
	ra = {"invoices": chep(bo, "invoices", them=lambda x: {"don_hang_ls": x.get("order_id"), "hoa_don_ban_ls": x.get("sales_invoice_id"),
		"don_hang": None, "hoa_don_ban": None, "misa_ref_id": x.get("misa_ref_id")})}
	ra["einvoice_logs"] = chep(bo, "einvoice_logs", them=lambda x: {"owner": bo.id.get(x.get("created_by"), "Administrator")})
	chu = lambda v: None if v is None else str(int(v))  # noqa: E731
	ra["misa_invoice_snapshots"] = chep(bo, "misa_invoice_snapshots", them=lambda x: {"tong_tien": x.get("total_amount") or 0,
		"co_tong_tien": 0 if x.get("total_amount") is None else 1, "publish_status": chu(x.get("publish_status")), "einvoice_status": chu(x.get("einvoice_status")),
		"ky_hieu_chuan": ky_hieu_chat(x.get("inv_series")), "so_hddt_chuan": chuan_so(x.get("inv_no"))})
	for x in bo("company_einvoice_config")[:1]:
		anh = _cot("company_einvoice_config")
		frappe.db.set_single_value("NPP MISA Cau Hinh", {f: gia_tri_truong(bo, frappe.get_meta("NPP MISA Cau Hinh").get_field(f).fieldtype, x[k])
			for k, f in anh.items() if k in x and frappe.get_meta("NPP MISA Cau Hinh").get_field(f)})
	return ra


def luong(bo: Bo) -> int:
	ten = {x["id"]: f"KL-{x['month'][:7]}" for x in bo("payroll_runs")}
	bo.id.update(ten)
	chep(bo, "payroll_runs", ten=lambda x: ten[x["id"]], them=lambda x: {"docstatus": 1 if x["status"] == "locked" else 0,
		"owner": bo.id.get(x.get("created_by"), "Administrator")})
	dem = Counter()

	def dong(x):
		dem[x["payroll_run_id"]] += 1
		return {"parent": ten[x["payroll_run_id"]], "parenttype": "NPP Ky Luong", "parentfield": "dong_luong", "idx": dem[x["payroll_run_id"]],
			"docstatus": 1 if bo.theo_id("payroll_runs")[x["payroll_run_id"]]["status"] == "locked" else 0,
			"chi_tiet_tinh": json.dumps(bo.moi(x.get("computed_breakdown") or {}), ensure_ascii=False, default=float), "creation": bo.gio(x["created_at"])}

	return chep(bo, "payroll_run_items", them=dong, ds=sorted(bo("payroll_run_items"), key=lambda x: x["created_at"]))


def nhap(bo: Bo) -> dict[str, int]:
	from nppsale.cong import bang as B

	B.nap()
	frappe.flags.npp_duyet_anh_diem_ban = True
	try:
		for buoc in (cai_dat, nguoi_dung, nha_cung_cap, cong_ty_cua_nv, nhom_khach, san_pham, gia, khach_hang):
			buoc(bo)
		ra = rieng(bo)
	finally:
		frappe.flags.npp_duyet_anh_diem_ban = False
	return {**{b: len(bo(b)) for b in ("users", "suppliers", "customer_groups", "products", "customers")}, **ra}
