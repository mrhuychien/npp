/**
 * [Portal Frappe] Bọc luật nút của phiếu trả: phiếu TRƯỚC NGÀY CHUYỂN SỔ chỉ để xem (khung/chung-tu-cu.ts) — không Hoàn thành / Huỷ / Sửa. Màn chi tiết, xem
 * nhanh và ngăn điện thoại đều hỏi hai hàm này.
 */
import {
  duongSuaPhieuTra as duongSuaGoc, hanhDongPhieuTra as hanhDongGoc, type HanhDongPhieuTra, type PhieuTraXet,
} from "@goc/lib/returns/loai-phieu"
import { CAU_CHUNG_TU_CU, laIdCu } from "@khung/chung-tu-cu"

export * from "@goc/lib/returns/loai-phieu"

export function hanhDongPhieuTra(r: PhieuTraXet & { id?: string }, soDong?: number): HanhDongPhieuTra {
  if (laIdCu(r.id)) return { hoanThanh: false, huy: false, sua: false, lyDo: CAU_CHUNG_TU_CU }
  return hanhDongGoc(r, soDong)
}

export function duongSuaPhieuTra(r: PhieuTraXet & { id: string }): { href: string; nhan: string } | null {
  return laIdCu(r.id) ? null : duongSuaGoc(r)
}
