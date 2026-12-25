/**
 * CHỨNG TỪ CŨ (trước ngày chuyển sổ) chỉ để xem — chủ nhà 25/12/2026: "Sửa màn chứng từ cũ". Máy chủ từ chối mọi lời ghi chạm chúng (`LUU_TRU`,
 * nppsale/cong/bang/_luu_tru.py); màn nppsale không biết điều ấy nên vẫn mời Sửa / Huỷ / Trả hàng. Ở đây là MỘT chỗ trả lời "id này có phải tờ cũ không" và
 * "đường dẫn này có phải lối ghi lên tờ cũ không"; nơi dùng: `Link` + `Trang` (khung), lớp phủ `lib/returns/loai-phieu`, các chỗ vá ở `va-nguon.ts`.
 *
 * Nhận ra bằng DẠNG id, không hỏi máy chủ thêm: id nppsale là `gen_random_uuid()` = UUID bản 4. Chứng từ mới mang mã (`DH-0042`, `HD-…`, `PTH-…`); bảng của app
 * mới dùng UUID (khoản nợ, dòng) là bản 7 của Frappe — kể cả khoản nợ còn mở đã chuyển sang sổ mới, nên nợ ấy vẫn thu / trả được.
 */
const UUID_4 = "[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
const RE_ID = new RegExp(`^${UUID_4}$`, "i")

export const CAU_CHUNG_TU_CU = "Chứng từ trước ngày chuyển sổ — chỉ để xem, không sửa, huỷ hay trả hàng được."

export function laIdCu(id: unknown): boolean {
  return typeof id === "string" && RE_ID.test(id)
}

/** Lối vào màn GHI của một chứng từ có sẵn → màn XEM của nó. `an`: đích chỉ để sửa / lập tờ mới từ tờ ấy → nút dẫn tới đó phải ẩn. */
const DOAN: Array<{ re: RegExp; xem: string; an: boolean }> = [
  { re: /^\/sell\/edit\/([^/]+)$/, xem: "/orders/", an: true },
  { re: /^\/pos\/don-hang\/([^/]+)\/sua$/, xem: "/orders/", an: true },
  { re: /^\/sales-invoices\/([^/]+)\/edit$/, xem: "/sales-invoices/", an: true },
  { re: /^\/pos\/hoa-don\/([^/]+)\/sua$/, xem: "/sales-invoices/", an: true },
  { re: /^\/pos\/tra-hang\/([^/]+)\/sua$/, xem: "/returns/", an: true },
  { re: /^\/purchasing\/receipts\/([^/]+)\/edit$/, xem: "/purchasing/receipts/", an: true },
  { re: /^\/pos\/nhap-hang\/([^/]+)\/sua$/, xem: "/purchasing/receipts/", an: true },
  { re: /^\/purchase-returns\/([^/]+)\/edit$/, xem: "/purchase-returns/", an: true },
  { re: /^\/pos\/tra-ncc\/([^/]+)\/sua$/, xem: "/purchase-returns/", an: true },
  // Màn POS của đơn / phiếu vừa xem vừa sửa (`mode="lap"`): liên kết xem (khối chứng từ liên quan) đi sang màn xem, không ẩn.
  { re: /^\/pos\/don-hang\/([^/]+)$/, xem: "/orders/", an: false },
  { re: /^\/pos\/tra-hang\/([^/]+)$/, xem: "/returns/", an: false },
  { re: /^\/pos\/nhap-hang\/([^/]+)$/, xem: "/purchasing/receipts/", an: false },
  { re: /^\/pos\/tra-ncc\/([^/]+)$/, xem: "/purchase-returns/", an: false },
]
const THAM_SO: Array<{ duong: string; khoa: string; xem: string; traHang?: boolean }> = [
  { duong: "/sales-invoices/new", khoa: "order", xem: "/orders/" },
  { duong: "/pos/hoa-don/moi", khoa: "order", xem: "/orders/" },
  { duong: "/returns/new", khoa: "invoiceId", xem: "/sales-invoices/", traHang: true },
  { duong: "/pos/tra-hang/moi", khoa: "invoice", xem: "/sales-invoices/", traHang: true },
]

export interface LoiGhiCu {
  /** Màn xem của chứng từ ấy. */
  xem: string
  an: boolean
  /** Định lập phiếu trả gắn hoá đơn cũ → lập phiếu không gắn hoá đơn (máy chủ nhận) ở đây. */
  traKhongGan?: string
}

/** `href` (không tiền tố /nppsale) dẫn vào màn ghi của chứng từ CŨ → màn xem thay thế; không phải → null. */
export function loiGhiChungTuCu(href: string): LoiGhiCu | null {
  const [truoc, hoi = ""] = href.split("#")[0].split("?")
  const duong = truoc.length > 1 ? truoc.replace(/\/+$/, "") : truoc
  for (const d of DOAN) {
    const id = duong.match(d.re)?.[1]
    if (id && laIdCu(id)) return { xem: d.xem + id, an: d.an }
  }
  const q = new URLSearchParams(hoi)
  for (const t of THAM_SO) {
    const id = q.get(t.khoa)
    if (duong !== t.duong || !laIdCu(id)) continue
    const khach = q.get("customerId")
    return { xem: t.xem + id, an: true, ...(t.traHang ? { traKhongGan: `/returns/new${khach ? `?customerId=${encodeURIComponent(khach)}` : ""}` } : {}) }
  }
  return null
}

const RE_XEM = new RegExp(
  `^/(orders|sales-invoices|returns|purchasing/receipts|purchase-returns|finance/cash-receipts|finance/phieu-chi-ncc|inventory/entries|receivables|payables)/${UUID_4}/?$`, "i")

/** Đang ở màn XEM (không phải màn in) của một chứng từ cũ → hiện dải nhắc. */
export function dangXemChungTuCu(duong: string): boolean {
  return RE_XEM.test(duong)
}
