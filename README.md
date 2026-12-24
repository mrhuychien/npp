# nppsale — app ERPNext v16 cho nhà phân phối (chuyển từ npp.sale)

App Frappe độc lập, cài lên bench ERPNext `version-16`, mỗi nhà phân phối một site. Toàn bộ giao diện là SPA chạy ngoài Desk ở
tiền tố `/nppsale/`; mọi thao tác tiền / kho / trạng thái đi qua whitelisted method Python.

- Bản bàn bạc và quyết định đã chốt: `docs/chuyen-doi/00_ban_bac_chot.md`
- Kết quả PoC P0 (đo thật trên bench v16 ngày 05/11, soát và đo lại 06/11 và 10/11/2026): `docs/chuyen-doi/poc/00_ket_qua_poc.md`; nguyên văn máy in ra: `docs/chuyen-doi/poc/01_bang_chung.md`
- Blueprint (duyệt từng tệp): `docs/chuyen-doi/blueprint/`
- Khảo sát nppsale (màn hình, dữ liệu, nghiệp vụ, kiểm chứng ERPNext): `docs/chuyen-doi/khao-sat/`

## Cài

```bash
bench get-app https://github.com/mrhuychien/npp
bench --site <site> install-app nppsale
bench --site <site> execute nppsale.thiet_lap.site_moi.dung --kwargs "{'ten_cong_ty': 'NPP …', 'viet_tat': 'NPP'}"
bench build --app nppsale
```

Chuyển sổ từ npp.sale, ngày cắt, tên miền cũ, sao lưu / khôi phục: `docs/chuyen-doi/cat_chuyen.md`.

Máy chủ cần gì, lệnh cho chạy thật (nginx, supervisor, HTTPS): mục 0 của tài liệu ấy. Cài từ GitHub đã diễn tập 24/12/2026: bench tự đặt thư mục
`apps/nppsale` theo `name` trong `pyproject.toml` dù repo tên `npp`, và tự dựng giao diện.

## Thư mục

| | |
|---|---|
| `nppsale/hooks.py` | route vỏ SPA `/nppsale/<path>` → `www/nppsale`, `page_renderer` cho `sw.js` / manifest |
| `nppsale/portal/` | phục vụ tệp portal không cache (`tinh.py`) |
| `nppsale/www/nppsale/` | vỏ SPA (`no_cache = 1`) |
| `nppsale/public/portal/` | `sw.js`, `manifest.webmanifest` (kèm `app/` do Vite build ra) |
| `nppsale/poc/` | script dựng site thử (`setup.py`) và mười điểm đo (`do.py`) — **không** chạy trên site thật |
| `nppsale/npp_*/` | DocType theo mô-đun, sinh từ blueprint 02 bằng `tools/dung_doctype.py` |
| `nppsale/cong/` | cổng dữ liệu: nhận câu hỏi kiểu PostgREST của portal, RLS theo vai (`cong/bang/`) |
| `nppsale/rpc/`, `nppsale/luat/`, `nppsale/su_kien/` | thao tác tiền / kho / trạng thái · luật thuần không đụng DB · sự kiện chứng từ |
| `nppsale/thiet_lap/`, `nppsale/patches/` | dựng site, trường tuỳ biến, chỉ mục · bản vá khi nâng cấp |
| `nppsale/chuyen_doi/` | xuất sổ cũ, rà, nhập, đối chiếu, ảnh |
| `portal/` | mã giao diện (Vite + React) |
| `trien_khai/` | sao lưu máy chủ |
