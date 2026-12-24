/**
 * `crypto.randomUUID` cho trình duyệt không có nó: iPhone dưới iOS 15.4, máy Android cũ, và trang mở bằng HTTP. nppsale thiếu hàm này thì
 * tự ghép chuỗi "giờ-ngẫu nhiên" làm mã chống gửi trùng — không phải uuid, máy chủ trả 22P02 và đơn không gửi được.
 */
export function caiMaUuid(c: Crypto | undefined = globalThis.crypto) {
  if (!c || typeof c.randomUUID === "function" || typeof c.getRandomValues !== "function") return
  Object.defineProperty(c, "randomUUID", {
    configurable: true,
    value: () => {
      const b = c.getRandomValues(new Uint8Array(16))
      b[6] = (b[6] & 0x0f) | 0x40
      b[8] = (b[8] & 0x3f) | 0x80
      const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("")
      return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
    },
  })
}
