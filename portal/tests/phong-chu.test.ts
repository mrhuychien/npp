/** Font tự lưu: vỏ trang không gọi ra Google, @font-face trỏ đúng tệp có thật trong mã nppsale ghim, biến --font-manrope có giá trị. */
import fs from "node:fs"
import path from "node:path"
import { expect, it } from "vitest"

const goc = path.resolve(__dirname, "..")
it("Manrope tự lưu", () => {
  const vo = fs.readFileSync(path.join(goc, "../nppsale/www/nppsale/index.html"), "utf8")
  expect(vo).not.toMatch(/fonts\.(googleapis|gstatic)\.com/)
  const tepCss = path.join(goc, "src/khung/phong-chu.css")
  const css = fs.readFileSync(tepCss, "utf8")
  const url = /url\("([^"]+)"\)/.exec(css)![1]
  expect(fs.readFileSync(path.resolve(path.dirname(tepCss), url)).subarray(0, 4).toString()).toBe("wOF2")
  expect(css).toMatch(/--font-manrope:\s*"Manrope"/)
  expect(fs.readFileSync(path.join(goc, "src/khung/main.tsx"), "utf8")).toContain('import "./phong-chu.css"')
})
