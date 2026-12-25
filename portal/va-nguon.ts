/**
 * VÁ MÀN NPPSALE LÚC BUILD — đổi vài điều kiện giữa trang mà lớp phủ (src/thay) chỉ thay được bằng cách chép cả tệp (trang đơn hàng 3.100 dòng). Mỗi chỗ vá là
 * chuỗi NGUYÊN VĂN phải có đúng `so` lần trong nguon/; nguồn đổi làm trượt thì build DỪNG (và tests/chung-tu-cu.test.ts đỏ) thay vì lặng lẽ mất chỗ vá.
 *
 * Hiện chỉ có một việc: chứng từ trước ngày chuyển sổ chỉ để xem → ẩn nút ghi (luật: src/khung/chung-tu-cu.ts, `laIdCu`). Nút dẫn sang màn khác (Sửa, Trả hàng)
 * do `Link` / `NewTabLink` tự ẩn; ở đây là các nút gọi thẳng máy chủ hoặc đi bằng `router.push`.
 * Giữ nguyên trên tờ cũ: In, Xuất Excel, Đặt lại đơn, Thu tiền (nợ còn mở đã sang sổ mới), Phát hành HĐĐT (máy chủ nhận — api/misa.py).
 */
import path from "node:path"
import type { Plugin } from "vite"

export interface ChoVa { tim: string; thay: string; so?: number }

const D = "app/(dashboard)"
const NHAP = `import { CAU_CHUNG_TU_CU, laIdCu } from "@khung/chung-tu-cu"\n`

/** Nợ cũ đã tất toán (id bản 4): không sửa / đổi trạng thái / xoá; lần thu – trả cũ không đối soát được. Nợ còn mở là id mới → giữ đủ nút. */
const noCu = (bien: string): ChoVa[] => [
  { tim: `const canVerify = user && [`, thay: `const canVerify = user && !laIdCu(${bien}.id) && [` },
  { tim: `const canOverrideStatus = user && [`, thay: `const canOverrideStatus = user && !laIdCu(${bien}.id) && [` },
  { tim: `const isUnverified = !p.verified_at`, thay: `const isUnverified = !p.verified_at && !laIdCu(p.id)`, so: 2 },
  { tim: `payments.some((p) => !p.verified_at)`, thay: `payments.some((p) => !p.verified_at && !laIdCu(p.id))` },
]

export const VA: Record<string, ChoVa[]> = {
  [`${D}/orders/[id]/page.tsx`]: [
    { tim: `const availableTransitions = STATUS_FLOW[order.status] || []`, thay: `const availableTransitions = laIdCu(order.id) ? [] : STATUS_FLOW[order.status] || []` },
    { tim: `hasUpdatePermission: hasPermission(user.role, "orders", "update"),`, thay: `hasUpdatePermission: !laIdCu(order.id) && hasPermission(user.role, "orders", "update"),` },
    { tim: `editCtx ? whyCannotEdit(editCtx) : null`, thay: `laIdCu(order.id) ? "Đơn trước ngày chuyển sổ — chỉ để xem." : editCtx ? whyCannotEdit(editCtx) : null` },
    { tim: `    canDeleteOrder(user, order, hasPermission`, thay: `    !laIdCu(order.id) &&\n    canDeleteOrder(user, order, hasPermission` },
    { tim: `  const canInvoice =\n    !!user &&`, thay: `  const canInvoice =\n    !!user && !laIdCu(order.id) &&` },
  ],
  [`${D}/orders/page.tsx`]: [
    { tim: `(o) => o.status === "draft" || o.status === "submitted"\n`, thay: `(o) => !laIdCu(o.id) && (o.status === "draft" || o.status === "submitted")\n`, so: 2 },
  ],
  "components/orders/order-drawer.tsx": [
    { tim: `{pending && canApprove && (`, thay: `{pending && canApprove && !laIdCu(order.id) && (` },
    { tim: `{canEdit && (`, thay: `{canEdit && !laIdCu(order.id) && (` },
    { tim: `{canCancel && (order.status`, thay: `{canCancel && !laIdCu(order.id) && (order.status` },
  ],
  [`${D}/sales-invoices/[id]/page.tsx`]: [
    { tim: `{canManage && posted && (`, thay: `{canManage && posted && !laIdCu(inv.id) && (` },
  ],
  "components/sales-invoices/invoice-drawer.tsx": [
    { tim: `{canEdit && posted && (`, thay: `{canEdit && posted && !laIdCu(invoice.id) && (`, so: 2 },
  ],
  "app/pos/hoa-don/[id]/page.tsx": [
    { tim: `            <PanelButton\n              width={92}`, thay: `            {!laIdCu(id) && <PanelButton\n              width={92}` },
    { tim: `              Trả hàng\n            </PanelButton>`, thay: `              Trả hàng\n            </PanelButton>}` },
    { tim: `            <PanelButton\n              variant="warn"`, thay: `            {!laIdCu(id) && <PanelButton\n              variant="warn"` },
    { tim: `              Sửa HĐ\n            </PanelButton>`, thay: `              Sửa HĐ\n            </PanelButton>}` },
    { tim: `head?.status === "posted"\n`, thay: `head?.status === "posted" && !laIdCu(id)\n` },
    { tim: `            {daHuy && (\n              <p className="mt-3`, thay: `            {laIdCu(id) && <p data-testid="chung-tu-cu" className="mt-3 text-[11.5px] leading-snug text-[var(--pos-warn)]">{CAU_CHUNG_TU_CU}</p>}\n            {daHuy && (\n              <p className="mt-3` },
  ],
  "components/pos/source-invoice-modal.tsx": [
    { tim: `{conTra > 0 ? (`, thay: `{laIdCu(r.id) ? (\n                      <span title={CAU_CHUNG_TU_CU} className="text-[11.5px] text-[var(--pos-dim)]">chỉ để xem</span>\n                    ) : conTra > 0 ? (` },
  ],
  [`${D}/returns/new/page.tsx`]: [
    { tim: `const rows = (data as InvoiceLite[]) ?? []`, thay: `const rows = ((data as InvoiceLite[]) ?? []).filter((r) => !laIdCu(r.id))` },
  ],
  [`${D}/returns/[id]/page.tsx`]: [
    { tim: `const canEdit = !!user && duocSuaPhieuTra(`, thay: `const canEdit = !!user && !laIdCu(ret.id) && duocSuaPhieuTra(` },
    { tim: `const canApprove = !!user && hasPermission(`, thay: `const canApprove = !!user && !laIdCu(ret.id) && hasPermission(` },
    { tim: `) : canPickSeller && (`, thay: `) : canPickSeller && !laIdCu(ret.id) && (` },
  ],
  [`${D}/purchasing/receipts/[id]/page.tsx`]: [
    { tim: `const ghiDuoc = duocGhiMuaHang(user?.role)`, thay: `const ghiDuoc = !laIdCu(id) && duocGhiMuaHang(user?.role)` },
  ],
  [`${D}/purchase-returns/[id]/page.tsx`]: [
    { tim: `const ghiDuoc = duocGhiMuaHang(user?.role)`, thay: `const ghiDuoc = !laIdCu(id) && duocGhiMuaHang(user?.role)` },
  ],
  [`${D}/finance/cash-receipts/[id]/page.tsx`]: [
    { tim: `  const canConfirm =\n    !!user &&`, thay: `  const canConfirm =\n    !!user && !laIdCu(receipt?.id) &&` },
    { tim: `  const canVoid =\n    !!user &&`, thay: `  const canVoid =\n    !!user && !laIdCu(receipt?.id) &&` },
  ],
  [`${D}/finance/phieu-chi-ncc/[id]/page.tsx`]: [
    { tim: `{!daHuy && duocChiTraNcc(`, thay: `{!daHuy && !laIdCu(phieu.id) && duocChiTraNcc(` },
  ],
  [`${D}/finance/expenses/page.tsx`]: [
    { tim: `const xoaDuoc = (e: DongChi) => !!canDelete &&`, thay: `const xoaDuoc = (e: DongChi) => !!canDelete && !laIdCu(e.id) &&` },
    { tim: `actions={xem?.ncc && chiNccDuoc ? (`, thay: `actions={xem?.ncc && chiNccDuoc && !laIdCu(xem.ncc.id) ? (` },
  ],
  [`${D}/inventory/entries/[id]/page.tsx`]: [
    { tim: `const canEdit = user && hasPermission(`, thay: `const canEdit = user && !laIdCu(entry.id) && hasPermission(` },
    { tim: `const canDelete = user && hasPermission(`, thay: `const canDelete = user && !laIdCu(entry.id) && hasPermission(` },
    { tim: `                {entry.status === "draft" && (\n                  <Button\n                    className="w-full h-11 bg-[#175cd3]`, thay: `                {entry.status === "draft" && !laIdCu(entry.id) && (\n                  <Button\n                    className="w-full h-11 bg-[#175cd3]` },
  ],
  [`${D}/inventory/entries/page.tsx`]: [
    { tim: `duyet: !!canUpdate &&`, thay: `duyet: !!canUpdate && !laIdCu(e.id) &&` },
    { tim: `huy: !!canUpdate &&`, thay: `huy: !!canUpdate && !laIdCu(e.id) &&` },
    { tim: `xoa: !!canDelete &&`, thay: `xoa: !!canDelete && !laIdCu(e.id) &&` },
  ],
  [`${D}/receivables/[id]/page.tsx`]: noCu("receivable"),
  [`${D}/payables/[id]/page.tsx`]: [
    ...noCu("payable"),
    { tim: `const canEdit = user && [`, thay: `const canEdit = user && !laIdCu(payable.id) && [` },
    { tim: `const canDelete = user && user.role`, thay: `const canDelete = user && !laIdCu(payable.id) && user.role` },
  ],
}

/** `rel` tính từ nguon/src. Không có trong bảng → trả nguyên. */
export function vaMa(rel: string, ma: string): string {
  const ds = VA[rel]
  if (!ds) return ma
  let ra = ma
  for (const { tim, thay, so = 1 } of ds) {
    const n = ra.split(tim).length - 1
    if (n !== so) throw new Error(`va-nguon: ${rel} — chỗ vá "${tim.trim().slice(0, 80)}" có ${n} lần, cần ${so}. Nguồn nppsale đã đổi: sửa lại portal/va-nguon.ts.`)
    ra = ra.split(tim).join(thay)
  }
  const dau = ra.match(/^\s*"use client";?[^\n]*\n/)?.[0] ?? ""
  return dau + NHAP + ra.slice(dau.length)
}

export function vaNguon(nguon: string): Plugin {
  return {
    name: "npp-va-nguon",
    enforce: "pre",
    transform(ma, id) {
      const tep = id.split("?")[0]
      if (!tep.startsWith(nguon + path.sep)) return null
      const rel = path.relative(nguon, tep).split(path.sep).join("/")
      return VA[rel] ? { code: vaMa(rel, ma), map: null } : null
    },
  }
}
