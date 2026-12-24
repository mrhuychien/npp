#!/usr/bin/env bash
# Sao lưu một site NPP Sale: bench backup (CSDL + tệp + site_config) → thử khôi phục (tuỳ chọn) → mã hoá age → đẩy ra ngoài máy bằng rclone → ghi kết quả
# vào DocType "NPP Sao Luu". Chạy bằng cron của người dùng cài bench, ví dụ 02:00 mỗi ngày:
#   0 2 * * * /home/frappe/frappe-bench/apps/nppsale/trien_khai/sao_luu.sh /home/frappe/npp-sao-luu.env >> /home/frappe/npp-sao-luu.log 2>&1
#
# Tệp cấu hình (chmod 600; KHÔNG để trong repo, KHÔNG gửi qua chat):
#   BENCH=/home/frappe/frappe-bench        thư mục bench
#   SITE=npp.example.vn                    site
#   AGE_NHAN=age1…                         khoá CÔNG KHAI age (khoá riêng cất ngoài máy chủ — thiếu nó là không mở được bản sao)
#   RCLONE_DICH=gdrive:npp-backup/npp      nơi lưu rclone (rclone config làm sẵn trên máy chủ)
#   GIU_NGAY=30                            xoá bản cũ hơn N ngày ở nơi lưu (0 = không xoá)
#   SITE_THU=thu-khoi-phuc.local           (tuỳ chọn) site trống dùng để khôi phục thử — dữ liệu của nó bị GHI ĐÈ mỗi lượt
#   LOAI=hang_ngay                         hang_ngay | tay | truoc_nang_cap
set -Eeuo pipefail
umask 077
CAU_HINH="${1:?Thiếu đường dẫn tệp cấu hình}"
# shellcheck disable=SC1090
source "$CAU_HINH"
: "${BENCH:?}" "${SITE:?}" "${AGE_NHAN:?}" "${RCLONE_DICH:?}"
GIU_NGAY="${GIU_NGAY:-30}"; LOAI="${LOAI:-hang_ngay}"; SITE_THU="${SITE_THU:-}"
if [[ -n "$SITE_THU" && "$SITE_THU" == "$SITE" ]]; then echo "SITE_THU trùng SITE — dừng, khôi phục thử sẽ ghi đè site thật"; exit 2; fi
cd "$BENCH"
exec 9>"/tmp/npp-sao-luu-$SITE.khoa"; flock -n 9 || { echo "Đang có lượt sao lưu khác"; exit 3; }

ghi() { # ghi <json kwargs>
	bench --site "$SITE" execute nppsale.lich.sao_luu.ghi_ket_qua --kwargs "$1" | tail -1 | tr -d '"'
}
TAM="$(mktemp -d)"; LUOT=""; BUOC="mở lượt"
xong() { rm -rf "$TAM"; }
hong() {
	local ma=$?
	trap - ERR
	echo "HỎNG ở bước: $BUOC (mã $ma)"
	[[ -n "$LUOT" ]] && ghi "{\"ket_qua\": \"that_bai\", \"luot\": \"$LUOT\", \"loi\": \"Hỏng ở bước: $BUOC (mã $ma)\"}" || true
	exit 1
}
trap hong ERR; trap xong EXIT

LUOT="$(ghi "{\"loai\": \"$LOAI\"}")"
BUOC="bench backup"
bench --site "$SITE" backup --with-files --backup-path "$TAM/ban"
CSDL="$(ls "$TAM"/ban/*-database.sql.gz)"; TEP="$(ls "$TAM"/ban/*-files.tar | grep -v private)"; TEP_RIENG="$(ls "$TAM"/ban/*-private-files.tar)"
CAU="$(ls "$TAM"/ban/*-site_config_backup.json)"
gzip -t "$CSDL"

THU="chua"
if [[ -n "$SITE_THU" ]]; then
	BUOC="khôi phục thử"
	bench --site "$SITE_THU" --force restore "$CSDL" ${MARIADB_ROOT_FILE:+--db-root-password "$(cat "$MARIADB_ROOT_FILE")"}
	bench --site "$SITE_THU" execute nppsale.lich.sao_luu.dem_kiem > "$TAM/thu"
	bench --site "$SITE" execute nppsale.lich.sao_luu.dem_kiem > "$TAM/that"
	# sổ thật có thể thêm chứng từ trong lúc chạy: bản khôi phục phải có dữ liệu và không nhiều hơn sổ thật
	python3 - "$TAM/thu" "$TAM/that" <<'PY'
import json, sys
a, b = (json.loads(open(p).read().strip().splitlines()[-1]) for p in sys.argv[1:3])
if not a or any(a[k] > b.get(k, 0) for k in a) or (sum(b.values()) and not sum(a.values())):
	sys.exit(f"bản khôi phục lệch: {a} / {b}")
PY
	THU="dat"
fi

BUOC="mã hoá"
for t in "$CSDL" "$TEP" "$TEP_RIENG" "$CAU"; do age -r "$AGE_NHAN" -o "$t.age" "$t"; rm -f "$t"; done
BUOC="đẩy ra ngoài máy"
rclone copy "$TAM/ban" "$RCLONE_DICH" --include '*.age'
rclone check "$TAM/ban" "$RCLONE_DICH" --include '*.age' --one-way
if [[ "$GIU_NGAY" -gt 0 ]]; then BUOC="xoá bản cũ"; rclone delete "$RCLONE_DICH" --include '*.age' --min-age "${GIU_NGAY}d"; fi
MB="$(du -cm "$TAM"/ban/*.age | tail -1 | cut -f1)"
BUOC="ghi kết quả"
ghi "{\"ket_qua\": \"thanh_cong\", \"luot\": \"$LUOT\", \"tep_csdl\": \"$(basename "$CSDL").age\", \"tep_files\": \"$(basename "$TEP").age, $(basename "$TEP_RIENG").age\", \"co_site_config\": 1, \"ma_hoa\": 1, \"kich_thuoc_mb\": $MB, \"dich\": \"$RCLONE_DICH\", \"thu_khoi_phuc\": \"$THU\"}" >/dev/null
echo "Xong: $RCLONE_DICH ($MB MB, thử khôi phục: $THU)"
