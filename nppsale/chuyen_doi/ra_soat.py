"""Rà sổ cũ trước khi nhập. `chan` = phải xử lý xong ở app cũ (nhập là hỏng, mất việc đang dở, hoặc lệch số); `biet` = công cụ tự xử lý, chỉ để biết."""
from __future__ import annotations

import re
from collections import defaultdict

from nppsale.luat.sdt import chuan_hoa_sdt, chuan_hoa_sdt_khach, sdt_hop_le

from .bo import Bo, gap, so
from .luu_tru import LS

# MariaDB từ chối UUID có số phiên bản > 5 mà ô biến thể < 8; `gen_random_uuid()` của Postgres (phiên bản 4) không bao giờ rơi vào đây
_UUID_LA = re.compile(r"^.{14}[6-9a-f].{4}[0-7]")

# trạng thái dở dang: nhập vào lưu trữ là không ai làm tiếp được
DO_DANG = (
	("sales_orders", "order_code", {"draft", "submitted", "partially_invoiced"}, "đơn hàng chưa xuất / còn nháp — xuất hàng hoặc huỷ"),
	("returns", "return_code", {"draft", "submitted"}, "phiếu trả Nháp / Chờ xử lý — nhập kho hoặc huỷ"),
	("cash_receipts", "receipt_code", {"pending"}, "phiếu thu chưa xác nhận — xác nhận hoặc huỷ"),
	("purchase_invoices", "receipt_code", {"draft"}, "phiếu nhập còn nháp — hoàn thành hoặc xoá"),
	("supplier_returns", "return_code", {"draft"}, "phiếu trả NCC còn nháp — xuất kho hoặc xoá"),
	("stock_entries", "entry_code", {"draft"}, "phiếu kho / kiểm kê còn nháp — duyệt hoặc xoá"),
)


def _trung(ds, khoa, ten) -> list[str]:
	nhom = defaultdict(list)
	for x in ds:
		k = khoa(x)
		if k:
			nhom[k].append(str(ten(x)))
	return [f"{k}: {', '.join(v[:5])}" + (f" … ({len(v)})" if len(v) > 5 else "") for k, v in nhom.items() if len(v) > 1]


def _vai(ds: list, n: int = 10) -> str:
	return ", ".join(map(str, ds[:n])) + (f" … (tất cả {len(ds)})" if len(ds) > n else "")


def soat(bo: Bo) -> dict[str, list[str]]:
	chan: list[str] = []
	biet: list[str] = []
	bo.doc_het()
	chan += [f"Tệp xuất hỏng / thiếu — xuất lại: {x}" for x in bo.lech_chu_ky]
	for bang, ma, tt, cau in DO_DANG:
		ds = [x.get(ma) or x["id"] for x in bo(bang) if x["status"] in tt]
		if ds:
			chan.append(f"{len(ds)} {cau}: {_vai(ds)}")
	hang = {x["id"]: x for x in bo("products")}
	am = [f"{x['batch_code']} ({so(x['qty_on_hand']):f})" for x in bo("batches") if so(x["qty_on_hand"]) < 0]
	if am:
		chan.append(f"{len(am)} lô tồn ÂM — kiểm kê lại: {_vai(am)}")
	for cau, ds in (
		("Trùng mã lô (site mới: một mã một lô)", _trung(bo("batches"), lambda x: gap(x["batch_code"]), lambda x: f"{x['batch_code']} — {hang[x['product_id']]['sku']}")),
		("Trùng SKU (không phân biệt hoa / thường / dấu)", _trung(bo("products"), lambda x: gap(x["sku"]), lambda x: f"{x['sku']} {x['name']}")),
		("Trùng SĐT khách sau khi chuẩn hoá", _trung(bo("customers"), lambda x: chuan_hoa_sdt_khach(x.get("phone")),
			lambda x: x.get("store_name") or x.get("name") or x["id"])),
		("Trùng SĐT nhân viên", _trung(bo("users"), lambda x: chuan_hoa_sdt(x.get("phone")) if sdt_hop_le(x.get("phone")) else None, lambda x: x["full_name"])),
		("Trùng tên nhóm khách", _trung(bo("customer_groups"), lambda x: gap(x["name"]), lambda x: x["name"])),
		("Trùng mã NCC", _trung(bo("suppliers"), lambda x: gap(x.get("code")), lambda x: x["name"])),
		("Trùng mã hoá đơn", _trung(bo("sales_invoices"), lambda x: gap(x["invoice_code"]), lambda x: x["id"])),
		("Trùng mã phiếu chi NCC", _trung(bo("supplier_payments"), lambda x: gap(x["code"]), lambda x: x["id"])),
		("Nhiều khoản nợ đầu kỳ cho một khách", _trung((x for x in bo("receivables") if x["opening_balance"]), lambda x: x["customer_id"], lambda x: x["id"])),
	):
		chan += [f"{cau}: {x}" for x in ds]
	la = [x["sku"] for x in bo("products") if not (x.get("sku") or "").strip() or re.search(r"[/|<>]", x["sku"])]
	if la:
		chan.append(f"SKU trống hoặc có ký tự / | < >: {_vai(la)}")
	dv = defaultdict(list)
	for u in bo("product_units"):
		dv[u["product_id"]].append(u["unit_name"])
	for sp, ds in dv.items():
		co = [gap(u) for u in ds]
		if len(set(co)) < len(co):
			chan.append(f"{hang[sp]['sku']}: đơn vị trùng nhau {ds}")
	thieu = [x.get("receipt_code") or x["id"] for x in bo("purchase_invoices") if x["status"] == "completed" and so(x["total"]) != 0 and not x.get("payable_id")]
	if thieu:
		chan.append(f"Phiếu nhập hoàn thành mà không có công nợ NCC: {_vai(thieu)}")

	id_la = [f"{b} {x['id']}" for b in LS for x in bo(b) if _UUID_LA.match(x["id"])]
	if id_la:
		chan.append(f"Id cũ không phải UUID hợp lệ với MariaDB (id lập tay, không do Postgres sinh): {_vai(id_la)}")

	nv = [x["full_name"] for x in bo("users") if not sdt_hop_le(x.get("phone"))]
	if nv:
		biet.append(f"{len(nv)} nhân viên không có SĐT hợp lệ — đăng nhập bằng mã QR hoặc bổ sung SĐT sau: {_vai(nv)}")
	tx = [x["full_name"] for x in bo("users") if x["role"] == "driver"]
	if tx:
		biet.append(f"{len(tx)} tài khoản vai Tài xế — nhập ở trạng thái khoá: {_vai(tx)}")
	biet += [f"Trùng mã vạch (giữ ở hàng tạo trước, hàng sau để trống): {x}" for x in
		_trung(sorted(bo("products"), key=lambda x: x["created_at"]), lambda x: (x.get("barcode") or "").strip().lower(), lambda x: x["sku"])]
	viet = defaultdict(set)
	for u in [x["base_unit"] for x in bo("products")] + [x["unit_name"] for x in bo("product_units")]:
		viet[gap(u)].add(str(u).strip())
	biet += [f"Đơn vị viết nhiều kiểu, gộp làm một: {', '.join(sorted(v))}" for v in viet.values() if len(v) > 1]
	co_dv = {x["id"]: {gap(x["base_unit"])} | {gap(u) for u in dv.get(x["id"], ())} for x in bo("products")}
	thua = sorted({f"{hang[x['product_id']]['sku']} / {x['unit_name']}" for b in ("price_lists", "purchase_price_lists") for x in bo(b)
		if gap(x["unit_name"]) not in co_dv[x["product_id"]]})
	if thua:
		biet.append(f"Giá đặt cho đơn vị mặt hàng không còn — bỏ qua: {_vai(thua)}")
	dk = {str(x.get("payment_terms") or "").strip() for b in ("customers", "suppliers") for x in bo(b)} - {"", "COD"}
	dk = sorted(x for x in dk if not re.fullmatch(r"NET\d{1,3}", x))
	if dk:
		biet.append(f"Điều khoản thanh toán lạ, để trống: {_vai(dk)}")
	hong = [x["batch_code"] for x in bo("batches") if so(x["qty_on_hand"]) > 0 and x["status"] != "available"]
	if hong:
		biet.append(f"Lô không ở trạng thái bán được mà còn tồn — nhập kèm khoá lô: {_vai(hong)}")
	if bo.chu_ky.get("thieu_bang"):
		biet.append(f"Sổ cũ chưa có bảng (chưa chạy migration): {', '.join(bo.chu_ky['thieu_bang'])}")
	return {"chan": chan, "biet": biet}
