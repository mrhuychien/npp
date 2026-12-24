#!/usr/bin/env python3
"""Bộ vàng lương: số liệu ngẫu nhiên (hạt cố định) → CHÍNH `compute_payroll_run` của nppsale trong một giao dịch rồi ROLLBACK →
nppsale/tests/du_lieu/luong_mau.json (đọc ở nppsale.tests.test_luat_luong). Mỗi tổ chức một cấu hình; mỗi HĐ kèm một ĐƠN cùng ngày cùng tiền để luật
"đếm đơn" của nppsale và "đếm HĐ" của bản Frappe (câu 7) ra cùng số.

	VANG_BC_PSQL="psql -h … -U postgres" python3 tools/vang_luong.py
"""
import json
import os
import random
import shlex
import subprocess
from datetime import date, timedelta
from pathlib import Path

RA = Path(__file__).resolve().parent.parent / "nppsale/tests/du_lieu/luong_mau.json"
R = random.Random(173)
THANG = [date(2026, 2, 1), date(2026, 8, 1), date(2026, 11, 1)]


def q(v):
	return "NULL" if v is None else str(v).lower() if isinstance(v, bool) else str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "''") + "'"


def ngay(t):
	return (t + timedelta(days=R.randint(0, 27))).isoformat()


def bo(i):
	t = THANG[i % 3]
	cf = None if i % 9 == 8 else {"base_salary": R.choice([3700000, 5000001, 0]), "gas_allowance": R.choice([1000000, 0]), "phone_allowance": R.choice([300000, 0]),
		"working_days_per_month": R.choice([26, 24]), "kpi_target_revenue": R.choice([0, 100000000, 30000000, 70000003]),
		"target_tiers": R.choice([[], [{"min_percent": p, "bonus": b, "label": f"Đạt {p}%"} for p, b in ((100, 900000), (70, 1000000), (80, 750000.5), (90, 1))]]),
		"over_target_percent": R.choice([5, 0, 2.5]), "under_60_percent": R.choice([6, 1.25]), "is_active": R.random() > 0.1}
	nv = []
	for _ in range(6):
		muc = R.choice([0.1, 0.599, 0.6, 0.65, 0.7, 0.85, 1, 1.3]) * ((cf or {}).get("kpi_target_revenue") or 50000000)
		n = R.choice([0, 1, 4, 9, 14])
		hd = [[ngay(t), round(muc / n) if R.random() < 0.7 else R.choice([500000, 1999999.5, 2000000])] for _ in range(n)]
		if n and R.random() < 0.6:  # tổng đúng mốc
			hd[-1][1] = max(0, round(muc - sum(x[1] for x in hd[:-1]), 2))
		oc = None
		if R.random() < 0.6:
			oc = {"period": R.choice(["week", "month"]), "min_order_count": R.choice([1, 2, 3, 5]), "min_order_value": R.choice([0, 1000000, 2000000]),
				"bonus_per_order": R.choice([5000, 12500.5])}
		nv.append({"hd": hd, "tra": R.choice([0, 0, 0, 1250000, 400000000]),
			"cong": [R.choice(["present", "present", "half_day", "absent", "leave", "holiday"]) for _ in range(R.choice([0, 5, 26]))],
			"bac": [[R.choice([0, 1000000, 30000000, 60000000]) + k, R.choice(["percent", "fixed"]), R.choice([1.5, 2, 500000])] for k in range(R.choice([0, 0, 0, 1, 3]))],
			"oc": oc, "hoat_dong": R.choice([None, None, 250000, 99999.5]),
			"tay": R.choice([None, {"overtime": 120000, "deductions": 45000, "manual_adjustment": -30000}])})
	return {"thang": t.isoformat(), "cau_hinh": cf, "nv": nv}


def main():
	ds = [bo(i) for i in range(60)]
	s = ["\\set ON_ERROR_STOP on", "BEGIN;", "SET session_replication_role = replica;"]
	for i, b in enumerate(ds):
		o = f"17300000-0000-0000-0000-{i:012d}"
		k = f"17300000-0000-0000-0003-{i:012d}"
		r = f"17300000-0000-0000-0002-{i:012d}"
		chu = f"17300000-0000-0000-0009-{i:012d}"
		s.append(f"INSERT INTO organizations(id, name, slug) VALUES ('{o}', 'luong {i}', 'luong-mau-{i}');")
		s.append(f"INSERT INTO users(id, org_id, full_name, role, phone) VALUES ('{chu}', '{o}', 'chu', 'owner', '08{i:08d}');")
		s.append(f"INSERT INTO customers(id, org_id, store_name, owner_name, address, phone) VALUES ('{k}', '{o}', 'K', 'K', 'K', '07{i:08d}');")
		c = b["cau_hinh"]
		if c:
			g = {**c, "target_tiers": json.dumps(c["target_tiers"], ensure_ascii=False)}
			s.append(f"INSERT INTO hr_salary_config(org_id, {', '.join(g)}) VALUES ('{o}', {', '.join(q(v) for v in g.values())});")
		s.append(f"INSERT INTO payroll_runs(id, org_id, month) VALUES ('{r}', '{o}', '{b['thang']}');")
		for j, n in enumerate(b["nv"]):
			u = f"17300000-0000-0000-0001-{i * 100 + j:012d}"
			s.append(f"INSERT INTO users(id, org_id, full_name, role, phone) VALUES ('{u}', '{o}', 'nv{j}', 'sales', '09{i * 100 + j:08d}');")
			for m, (ng, tien) in enumerate(n["hd"]):
				ma = f"L{i}-{j}-{m}"
				don = f"17300000-0000-0000-0004-{i * 10000 + j * 100 + m:012d}"
				s.append(f"INSERT INTO sales_orders(id, org_id, order_seq, order_code, customer_id, sales_user_id, order_date, status, total) VALUES ('{don}', '{o}', {j * 100 + m + 1}, '{ma}', '{k}', "
					f"'{u}', '{ng}', 'completed', {tien});")
				s.append(f"INSERT INTO sales_invoices(org_id, order_id, invoice_seq, invoice_code, customer_id, sales_user_id, invoice_date, status, total) VALUES ('{o}', '{don}', {j * 100 + m + 1}, "
					f"'{ma}', '{k}', '{u}', '{ng}', 'posted', {tien});")
			if n["tra"]:
				s.append(f"INSERT INTO returns(org_id, customer_id, sales_user_id, requested_by, reason, status, credit_note_amount, revenue_date) VALUES ('{o}', '{k}', '{u}', "
					f"'{u}', 'damaged', 'completed', {n['tra']}, '{b['thang']}');")
			s += [f"INSERT INTO hr_attendance(org_id, user_id, work_date, status) VALUES ('{o}', '{u}', '{(date.fromisoformat(b['thang']) + timedelta(days=x)).isoformat()}', "
				f"'{t}');" for x, t in enumerate(n["cong"])]
			s += [f"INSERT INTO salary_kpi_tiers(org_id, user_id, month, min_revenue, bonus_type, bonus_value) VALUES ('{o}', '{u}', '{b['thang']}', {x}, '{y}', {z});"
				for x, y, z in n["bac"]]
			if n["oc"]:
				e = n["oc"]
				s.append(f"INSERT INTO salary_order_count_bonus_configs(org_id, user_id, period, min_order_count, min_order_value, bonus_per_order, effective_from) VALUES "
					f"('{o}', '{u}', '{e['period']}', {e['min_order_count']}, {e['min_order_value']}, {e['bonus_per_order']}, '2026-01-01');")
			if n["hoat_dong"] is not None:
				s.append(f"INSERT INTO monthly_activity_bonuses(org_id, user_id, month, amount, created_by) VALUES ('{o}', '{u}', '{b['thang']}', {n['hoat_dong']}, '{chu}');")
			if n["tay"]:
				s.append(f"INSERT INTO payroll_run_items(payroll_run_id, user_id, {', '.join(n['tay'])}) VALUES ('{r}', '{u}', {', '.join(map(str, n['tay'].values()))});")
	s.append("SET session_replication_role = origin;")
	for i in range(len(ds)):
		s.append(f"SELECT set_config('request.jwt.claims', '{{\"sub\":\"17300000-0000-0000-0009-{i:012d}\",\"role\":\"authenticated\"}}', true), "
			f"set_config('request.jwt.claim.sub', '17300000-0000-0000-0009-{i:012d}', true) \\g /dev/null")
		s.append(f"SELECT public.compute_payroll_run('17300000-0000-0000-0002-{i:012d}') \\g /dev/null")
	s.append("SELECT 'KQ', right(i.user_id::text, 12)::int, to_jsonb(i) - 'id' - 'payroll_run_id' - 'user_id' - 'created_at' - 'updated_at' FROM payroll_run_items i "
		"WHERE i.payroll_run_id::text LIKE '17300000-0000-0000-0002-%' ORDER BY 2;")
	s.append("ROLLBACK;")
	k = subprocess.run(shlex.split(os.environ.get("VANG_BC_PSQL", "psql")) + ["-d", "npp", "-At", "-F", "\t"], input="\n".join(s), text=True, capture_output=True, cwd="/tmp")
	if k.returncode:
		raise SystemExit(k.stderr[-2000:])
	dem = 0
	for x in k.stdout.splitlines():
		p = x.split("\t", 2)
		if p[0] == "KQ":
			ds[int(p[1]) // 100]["nv"][int(p[1]) % 100]["mong"] = json.loads(p[2])
			dem += 1
	assert dem == 360, dem
	RA.write_text(json.dumps({"ghi_chu": "sinh bằng tools/vang_luong.py từ compute_payroll_run (nppsale mig 268) — đừng sửa tay", "bo": ds}, ensure_ascii=False,
		separators=(",", ":")) + "\n")
	print(dem, "dòng lương;", {k: sum(1 for b in ds for n in b["nv"] if n["mong"]["computed_breakdown"]["low_perf"] == k) for k in
		("normal", "under_60", "under_70", "over_100")})


main()
