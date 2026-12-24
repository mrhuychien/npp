"""Dựng câu SQL (MariaDB) cho một yêu cầu đọc của cổng. Thuần — không import frappe; tham số kiểu %(p0)s cho frappe.db.sql."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from . import chon as C
from . import dang_ky as D
from . import loc as L


class LoiCong(Exception):
	"""Lỗi trả về trình duyệt theo dạng PostgREST: {message, code, details, hint}."""

	def __init__(self, ma: str, thong_diep: str, chi_tiet: str | None = None, http: int = 400):
		super().__init__(thong_diep)
		self.ma, self.thong_diep, self.chi_tiet, self.http = ma, thong_diep, chi_tiet, http

	def to_dict(self):
		return {"message": self.thong_diep, "code": self.ma, "details": self.chi_tiet, "hint": None}


class BoThamSo:
	def __init__(self):
		self.gia_tri: dict = {}
		self._n = 0

	def them(self, v) -> str:
		ten = f"p{self._n}"
		self._n += 1
		self.gia_tri[ten] = v
		return f"%({ten})s"


def _bieu(bang: D.Bang, ten_cot: str, bd: str) -> tuple[str, D.CotDef]:
	cd = bang.cot_def(ten_cot)
	if cd is None:
		raise LoiCong("42703", f'column {bang.ten}.{ten_cot} does not exist')
	return cd.sql.replace("{t}", bd), cd


# Múi giờ của site (System Settings.time_zone — Frappe lưu datetime KHÔNG múi giờ theo giờ ấy). Tệp này thuần: phía Frappe gắn hàm đọc múi giờ
# (`truy_van._mui_gio`, `dat_mui_gio`); bài thuần dùng mặc định giờ VN (một site = một NPP ở VN — đặc tả báo cáo §0.3).
_MUI_GIO: dict = {"ham": None}


def dat_mui_gio(ham) -> None:
	_MUI_GIO["ham"] = ham


def _mui_gio_site():
	ham = _MUI_GIO["ham"]
	if ham is not None:
		return ham()
	from zoneinfo import ZoneInfo

	return ZoneInfo("Asia/Ho_Chi_Minh")


def gio_loc(v):
	"""🔧 C1 (đặc tả báo cáo P6 §3.3, L5): giá trị lọc của cột kiểu `gio` — chuỗi / datetime CÓ múi giờ (`…Z`, `…+07:00`, `…-05:00`) → chuỗi giờ SITE
	không múi giờ `YYYY-MM-DD HH:MM:SS.ffffff` (như phía ghi `_chung.gio_vao`). MariaDB 10.11 tự cắt đuôi múi giờ (cảnh báo 1292) rồi so như giờ địa
	phương: `+07:00` đúng nhờ trùng giờ site, `Z` LỆCH 7 GIỜ (`/reports` trang gộp lọc `receivables.created_at ≥ toISOString()`, `/analytics/customers/
	overview` đếm khách mới). Chuỗi KHÔNG múi giờ / chỉ ngày giữ nguyên (đọc như giờ site — Postgres phiên UTC hiểu là UTC: ⚠K nhỏ, ❓Q5); giá trị
	không đọc được giữ nguyên (MariaDB tự xử như trước)."""
	import datetime as _dt

	if isinstance(v, str):
		try:
			d = _dt.datetime.fromisoformat(v.strip())
		except ValueError:
			return v
	elif isinstance(v, _dt.datetime):
		d = v
	else:
		return v
	if d.tzinfo is None:
		return v
	return d.astimezone(_mui_gio_site()).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S.%f")


def _ep(cd: D.CotDef, v):
	"""Giá trị bộ lọc → giá trị so sánh theo kiểu cột."""
	if v is None:
		return None
	if cd.kieu == "bool":
		if isinstance(v, str):
			return 1 if v.strip().lower() in ("true", "t", "1", "yes") else 0
		return 1 if v else 0
	if cd.kieu == "gio":
		return gio_loc(v)
	return v


def dieu_kien(bang: D.Bang, nut, bd: str, ts: BoThamSo) -> str:
	if isinstance(nut, (L.Va, L.Hoac)):
		noi = " AND " if isinstance(nut, L.Va) else " OR "
		phan = [dieu_kien(bang, c, bd, ts) for c in nut.con] or ["1=1"]
		s = "(" + noi.join(phan) + ")"
		return f"NOT {s}" if nut.phu_dinh else s
	if not isinstance(nut, L.Dieu):
		raise LoiCong("PGRST100", f"bộ lọc không hợp lệ: {nut!r}")
	e, cd = _bieu(bang, nut.cot, bd)
	op, v = nut.op, nut.gt
	if op == "eq":
		s = f"{e} IS NULL" if v is None else f"{e} = {ts.them(_ep(cd, v))}"
	elif op == "neq":
		s = f"{e} IS NOT NULL" if v is None else f"{e} <> {ts.them(_ep(cd, v))}"
	elif op in ("gt", "gte", "lt", "lte"):
		s = f"{e} {dict(gt='>', gte='>=', lt='<', lte='<=')[op]} {ts.them(_ep(cd, v))}"
	elif op == "like":
		s = f"{e} LIKE {ts.them(v)}"
	elif op == "ilike":
		s = f"LOWER({e}) LIKE LOWER({ts.them(v)})"
	elif op == "is":
		s = f"{e} IS NULL" if v is None else (f"{e} IS TRUE" if v else f"{e} IS FALSE")
	elif op == "in":
		ds = list(v) if isinstance(v, (list, tuple, set)) else [v]
		s = "1=0" if not ds else f"{e} IN (" + ", ".join(ts.them(_ep(cd, x)) for x in ds) + ")"
	elif op in ("cs", "cd", "ov"):
		import json as _json
		val = v if isinstance(v, str) else _json.dumps(v, ensure_ascii=False)
		if op == "cs":
			s = f"JSON_CONTAINS({e}, {ts.them(val)})"
		elif op == "cd":
			s = f"JSON_CONTAINS({ts.them(val)}, {e})"
		else:
			s = f"JSON_OVERLAPS({e}, {ts.them(val)})"
	elif op == "isdistinct":
		s = f"NOT ({e} <=> {ts.them(_ep(cd, v))})"
	else:
		raise LoiCong("PGRST100", f"toán tử chưa hỗ trợ: {op}")
	return f"NOT ({s})" if nut.phu_dinh else s


def vế_rls(bang: D.Bang, nc: D.NguCanh, bd: str, ts: BoThamSo) -> str:
	if nc.bo_qua_rls or bang.rls is None:
		return "1=1"
	kq = bang.rls(nc)
	if kq is None or kq is True:
		return "1=1"
	if kq is False:
		return "1=0"
	sql, tham = kq if isinstance(kq, tuple) else (kq, {})
	# Đổi tên tham số của RLS sang dãy chung để không đụng nhau giữa bảng gốc / bảng lồng
	for k, v in (tham or {}).items():
		sql = sql.replace(f"%({k})s", ts.them(v))
	return "(" + sql.replace("{t}", bd) + ")"


# ------------------------------------------------------------------------------------------------ nguồn gộp sổ thật + lưu trữ (P8, blueprint §7.1 điểm 2)
# Bảng có nhánh lưu trữ được thay bằng một Bang GỘP: mỗi cột là `{t}.`<tên cột nppsale>``, FROM là dấu chờ `⟦GOP:n⟧`. Dựng câu xong mới điền dấu chờ bằng
# `(SELECT … sổ thật WHERE … UNION ALL SELECT … lưu trữ WHERE …)` — chỉ gồm cột câu ấy dùng, và bộ lọc + vế RLS (+ sắp / giới hạn trang) đẩy vào TỪNG nhánh nên
# chỉ mục của mỗi bảng vẫn dùng được.
COT_LUU_TRU = "luu_tru"
COT_AN = "_tt"


def lay_gop(ten: str, nc: D.NguCanh) -> D.Bang | None:
	"""Bảng như người gọi thấy (`nhin`), gộp thêm nhánh lưu trữ khi site có dữ liệu lưu trữ."""
	bang = D.nhin(D.lay(ten), nc)
	if bang is None or bang.luu_tru is None:
		return bang
	ls = bang.luu_tru(bang, nc)
	if ls is None:
		return bang
	if isinstance(ls, tuple):  # sổ thật cũng đọc khác đi khi có lưu trữ (khoản nợ chuyển sang nối về chứng từ cũ)
		bang, ls = ls
	# thứ tự mặc định viết bằng biểu thức thô (dòng con theo `idx`) → cột ẩn `_tt<i>`: sổ thật dùng biểu thức ấy, lưu trữ dùng `idx` (thứ tự lúc nhập)
	tt, an_that, an_cu = [], {}, {}
	for i, o in enumerate(bang.thu_tu_mac_dinh):
		if isinstance(o, SapXepNoiBo):
			k = f"{COT_AN}{i}"
			an_that[k], an_cu[k] = D.CotDef(o.bieu, "so"), D.CotDef("{t}.`idx`", "so")
			o = {"cot": k, "tang": o.tang, "null_dau": o.null_dau}
		tt.append(o)
	bang = replace(bang, cot={**bang.cot, **an_that})
	ls = replace(ls, cot={**ls.cot, **an_cu})
	cot = {k: D.CotDef("{t}.`" + k + "`", cd.kieu) for k, cd in bang.cot.items()}
	cot[COT_LUU_TRU] = D.CotDef("{t}.`" + COT_LUU_TRU + "`", "bool")
	that = replace(bang, luu_tru=None, cot={**bang.cot, COT_LUU_TRU: D.CotDef("0", "bool")})
	cu = replace(ls, luu_tru=None, cot={**ls.cot, COT_LUU_TRU: D.CotDef("1", "bool")})
	return replace(bang, nguon="", cot=cot, rls=None, an_cot={}, cot_theo_nguoi=None, luu_tru=None, nhanh=(that, cu),
		thu_tu_mac_dinh=tt)


def cac_nhanh(bang: D.Bang) -> tuple:
	return bang.nhanh or (bang,)


def cau_nhanh(mau: str, nc: D.NguCanh, rls: bool = True) -> list[tuple[str, dict]]:
	"""Câu SQL của RPC báo cáo viết trên CỘT nppsale, chạy riêng cho sổ thật và (nếu site có) lưu trữ — nơi gọi cộng kết quả ở Python; không UNION nên mỗi câu
	đi đúng chỉ mục của bảng mình. Mẫu: `<sales_invoices si>` = nguồn của bảng cổng, `<ve si>` = vế RLS của người gọi (`rls=False` → 1=1, hàm SECURITY
	DEFINER), `si.[total]` = biểu thức cột. Bảng không có nhánh lưu trữ (khách, hàng) dùng chung cho cả hai câu."""
	ten = {bd: t for t, bd in re.findall(r"<(\w+) (\w+)>", mau) if t != "ve"}
	bang = {bd: lay_gop(t, nc) for bd, t in ten.items()}
	thieu = [t for bd, t in ten.items() if bang[bd] is None]
	if thieu:
		raise LoiCong("42P01", f'relation "public.{thieu[0]}" does not exist', http=404)
	ra = []
	for i in range(max(len(cac_nhanh(b)) for b in bang.values())):
		n = {bd: b.nhanh[i] if b.nhanh else b for bd, b in bang.items()}
		ts = BoThamSo()

		def thay(m, n=n, ts=ts):
			t, bd = m.groups()
			if t != "ve":
				return f"{n[bd].nguon} {bd}"
			return vế_rls(n[bd], nc, bd, ts) if rls else "1=1"

		sql = re.sub(r"<(\w+) (\w+)>", thay, mau)
		ra.append((re.sub(r"\b(\w+)\.\[(\w+)\]", lambda m, n=n: _bieu(n[m.group(1)], m.group(2), m.group(1))[0], sql), ts.gia_tri))
	return ra


class BoGop:
	"""Các dấu chờ nguồn gộp của MỘT câu: `cho(bang, ve, …)` trả chuỗi FROM; `dien(sql)` thay bằng câu UNION thật."""

	def __init__(self, nc: D.NguCanh, ts: BoThamSo):
		self.nc, self.ts, self.muc = nc, ts, []

	def cho(self, bang: D.Bang, ve=(), thu_tu=None, toi_da: int | None = None) -> str:
		"""`ve`: các hàm (bảng nhánh, bí danh) → vế WHERE đẩy vào từng nhánh. Bảng không gộp → nguồn của nó (vế do nơi gọi tự đặt)."""
		if not bang.nhanh:
			return bang.nguon
		self.muc.append((bang, tuple(ve), thu_tu, toi_da))
		return f"⟦GOP:{len(self.muc) - 1}⟧"

	def dien(self, sql: str) -> str:
		def thay(m):
			i, bd = int(m.group(1)), m.group(2)
			bang, ve, thu_tu, toi_da = self.muc[i]
			dung = [k for k in dict.fromkeys(re.findall(rf"\b{re.escape(bd)}\.`(\w+)`", sql)) if k in bang.cot] or [bang.khoa]
			phan = []
			for j, n in enumerate(bang.nhanh):
				b = f"q_g{i}_{j}"
				chon = ", ".join(f"{n.cot[k].sql.replace('{t}', b)} AS `{k}`" for k in dung)
				dk = [vế_rls(n, self.nc, b, self.ts)] + [f(n, b) for f in ve]
				cau = f"SELECT {chon} FROM {n.nguon} {b} WHERE {' AND '.join(dk)}"
				if toi_da is not None:
					cau = f"({cau}{_sap_xep(n, thu_tu, b)} LIMIT {toi_da})"
				phan.append(cau)
			return f"({' UNION ALL '.join(phan)}) {bd}"

		return re.sub(r"⟦GOP:(\d+)⟧ (\w+)", thay, sql)


@dataclass(frozen=True)
class SapXepNoiBo:
	"""Mục sắp do MÃ dựng — biểu thức SQL thô (`{t}` = bí danh bảng): thứ tự mặc định trên cột NGUỒN không phải cột nppsale (dòng con theo `idx` —
	nppsale.cong.bang.phieu_kho), câu con sắp theo cột bảng lồng nhiều-một (`_thu_tu_long_mot`). JSON của trình duyệt KHÔNG dựng được kiểu này: mục
	`thu_tu` của yêu cầu đi qua `_thu_tu_vao` (chỉ cột đã khai) — soát P4: khoá `sql` / `_bieu` gửi từ trình duyệt từng được chèn nguyên văn vào ORDER
	BY (tiêm SQL — mọi NV đăng nhập đọc dò được bảng bất kỳ)."""
	bieu: str
	tang: bool = True
	null_dau: bool | None = None


KHOA_THU_TU = ("cot", "tang", "null_dau", "bang_ngoai")


def _thu_tu_vao(ds) -> list[dict]:
	"""`thu_tu` của yêu cầu (trình duyệt — `.order(cot, {ascending, nullsFirst, referencedTable})` của lớp client cổng) → dict MỚI chỉ gồm `cot` (chuỗi),
	`tang` (bool), `null_dau` (bool | None), `bang_ngoai` (chuỗi | None); khoá lạ / sai kiểu → PGRST100 (PostgREST: "failed to parse order")."""
	if ds is None:
		return []
	if not isinstance(ds, list):
		raise LoiCong("PGRST100", "failed to parse order: thu_tu phải là mảng")
	ra = []
	for o in ds:
		if not isinstance(o, dict):
			raise LoiCong("PGRST100", f"failed to parse order: {o!r}")
		la = sorted(set(o) - set(KHOA_THU_TU))
		if la:
			raise LoiCong("PGRST100", f"failed to parse order: khoá lạ {', '.join(la)}")
		cot, tang, null_dau, ngoai = o.get("cot"), o.get("tang", True), o.get("null_dau"), o.get("bang_ngoai")
		if not isinstance(cot, str) or not cot or not isinstance(tang, bool) or not isinstance(null_dau, (bool, type(None))) \
				or not isinstance(ngoai, (str, type(None))):
			raise LoiCong("PGRST100", f"failed to parse order: {o!r}")
		ra.append({"cot": cot, "tang": tang, "null_dau": null_dau, "bang_ngoai": ngoai or None})
	return ra


@dataclass
class KeHoachLong:
	nut: C.Long
	quan_he: D.QuanHe
	bang: D.Bang
	khoa_an: str  # bí danh cột ẩn chứa giá trị nối ở bảng cha
	dieu: list = field(default_factory=list)
	thu_tu: list = field(default_factory=list)
	con: list = field(default_factory=list)  # KeHoachLong lồng tiếp


@dataclass
class KeHoach:
	sql: str
	tham: dict
	sql_dem: str | None
	tham_dem: dict | None
	cot_ra: list  # [(khoa_ra, bi_danh_sql, kieu)] theo đúng thứ tự select
	long: list  # [KeHoachLong]
	co_gop: bool = False


def _cot_chon(bang: D.Bang, nut_chon: list, bd: str, ts_unused=None):
	"""→ (danh sách (biểu thức, bí danh SQL, khoá ra, kiểu), các nút lồng, các nút gộp)."""
	cot, long, gop = [], [], []
	for nut in nut_chon:
		if isinstance(nut, C.TatCa):
			for ten, cd in bang.cot.items():
				if not ten.startswith(COT_AN):
					cot.append((cd.sql.replace("{t}", bd), f"c__{ten}", ten, cd.kieu))
		elif isinstance(nut, C.Cot):
			e, cd = _bieu(bang, nut.ten, bd)
			cot.append((e, f"c__{nut.khoa_ra}", nut.khoa_ra, cd.kieu))
		elif isinstance(nut, C.Long):
			long.append(nut)
		elif isinstance(nut, C.Gop):
			gop.append(nut)
	return cot, long, gop


def _sap_xep(bang: D.Bang, thu_tu: list, bd: str) -> str:
	"""ORDER BY: mục dict (từ yêu cầu — đã qua `_thu_tu_vao`, hoặc thứ tự mặc định khai `{"cot": …}`) LUÔN qua `_bieu` (cột đã khai của bảng);
	biểu thức thô chỉ từ `SapXepNoiBo` (mã dựng)."""
	phan = []
	for o in thu_tu or []:
		if isinstance(o, SapXepNoiBo):
			e, tang, null_dau = o.bieu.replace("{t}", bd), o.tang, o.null_dau
		else:
			e = _bieu(bang, o["cot"], bd)[0]
			tang = o.get("tang", True)
			null_dau = o.get("null_dau")
		if null_dau is None:
			null_dau = not tang  # mặc định PostgREST: asc → NULL cuối; desc → NULL đầu
		phan.append(f"({e} IS NULL) {'DESC' if null_dau else 'ASC'}")
		phan.append(f"{e} {'ASC' if tang else 'DESC'}")
	return (" ORDER BY " + ", ".join(phan)) if phan else ""


def _thu_tu_long_mot(bang: D.Bang, thu_tu: list[dict], nut_long: list, nc: D.NguCanh, ts: BoThamSo, bd: str) -> list:
	"""`.order('supplier(name)')` — PostgREST sắp bảng gốc theo cột của bảng lồng NHIỀU-MỘT có trong select (`supplier:suppliers(name, code)`;
	đặc tả kho_mua §4.1: `/payables`, `/purchasing/invoices` — `SAP_XEP_CONG_NO_NCC`, `SAP_XEP_HD_MUA` của src/lib/list/sap-xep-may-chu.ts).
	Biểu thức sắp = câu con lấy cột ấy của dòng nối (kèm vế RLS của bảng đích — dòng không thấy được thì NULL như PostgREST). Bảng lồng không
	có trong select → PGRST108; lồng một-nhiều → PGRST118 (lời PostgREST 12)."""
	ra = []
	for i, o in enumerate(thu_tu):
		cot = o.get("cot") or ""
		if not (cot.endswith(")") and "(" in cot):
			ra.append(o)
			continue
		ten, _, con = cot[:-1].partition("(")
		nl = next((x for x in nut_long if ten in (x.khoa_ra, x.ten)), None)
		if nl is None:
			raise LoiCong("PGRST108", f"'{ten}' is not an embedded resource in this request",
				f"Verify that '{ten}' is included in the 'select' query parameter.")
		qh = D.tim_quan_he(bang, nl.ten, nl.goi_y)
		if qh is None:
			raise LoiCong("PGRST200", f"Could not find a relationship between '{bang.ten}' and '{nl.ten}' in the schema cache")
		if qh.nhieu:
			raise LoiCong("PGRST118", f"A related order on '{ten}' is not possible",
				f"'{bang.ten}' and '{qh.bang}' do not form a many-to-one or one-to-one relationship")
		bang_dich = lay_gop(qh.bang, nc)
		if bang_dich is None:
			raise LoiCong("42P01", f'relation "public.{qh.bang}" does not exist', http=404)
		al = f"q_o{i}"
		e_nay, _ = _bieu(bang, qh.cot_nay, bd)
		cau = []
		for n in cac_nhanh(bang_dich):  # khoá nối chỉ khớp ở một nhánh
			e_kia, _ = _bieu(n, qh.cot_kia, al)
			e_cot, _ = _bieu(n, con.strip(), al)
			cau.append(f"(SELECT {e_cot} FROM {n.nguon} {al} WHERE {e_kia} = {e_nay} AND {vế_rls(n, nc, al, ts)} LIMIT 1)")
		ra.append(SapXepNoiBo(cau[0] if len(cau) == 1 else f"COALESCE({', '.join(cau)})", o.get("tang", True), o.get("null_dau")))
	return ra


def ke_hoach_doc(yc: dict, nc: D.NguCanh) -> tuple[KeHoach, D.Bang]:
	"""yc: {"bang", "select", "loc", "thu_tu", "range": [tu, den], "limit", "count", "head"}."""
	bang = lay_gop(yc.get("bang") or "", nc)
	if bang is None:
		raise LoiCong("42P01", f'relation "public.{yc.get("bang")}" does not exist', http=404)
	try:
		nut_chon = C.doc_select(yc.get("select"))
		dieu_goc, dieu_long = L.doc_loc(yc.get("loc"))
	except (C.LoiChon, L.LoiLoc) as e:
		raise LoiCong("PGRST100", str(e))
	if bang.nguon_theo_loc is not None:
		khac = bang.nguon_theo_loc(dieu_goc)
		if khac:
			bang = replace(bang, nguon=khac)
	ts = BoThamSo()
	gop = BoGop(nc, ts)
	bd = "q_b"  # bí danh bảng gốc — đặt lạ để không đụng bí danh trong câu con của sổ đăng ký (b, d, l…)
	cot, nut_long, nut_gop = _cot_chon(bang, nut_chon, bd)
	# vế của câu gốc viết dạng hàm (bảng, bí danh): bảng thường áp thẳng ở WHERE ngoài; bảng gộp đẩy vào từng nhánh
	ve = [lambda b, a, d=d: dieu_kien(b, d, a, ts) for d in dieu_goc]

	# Thứ tự: phần của bảng gốc và phần của bảng lồng — mục của yêu cầu dựng lại thành dict mới (chỉ cột đã khai — soát P4: tiêm SQL qua `thu_tu`)
	thu_tu_yc = _thu_tu_vao(yc.get("thu_tu"))
	thu_tu_goc = [o for o in thu_tu_yc if not o["bang_ngoai"]]
	thu_tu_long: dict[str, list] = {}
	for o in thu_tu_yc:
		if o["bang_ngoai"]:
			thu_tu_long.setdefault(o["bang_ngoai"], []).append(o)

	if nut_gop and nut_long:
		return _ke_hoach_gop_long(bang, yc, nc, cot, nut_long, nut_gop, ve, dieu_long, thu_tu_goc, ts, bd, gop), bang

	ke_long = []
	for i, nl in enumerate(nut_long):
		kl = _ke_hoach_long(bang, nl, f"k{i}", dieu_long, thu_tu_long, nc)
		ke_long.append(kl)
		e_nay, cd_nay = _bieu(bang, kl.quan_he.cot_nay, bd)
		cot.append((e_nay, kl.khoa_an, None, cd_nay.kieu))
		if nl.inner:
			ve.append(lambda b, a, kl=kl, i=i: _exists_long(kl, _bieu(b, kl.quan_he.cot_nay, a)[0], nc, ts, f"e{i}"))
	where = ["1=1"] if bang.nhanh else [vế_rls(bang, nc, bd, ts)] + [f(bang, bd) for f in ve]

	if nut_gop:
		nhom = [c for c in cot]
		chon = [f"{c[0]} AS `{c[1]}`" for c in nhom]
		cot_ra = [(c[2], c[1], c[3]) for c in nhom]
		for j, g in enumerate(nut_gop):
			if g.ham == "count" and g.cot is None:
				ex = "COUNT(*)"
				kieu = "so"
			else:
				e, cd = _bieu(bang, g.cot, bd)
				ex = f"{g.ham.upper()}({e})"
				kieu = "so" if g.ham == "count" else ("tien" if cd.kieu in ("tien", "so") else cd.kieu)
			chon.append(f"{ex} AS `g__{j}`")
			cot_ra.append((g.khoa_ra, f"g__{j}", kieu))
		sql = f"SELECT {', '.join(chon)} FROM {gop.cho(bang, ve)} {bd} WHERE {' AND '.join(where)}"
		if nhom:
			sql += " GROUP BY " + ", ".join(c[0] for c in nhom)
		sql += _sap_xep(bang, thu_tu_goc, bd) if thu_tu_goc and all(bang.cot_def(o['cot']) for o in thu_tu_goc) else ""
		return KeHoach(gop.dien(sql), ts.gia_tri, None, None, cot_ra, [], co_gop=True), bang

	thu_tu_goc = _thu_tu_long_mot(bang, thu_tu_goc, nut_long, nc, ts, bd)
	if not cot:
		cot.append((bang.cot[bang.khoa].sql.replace("{t}", bd), "c__" + bang.khoa, None, bang.cot[bang.khoa].kieu))
	chon = [f"{c[0]} AS `{c[1]}`" for c in cot]
	cot_ra = [(c[2], c[1], c[3]) for c in cot if c[2] is not None]
	# không sắp → thứ tự mặc định của bảng (dòng con theo idx — Postgres trả theo thứ tự chèn), chỉ ở đường đọc thường (không gộp nhóm)
	thu_tu = thu_tu_goc or list(bang.thu_tu_mac_dinh)
	tu, so = None, None
	if yc.get("range"):
		tu, den = int(yc["range"][0]), int(yc["range"][1])
		so = max(0, den - tu + 1)
	if yc.get("limit") is not None:
		so = int(yc["limit"]) if so is None else min(so, int(yc["limit"]))
	# bảng gộp có giới hạn trang: mỗi nhánh chỉ cần (bỏ qua + lấy) dòng đầu theo CÙNG thứ tự — sắp theo cột bảng lồng (biểu thức riêng) thì không đẩy
	day = so is not None and all(isinstance(o, dict) for o in thu_tu)
	noi = f" WHERE {' AND '.join(where)}"
	sql = f"SELECT {', '.join(chon)} FROM {gop.cho(bang, ve, thu_tu, (tu or 0) + so if day else None)} {bd}" + noi + _sap_xep(bang, thu_tu, bd)
	if so is not None:
		sql += f" LIMIT {so}" + (f" OFFSET {tu}" if tu is not None else "")
	sql_dem = tham_dem = None
	if yc.get("count") in ("exact", "planned", "estimated"):
		sql_dem = gop.dien(f"SELECT COUNT(*) AS n FROM {gop.cho(bang, ve)} {bd}" + noi)
		tham_dem = dict(ts.gia_tri)
	sql = gop.dien(sql)
	return KeHoach(sql, ts.gia_tri, sql_dem, tham_dem, cot_ra, ke_long), bang


def _ke_hoach_gop_long(bang, yc, nc, cot, nut_long, nut_gop, ve, dieu_long, thu_tu_goc, ts, bd, gop) -> KeHoach:
	"""Gộp nhóm theo cột của bảng lồng NHIỀU-MỘT (PostgREST: `count(), customer:customers!inner(channel)` → mỗi nhóm một dòng
	{count, customer: {channel}}). Nối bảng lồng bằng JOIN (inner → INNER JOIN, còn lại LEFT JOIN) kèm vế RLS + bộ lọc của nó;
	cột ra dạng (khoá lồng, cột) để dựng object lồng. Bảng lồng một-nhiều / lồng nhiều cấp / gộp bên trong bảng lồng: chưa hỗ trợ."""
	join = []
	nhom = list(cot)  # (biểu thức, bí danh, khoá ra, kiểu) của bảng gốc
	for i, nl in enumerate(nut_long):
		qh = D.tim_quan_he(bang, nl.ten, nl.goi_y)
		if qh is None:
			raise LoiCong("PGRST200", f"Could not find a relationship between '{bang.ten}' and '{nl.ten}' in the schema cache")
		if qh.nhieu or any(isinstance(x, (C.Long, C.Gop)) for x in nl.con):
			raise LoiCong("PGRST100", "gộp nhóm kèm bảng lồng một-nhiều / lồng nhiều cấp chưa hỗ trợ ở cổng — dùng đường lùi")
		bang_dich = lay_gop(qh.bang, nc)
		if bang_dich is None:
			raise LoiCong("42P01", f'relation "public.{qh.bang}" does not exist', http=404)
		al = f"q_j{i}"
		e_nay, _ = _bieu(bang, qh.cot_nay, bd)
		e_kia, _ = _bieu(bang_dich, qh.cot_kia, al)
		dk = dieu_long.get(nl.khoa_ra, []) + (dieu_long.get(nl.ten, []) if nl.khoa_ra != nl.ten else [])
		on = [f"{e_kia} = {e_nay}", vế_rls(bang_dich, nc, al, ts)] + [dieu_kien(bang_dich, d, al, ts) for d in dk]
		join.append(f"{'INNER' if nl.inner else 'LEFT'} JOIN {gop.cho(bang_dich)} {al} ON {' AND '.join(on)}")
		con = nl.con or [C.TatCa()]
		for x in con:
			ten_cot = list(bang_dich.cot) if isinstance(x, C.TatCa) else [x.ten]
			for tc in ten_cot:
				e, cd = _bieu(bang_dich, tc, al)
				ra = tc if isinstance(x, C.TatCa) else (x.bi_danh or x.ten)
				nhom.append((e, f"n{i}__{ra}", (nl.khoa_ra, ra), cd.kieu))
	chon = [f"{c[0]} AS `{c[1]}`" for c in nhom]
	cot_ra = [(c[2], c[1], c[3]) for c in nhom if c[2] is not None]
	for j, g in enumerate(nut_gop):
		if g.ham == "count" and g.cot is None:
			ex, kieu = "COUNT(*)", "so"
		else:
			e, cd = _bieu(bang, g.cot, bd)
			ex = f"{g.ham.upper()}({e})"
			kieu = "so" if g.ham == "count" else ("tien" if cd.kieu in ("tien", "so") else cd.kieu)
		chon.append(f"{ex} AS `g__{j}`")
		cot_ra.append((g.khoa_ra, f"g__{j}", kieu))
	where = ["1=1"] if bang.nhanh else [vế_rls(bang, nc, bd, ts)] + [f(bang, bd) for f in ve]
	sql = f"SELECT {', '.join(chon)} FROM {gop.cho(bang, ve)} {bd} {' '.join(join)} WHERE {' AND '.join(where)}"
	if nhom:
		sql += " GROUP BY " + ", ".join(c[0] for c in nhom)
	sql += _sap_xep(bang, thu_tu_goc, bd) if thu_tu_goc and all(bang.cot_def(o['cot']) for o in thu_tu_goc) else ""
	return KeHoach(gop.dien(sql), ts.gia_tri, None, None, cot_ra, [], co_gop=True)


def _ke_hoach_long(bang_cha: D.Bang, nl: C.Long, khoa_an: str, dieu_long: dict, thu_tu_long: dict, nc) -> KeHoachLong:
	qh = D.tim_quan_he(bang_cha, nl.ten, nl.goi_y)
	if qh is None:
		raise LoiCong("PGRST200", f"Could not find a relationship between '{bang_cha.ten}' and '{nl.ten}' in the schema cache")
	bang_dich = lay_gop(qh.bang, nc)
	if bang_dich is None:
		raise LoiCong("42P01", f'relation "public.{qh.bang}" does not exist', http=404)
	dk = dieu_long.get(nl.khoa_ra, []) + (dieu_long.get(nl.ten, []) if nl.khoa_ra != nl.ten else [])
	tt = thu_tu_long.get(nl.khoa_ra, []) + (thu_tu_long.get(nl.ten, []) if nl.khoa_ra != nl.ten else [])
	kl = KeHoachLong(nut=nl, quan_he=qh, bang=bang_dich, khoa_an=f"__{khoa_an}", dieu=dk, thu_tu=tt)
	# lồng tiếp: điều kiện / thứ tự của bảng lồng cấp 2 viết dạng "a.b.cot" chưa hỗ trợ — chỉ cấp 1
	kl.con = [_ke_hoach_long(bang_dich, c, f"{khoa_an}_{j}", {}, {}, nc) for j, c in
		enumerate([x for x in nl.con if isinstance(x, C.Long)])]
	return kl


def _exists_long(kl: KeHoachLong, e_cha: str, nc, ts: BoThamSo, bd: str) -> str:
	co = []
	for n in cac_nhanh(kl.bang):
		e_kia, _ = _bieu(n, kl.quan_he.cot_kia, bd)
		phan = [f"{e_kia} = {e_cha}", vế_rls(n, nc, bd, ts)] + [dieu_kien(n, d, bd, ts) for d in kl.dieu]
		co.append(f"EXISTS (SELECT 1 FROM {n.nguon} {bd} WHERE {' AND '.join(phan)})")
	return co[0] if len(co) == 1 else f"({' OR '.join(co)})"


def cau_long(kl: KeHoachLong, khoa: list, nc) -> tuple[str, dict, list]:
	"""Câu lấy dòng bảng lồng cho một lô khoá của bảng cha → (sql, tham số, cột ra)."""
	ts = BoThamSo()
	bd = "q_l"  # bí danh bảng lồng — xem trên
	nut_chon = [x for x in kl.nut.con if not isinstance(x, C.Long)] or ([C.TatCa()] if not kl.con else [])
	cot, _, gop = _cot_chon(kl.bang, nut_chon, bd)
	if gop:
		raise LoiCong("PGRST100", "gộp nhóm trong bảng lồng chưa hỗ trợ ở cổng")
	e_kia, cd_kia = _bieu(kl.bang, kl.quan_he.cot_kia, bd)
	cot.append((e_kia, "__noi", None, cd_kia.kieu))
	for c in kl.con:
		e_nay, cd_nay = _bieu(kl.bang, c.quan_he.cot_nay, bd)
		cot.append((e_nay, c.khoa_an, None, cd_nay.kieu))
	gop = BoGop(nc, ts)
	ve = [lambda b, a: f"{_bieu(b, kl.quan_he.cot_kia, a)[0]} IN (" + ", ".join(ts.them(k) for k in khoa) + ")"]
	ve += [lambda b, a, d=d: dieu_kien(b, d, a, ts) for d in kl.dieu]
	where = ["1=1"] if kl.bang.nhanh else [vế_rls(kl.bang, nc, bd, ts)] + [f(kl.bang, bd) for f in ve]
	sql = gop.dien("SELECT " + ", ".join(f"{c[0]} AS `{c[1]}`" for c in cot) + f" FROM {gop.cho(kl.bang, ve)} {bd} WHERE "
		+ " AND ".join(where) + _sap_xep(kl.bang, kl.thu_tu or list(kl.bang.thu_tu_mac_dinh), bd))
	cot_ra = [(c[2], c[1], c[3]) for c in cot if c[2] is not None]
	return sql, ts.gia_tri, cot_ra
