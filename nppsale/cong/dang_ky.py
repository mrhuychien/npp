"""Sổ đăng ký bảng của cổng tương thích.

Mỗi bảng nppsale mà giao diện gọi `.from("<bang>")` được khai một lần (ở nppsale/cong/bang/*.py):
- nguon: biểu thức FROM (bảng DocType `tabX` hoặc câu con) — bí danh do bộ dựng đặt;
- cot: tên cột nppsale → CotDef(biểu thức SQL dùng "{t}" thay bí danh bảng, kiểu dữ liệu, trường DocType để ghi);
- quan_he: để select lồng (customer:customers(...), lines:sales_order_lines(...));
- rls(ngu_canh): vế lọc theo người — chép đúng chính sách RLS đang chạy của nppsale; None = không lọc, False = cấm hết;
- ghi: bộ xử lý ghi (None = chỉ qua RPC — ghi thẳng bị từ chối như mig 214);
- an_cot: cột → hàm(ngu_canh) "được xem không" — không được thì cổng trả NULL ở mọi chỗ đọc cột ấy (chọn, lọc, sắp, bảng lồng).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

KIEU = {"chuoi", "so", "tien", "ngay", "gio", "bool", "json"}


@dataclass
class CotDef:
	sql: str
	kieu: str = "chuoi"
	truong: str | None = None  # trường DocType để ghi thẳng (None = không ghi thẳng được)

	def __post_init__(self):
		if self.kieu not in KIEU:
			raise ValueError(f"kiểu cột không hợp lệ: {self.kieu}")


@dataclass
class QuanHe:
	bang: str  # bảng nppsale đích
	cot_nay: str  # cột (tên nppsale) ở bảng này
	cot_kia: str  # cột (tên nppsale) ở bảng đích
	nhieu: bool  # True: một-nhiều → mảng; False: nhiều-một → object / null
	ten_fk: tuple = ()  # tên khoá ngoại kiểu PostgREST để chọn đúng quan hệ ("sales_orders_sales_user_id_fkey")


@dataclass
class NguCanh:
	"""Người đang gọi — đủ cho vế RLS."""
	user: str
	vai: str | None = None  # vai nppsale: owner / manager / accountant / sales / warehouse …
	quyen: frozenset = frozenset()  # khoá quyền đã tính (mô-đun.hành_động, ô riêng)
	bo_qua_rls: bool = False  # Administrator / System Manager chạy việc nền
	them: dict = field(default_factory=dict)


@dataclass
class Bang:
	ten: str
	nguon: str
	cot: dict
	khoa: str = "id"
	quan_he: list = field(default_factory=list)
	rls: Callable[[NguCanh], Any] | None = None
	ghi: Any = None
	mo_ta: str = ""
	an_cot: dict = field(default_factory=dict)
	# khi yêu cầu không sắp: [{"cot": …, "tang": bool}] hoặc `sql.SapXepNoiBo` (biểu thức trên cột nguồn — dòng con theo idx như Postgres)
	thu_tu_mac_dinh: list = field(default_factory=list)
	# nguồn thay theo bộ lọc mức gốc của yêu cầu (danh sách điều kiện AND): trả biểu thức FROM khác (CÙNG dòng kết quả với bộ lọc ấy, rẻ hơn) hoặc None —
	# vd `batches` lọc `qty_on_hand > 0` chỉ gộp gói lô của lô còn hàng (nppsale.cong.bang.kho.nguon_theo_loc — P6 M0)
	nguon_theo_loc: Callable[[list], str | None] | None = None
	# cột tính THEO NGƯỜI GỌI: hàm(ngữ cảnh) → {tên cột: CotDef} thay cột cùng tên — câu con trên bảng KHÁC phải mang vế RLS của bảng ấy cho người gọi
	# (view `security_invoker` của nppsale — vd `v_hoa_don_con_lai.con_lai` chỉ trừ phiếu trả người gọi thấy được, mig 257). `nhin` thay vào.
	cot_theo_nguoi: Callable[[NguCanh], dict] | None = None

	# nguồn LƯU TRỮ (P8 — chứng từ nppsale trước ngày cắt, `NPP LS *`): hàm(bảng đã `nhin`, ngữ cảnh) → Bang nhánh lưu trữ (cùng tên cột, vế RLS riêng)
	# hoặc None (site chưa có dữ liệu lưu trữ). Có nhánh → câu đọc của cổng là UNION ALL sổ thật + lưu trữ (nppsale.cong.sql — "nguồn gộp").
	luu_tru: Callable[[Bang, NguCanh], Bang | None] | None = None
	nhanh: tuple = ()  # chỉ ở bảng GỘP do bộ dựng tạo: (bảng sổ thật, bảng lưu trữ)

	def cot_def(self, ten: str) -> CotDef | None:
		return self.cot.get(ten)


SO_DANG_KY: dict[str, Bang] = {}


def dang_ky(bang: Bang) -> Bang:
	if bang.khoa not in bang.cot:
		raise ValueError(f"{bang.ten}: khoá {bang.khoa} chưa khai trong cột")
	SO_DANG_KY[bang.ten] = bang
	return bang


def lay(ten: str) -> Bang | None:
	return SO_DANG_KY.get(ten)


def nhin(bang: Bang | None, nc: NguCanh) -> Bang | None:
	"""Bảng như người gọi được thấy: cột tính theo người gọi (`cot_theo_nguoi`) thay vào; cột trong `an_cot` mà người gọi không được xem → biểu thức NULL
	(giữ kiểu, không ghi thẳng). Mọi chỗ dựng câu đọc lấy bảng qua đây (bảng gốc + bảng lồng) — lọc / sắp trên cột bị che thành lọc trên NULL, không lộ
	số; lọc / sắp / gộp trên cột tính theo người gọi dùng đúng biểu thức của người ấy."""
	if bang is None or (not bang.an_cot and bang.cot_theo_nguoi is None):
		return bang  # không xét `bo_qua_rls`: dòng trả lại sau khi ghi bỏ vế RLS dòng nhưng cột vẫn che theo đúng người gọi
	cot = dict(bang.cot)
	if bang.cot_theo_nguoi is not None:
		cot.update({ten: cd for ten, cd in bang.cot_theo_nguoi(nc).items() if ten in cot})
	for ten, duoc in bang.an_cot.items():
		if ten in cot and not duoc(nc):
			cot[ten] = CotDef("NULL", cot[ten].kieu, None)
	if cot == bang.cot:
		return bang
	from dataclasses import replace

	return replace(bang, cot=cot)


def tim_quan_he(bang: Bang, ten: str, goi_y: list[str]) -> QuanHe | None:
	"""Chọn quan hệ cho nút lồng `ten!goi_y(...)`: theo tên bảng đích (hoặc tên cột nối), rồi theo gợi ý tên khoá ngoại / cột."""
	ung = [q for q in bang.quan_he if q.bang == ten]
	if not ung:
		ung = [q for q in bang.quan_he if q.cot_nay == ten]
	if goi_y:
		loc = [q for q in ung if any(g in q.ten_fk or g == q.cot_nay or g == q.cot_kia for g in goi_y)]
		if loc:
			ung = loc
	if len(ung) == 1:
		return ung[0]
	if len(ung) > 1:
		# PostgREST báo PGRST201 (nhiều quan hệ) — nppsale luôn ghi rõ !fkey ở những chỗ ấy
		return None
	return None
