"""Ảnh điểm bán: tải từ kho cũ rồi nạp vào site.

	python3 nppsale/chuyen_doi/anh.py <thư mục xuất> <thư mục ảnh>          (chạy ở đâu cũng được — kho ảnh cũ đọc công khai, không cần khoá)
	bench --site <site> execute nppsale.chuyen_doi.anh.nap --kwargs "{'thu_muc': '…', 'thu_muc_anh': '…'}"

Cả hai chạy lại được: ảnh đã có thì bỏ qua. Chỉ lấy ảnh còn được trỏ tới (điểm bán, yêu cầu đổi, lượt ghé cũ) — tệp mồ côi ở kho cũ không mang sang.
Phần tải chỉ dùng thư viện chuẩn, không nhập frappe."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

BANG_ANH = ("customer_photos", "customer_photo_requests", "visit_logs")
_KHO = re.compile(r"^https://[^/]+/storage/v1/object/public/(customer-photos/[0-9a-fA-F-]{36}/[0-9a-fA-F-]{36}/[\w-]+\.jpg)(?:\?.*)?$")
TOI_DA = 8 * 1024 * 1024


def duong_cu(url: str | None) -> str | None:
	"""`customer-photos/<org>/<khách>/<ô>-<ms>.jpg` của một địa chỉ ảnh cũ; ảnh ngoài kho / sai khuôn → None."""
	m = _KHO.match(unquote(url or ""))
	return m.group(1) if m else None


def tai(thu_muc: str, thu_muc_anh: str) -> dict:
	from concurrent.futures import ThreadPoolExecutor
	from urllib.request import urlopen

	can = {}
	for b in BANG_ANH:
		p = Path(thu_muc) / f"{b}.jsonl"
		for dong in p.read_text(encoding="utf-8").splitlines() if p.exists() else ():
			u = json.loads(dong).get("photo_url")
			if duong_cu(u):
				can[duong_cu(u)] = u
	hong = []

	def mot(x):
		dich = Path(thu_muc_anh) / x[0]
		if dich.exists():
			return 0
		try:
			with urlopen(x[1], timeout=60) as r:
				nd = r.read(TOI_DA + 1)
			if len(nd) > TOI_DA or not nd.startswith(b"\xff\xd8"):
				raise ValueError("không phải ảnh JPEG dưới 8 MB")
		except Exception as e:  # noqa: BLE001 — một ảnh hỏng không dừng cả lượt
			hong.append(f"{x[0]}: {e}")
			return 0
		dich.parent.mkdir(parents=True, exist_ok=True)
		tam = dich.with_suffix(".dang-tai")
		tam.write_bytes(nd)
		os.replace(tam, dich)
		return 1

	with ThreadPoolExecutor(8) as ex:
		n = sum(ex.map(mot, can.items()))
	return {"can": len(can), "tai_moi": n, "hong": hong}


def nap(thu_muc: str, thu_muc_anh: str, org: str | None = None) -> dict:
	"""Nạp vào kho tệp riêng tư của site, đổi id khách cũ sang mã mới. Ảnh nào thiếu tệp thì liệt kê, không dừng."""
	import frappe

	from nppsale.chuyen_doi import doi_chieu
	from nppsale.chuyen_doi.bo import Bo

	bo = Bo(thu_muc, org)
	doi_chieu.nap_id(bo)
	ma_org = frappe.db.get_single_value("NPP Cai Dat", "org_id")
	can = {duong_cu(x.get("photo_url")): x["customer_id"] for b in BANG_ANH for x in bo(b) if duong_cu(x.get("photo_url"))}
	co = set(frappe.get_all("File", filters={"npp_duong_dan": ("like", "customer-photos/%")}, pluck="npp_duong_dan"))
	kq = {"can": len(can), "nap_moi": 0, "thieu_tep": [], "hong": []}
	for cu in sorted(can):
		bucket, _org, khach, tep = cu.split("/")
		moi = bo.id.get(khach)
		if not moi:  # đường dẫn của khách đã xoá mà dòng ảnh còn trỏ tới
			kq["thieu_tep"].append(cu)
			continue
		duong = f"{bucket}/{ma_org}/{moi}/{tep}"
		if duong in co:
			continue
		p = Path(thu_muc_anh) / cu
		if not p.is_file():
			kq["thieu_tep"].append(cu)
			continue
		try:
			frappe.get_doc({"doctype": "File", "file_name": tep, "is_private": 1, "content": p.read_bytes(), "attached_to_doctype": "Customer",
				"attached_to_name": moi, "npp_duong_dan": duong}).insert(ignore_permissions=True)
		except OSError as e:  # tệp ảnh hỏng (Pillow không đọc được)
			kq["hong"].append(f"{cu}: {e}")
			continue
		kq["nap_moi"] += 1
		if kq["nap_moi"] % 200 == 0:
			frappe.db.commit()
	frappe.db.commit()
	print(f"Cần {kq['can']} ảnh, nạp mới {kq['nap_moi']}, thiếu tệp {len(kq['thieu_tep'])}, tệp hỏng {len(kq['hong'])}")
	for x in [*kq["thieu_tep"], *kq["hong"]][:50]:
		print("  -", x)
	return kq


if __name__ == "__main__":
	if len(sys.argv) != 3:
		sys.exit(__doc__)
	kq = tai(*sys.argv[1:])
	print(f"Cần {kq['can']} ảnh, tải mới {kq['tai_moi']}, hỏng {len(kq['hong'])}")
	for x in kq["hong"][:50]:
		print("  -", x)
	sys.exit(1 if kq["hong"] else 0)
