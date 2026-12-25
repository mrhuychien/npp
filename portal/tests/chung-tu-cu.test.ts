/**
 * Chứng từ trước ngày chuyển sổ chỉ để xem (chủ nhà 25/12/2026 "Sửa màn chứng từ cũ"): nhận id cũ, lối ghi nào phải khoá, chỗ vá còn khớp nguồn.
 */
import fs from "node:fs"
import path from "node:path"
import { createElement } from "react"
import { createRoot } from "react-dom/client"
import { flushSync } from "react-dom"
import { MemoryRouter } from "react-router-dom"
import ts from "typescript"
import { describe, expect, it } from "vitest"
import Link from "next/link"
import { NewTabLink } from "@/components/ui/new-tab-link"
import { duongSuaPhieuTra, hanhDongPhieuTra } from "@/lib/returns/loai-phieu"
import { posEditInvoiceHref, posEditOrderHref, posEditPurchaseHref, posEditSupplierReturnHref, posNewInvoiceHref, posNewReturnHref } from "@/lib/nav/pos-preview"
import { dangXemChungTuCu, laIdCu, loiGhiChungTuCu } from "@khung/chung-tu-cu"
import { VA, vaMa } from "../va-nguon"

const CU = "3af22936-35b3-44ec-81be-a6bc066999c0"
/** Khoản nợ còn mở đã chuyển sang sổ mới: UUID bản 7 của Frappe. */
const NO_MOI = "01a2a9bc-5eb1-7478-8732-3230a3ed3202"
const NGUON = path.resolve(__dirname, "..", "nguon", "src")

describe("nhận chứng từ cũ", () => {
  it("chỉ id nppsale (UUID bản 4) là cũ; mã mới và khoản nợ sống thì không", () => {
    expect(laIdCu(CU)).toBe(true)
    for (const id of [NO_MOI, "DH-0042", "HD-0042-1", "PTH-0001", "moi", "", null, undefined]) expect(laIdCu(id), String(id)).toBe(false)
  })
  it("dải nhắc: màn xem của tờ cũ, không phải màn in / danh sách / nợ sống", () => {
    for (const p of [`/orders/${CU}`, `/sales-invoices/${CU}`, `/finance/cash-receipts/${CU}`, `/payables/${CU}`]) expect(dangXemChungTuCu(p), p).toBe(true)
    for (const p of [`/orders/${CU}/print`, "/orders", "/orders/DH-0042", `/receivables/${NO_MOI}`, `/customers/${CU}`]) expect(dangXemChungTuCu(p), p).toBe(false)
  })
})

describe("lối ghi lên chứng từ cũ", () => {
  it("mọi lối sửa / lập từ tờ cũ có màn xem thay; cùng lối ấy với tờ mới thì mở như thường", () => {
    const loi: Array<[(id: string) => string, string]> = [
      [posEditOrderHref, "/orders/"], [(i) => `/sell/edit/${i}`, "/orders/"], [posNewInvoiceHref, "/orders/"], [(i) => `/sales-invoices/new?order=${i}`, "/orders/"],
      [posEditInvoiceHref, "/sales-invoices/"], [(i) => `/sales-invoices/${i}/edit`, "/sales-invoices/"],
      [(i) => posNewReturnHref({ invoiceId: i, customerId: "KH-00003" }), "/sales-invoices/"], [(i) => `/returns/new?invoiceId=${i}&customerId=KH-00003`, "/sales-invoices/"],
      [(i) => `/pos/tra-hang/${i}/sua`, "/returns/"], [posEditPurchaseHref, "/purchasing/receipts/"], [(i) => `/purchasing/receipts/${i}/edit`, "/purchasing/receipts/"],
      [posEditSupplierReturnHref, "/purchase-returns/"], [(i) => `/purchase-returns/${i}/edit`, "/purchase-returns/"],
    ]
    for (const [f, xem] of loi) {
      expect(loiGhiChungTuCu(f(CU)), f(CU)).toMatchObject({ xem: xem + CU, an: true })
      expect(loiGhiChungTuCu(f("X-0042")), f("X-0042")).toBeNull()
    }
  })
  it("trả hàng của hoá đơn cũ → chỉ sang phiếu không gắn hoá đơn, giữ khách", () => {
    expect(loiGhiChungTuCu(`/returns/new?invoiceId=${CU}&customerId=KH-00003`)?.traKhongGan).toBe("/returns/new?customerId=KH-00003")
  })
  it("xem, in, đặt lại đơn, thu tiền không bị khoá", () => {
    for (const h of [`/orders/${CU}`, `/pos/hoa-don/${CU}`, `/in/hoa-don/${CU}`, `/sell/reorder/${CU}`, `/orders/${CU}/print`,
      `/finance/cash-receipts/new?customerId=KH-00003&invoiceId=${CU}`]) expect(loiGhiChungTuCu(h), h).toBeNull()
  })
})

describe("nút liên kết", () => {
  const ve = (C: any, href: string) => {
    const o = document.createElement("div")
    flushSync(() => createRoot(o).render(createElement(MemoryRouter, null, createElement(C, { href }, "Nút"))))
    return o.innerHTML
  }
  it("Sửa / Trả hàng tờ cũ không vẽ; tờ mới vẫn vẽ; liên kết xem trong POS sang màn xem", () => {
    for (const C of [Link, NewTabLink]) {
      expect(ve(C, `/sales-invoices/${CU}/edit`)).toBe("")
      expect(ve(C, `/returns/new?invoiceId=${CU}`)).toBe("")
      expect(ve(C, "/sales-invoices/HD-0042/edit")).toContain("/sales-invoices/HD-0042/edit")
      expect(ve(C, `/pos/don-hang/${CU}`)).toContain(`href="/orders/${CU}"`)
    }
  })
  it("phiếu trả cũ: không Hoàn thành / Huỷ / Sửa; phiếu mới theo luật cũ", () => {
    const p = { status: "completed", credit_with_invoice: false }
    expect(hanhDongPhieuTra({ ...p, id: CU })).toMatchObject({ hoanThanh: false, huy: false, sua: false })
    expect(duongSuaPhieuTra({ ...p, id: CU })).toBeNull()
    expect(hanhDongPhieuTra({ ...p, id: "PTH-0001" })).toMatchObject({ huy: "huy", sua: true })
    expect(duongSuaPhieuTra({ ...p, id: "PTH-0001" })?.href).toBe("/pos/tra-hang/PTH-0001")
  })
})

describe("chỗ vá màn nppsale", () => {
  it.each(Object.keys(VA))("%s: đủ chỗ vá, mã ra đúng cú pháp", (rel) => {
    const ra = vaMa(rel, fs.readFileSync(path.join(NGUON, rel), "utf8"))
    expect(ra.trimStart().startsWith('"use client"')).toBe(true)
    const loi = ts.transpileModule(ra, { fileName: "x.tsx", reportDiagnostics: true, compilerOptions: { jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020 } }).diagnostics
    expect(loi).toEqual([])
  })
  it("nguồn đổi làm trượt chỗ vá → báo lỗi, không lặng lẽ bỏ qua", () => {
    expect(() => vaMa("components/orders/order-drawer.tsx", '"use client"\n')).toThrow(/va-nguon/)
  })
})
