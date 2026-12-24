"""Kỳ lương + bảng nhân sự / khuyến mãi / di sản trên cổng (P7), chạy trên Sổ BC. Doanh số, hàng trả, lương của hai NV ở kỳ 10 và 11/2026 là số
`compute_payroll_run` của nppsale trả trên CÙNG sổ (`vbc_s1` của tools/vang_bao_cao.py); công thức từng nhánh so ở test_luat_luong (360 dòng vàng)."""
from __future__ import annotations

import frappe

from .test_bao_cao import _TrenSoBC

CAU_HINH = {"name": "NVBH", "base_salary": 3700000, "gas_allowance": 1000000, "phone_allowance": 300000, "working_days_per_month": 26, "kpi_target_revenue": 1000000,
	"target_tiers": [{"min_percent": 70, "bonus": 500000, "label": "70"}], "over_target_percent": 5, "under_60_percent": 6, "is_active": True}
CHU_QL_KT = ("CHU", "QL", "KT")


class TestLuong(_TrenSoBC):
	def setUp(self):
		super().setUp()
		for dt in ("NPP Ky Luong Dong", "NPP Ky Luong", "NPP Cham Cong", "NPP Bac KPI", "NPP Thuong So Don", "NPP Thuong Hoat Dong", "NPP Thuong Thang"):
			frappe.db.delete(dt)
		frappe.db.delete("Singles", {"doctype": "NPP Cau Hinh Luong"})
		frappe.clear_document_cache("NPP Cau Hinh Luong", "NPP Cau Hinh Luong")

	def _q(self, nguoi, bang, select="*", loc=(), **k):
		return self._cong(self._email_cua(nguoi), {"bang": bang, "select": select, "loc": [{"op": op, "cot": c, "gt": g} for c, op, g in loc], **k}, "2026-11-30T10:00:00+07:00")

	def _ghi(self, nguoi, bang, hd, gt=None, loc=(), **k):
		return self._q(nguoi, bang, "*", loc, hanh_dong=hd, gia_tri=gt, **k)

	def _ok(self, ket):
		self.assertNotIn("error", ket, ket)
		return ket["data"]

	def _ma(self, ket, ma):
		self.assertIn("error", ket, ket)
		self.assertEqual(ket["error"]["code"], ma, ket)
		return ket["error"]["message"]

	def _e(self, ng):
		return self._email_cua(ng)

	def _ky(self, thang="2026-11-01"):
		return self._ok(self._ghi("KT", "payroll_runs", "insert", {"org_id": self.sd.ma["org"], "month": thang, "status": "draft", "created_by": self._e("KT")}))[0]

	def _dong(self, ky, ng="KT"):
		return {r["user_id"]: r for r in self._ok(self._q(ng, "payroll_run_items", loc=[("payroll_run_id", "eq", ky)]))}

	# ------------------------------------------------------------------------------------------------ kỳ lương
	def test_nhu_postgres(self):
		self._ok(self._ghi("CHU", "hr_salary_config", "insert", CAU_HINH))
		mong = {"2026-10-01": {"NV_AN": (240000, 0, 14400, 0, 12888), "NV_BINH": (0, 0, 0, 0, 0)},
			"2026-11-01": {"NV_AN": (774000, 290000, 29040, 0, 25991), "NV_BINH": (337200, 19440, 19066, 0, 17064)}}
		for thang, nv in mong.items():
			ky = self._ky(thang)
			self.assertEqual((ky["id"], ky["status"], ky["month"]), (f"KL-{thang[:7]}", "draft", thang))
			self.assertEqual(self._ok(self._rpc("KT", "compute_payroll_run", {"p_run_id": ky["id"]})), 2)
			dong = self._dong(ky["id"])
			self.assertEqual({k: (b["computed_breakdown"]["revenue_gross"], b["computed_breakdown"]["returns_deducted"], b["prorated_base"], b["kpi_bonus"], b["net_salary"])
				for k, b in dong.items()}, {self._e(k): v for k, v in nv.items()})
			self.assertTrue(all(b["computed_breakdown"]["oc_nguon"] == "hoa_don" for b in dong.values()))

	def test_vong_doi(self):
		self._ok(self._ghi("CHU", "hr_salary_config", "insert", {**CAU_HINH, "kpi_target_revenue": 0}))
		ky = self._ky()["id"]
		self._ma(self._ghi("QL", "payroll_runs", "insert", {"month": "2026-11-15"}), "23505")
		self._ma(self._ghi("NV_AN", "payroll_runs", "insert", {"month": "2026-12-01"}), "42501")
		for ng, loi in (("NV_AN", "FORBIDDEN_ROLE"), ("TK", "FORBIDDEN_ROLE")):
			for ham in ("compute_payroll_run", "lock_payroll_run"):
				self.assertIn(loi, self._rpc(ng, ham, {"p_run_id": ky})["error"]["message"])
		self.assertIn("PAYROLL_RUN_NOT_FOUND", self._rpc("KT", "compute_payroll_run", {"p_run_id": "KL-1999-01"})["error"]["message"])
		an, binh = self._e("NV_AN"), self._e("NV_BINH")
		# nguồn cộng thêm: chấm công, thưởng số HĐ, thưởng hoạt động
		self._ok(self._ghi("QL", "hr_attendance", "upsert", [{"user_id": an, "work_date": "2026-11-02", "status": "present"},
			{"user_id": an, "work_date": "2026-11-03", "status": "half_day"}], on_conflict="user_id,work_date"))
		self._ok(self._ghi("QL", "hr_attendance", "upsert", {"user_id": an, "work_date": "2026-11-03", "status": "holiday"}, on_conflict="user_id,work_date"))
		self.assertEqual(frappe.db.count("NPP Cham Cong"), 2)
		so_hd = frappe.db.count("Sales Invoice", {"docstatus": 1, "is_return": 0, "npp_nhan_vien": an, "posting_date": ("between", ["2026-11-01", "2026-11-30"])})
		self.assertEqual(so_hd, 2)
		self._ok(self._ghi("KT", "salary_order_count_bonus_configs", "insert", {"user_id": an, "period": "month", "min_order_count": 1, "min_order_value": 0,
			"bonus_per_order": 7000, "effective_from": "2026-11-15"}))
		self._ok(self._ghi("KT", "monthly_activity_bonuses", "upsert", {"user_id": an, "month": "2026-11-01", "amount": 90000, "created_by": binh}, on_conflict="user_id,month"))
		self._ok(self._ghi("KT", "monthly_activity_bonuses", "upsert", {"user_id": an, "month": "2026-11-01", "amount": 50000}, on_conflict="user_id,month"))
		self.assertEqual(self._ok(self._rpc("QL", "compute_payroll_run", {"p_run_id": ky})), 2)
		d = self._dong(ky)[an]
		goc = 3700000 + 1300000 - 388500
		self.assertEqual((d["actual_workdays"], d["order_count_bonus"], d["activity_bonus"], d["social_insurance"], d["net_salary"]),
			(2, 7000 * so_hd, 50000, 388500, goc + 7000 * so_hd + 50000))
		# sửa tay: chỉ cột được sửa; thực nhận gửi lên bị bỏ; tính lại giữ điều chỉnh, BHXH tính lại
		self.assertEqual(self._ghi("NV_AN", "payroll_run_items", "update", {"manual_adjustment": 1}, [("id", "eq", d["id"])])["data"], [])
		self._ma(self._ghi("KT", "payroll_run_items", "update", {"kpi_bonus": 1}, [("id", "eq", d["id"])]), "42501")
		self._ma(self._ghi("KT", "payroll_run_items", "insert", {"payroll_run_id": ky, "user_id": an}), "42501")
		s = self._ok(self._ghi("KT", "payroll_run_items", "update", {"manual_adjustment": -100000, "social_insurance": 0, "notes": "bù", "net_salary": 9,
			"updated_at": "2026-11-30T00:00:00Z"}, [("id", "eq", d["id"])]))[0]
		self.assertEqual((s["net_salary"], s["notes"], s["id"]), (d["net_salary"] + 388500 - 100000, "bù", d["id"]))
		self._ok(self._rpc("KT", "compute_payroll_run", {"p_run_id": ky}))
		s = self._dong(ky)[an]
		self.assertEqual((s["id"], s["manual_adjustment"], s["social_insurance"], s["net_salary"]), (d["id"], -100000, 388500, d["net_salary"] - 100000))
		# NV nghỉ → tính lại thì bỏ dòng
		frappe.db.set_value("NPP Nhan Vien", binh, "dang_hoat_dong", 0)
		self.assertEqual(self._ok(self._rpc("KT", "compute_payroll_run", {"p_run_id": ky})), 1)
		self.assertEqual(set(self._dong(ky)), {an})
		# khoá
		self.assertEqual(self._ok(self._rpc("NV_AN", "my_payslips")), [])
		self._ok(self._rpc("CHU", "lock_payroll_run", {"p_run_id": ky}))
		self._ok(self._rpc("CHU", "lock_payroll_run", {"p_run_id": ky}))
		k = self._ok(self._q("QL", "payroll_runs"))[0]
		self.assertEqual((k["status"], k["locked_by"]), ("locked", self._e("CHU")))
		self.assertTrue(k["locked_at"])
		self.assertIn("PAYROLL_RUN_LOCKED", self._rpc("KT", "compute_payroll_run", {"p_run_id": ky})["error"]["message"])
		self.assertIn("PAYROLL_RUN_LOCKED", self._ghi("KT", "payroll_run_items", "update", {"notes": "x"}, [("id", "eq", d["id"])])["error"]["message"])
		doc = frappe.get_doc("NPP Ky Luong", ky)
		with self.assertRaisesRegex(Exception, "PAYROLL_RUN_LOCKED"):
			doc.cancel()
		p = self._ok(self._rpc("NV_AN", "my_payslips"))
		self.assertEqual([(x["payroll_run_id"], x["month"], x["net_salary"]) for x in p], [(ky, "2026-11-01", s["net_salary"])])
		self.assertEqual(self._ok(self._rpc("KT", "my_payslips")), [])
		for ng in ("NV_AN", "TK"):
			self.assertEqual(self._ok(self._q(ng, "payroll_runs")) + self._ok(self._q(ng, "payroll_run_items")), [])

	def test_phieu_tra_khong_ten_nv(self):
		"""Phiếu trả không ghi NV: theo NV của HĐ; không gắn gì → NV của đơn hoàn thành gần nhất của khách."""
		from nppsale.rpc.luong import hang_tra_theo_nv

		an, binh = self._e("NV_AN"), self._e("NV_BINH")
		tra = lambda: {k: int(v) for k, v in hang_tra_theo_nv("2026-11-01", "2026-11-30").items()}  # noqa: E731
		self.assertEqual(tra(), {an: 290000, binh: 19440})
		frappe.db.sql("UPDATE `tabNPP Phieu Tra` SET nhan_vien = NULL")
		self.assertEqual(tra(), {an: 50000, binh: 19440, None: 240000})  # đơn của khách lập SAU ngày trừ → không ai (Postgres: như vậy)
		frappe.db.sql("UPDATE `tabSales Order` SET transaction_date = '2026-11-13'")
		self.assertEqual(tra(), {an: 290000, binh: 19440})

	# ------------------------------------------------------------------------------------------------ cấu hình
	def test_cau_hinh_luong(self):
		self.assertEqual(self._ok(self._q("CHU", "hr_salary_config")), [])
		self.assertEqual(self._ok(self._rpc("NV_AN", "my_sales_target")), 0)
		self._ma(self._ghi("QL", "hr_salary_config", "insert", CAU_HINH), "42501")
		r = self._ok(self._ghi("CHU", "hr_salary_config", "insert", {**CAU_HINH, "org_id": self.sd.ma["org"]}))[0]
		self.assertEqual({k: r[k] for k in CAU_HINH}, CAU_HINH)
		self.assertEqual(self._ok(self._rpc("NV_AN", "my_sales_target")), 1000000)
		s = self._ok(self._ghi("CHU", "hr_salary_config", "update", {"base_salary": 0, "kpi_target_revenue": 2000000}, [("id", "eq", r["id"])]))[0]
		self.assertEqual((s["base_salary"], s["kpi_target_revenue"], s["phone_allowance"]), (0, 2000000, 300000))
		self.assertEqual(len(self._ok(self._q("KT", "hr_salary_config", loc=[("is_active", "eq", True)]))), 1)
		self.assertEqual(self._ok(self._q("NV_AN", "hr_salary_config")), [])
		self._ma(self._ghi("CHU", "hr_salary_config", "delete", loc=[("id", "eq", r["id"])]), "42501")

	def test_thuong_thang_va_bac(self):
		o = {"period": "2026-11", "tiers": [{"min_revenue": 1, "bonus": 2}], "per_unit_bonuses": [], "order_milestone_tiers": [], "kpi_metrics": [{"a": "Phủ"}], "notes": "n"}
		r = self._ok(self._ghi("CHU", "hr_monthly_bonus", "insert", o))[0]
		self.assertEqual({k: r[k] for k in o}, o)
		self._ma(self._ghi("CHU", "hr_monthly_bonus", "insert", o), "23505")
		s = self._ok(self._ghi("CHU", "hr_monthly_bonus", "update", {**o, "notes": "m"}, [("id", "eq", r["id"])]))[0]
		self.assertEqual((s["notes"], s["tiers"]), ("m", o["tiers"]))
		self._ma(self._ghi("CHU", "hr_monthly_bonus", "update", {"period": "2026-12"}, [("id", "eq", r["id"])]), "42501")
		self._ma(self._ghi("KT", "hr_monthly_bonus", "insert", {**o, "period": "2026-12"}), "42501")
		self.assertIn("error", self._ghi("CHU", "hr_monthly_bonus", "insert", {**o, "period": "2026-13"}))
		b = {"user_id": self._e("NV_AN"), "month": "2026-11-01", "min_revenue": 100000, "bonus_type": "percent", "bonus_value": 1.5, "order_index": 0}
		r = self._ok(self._ghi("KT", "salary_kpi_tiers", "insert", b))[0]
		self.assertEqual({k: r[k] for k in b}, b)
		self._ma(self._ghi("KT", "salary_kpi_tiers", "insert", {**b, "bonus_type": "x"}), "23514")
		self._ma(self._ghi("KT", "salary_kpi_tiers", "insert", {**b, "min_revenue": None}), "23502")
		self._ma(self._ghi("QL", "salary_kpi_tiers", "insert", b), "42501")
		self.assertEqual(self._ghi("QL", "salary_kpi_tiers", "delete", loc=[("id", "eq", r["id"])])["data"], [])
		sd = self._ok(self._ghi("KT", "salary_order_count_bonus_configs", "insert", {"user_id": self._e("NV_AN"), "period": "month", "min_order_count": 1,
			"min_order_value": 1, "bonus_per_order": 1, "effective_from": "2026-11-01"}))[0]
		# §7.1 điểm 22 (chủ nhà 24/12/2026 "không xem được"): NVBH chỉ thấy của mình, văn phòng thấy hết
		for bang, id_ in (("salary_kpi_tiers", r["id"]), ("salary_order_count_bonus_configs", sd["id"])):
			for ai, co in (("NV_AN", 1), ("NV_BINH", 0), ("CHU", 1), ("QL", 1), ("KT", 1)):
				self.assertEqual(len(self._ok(self._q(ai, bang, loc=[("id", "eq", id_)]))), co, (bang, ai))
		self._ok(self._ghi("KT", "salary_order_count_bonus_configs", "delete", loc=[("id", "eq", sd["id"])]))
		self.assertEqual(len(self._ok(self._ghi("KT", "salary_kpi_tiers", "delete", loc=[("id", "eq", r["id"])]))), 1)

	def test_cham_cong_rls(self):
		for ng in ("NV_AN", "NV_BINH"):
			self._ok(self._ghi("CHU", "hr_attendance", "upsert", {"user_id": self._e(ng), "work_date": "2026-11-05", "check_in": "07:30:00"}, on_conflict="user_id,work_date"))
		self.assertEqual([(r["user_id"], r["status"], r["check_in"][:8]) for r in self._ok(self._q("NV_AN", "hr_attendance"))], [(self._e("NV_AN"), "present", "07:30:00")])
		self.assertEqual(len(self._ok(self._q("KT", "hr_attendance"))), 2)
		self._ma(self._ghi("KT", "hr_attendance", "upsert", {"user_id": self._e("NV_AN"), "work_date": "2026-11-05", "status": "leave"}, on_conflict="user_id,work_date"), "42501")
		self._ma(self._ghi("CHU", "hr_attendance", "insert", {"user_id": self._e("NV_AN"), "work_date": "2026-11-05"}), "23505")
		self._ma(self._ghi("CHU", "hr_attendance", "insert", {"user_id": "ma", "work_date": "2026-11-06"}), "23503")

	# ------------------------------------------------------------------------------------------------ khuyến mãi, hoa hồng, di sản
	def test_khuyen_mai_hoa_hong(self):
		nhom = frappe.get_all("Customer Group", filters={"is_group": 0}, pluck="name", limit=2)
		km = {"name": "Mua 10 tặng 1", "type": "buy_x_get_y", "rules": {"buy": 10, "get": 1}, "priority": 2, "target_groups": nhom, "starts_at": "2026-11-01", "ends_at": None,
			"is_active": True}
		r = self._ok(self._ghi("QL", "promotions", "insert", km))[0]
		self.assertEqual({k: r[k] for k in km}, km)
		self.assertEqual(self._ok(self._ghi("QL", "promotions", "update", {"is_active": False, "target_groups": nhom[:1]}, [("id", "eq", r["id"])]))[0]["target_groups"], nhom[:1])
		self.assertEqual(len(self._ok(self._q("NV_AN", "promotions", loc=[("id", "eq", r["id"])]))), 1)
		self._ma(self._ghi("KT", "promotions", "insert", km), "42501")
		self._ok(self._ghi("CHU", "promotions", "delete", loc=[("id", "eq", r["id"])]))
		cs = {"name": "HH 2%", "type": "tiered", "tiers": [{"min": 0, "rate": 2}], "applies_to": "all", "effective_from": "2026-11-01", "effective_to": None, "is_active": True}
		r = self._ok(self._ghi("CHU", "commission_policies", "insert", cs))[0]
		self.assertEqual({k: r[k] for k in cs}, cs)
		self._ma(self._ghi("QL", "commission_policies", "insert", cs), "42501")
		v = self._ok(self._ghi("KT", "commission_wallets", "insert", {"user_id": self._e("NV_AN"), "period": "2026-11", "earned": 500, "paid": 200}))[0]
		self.assertEqual(v["balance"], 300)
		x = self._ok(self._q("NV_AN", "commission_wallets", "id, balance, user:users(*)", thu_tu=[{"cot": "earned", "tang": False}]))
		self.assertEqual((x[0]["balance"], x[0]["user"]["id"]), (300, self._e("NV_AN")))
		self.assertEqual(self._ok(self._q("NV_BINH", "commission_wallets")), [])

	def test_di_san(self):
		from nppsale.cong.bang.di_san import BANG

		for b in BANG:
			self.assertEqual(self._ok(self._q("CHU", b)), [], b)
			self.assertIn("LEGACY_FLOW_REMOVED", self._ghi("CHU", b, "insert", {"id": "x"})["error"]["message"])
		self.assertEqual(self._ok(self._q("CHU", "deliveries", "id, driver:users!deliveries_driver_id_fkey(full_name), delivery_lines(id, order:sales_orders(order_code))")), [])
