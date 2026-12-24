#!/usr/bin/env python3
"""Xuất sổ nppsale (Postgres / Supabase) ra thư mục tệp: mỗi bảng một tệp `<bảng>.jsonl` (một dòng JSON mỗi bản ghi) + `chu_ky.json` (số dòng, tổng tiền).

	python3 xuat.py <thư mục>            (cần `psql` ≥ 14 cùng máy; KHÔNG cần Frappe)

Kết nối đọc từ tệp dịch vụ của Postgres, không gõ mật khẩu trên dòng lệnh, không gửi qua chat:
	~/.pg_service.conf   [nppsale_cu]  host=…  port=5432  dbname=postgres  user=…  sslmode=require
	~/.pgpass            <host>:5432:postgres:<user>:<mật khẩu>     (chmod 600)
	export PGSERVICE=nppsale_cu
Chỉ ĐỌC: mọi bảng chép trong MỘT giao dịch REPEATABLE READ READ ONLY — số liệu giữa các bảng khớp nhau dù app còn người dùng. Bảng sổ chưa có (chưa chạy
migration) thì bỏ qua, ghi trong `chu_ky.json`. Thư mục xuất chứa dữ liệu thật của khách hàng và mã QR đăng nhập: giữ kín, xoá sau khi chuyển xong."""
from __future__ import annotations

import json
import os
import subprocess
import sys

# bảng → các cột cộng tổng làm chữ ký
BANG = {
	"organizations": (), "approval_rules": (), "pricing_rules": (), "users": (), "qr_login_tokens": (), "role_permissions": (),
	"user_permission_overrides": (), "user_suppliers": (), "suppliers": (), "products": (), "product_units": ("conversion",),
	"price_lists": ("price",), "purchase_price_lists": ("price",), "customer_groups": (), "customers": ("credit_limit",), "customer_assignments": (),
	"sales_routes": (), "pjp_routes": (), "visit_logs": (), "customer_photos": (), "customer_photo_requests": (), "ban_giao_khach_log": (),
	"notifications": (), "batches": ("qty_on_hand",),
	"sales_orders": ("total",), "sales_order_lines": ("quantity", "line_total"), "order_status_history": (), "order_activity_log": (),
	"sales_invoices": ("total",), "sales_invoice_lines": ("quantity", "line_total"), "returns": ("credit_note_amount",),
	"return_lines": ("quantity", "line_total"), "receivables": ("amount", "paid"), "payments": ("amount",), "cash_receipts": ("submitted_amount",),
	"cash_receipt_lines": ("amount",), "purchase_invoices": ("total",), "purchase_invoice_lines": ("quantity", "line_total"),
	"supplier_returns": ("total",), "supplier_return_lines": ("quantity", "line_total"), "payables": ("amount", "paid"), "payable_payments": ("amount",),
	"supplier_payments": ("amount",), "expense_categories": (), "expenses": ("amount",), "stock_entries": (),
	"stock_entry_lines": ("quantity",), "invoices": ("total",), "einvoice_logs": (), "misa_invoice_snapshots": (), "company_einvoice_config": (),
	"hr_attendance": (), "hr_monthly_bonus": (), "hr_salary_config": (), "salary_kpi_tiers": (), "salary_order_count_bonus_configs": (),
	"monthly_activity_bonuses": ("amount",), "payroll_runs": (), "payroll_run_items": ("net_salary",), "commission_policies": (),
	"commission_wallets": ("balance",), "promotions": (),
}
BO_COT = {"company_einvoice_config": ("username_enc", "password_enc")}  # mã hoá bằng khoá của app cũ — nhập lại tay ở màn Cài đặt HĐĐT


def psql(sql: str) -> str:
	lenh = os.environ.get("NPPSALE_PSQL", "psql").split()
	ra = subprocess.run([*lenh, "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1"], input=sql, capture_output=True, text=True, check=False,
		env={**os.environ, "PGTZ": "UTC", "PGCLIENTENCODING": "UTF8"})
	if ra.returncode:
		raise SystemExit(f"psql hỏng:\n{ra.stderr[-3000:]}")
	return ra.stdout


def xuat(dich: str) -> dict:
	os.makedirs(dich, mode=0o700, exist_ok=True)
	if os.listdir(dich):
		raise SystemExit(f"Thư mục {dich} không rỗng — chọn thư mục mới (không trộn hai lần xuất).")
	co = json.loads(psql("SELECT json_object_agg(table_name, cot) FROM (SELECT table_name, json_agg(column_name) AS cot FROM information_schema.columns "
		"WHERE table_schema = 'public' GROUP BY 1) x"))
	thieu = [b for b in BANG if b not in co]
	for b in ("sales_invoices", "receivables", "batches", "customers"):
		if b in thieu:
			raise SystemExit(f"Không thấy bảng {b} — sai cơ sở dữ liệu, hoặc tài khoản không có quyền đọc.")
	lenh = ["SET statement_timeout = 0;", "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;"]
	ky = []
	for b, tong in BANG.items():
		if b in thieu:
			continue
		bo = "".join(f" - '{x}'" for x in BO_COT.get(b, ()))
		# dạng CSV với ký tự điều khiển làm dấu ngoặc / phân cách: JSON không bao giờ chứa chúng ở dạng thô → tệp ra đúng từng ký tự, không thoát thêm
		lenh.append(f"\\copy (SELECT to_jsonb(t){bo} FROM public.{b} t ORDER BY t.ctid) TO '{os.path.join(os.path.abspath(dich), b)}.jsonl' "
			"WITH (FORMAT csv, QUOTE E'\\x01', DELIMITER E'\\x02')")
		cong = "".join(f", '{c}', COALESCE(SUM({c}), 0)::text" for c in tong if c in co[b])
		ky.append(f"SELECT json_build_object('bang', '{b}', 'dong', COUNT(*), 'tong', json_build_object({cong[2:]})) FROM public.{b};")
	lenh += ky + ["SELECT json_build_object('luc', now());", "COMMIT;"]
	ds = [json.loads(x) for x in psql("\n".join(lenh)).splitlines() if x.startswith("{")]
	chu_ky = {"luc": ds.pop()["luc"], "thieu_bang": thieu, "bang": {x["bang"]: {"dong": x["dong"], "tong": x["tong"]} for x in ds}}
	with open(os.path.join(dich, "chu_ky.json"), "w", encoding="utf-8") as f:
		json.dump(chu_ky, f, ensure_ascii=False, indent=1)
	return chu_ky


if __name__ == "__main__":
	if len(sys.argv) != 2:
		raise SystemExit(__doc__)
	os.umask(0o077)
	kq = xuat(sys.argv[1])
	for b, x in kq["bang"].items():
		print(f"{b:36} {x['dong']:>9}  " + "  ".join(f"{k}={v}" for k, v in x["tong"].items()))
	if kq["thieu_bang"]:
		print("Sổ không có bảng:", ", ".join(kq["thieu_bang"]))
