# Ornakuy Poster Bot

Mengambil pesanan dari channel Discord (kode + foto depan + foto belakang), membuat poster chrome dengan OpenAI, menyimpannya di repo, menampilkannya di dashboard, dan mengirim posternya kembali ke Discord.

## Format pesan di Discord
Satu pesan berisi:
- kode 6 karakter, misalnya `F3E7D7`
- 2 gambar: **gambar pertama = depan**, **gambar kedua = belakang**

## Secrets (Settings → Secrets and variables → Actions → Secrets)
| Nama | Isi |
|---|---|
| `DISCORD_BOT_TOKEN` | token bot Discord |
| `DISCORD_CHANNEL_ID` | ID channel sumber (mis. #side-job-avatar) |
| `OPENAI_API_KEY` | API key OpenAI |
| `DISCORD_RESULT_CHANNEL_ID` | (opsional) channel tujuan poster |

## Variables opsional (tab Variables)
| Nama | Default | Keterangan |
|---|---|---|
| `IMAGE_QUALITY` | `high` | `low` / `medium` / `high` |
| `TEXT_MODE` | `script` | `script` = kode ditempel script (selalu benar), `ai` = kode ditulis AI |
| `MAX_PER_RUN` | `3` | batas poster per sekali jalan |
| `POST_BACK` | `true` | kirim poster ke Discord |
| `IMAGE_MODEL` | `gpt-image-2` | model gambar OpenAI |

## Tes manual
Tab **Actions → Generate poster dari Discord → Run workflow**. Isi `only_code` untuk mengetes satu kode tertentu.

Jalan pertama hanya memproses 1 pesanan terbaru supaya saldo aman.

Font: Inter Display (SIL Open Font License).

## 🤖 Auto Post TikTok via VSPhone
Tab **🤖 Auto Post** di dashboard: pilih video (folder Drive *Konten Roblox* atau upload baru ≤35 MB), caption, HP, lalu **Kirim sekarang** atau **Jadwalkan** (WIB).

Alur: dashboard → Apps Script (simpan job, picu workflow) → GitHub Actions `vsphone-post.yml` → VSPhone API (upload ke `/DCIM/Camera`, media scan, buka TikTok lewat *Share → Video*, Next, caption, Post) → status + 3 screenshot bukti ke Drive folder **VSPhone Bukti** → tampil di dashboard.

- **Secrets** (Settings → Secrets → Actions): `VSPHONE_AK`, `VSPHONE_SK`, `APPS_SCRIPT_URL`, `APPS_SCRIPT_PIN`. Tidak pernah dikirim ke browser.
- **Tambah HP**: tab Auto Post → ＋ Tambah HP (padCode dari VSPhone) → isi label/@akun → 💾 Simpan. Paket TikTok (Asia `trill` / global `musically`) dideteksi otomatis.
- **Dry run**: centang *Dry run* → semua langkah jalan kecuali tombol Post. Tes cepat 1 HP: Actions → *VSPhone - tes posting 1 HP*.
- **Jadwal**: cron `vsphone-post.yml` tiap 15 menit mengecek job jatuh tempo (bisa mundur 5–20 menit).
- **Anti-ban**: jeda acak antar HP (default 3–15 menit), spintax `{a|b}` + acak urutan hashtag per akun, retry maks 2x lalu lanjut HP berikutnya.
- Kode Apps Script tambahan: `vsphone/apps-script-tambahan.gs` (sudah terpasang di project *Ornakuy Poster*).

## 🤖 Auto Generate poster (ChatGPT web, Tampermonkey)
1. Pasang ekstensi **Tampermonkey** di Chrome.
2. Buka https://raw.githubusercontent.com/afriyoe/ornakuy-poster-bot/main/tampermonkey/ornakuy-autogen.user.js → **Install**.
3. Buka https://chatgpt.com (login akun generate) → panel **🤖 ORNA Auto Generate** muncul di kanan bawah → klik ⚙ isi PIN dashboard (opsional: link Project ChatGPT) → centang **aktif**.
4. Biarkan tab itu terbuka. Tiap 3 menit script cek pesanan baru dari Discord, kirim lembar A/B/C + prompt ke ChatGPT, tunggu gambar, lalu upload ke Drive *Hasil generate*. Kena batas gambar → jeda 1 jam otomatis. Pesanan yang gagal 2x dilewati.
