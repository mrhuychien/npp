/** Bọc trang của nppsale: truyền props `params` / `searchParams` như Next App Router, Suspense theo loading.tsx gần nhất; chứng từ cũ chỉ để xem. */
import { Suspense, type ComponentType, type ReactNode } from "react"
import { useParams, usePathname, useSearchParams } from "./next/navigation"
import { dangXemChungTuCu, loiGhiChungTuCu } from "./chung-tu-cu"
import { DaiChungTuCu, ManChungTuCu } from "./chung-tu-cu-man"

export function Trang({ C, cho }: { C: ComponentType<any>; cho?: ReactNode }) {
  const params = useParams()
  const sp = useSearchParams()
  const duong = usePathname()
  const searchParams: Record<string, string | string[]> = {}
  for (const k of new Set(sp.keys())) {
    const ds = sp.getAll(k)
    searchParams[k] = ds.length > 1 ? ds : ds[0]
  }
  const loi = loiGhiChungTuCu(`${duong}?${sp.toString()}`)
  if (loi) return <ManChungTuCu loi={loi} />
  return (
    <Suspense fallback={cho ?? null}>
      {dangXemChungTuCu(duong) && <DaiChungTuCu />}
      <C params={params} searchParams={searchParams} />
    </Suspense>
  )
}
