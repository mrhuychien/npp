"use client"

/**
 * [Portal Frappe] Bọc `NewTabLink` (thẻ `<a>` thường, không qua `Link` của khung): lối ghi lên chứng từ trước ngày chuyển sổ thì ẩn hẳn, liên kết xem trong POS
 * sang màn xem (khung/chung-tu-cu.ts).
 */
import type { ComponentProps } from "react"
import { NewTabLink as NewTabLinkGoc } from "@goc/components/ui/new-tab-link"
import { loiGhiChungTuCu } from "@khung/chung-tu-cu"

export * from "@goc/components/ui/new-tab-link"

export function NewTabLink(p: ComponentProps<typeof NewTabLinkGoc>) {
  const cu = loiGhiChungTuCu(p.href)
  if (cu?.an) return null
  return <NewTabLinkGoc {...p} href={cu?.xem ?? p.href} />
}
