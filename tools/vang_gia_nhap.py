#!/usr/bin/env python3
"""Bộ vàng của luật giá nhập (`_gia_nhap_don_vi` — mig 266): sinh mặt hàng ngẫu nhiên (hạt cố định), hỏi CHÍNH hàm Postgres của nppsale trong một giao
dịch rồi ROLLBACK, ghi nppsale/tests/du_lieu/gia_nhap_mau.json cho nppsale.tests.test_luat_gia_nhap.

	VANG_BC_PSQL="psql -h … -U postgres" python3 tools/vang_gia_nhap.py        (sổ thử `npp` đã chạy đủ migration)
"""
import json
import os
import random
import shlex
import subprocess
from pathlib import Path

RA = Path(__file__).resolve().parent.parent / "nppsale/tests/du_lieu/gia_nhap_mau.json"
DV = ["chai", "hộp", "Lốc", "thùng", "Cái"]
R = random.Random(266)


def q(v):
	return "NULL" if v is None else str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "''") + "'"


def main():
	hang = []
	for i in range(160):
		co_so, *khac = R.sample(DV, R.randint(1, 4))
		he_so = {u: R.choice([3, 6, 7, 12, 24, 48]) for u in khac if R.random() < 0.85}
		gia = {u: R.choice([0, 1000, 33333, 7777.5, 100001, 160000, 12345.49]) for u in [co_so, *khac, "la"] if R.random() < 0.4}
		hang.append({"co_so": co_so, "gia_von": R.choice([0, 0, 9000, 3333.33, 1250.5]), "he_so": he_so, "gia": gia})
	sql = ["\\set ON_ERROR_STOP on", "BEGIN;", "SET session_replication_role = replica;",
		"INSERT INTO organizations(id, name, slug) VALUES ('26600000-0000-0000-0000-000000000000', 'gia nhap mau', 'gia-nhap-mau');"]
	goi = []
	for i, h in enumerate(hang):
		ma = f"26600000-0000-0000-0001-{i:012d}"
		sql.append(f"INSERT INTO products(id, org_id, sku, name, base_unit, cost_price) VALUES ('{ma}', '26600000-0000-0000-0000-000000000000', 'GN{i}', 'GN{i}', "
			f"{q(h['co_so'])}, {q(h['gia_von'])});")
		sql += [f"INSERT INTO product_units(product_id, unit_name, conversion) VALUES ('{ma}', {q(u)}, {c});" for u, c in h["he_so"].items()]
		sql += [f"INSERT INTO purchase_price_lists(org_id, product_id, unit_name, price) VALUES ('26600000-0000-0000-0000-000000000000', '{ma}', {q(u)}, {g});"
			for u, g in h["gia"].items()]
		for u in [h["co_so"], *h["he_so"], "la", "", None]:
			for hs in (None, 0, R.choice([5, 12, 0.5])):
				goi.append((i, u, hs, ma))
	vals = ",".join(f"({n}, '{m}'::uuid, {q(u)}::text, {q(hs)}::numeric)" for n, (_i, u, hs, m) in enumerate(goi))
	sql.append(f"SELECT 'KQ', v.n, public._gia_nhap_don_vi(v.p, v.u, v.h) FROM (VALUES {vals}) v(n, p, u, h) ORDER BY v.n;")
	sql.append("SELECT 'TT', p.sku, string_agg(g.unit_name, '|' ORDER BY g.unit_name, g.id) FROM purchase_price_lists g JOIN products p ON p.id = g.product_id "
		"WHERE p.sku LIKE 'GN%' AND p.org_id = '26600000-0000-0000-0000-000000000000' GROUP BY 2;")
	sql.append("ROLLBACK;")
	lenh = shlex.split(os.environ.get("VANG_BC_PSQL", "psql")) + ["-d", "npp", "-At", "-F", "\t"]
	k = subprocess.run(lenh, input="\n".join(sql), text=True, capture_output=True, cwd="/tmp")
	if k.returncode:
		raise SystemExit(k.stderr[-2000:])
	kq = {}
	for d in k.stdout.splitlines():
		p = d.split("\t")
		if p[0] == "KQ":
			kq[int(p[1])] = int(p[2])
		elif p[0] == "TT":
			h = hang[int(p[1][2:])]
			h["gia"] = {u: h["gia"][u] for u in p[2].split("|")}  # thứ tự tên đơn vị của Postgres
	assert len(kq) == len(goi)
	RA.write_text(json.dumps({"ghi_chu": "sinh bằng tools/vang_gia_nhap.py từ _gia_nhap_don_vi (mig 266) — đừng sửa tay", "hang": hang,
		"ca": [[i, u, hs, kq[n]] for n, (i, u, hs, _m) in enumerate(goi)]}, ensure_ascii=False, separators=(",", ":")) + "\n")
	print(len(hang), "mặt hàng,", len(goi), "ca;", sum(1 for v in kq.values() if v), "ca khác 0")


main()
