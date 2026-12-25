/** Dải nhắc trên màn xem chứng từ cũ + màn thay cho lối sửa của nó (xem chung-tu-cu.ts). */
import { Archive } from "lucide-react"
import Link from "./next/link"
import { CAU_CHUNG_TU_CU, type LoiGhiCu } from "./chung-tu-cu"

export function DaiChungTuCu() {
  return (
    <div role="note" data-testid="chung-tu-cu"
      className="no-print mb-3 max-lg:mb-7 flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-sm font-semibold text-amber-900 print:hidden">
      <Archive className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <span>{CAU_CHUNG_TU_CU}</span>
    </div>
  )
}

export function ManChungTuCu({ loi }: { loi: LoiGhiCu }) {
  return (
    <div data-testid="chung-tu-cu-khoa" className="mx-auto grid max-w-md gap-4 px-4 py-16 text-center">
      <Archive className="mx-auto h-10 w-10 text-amber-700" aria-hidden />
      <h1 className="text-lg font-bold text-foreground">Chứng từ này chỉ để xem</h1>
      <p className="text-sm text-muted-foreground">
        {CAU_CHUNG_TU_CU}
        {loi.traKhongGan && " Khách trả hàng đã mua ở hoá đơn này thì lập phiếu trả không gắn hoá đơn."}
      </p>
      <div className="grid gap-2">
        <Link href={loi.xem} replace className="grid h-11 place-items-center rounded-xl bg-primary text-sm font-semibold text-primary-foreground">
          Xem chứng từ
        </Link>
        {loi.traKhongGan && (
          <Link href={loi.traKhongGan} replace className="grid h-11 place-items-center rounded-xl border bg-card text-sm font-semibold text-foreground">
            Lập phiếu trả không gắn hoá đơn
          </Link>
        )}
      </div>
    </div>
  )
}
