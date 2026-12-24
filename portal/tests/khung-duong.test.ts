import { describe, expect, it, vi } from "vitest"
import { boGocApp, duongApp } from "@khung/duong"
import { docDaiThanhPost, doiYeuCau, laApiCu, TRAN_DIA_CHI } from "@khung/api-cu"
import { posTargetFor } from "@/lib/nav/pos-preview"
import { posTargetFor as posTargetForGoc } from "@goc/lib/nav/pos-preview"

describe("đường dẫn portal dưới /nppsale", () => {
  it("duongApp chỉ thêm tiền tố cho đường dẫn của app", () => {
    expect(duongApp("/sales-invoices/1")).toBe("/nppsale/sales-invoices/1")
    expect(duongApp("/")).toBe("/nppsale")
    expect(duongApp("/nppsale/orders")).toBe("/nppsale/orders")
    expect(duongApp("/api/method/x")).toBe("/api/method/x")
    expect(duongApp("/assets/a.png")).toBe("/assets/a.png")
    expect(duongApp("https://x.vn/a")).toBe("https://x.vn/a")
    expect(duongApp("//cdn/x")).toBe("//cdn/x")
    expect(duongApp("orders")).toBe("orders")
  })

  it("boGocApp ngược lại duongApp", () => {
    expect(boGocApp("/nppsale/sell/edit/1?x=1")).toBe("/sell/edit/1?x=1")
    expect(boGocApp("/nppsale")).toBe("/")
    expect(boGocApp("/nppsalex/a")).toBe("/nppsalex/a")
  })

  it("posTargetFor của lớp phủ nhận cả thẻ <a> đã có tiền tố, kết quả như bản gốc", () => {
    for (const h of ["/sell/edit/abc", "/sales-invoices/new?order=o1", "/orders"]) {
      expect(posTargetFor(duongApp(h))).toBe(posTargetForGoc(h))
    }
    expect(posTargetForGoc("/sell/edit/abc")).not.toBeNull()
  })
})

describe("route /api cũ của Next → nppsale.api.tuyen.goi", () => {
  it("nhận diện đúng", () => {
    expect(laApiCu("/api/admin/users/1/password")).toBe(true)
    expect(laApiCu("/api/method/login")).toBe(false)
    expect(laApiCu("/rest/v1/x")).toBe(false)
  })
  it("giữ đường dẫn + phương thức gốc trong header, ghi kèm CSRF", () => {
    ;(window as any).NPP_CONTEXT = { user: "u", csrf_token: "c1" }
    const [u, i] = doiYeuCau("/api/einvoice/publish?x=1", { method: "PATCH", body: "{}", headers: { "Content-Type": "application/json" } })
    expect(u).toBe("/api/method/nppsale.api.tuyen.goi")
    expect(i.method).toBe("POST")
    const h = new Headers(i.headers)
    expect(h.get("X-Npp-Duong")).toBe("/api/einvoice/publish?x=1")
    expect(h.get("X-Npp-Phuong-Thuc")).toBe("PATCH")
    expect(h.get("X-Frappe-CSRF-Token")).toBe("c1")
    const [, g] = doiYeuCau("/api/do-nap")
    expect(g.method).toBe("GET")
  })
})

describe("crypto.randomUUID cho trình duyệt không có", () => {
  it("sinh uuid v4 đúng dạng, không trùng; có sẵn thì không đụng", async () => {
    const { caiMaUuid } = await import("@khung/ma-uuid")
    const that = globalThis.crypto
    const cu = { getRandomValues: (a: Uint8Array) => that.getRandomValues(a) } as unknown as Crypto
    caiMaUuid(cu)
    const ds = Array.from({ length: 200 }, () => cu.randomUUID())
    for (const x of ds) expect(x).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    expect(new Set(ds).size).toBe(200)
    const san = () => "s" as any
    const moi = { randomUUID: san, getRandomValues: () => null } as unknown as Crypto
    caiMaUuid(moi)
    expect(moi.randomUUID).toBe(san)
  })
})

describe("câu đọc có địa chỉ quá dài với gunicorn (4.094 ký tự)", () => {
  const dai = { loc: [{ op: "in", cot: "id", gt: Array.from({ length: 200 }, (_, i) => `1f7f21f3-b9e3-49a9-87cc-${String(i).padStart(12, "0")}`) }] }
  it("câu ngắn và câu ghi giữ nguyên", () => {
    expect(TRAN_DIA_CHI).toBeLessThan(4094 - "GET  HTTP/1.1".length)
    expect(docDaiThanhPost("/rest/v1/customers?q=%7B%7D", { method: "GET" })).toBeNull()
    expect(docDaiThanhPost("/rest/v1/x?q=" + "a".repeat(9000), { method: "POST" })).toBeNull()
    expect(docDaiThanhPost("/assets/x?q=" + "a".repeat(9000))).toBeNull()
  })
  it("đi hết đường thật: client → bộ hẹn giờ → window.fetch gửi POST ngắn, giữ q + sau, kèm CSRF", async () => {
    const goi: Array<[string, RequestInit | undefined]> = []
    ;(window as any).fetch = vi.fn(async (u: any, i?: RequestInit) => {
      goi.push([String(u), i])
      return new Response(JSON.stringify({ data: [{ id: "a" }], count: 7 }), { status: 200 })
    })
    vi.resetModules()
    const { caiApiCu } = await import("@khung/api-cu")
    const { createClient } = await import("@/lib/supabase/client")
    ;(window as any).NPP_CONTEXT = { user: "u", csrf_token: "c9" }
    caiApiCu()
    const r = await createClient().from("customers").select("id", { count: "exact" }).in("id", dai.loc[0].gt)
    expect([r.data, r.count]).toEqual([[{ id: "a" }], 7])
    await (createClient() as any).rpc("ton_kho_trang", { p: 1 }, { get: true }).in("id", dai.loc[0].gt)
    expect(goi.map(([u, i]) => [u, i?.method])).toEqual([["/rest/v1/customers", "POST"], ["/rest/v1/rpc/ton_kho_trang", "POST"]])
    const h = new Headers(goi[0][1]?.headers)
    expect([h.get("X-Npp-Doc"), h.get("X-Frappe-CSRF-Token")]).toEqual(["1", "c9"])
    expect(JSON.parse(String(goi[0][1]?.body)).q.loc[0].gt).toHaveLength(200)
    const than = JSON.parse(String(goi[1][1]?.body))
    expect(than.q).toEqual({ p: 1 })
    expect(than.sau.loc[0].gt).toHaveLength(200)
  })
})

describe("cửa sổ: window.open + thẻ <a> thường", () => {
  it("thêm tiền tố khi mở tab và khi bấm thẻ", async () => {
    const mo = vi.fn(() => null)
    window.open = mo as unknown as typeof window.open
    const { caiCuaSo } = await import("@khung/cua-so")
    caiCuaSo()
    window.open("/pos/hoa-don/moi?order=1", "_blank")
    expect(mo).toHaveBeenCalledWith("/nppsale/pos/hoa-don/moi?order=1", "_blank", undefined)
    const a = document.createElement("a")
    a.setAttribute("href", "/home")
    document.body.appendChild(a)
    a.addEventListener("click", (e) => e.preventDefault())
    a.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }))
    expect(a.getAttribute("href")).toBe("/nppsale/home")
  })
})

describe("sendBeacon tới /api cũ đi bằng fetch keepalive (để có CSRF)", () => {
  it("chuyển sang fetch, trả true; địa chỉ khác giữ beacon gốc", async () => {
    const beacon = vi.fn(() => true)
    ;(navigator as any).sendBeacon = beacon
    const goi: Array<[string, RequestInit | undefined]> = []
    ;(window as any).fetch = vi.fn(async (u: any, i?: RequestInit) => {
      goi.push([String(u), i])
      return new Response(null, { status: 204 })
    })
    vi.resetModules()
    const { caiApiCu } = await import("@khung/api-cu")
    caiApiCu()
    expect(navigator.sendBeacon("/api/do-nap", new Blob(["{}"], { type: "application/json" }))).toBe(true)
    await new Promise((r) => setTimeout(r, 0))
    expect(goi[0][0]).toBe("/api/method/nppsale.api.tuyen.goi")
    expect(goi[0][1]?.keepalive).toBe(true)
    expect(new Headers(goi[0][1]?.headers).get("X-Npp-Duong")).toBe("/api/do-nap")
    expect(beacon).not.toHaveBeenCalled()
    navigator.sendBeacon("https://x.vn/thu", "a")
    expect(beacon).toHaveBeenCalledTimes(1)
  })
})
