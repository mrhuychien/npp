"""Bộ dữ liệu đã xuất (`xuat.py`): đọc tệp, kiểm chữ ký, chọn NPP, đổi giờ, đổi id cũ → tên bản ghi mới."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import unicodedata
from decimal import Decimal
from zoneinfo import ZoneInfo

import frappe

# bảng con không có `org_id` → (cột trỏ cha, bảng cha)
CHA = {"product_units": ("product_id", "products"), "price_lists": ("product_id", "products"), "sales_order_lines": ("order_id", "sales_orders"),
	"order_status_history": ("order_id", "sales_orders"), "sales_invoice_lines": ("invoice_id", "sales_invoices"), "return_lines": ("return_id", "returns"),
	"payments": ("receivable_id", "receivables"), "cash_receipt_lines": ("receipt_id", "cash_receipts"),
	"purchase_invoice_lines": ("invoice_id", "purchase_invoices"), "supplier_return_lines": ("return_id", "supplier_returns"),
	"payable_payments": ("payable_id", "payables"), "stock_entry_lines": ("entry_id", "stock_entries"), "customer_assignments": ("customer_id", "customers"),
	"payroll_run_items": ("payroll_run_id", "payroll_runs"), "qr_login_tokens": ("user_id", "users"), "commission_wallets": ("user_id", "users")}
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def so(v) -> Decimal:
	return Decimal(str(v)) if v is not None else Decimal(0)


def gap(s) -> str:
	"""Dạng so trùng của MariaDB: không phân biệt hoa / thường / dấu, bỏ dấu cách hai đầu."""
	s = unicodedata.normalize("NFD", str(s or "").strip().lower()).replace("đ", "d")
	return "".join(c for c in s if not unicodedata.combining(c))


def _dong(chu: str) -> dict:
	"""Một dòng JSON: số tiền ở cột giữ Decimal; số nằm trong cột JSON là số thường."""
	return {k: json.loads(json.dumps(v, default=float)) if isinstance(v, (dict, list)) else v for k, v in json.loads(chu, parse_float=Decimal).items()}


class Bo:
	def __init__(self, thu_muc: str, org: str | None = None):
		self.thu_muc = os.path.abspath(os.path.expanduser(thu_muc))
		p = os.path.join(self.thu_muc, "chu_ky.json")
		if not os.path.exists(p):  # SystemExit: `bench execute` chạy lại lệnh khi gặp lỗi khác, che mất câu báo
			raise SystemExit(f"DỪNG: không thấy {p} — thư mục này không phải thư mục xuat.py đã xuất.")
		with open(p, encoding="utf-8") as f:
			self.chu_ky = json.load(f)
		self.mui_gio = ZoneInfo(frappe.utils.get_system_timezone())
		self.id: dict[str, str] = {}  # uuid cũ → tên bản ghi mới (khách, hàng, NCC, người dùng, nhóm khách)
		self._bang: dict[str, list[dict]] = {}
		self.lech_chu_ky: list[str] = []
		ds = self._doc("organizations")
		if org:
			ds = [x for x in ds if org in (x["id"], x.get("slug"))]
		if len(ds) != 1:
			raise SystemExit("DỪNG: sổ xuất có nhiều đơn vị hoặc mã không khớp — thêm 'org': '<id>' của một đơn vị: "
				+ ", ".join(f"{x['id']} ({x['name']})" for x in self._doc("organizations")))
		self.org = ds[0]

	def _doc(self, ten: str) -> list[dict]:
		if ten in self._bang:
			return self._bang[ten]
		p = os.path.join(self.thu_muc, ten + ".jsonl")
		ds = []
		if os.path.exists(p):
			with open(p, encoding="utf-8", newline="\n") as f:
				ds = [_dong(x) for x in f if x.strip()]
		ky = self.chu_ky["bang"].get(ten)
		if ky is None and ds:
			self.lech_chu_ky.append(f"{ten}: có tệp mà chữ ký không có")
		elif ky is not None:
			if len(ds) != ky["dong"]:
				self.lech_chu_ky.append(f"{ten}: tệp {len(ds)} dòng, chữ ký {ky['dong']}")
			for c, t in ky["tong"].items():
				if sum((so(x.get(c)) for x in ds), Decimal(0)) != Decimal(t):
					self.lech_chu_ky.append(f"{ten}.{c}: tổng trong tệp khác chữ ký {t}")
		self._bang[ten] = ds
		return ds

	def __call__(self, ten: str) -> list[dict]:
		"""Dòng của NPP đang chuyển (bảng con theo cha)."""
		k = "\0" + ten
		if k not in self._bang:
			ds = self._doc(ten)
			if ten in CHA:
				cot, cha = CHA[ten]
				co = {x["id"] for x in self(cha)}
				ds = [x for x in ds if x.get(cot) in co]
			elif ten != "organizations":
				ds = [x for x in ds if x.get("org_id") in (None, self.org["id"])]
			self._bang[k] = ds
		return self._bang[k]

	def theo_id(self, ten: str) -> dict[str, dict]:
		k = "\1" + ten
		if k not in self._bang:
			self._bang[k] = {x["id"]: x for x in self(ten)}
		return self._bang[k]

	def doc_het(self) -> None:
		"""Đọc mọi tệp để soát chữ ký."""
		for b in self.chu_ky["bang"]:
			self._doc(b)

	def gio(self, v) -> dt.datetime | None:
		return dt.datetime.fromisoformat(v).astimezone(self.mui_gio).replace(tzinfo=None) if v else None

	def moi(self, v):
		"""Id cũ → tên mới; không phải id đã đổi (chứng từ lưu trữ giữ nguyên UUID) thì giữ. Đi vào cả danh sách / JSON và UUID nằm trong đường dẫn."""
		if isinstance(v, str):
			return self.id.get(v) or (_UUID.sub(lambda m: self.id.get(m[0], m[0]), v) if "-" in v and len(v) > 36 else v)
		if isinstance(v, list):
			return [self.moi(x) for x in v]
		if isinstance(v, dict):
			return {k: self.moi(x) for k, x in v.items()}
		return v


def gia_tri_truong(bo: Bo, kieu: str, v):
	"""Giá trị JSON của Postgres → giá trị cột MariaDB theo kiểu trường Frappe."""
	if kieu == "Datetime":
		return bo.gio(v)
	if kieu == "Check":
		return 1 if v in (True, 1, "t", "true") else 0
	if kieu in ("Currency", "Float", "Int", "Percent"):
		return v if v is not None else 0
	if kieu == "Date":
		return str(v)[:10] if v else None
	v = bo.moi(v)
	return json.dumps(v, ensure_ascii=False, default=float) if isinstance(v, (dict, list)) else v


def chen_thang(dt: str, dong: list[dict]) -> int:
	"""Chèn thẳng nhiều dòng (không chạy validate / hook): mỗi dòng đã có `name`; điền cột chuẩn của Frappe còn thiếu."""
	if not dong:
		return 0
	cot = list(dict.fromkeys(k for d in dong for k in d))
	bay_gio = frappe.utils.now_datetime()
	chuan = {"owner": "Administrator", "modified_by": "Administrator", "creation": bay_gio, "modified": bay_gio, "docstatus": 0, "idx": 0}
	cot += [c for c in chuan if c not in cot]
	frappe.db.bulk_insert(dt, cot, [tuple(d[c] if d.get(c) is not None else chuan.get(c) for c in cot) for d in dong], chunk_size=2000)
	return len(dong)
