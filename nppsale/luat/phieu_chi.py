"""Luật thuần của PHIẾU CHI chi phí (`expenses` của nppsale — mig 016; blueprint 02 §4.5 `NPP Phieu Chi`) — bút toán phải có của một phiếu."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

HINH_THUC = ("cash", "transfer", "ewallet")
NHOM = ("cogs", "operating", "hr", "financial", "tax", "other")


@dataclass(frozen=True)
class ButToan:
	vai: str  # "ghi_nhan" | "tra"
	ngay: date
	no: str
	co: str
	tien: Decimal


def but_toan_can(tien: Decimal, ngay_chi: date, da_tra: bool, ngay_tra: date | None, tk_chi_phi: str, tk_phai_tra: str, tk_tien: str | None) -> list[ButToan]:
	"""Trả ngay trong ngày chi (hoặc không ghi lúc trả) → MỘT bút toán Nợ chi phí / Có tiền; chưa trả → Nợ chi phí / Có chi phí phải trả; trả ngày
	khác → thêm Nợ chi phí phải trả / Có tiền ngày trả. Tiền 0 → không bút toán."""
	if tien <= 0:
		return []
	if da_tra and (ngay_tra is None or ngay_tra == ngay_chi):
		return [ButToan("ghi_nhan", ngay_chi, tk_chi_phi, tk_tien, tien)]
	ra = [ButToan("ghi_nhan", ngay_chi, tk_chi_phi, tk_phai_tra, tien)]
	if da_tra:
		ra.append(ButToan("tra", ngay_tra, tk_phai_tra, tk_tien, tien))
	return ra
