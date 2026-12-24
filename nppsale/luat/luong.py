"""Luật tính lương NVBH (thuần — không cần bench) — chép `compute_payroll_run` của nppsale (mig 096 / 126 / 173 / 192).

- Doanh số lương = Σ tiền HĐ ghi sổ − hàng trả, kẹp 0 (số thật ghi ở chi tiết).
- KPI: bậc riêng người / tháng (cao nhất ≤ doanh số) thắng; không có thì theo mức A: < 60 % → lương = doanh số × %, bỏ phụ cấp; < 70 % → không KPI;
  ≥ 70 % → cộng dồn các bậc đạt, > 100 % cộng thêm % phần vượt.
- Thưởng số đơn đếm HOÁ ĐƠN ghi sổ theo ngày HĐ (câu 7); chu kỳ tuần xét ngưỡng TỪNG tuần (thứ Hai – Chủ nhật), chỉ tuần đạt mới được thưởng.
- BHXH = tròn(lương CB hiệu lực × 10,5 %). Người nhập (tăng ca, khấu trừ, điều chỉnh, ghi chú) không bao giờ bị tính lại đè.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

O = Decimal(0)
TY_LE_BHXH = Decimal("0.105")
CONG_CONG = ("luong_cb_hieu_luc", "phu_cap", "thuong_kpi", "thuong_so_hd", "thuong_hoat_dong", "tang_ca", "dieu_chinh_tay")
CONG_TRU = ("khau_tru", "bhxh")


def d(v) -> Decimal:
	return O if v in (None, "") else v if isinstance(v, Decimal) else Decimal(str(v))


def tron(v: Decimal, so_le: int = 0) -> Decimal:
	return v.quantize(Decimal(1).scaleb(-so_le), rounding=ROUND_HALF_UP)


def cuoi_thang(dau: date) -> date:
	return (dau.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def dau_tuan(ngay: date) -> date:
	return ngay - timedelta(days=ngay.weekday())


@dataclass
class CauHinh:
	luong_co_ban: Decimal = O
	phu_cap_xang: Decimal = O
	phu_cap_dien_thoai: Decimal = O
	ngay_cong_chuan: Decimal = Decimal(26)
	muc_a: Decimal = O
	bac_pct_a: list = field(default_factory=list)  # [{min_percent, bonus, label}]
	pct_vuot_100: Decimal = O
	pct_duoi_60: Decimal = O


@dataclass
class ThuongSoHd:
	chu_ky: str
	so_toi_thieu: int
	gia_tri_toi_thieu: Decimal
	thuong_moi_hd: Decimal


@dataclass
class DauVao:
	"""Số của một NV trong tháng."""
	dau_ky: date
	ngay_cong: Decimal = O
	hoa_don: list = field(default_factory=list)  # [(ngày HĐ, tiền)] — HĐ ghi sổ
	hang_tra: Decimal = O
	bac_rieng: list = field(default_factory=list)  # [(doanh số tối thiểu, percent | fixed, giá trị)]
	thuong_so_hd: ThuongSoHd | None = None
	hoat_dong: Decimal = O


def ngay_cong_thuc(trang_thai: list[str]) -> Decimal:
	n = Counter(trang_thai)
	return Decimal(n["present"] + n["holiday"]) + Decimal("0.5") * n["half_day"]


def dem_thuong(hoa_don: list, cf: ThuongSoHd) -> tuple[int, int]:
	"""(số HĐ đủ giá trị trong tháng, số HĐ được thưởng)."""
	ngay = [n for n, tien in hoa_don if d(tien) >= d(cf.gia_tri_toi_thieu)]
	if cf.chu_ky == "week":
		tuan = Counter(dau_tuan(n) for n in ngay)
		return len(ngay), sum(k for k in tuan.values() if k >= cf.so_toi_thieu)
	return len(ngay), len(ngay) if len(ngay) >= cf.so_toi_thieu else 0


def _bac_dat(bac: list, pct: Decimal) -> tuple[Decimal, list]:
	ds = sorted(({"min_percent": d(b.get("min_percent")), "bonus": d(b.get("bonus")), "label": b.get("label"),
		"passed": d(b.get("min_percent")) <= pct} for b in bac), key=lambda b: b["min_percent"])
	return sum((b["bonus"] for b in ds if b["passed"]), O), ds


def tinh_dong(cf: CauHinh, dv: DauVao) -> dict:
	"""→ các trường máy tính của `NPP Ky Luong Dong` (không có trường người nhập) + `chi_tiet_tinh` đúng khoá của mig 096."""
	gop = sum((d(t) for _n, t in dv.hoa_don), O)
	tra = d(dv.hang_tra)
	thuan_that = gop - tra
	ds = max(O, thuan_that)
	xang, dien_thoai = d(cf.phu_cap_xang), d(cf.phu_cap_dien_thoai)
	co_phu_cap = xang + dien_thoai > 0
	hieu_luc, kpi, muc, bac_ct = d(cf.luong_co_ban), O, "normal", []
	muc_a = d(cf.muc_a)
	rieng = max((b for b in dv.bac_rieng if d(b[0]) <= ds), key=lambda b: d(b[0]), default=None)
	if rieng is not None:
		kpi = tron(ds * d(rieng[2]) / 100) if rieng[1] == "percent" else d(rieng[2])
	elif muc_a > 0:
		pct = ds / muc_a * 100
		if pct < 60:
			muc, hieu_luc, xang, dien_thoai = "under_60", tron(ds * d(cf.pct_duoi_60) / 100), O, O
		elif pct < 70:
			muc = "under_70"
		else:
			kpi, bac_ct = _bac_dat(cf.bac_pct_a or [], pct)
			if pct > 100 and d(cf.pct_vuot_100) > 0:
				muc = "over_100"
				kpi += tron((ds - muc_a) * d(cf.pct_vuot_100) / 100)
	dem, duoc = dem_thuong(dv.hoa_don, dv.thuong_so_hd) if dv.thuong_so_hd else (0, 0)
	oc = dv.thuong_so_hd
	return {
		"luong_co_ban": d(cf.luong_co_ban), "ngay_cong_chuan": d(cf.ngay_cong_chuan), "ngay_cong_thuc": d(dv.ngay_cong), "luong_cb_hieu_luc": hieu_luc,
		"phu_cap": xang + dien_thoai, "thuong_kpi": kpi, "thuong_so_hd": duoc * d(oc.thuong_moi_hd) if oc else O, "thuong_hoat_dong": d(dv.hoat_dong),
		"bhxh": tron(hieu_luc * TY_LE_BHXH),
		"chi_tiet_tinh": {
			"period_start": dv.dau_ky.isoformat(), "period_end": cuoi_thang(dv.dau_ky).isoformat(), "revenue": ds, "revenue_gross": gop,
			"returns_deducted": tra, "revenue_net_raw": thuan_that, "revenue_clamped": thuan_that < 0, "returns_excess": max(O, -thuan_that),
			"gas_allowance": xang, "phone_allowance": dien_thoai, "allowance_dropped": co_phu_cap and xang + dien_thoai == 0,
			"kpi_target_revenue": muc_a, "kpi_pct": tron(ds / muc_a * 100, 1) if muc_a > 0 else None,
			"kpi_model": "per_user_tier" if rieng is not None else "org_cumulative", "kpi_tier_breakdown": bac_ct, "low_perf": muc,
			"over_target_percent": d(cf.pct_vuot_100), "under_60_percent": d(cf.pct_duoi_60), "oc_count": dem, "oc_paid_count": duoc,
			"oc_period": oc.chu_ky if oc else "month", "oc_min_count": oc.so_toi_thieu if oc else 0,
			"oc_min_value": d(oc.gia_tri_toi_thieu) if oc else O, "oc_bonus_per_order": d(oc.thuong_moi_hd) if oc else O,
			"attendance_skipped": True,
		},
	}


def thuc_nhan(dong) -> Decimal:
	"""Mig 173: máy chủ tính trên MỌI lần lưu dòng."""
	return sum((d(dong.get(k)) for k in CONG_CONG), O) - sum((d(dong.get(k)) for k in CONG_TRU), O)
