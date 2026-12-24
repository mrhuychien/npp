"""Link cũ mang id UUID (dán Zalo, dấu trang): `/nppsale/customers/<uuid>` → 302 sang mã mới. Chỉ bốn loại danh mục đổi id khi chuyển sổ; chứng từ trước
ngày cắt giữ nguyên UUID (đọc từ lưu trữ) nên không cần đổi. UUID không có trong site thì để vỏ portal tự báo "không tìm thấy"."""
import re
from urllib.parse import quote

import frappe
from frappe.website.page_renderers.base_renderer import BaseRenderer

NOI = {"customers": ("Customer", "npp_id_cu"), "products": ("Item", "npp_id_cu"), "suppliers": ("Supplier", "npp_id_cu"),
	"settings/users": ("NPP Nhan Vien", "id_cu")}
_KHUON = re.compile(rf"^/nppsale/({'|'.join(NOI)})/([0-9a-f]{{8}}(?:-[0-9a-f]{{4}}){{3}}-[0-9a-f]{{12}})(/.*)?$", re.I)


def dich(duong: str) -> str | None:
	m = _KHUON.match(duong or "")
	if not m:
		return None
	dt, cot = NOI[m[1].lower()]
	ten = frappe.db.get_value(dt, {cot: m[2].lower()}, "name")
	return f"/nppsale/{m[1].lower()}/{quote(ten, safe='')}{quote(m[3] or '')}" if ten else None


class LinkCu(BaseRenderer):
	def can_render(self):
		try:
			self.dich = dich(frappe.local.request.path)
		except Exception:  # noqa: BLE001 — site chưa cài xong / không có request
			self.dich = None
		return bool(self.dich)

	def render(self):
		hoi = frappe.local.request.query_string.decode()
		return self.build_response("", 302, {"Location": self.dich + (f"?{hoi}" if hoi else ""), "Cache-Control": "no-store"})
