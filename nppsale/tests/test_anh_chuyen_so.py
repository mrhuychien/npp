"""Tải ảnh điểm bán từ kho cũ (`chuyen_doi/anh.py`, chạy ngoài Frappe): mạng giả, thư mục thật."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nppsale.chuyen_doi import anh

ORG, KH = "a0000000-0000-4000-8000-00000000000a", "20000000-0000-4000-8000-000000000001"
GOC = f"https://x.supabase.co/storage/v1/object/public/customer-photos/{ORG}/{KH}/"


class TestTaiAnh(unittest.TestCase):
	def test_tai(self):
		kho = {GOC + "1-1.jpg": b"\xff\xd8anh1", GOC + "2-2.jpg": b"\xff\xd8anh2", GOC + "3-3.jpg": b"<html>loi"}
		goi = []

		def mo(url, timeout=None):
			goi.append(url)
			if url not in kho:
				raise OSError("404")
			return io.BytesIO(kho[url])

		with tempfile.TemporaryDirectory() as t:
			so, noi = Path(t) / "so", Path(t) / "anh"
			so.mkdir()
			anh_ds = [GOC + "1-1.jpg", GOC + "3-3.jpg", GOC + "4-4.jpg", "http://noi-bo/x.jpg", None]
			(so / "customer_photos.jsonl").write_text("".join(json.dumps({"photo_url": u}) + "\n" for u in anh_ds))
			(so / "visit_logs.jsonl").write_text("".join(json.dumps({"photo_url": GOC + x}) + "\n" for x in ("1-1.jpg", "2-2.jpg")))
			with patch("urllib.request.urlopen", mo):
				kq = anh.tai(str(so), str(noi))
				self.assertEqual((kq["can"], kq["tai_moi"], len(kq["hong"])), (4, 2, 2))
				self.assertEqual(sorted(p.name for p in noi.rglob("*") if p.is_file()), ["1-1.jpg", "2-2.jpg"])  # tệp hỏng không để lại dấu
				self.assertEqual((noi / f"customer-photos/{ORG}/{KH}/1-1.jpg").read_bytes(), b"\xff\xd8anh1")
				self.assertNotIn("http://noi-bo/x.jpg", goi)
				goi.clear()
				kho[GOC + "4-4.jpg"] = b"\xff\xd8anh4"
				self.assertEqual(anh.tai(str(so), str(noi))["tai_moi"], 1)  # chạy lại chỉ tải phần thiếu
				self.assertEqual(sorted(goi), [GOC + "3-3.jpg", GOC + "4-4.jpg"])
