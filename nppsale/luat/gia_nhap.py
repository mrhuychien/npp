"""Giá NHẬP của đúng đơn vị một dòng (luật giá vốn của mọi màn có lợi nhuận — chủ nhà 10/12/2026, mig 266 `_gia_nhap_don_vi`, `giaNhapDonVi` của
giao diện) — luật thuần, không import frappe; bài: nppsale.tests.test_luat_gia_nhap (so từng ca với Postgres).

Thứ tự (chỉ nhận giá > 0; tròn tới đồng ở MỖI bước, nửa xa 0):
1. bảng giá nhập có giá ĐÚNG đơn vị dòng → giá ấy (thùng có giá thùng riêng thì không lấy giá hộp × hệ số);
2. có giá đơn vị cơ sở → × hệ số;
3. có giá một đơn vị khác có hệ số (đơn vị đầu theo thứ tự `gia`) → NHÂN trước rồi chia: giá × hệ số dòng / hệ số đơn vị ấy;
4. ô "Giá vốn" của sản phẩm (mỗi đơn vị cơ sở) × hệ số;
5. không có → 0.
Hệ số dòng = số chụp trên dòng (> 0) → đơn vị cơ sở 1 → danh mục → đơn vị lạ / hệ số ≤ 0: 1.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from .so import d, tron


@dataclass
class HangNhap:
	"""Danh mục của một mặt hàng cho phép tra giá nhập. `gia`: (đơn vị, giá) xếp theo tên đơn vị rồi id — như câu đọc của app và hàm SQL."""
	co_so: str
	gia_von: Decimal | None = None
	gia: list[tuple[str, Decimal]] = field(default_factory=list)
	he_so: dict[str, Decimal] = field(default_factory=dict)  # đơn vị quy đổi (KHÔNG gồm đơn vị cơ sở — `product_units`)


def he_so_dong(h: HangNhap, don_vi: str, he_so=None) -> Decimal:
	if he_so is not None and d(he_so) > 0:
		return d(he_so)
	if don_vi == h.co_so:
		return Decimal(1)
	x = h.he_so.get(don_vi)
	return d(x) if x is not None and d(x) > 0 else Decimal(1)


def gia_nhap_don_vi(h: HangNhap | None, don_vi: str | None, he_so=None) -> int:
	if h is None:
		return 0
	dv = don_vi or h.co_so
	gia = [(u, d(g)) for u, g in h.gia if d(g) > 0]
	for u, g in gia:
		if u == dv:
			return tron(g)
	hs = he_so_dong(h, dv, he_so)
	for u, g in gia:
		if u == h.co_so:
			return tron(g * hs)
	for u, g in gia:
		kia = d(h.he_so.get(u))
		if kia > 0:
			return tron(g * hs / kia)
	return tron(d(h.gia_von) * hs) if d(h.gia_von) > 0 else 0


def gia_von_cac_dong(dong: Iterable[tuple], danh_muc: Mapping[str, HangNhap]) -> Decimal:
	"""Σ SL × giá nhập của (mặt hàng, đơn vị, hệ số | None, SL)."""
	return sum((d(sl) * gia_nhap_don_vi(danh_muc.get(hang), dv, hs) for hang, dv, hs, sl in dong), Decimal(0))
