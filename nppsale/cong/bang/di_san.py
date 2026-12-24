"""Bảng của các luồng ĐÃ GỠ (chuyến giao — chủ nhà 24/09/2026; gộp đơn; bảng lương đời đầu): đọc rỗng, mọi ghi → LEGACY_FLOW_REMOVED (blueprint 02 §6.5–6.6).
Cột khai theo bảng nppsale để màn cũ còn đọc lướt qua không vỡ 42703."""
from __future__ import annotations

from ..dang_ky import Bang, QuanHe, dang_ky
from ._chung import c, rls_moi_nv
from .tien import GhiDaGo

# {bảng: ({cột: kiểu}, [(bảng đích, cột này, cột kia, nhiều?)])} — cột không ghi kiểu là chuỗi
BANG: dict[str, tuple[str, list]] = {
	"deliveries": ("id org_id driver_id vehicle route_name status started_at:gio completed_at:gio created_at:gio warehouse_confirmed_by warehouse_confirmed_at:gio "
		"driver_confirmed_by driver_confirmed_at:gio settled_at:gio settled_amount:tien goods_handover_at:gio goods_handover_by goods_handover_notes "
		"source_stock_entry_id", [("users", "driver_id"), ("users", "warehouse_confirmed_by"), ("users", "driver_confirmed_by"), ("users", "goods_handover_by"),
		("stock_entries", "source_stock_entry_id")]),
	"delivery_lines": ("id delivery_id order_id status pod_photo_url pod_signature delivered_at:gio notes payment_method amount_collected:tien",
		[("deliveries", "delivery_id"), ("sales_orders", "order_id")]),
	"driver_handovers": ("id org_id delivery_id driver_id handover_at:gio received_by_user_id status notes created_at:gio confirmed_at:gio",
		[("deliveries", "delivery_id"), ("users", "driver_id"), ("users", "received_by_user_id")]),
	"driver_handover_items": ("id handover_id source_type source_order_id product_id qty:tien unit_name conversion_factor:tien qty_in_base_uom:tien destination_zone "
		"reason unit_cost:tien swapped_to_customer:bool created_at:gio swap_movement_id",
		[("driver_handovers", "handover_id"), ("sales_orders", "source_order_id"), ("products", "product_id")]),
	"driver_handover_failed_orders": ("id handover_id order_id failure_reason notes created_at:gio", [("driver_handovers", "handover_id"), ("sales_orders", "order_id")]),
	"merged_orders": ("id merged_order_id source_order_id created_at:gio", [("sales_orders", "merged_order_id"), ("sales_orders", "source_order_id")]),
	"hr_payroll": ("id org_id user_id period working_days:so absent_days:so total_revenue:tien target_amount:tien target_percent:tien base_salary:tien gas_allowance:tien "
		"phone_allowance:tien target_bonus:tien over_target_bonus:tien monthly_revenue_bonus:tien deductions:tien total_salary:tien breakdown:json status confirmed_by "
		"confirmed_at:gio paid_at:gio notes created_at:gio", [("users", "user_id"), ("users", "confirmed_by")]),
}
CAU = {"hr_payroll": "Bảng lương đời đầu đã bỏ — dùng Bảng lương theo kỳ"}

for _ten, (_cot, _qh) in BANG.items():
	_k = dict((x.split(":") + ["chuoi"])[:2] for x in _cot.split())
	_quan = [QuanHe(b, k, "id", False, (f"{_ten}_{k}_fkey", k)) for b, k in _qh]
	_quan += [QuanHe(con, "id", k, True, (f"{con}_{k}_fkey",)) for con, (_c, qh) in BANG.items() for b, k in qh if b == _ten]
	dang_ky(Bang(ten=_ten, nguon="(SELECT " + ", ".join(f"NULL AS `{x}`" for x in _k) + " FROM DUAL WHERE 1 = 0)",
		cot={x: c("{t}.`" + x + "`", kieu) for x, kieu in _k.items()}, quan_he=_quan, rls=rls_moi_nv, ghi=GhiDaGo(CAU.get(_ten, "chức năng đã gỡ"))))
