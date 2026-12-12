"""Otomasi posting TikTok di 1 cloud phone VSPhone.

Alur:
  1. uploadFileV3 → video masuk ke /sdcard/DCIM/Camera/
  2. media scan → video muncul di galeri
  3. buka TikTok langsung ke editor lewat "Bagikan" (intent SEND), cadangan: tombol + → Unggah
  4. Berikutnya → isi caption → Posting (dilewati kalau dry run)
Tombol dicari lewat uiautomator dump (teks / content-desc / resource-id), bukan koordinat tetap.
Screenshot disimpan di folder `out` setiap langkah penting.
"""
import io
import os
import random
import re
import time
import urllib.parse

import requests

from client import VSPhone, VSPhoneError

PKGS = ["com.ss.android.ugc.trill", "com.zhiliaoapp.musically"]  # TikTok Asia / global
PKG = os.environ.get("TIKTOK_PKG", "")
DCIM = "/sdcard/DCIM/Camera/"

# Kata kunci tombol (Bahasa Indonesia + English sebagai cadangan)
T_CREATE = ["Create", "Buat", "Cipta", "Posting video", "Record video"]
T_UPLOAD = ["Upload", "Unggah", "Muat naik", "Gallery", "Galeri"]
T_NEXT = ["Next", "Berikutnya", "Selanjutnya", "Seterusnya", "Teruskan"]
T_POST = ["Post", "Posting", "Siarkan", "Hantar", "Post now", "Unggah sekarang"]
T_CAPTION_HINT = ["Tambahkan deskripsi", "Tambah penerangan", "Tambahkan keterangan", "penerangan", "Jelaskan", "deskripsi", "Add description", "Describe", "caption"]
# Popup umum yang aman ditutup / disetujui
T_POPUP = ["Izinkan", "IZINKAN", "Allow", "ALLOW", "Saat aplikasi digunakan", "While using the app",
           "Tidak sekarang", "Not now", "SEMASA MENGGUNAKAN APL", "Semasa menggunakan apl", "Benarkan", "BENARKAN", "Bukan sekarang", "Langkau", "Faham", "Lain kali", "Nanti", "Later", "Lewati", "Skip",
           "Mengerti", "Oke", "OK", "Got it", "Tolak", "Decline", "Jangan benarkan", "Jangan izinkan", "Don't allow", "Do not allow", "Batalkan pembaruan"]  # JANGAN "Close": itu tombol X editor
# Scrolling otomatis (saat HP kosong)
T_SEARCH = ["Search", "Cari", "Telusuri", "Carian", "Penelusuran", "Pencarian"]
T_LIKED = ["Unlike", "Liked", "Batal suka", "Batalkan suka", "Disukai", "Tidak suka lagi", "Nyahsuka"]
T_LIKE = ["Like", "Suka", "Sukai", "Menyukai"]
# Tarik data Promosi (akun utama)
T_PROMO = ["Promosi", "Promote", "Promosikan"]
T_TOOLS = ["Alat kreator", "Creator tools", "Alat bisnis", "Business tools", "Rangkaian bisnis", "Business suite", "TikTok Studio", "Alat pembuat"]
T_ORDERS = ["Riwayat pesanan", "Order history", "Semua pesanan", "All orders"]
T_MORE = ["Lihat lainnya", "Lihat semua", "Muat lebih banyak", "See more", "View all", "Load more"]
PROMO_WORDS = re.compile(r"biaya\s*iklan|riwayat\s*pesanan|tayangan\s*video|promosikan\s*lagi|order\s*history|ad\s*spend", re.I)


class StepError(Exception):
    pass


BT = "/data/local/tmp/orna_bt"  # waktu terakhir bot menyentuh HP (detik epoch)
ACT = ('up=$(cut -d. -f1 /proc/uptime); l=$(dumpsys power | grep -m1 mLastUserActivityTime | sed "s/.*=//;s/[^0-9].*//"); '
       f'n=$(date +%s); b=$(cat {BT} 2>/dev/null || echo 0); a=$((n - up + ${{l:-0}} / 1000))')


class HpDipakai(Exception):
    """HP sedang dibuka/disentuh orang → jangan diganggu, minta ditutup dulu."""


class Node:
    __slots__ = ("text", "rid", "cls", "desc", "clickable", "x1", "y1", "x2", "y2")

    def __init__(self, text, rid, cls, desc, clickable, bounds):
        self.text, self.rid, self.cls, self.desc = text, rid, cls, desc
        self.clickable = clickable == "true"
        m = re.findall(r"\d+", bounds)
        self.x1, self.y1, self.x2, self.y2 = (int(v) for v in m[:4]) if len(m) >= 4 else (0, 0, 0, 0)

    @property
    def center(self):
        return (self.x1 + self.x2) // 2, (self.y1 + self.y2) // 2

    def label(self):
        return self.text or self.desc or self.rid.split("/")[-1]


# Satu baris per node: text|resource-id|class|content-desc|clickable|bounds
DUMP_CMD = (
    "rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml >/dev/null 2>&1; "
    "grep -o '<node [^>]*' /sdcard/ui.xml | sed -E "
    "'s/.* text=\"([^\"]*)\" resource-id=\"([^\"]*)\" class=\"([^\"]*)\".* content-desc=\"([^\"]*)\".* clickable=\"([^\"]*)\".* bounds=\"([^\"]*)\".*/\\1|\\2|\\3|\\4|\\5|\\6/' "
    # buang node kosong yang tidak bisa diklik + persingkat id/class (output asyncCmd terbatas)
    "| grep -v -E '^\\|[^|]*\\|[^|]*\\|\\|false\\|' | sed -E 's/[a-z.]+:id\\///; s/\\|android\\.(widget|view)\\./|/'"
)


def drive_direct(url):
    """Ubah link share Google Drive jadi link unduh langsung."""
    m = re.search(r"/d/([\w-]{20,})", url) or re.search(r"[?&]id=([\w-]{20,})", url)
    if "drive.google.com" in url and m:
        return f"https://drive.usercontent.google.com/download?id={m.group(1)}&export=download&confirm=t"
    return url


class TikTokPoster:
    def __init__(self, vs: VSPhone, pad, out_dir="out", log=print):
        self.vs, self.pad, self.out, self.log = vs, pad, out_dir, log
        self.shots = []
        self.guard_since = None
        self.on_status = lambda status: None
        os.makedirs(out_dir, exist_ok=True)
        size = self.sh("wm size")
        m = re.search(r"Override size: (\d+)x(\d+)", size) or re.search(r"(\d+)x(\d+)", size)
        self.w, self.h = (int(m.group(1)), int(m.group(2))) if m else (720, 1280)
        global PKG
        if not PKG or True:
            pk = self.sh("pm list packages | grep -E 'musically|ugc.trill'")
            found = [x for x in PKGS if x in pk]
            if not found:
                raise StepError("TikTok tidak terpasang di HP ini")
            PKG = found[0]
        self.log(f"   TikTok: {PKG}")

    # ---------- dasar ----------
    def sh(self, cmd, timeout=120):
        if re.search(r"\binput (tap|keyevent|swipe|text)", cmd):
            # sentuhan bot dicatat di HP (supaya tidak dianggap orang); saat posting, kalau ada orang menyentuh → bot mengalah
            if self.guard_since:
                cmd = (f"{ACT}; if [ $a -gt $((b+15)) ] && [ $a -gt {self.guard_since} ]; then echo ORNA_HUMAN $((n-a)); "
                       f"else {cmd}; date +%s > {BT}; fi")
            else:
                cmd = f"{cmd}; date +%s > {BT}"
        out = self.vs.shell(self.pad, cmd, timeout)
        if "ORNA_HUMAN" in (out or ""):
            raise HpDipakai("HP dipakai orang saat bot sedang posting — bot berhenti & posting ditunda otomatis")
        return out

    def guard(self):
        self.sh("input keyevent 0")  # cek: ada orang yang memakai HP sejak bot mulai?

    def shot(self, name):
        try:
            url = self.vs.screenshot_url(self.pad)
            p = os.path.join(self.out, f"{len(self.shots) + 1:02d}_{name}.jpg")
            with open(p, "wb") as f:
                f.write(requests.get(url, timeout=60).content)
            self.shots.append(p)
            return p
        except Exception as e:
            self.log(f"   (screenshot {name} gagal: {e})")

    def dump(self, tries=4):
        for i in range(tries):
            # output perintah dibatasi ± 2 KB → simpan ke file lalu baca per potongan
            size_out = self.sh("(" + DUMP_CMD + ") > /sdcard/ui.txt; wc -c < /sdcard/ui.txt")
            try:
                size = int(size_out.strip().split()[-1])
            except Exception:
                size = 0
            out, pos = "", 0
            while pos < size and pos < 40000:
                chunk = self.sh(f"tail -c +{pos + 1} /sdcard/ui.txt | head -c 1500")
                if not chunk:
                    break
                out += chunk
                pos += 1500
            self.log(f"   (dump {size} byte, {out.count(chr(10))} baris)")
            nodes = []
            for line in out.splitlines():
                parts = line.split("|")
                if len(parts) == 6:
                    nodes.append(Node(*parts))
            if nodes:
                return nodes
            time.sleep(2)  # layar sedang animasi (video jalan) → coba lagi
        return []

    def save_dump(self, nodes, name):
        p = os.path.join(self.out, f"ui_{len(self.shots):02d}_{name}.txt")
        with open(p, "w", encoding="utf-8") as f:
            for n in nodes:
                f.write(f"{n.label()!r:40} id={n.rid} cls={n.cls.split('.')[-1]} click={n.clickable} [{n.x1},{n.y1},{n.x2},{n.y2}]\n")

    def red_button(self, y_from=0.8):
        """Cari tombol merah TikTok (Next / Post, #FE2C55) di screenshot bagian bawah layar → titik tengahnya.
        Dipakai saat layar tidak terbaca (video diputar) supaya tidak menebak posisi tetap — tata letak tiap HP bisa beda."""
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(requests.get(self.vs.screenshot_url(self.pad), timeout=60).content)).convert("RGB")
        except Exception as e:
            self.log(f"   (cek warna tombol gagal: {e})")
            return None
        W, H = img.size
        small = img.resize((max(1, W // 4), max(1, H // 4)))
        w, h = small.size
        px = small.load()
        red = lambda c: c[0] > 200 and c[1] < 110 and c[2] < 150 and c[0] - c[1] > 120
        rows = []  # baris yang punya potongan merah RAPAT selebar ≥25% layar (tombol), bukan bintik merah gambar/iklan
        for y in range(int(h * y_from), h):
            best, run, start, bs = 0, 0, 0, 0
            for x in range(w):
                if red(px[x, y]):
                    if run == 0:
                        start = x
                    run += 1
                    if run > best:
                        best, bs = run, start
                else:
                    run = 0
            if best >= w * 0.25:
                rows.append((y, bs, bs + best))
        if len(rows) < max(3, h * 0.025):
            return None
        mid = rows[len(rows) // 2]
        cx, cy = (mid[1] + mid[2]) / 2 / w * self.w, (rows[0][0] + rows[-1][0]) / 2 / h * self.h
        self.log(f"   tombol merah terlihat di ({int(cx)},{int(cy)})")
        return cx, cy

    def tap(self, x, y):
        self.sh(f"input tap {int(x)} {int(y)}")
        time.sleep(1.5)

    def tap_node(self, n):
        self.log(f"   tap: {n.label()}")
        self.tap(*n.center)

    @staticmethod
    def find(nodes, words, exact=False, cls=None):
        """Cari node berdasarkan teks/content-desc (urutan words = prioritas)."""
        for w in words:
            wl = w.lower()
            for n in nodes:
                if cls and cls not in n.cls:
                    continue
                for v in (n.text, n.desc):
                    v = v.strip().lower()
                    if v and (v == wl if exact else (v == wl or v.startswith(wl))):
                        return n
        return None

    def dismiss_popups(self, nodes, avoid=()):
        if re.search(r"unposted|keep editing|lanjutkan mengedit|belum diposting|draf.*sebelumnya", self.page_text(nodes), re.I):
            c = self.find(nodes, ["Cancel", "Batal", "Batalkan", "Discard", "Buang"], exact=True)
            if c:  # draf dari percobaan sebelumnya menutupi layar → buang, mulai dari bahan baru
                self.log(f"   dialog draf lama → {c.label()}")
                self.tap_node(c)
                return True
        perm = next((x for x in nodes if "permission_allow" in x.rid and "deny" not in x.rid), None)
        if perm:  # dialog izin Android (bahasa apa pun)
            self.log(f"   izin → {perm.label()}")
            self.tap_node(perm)
            return True
        n = self.find(nodes, T_POPUP, exact=True)
        if n and n.label() not in avoid:
            self.log(f"   popup → {n.label()}")
            self.tap_node(n)
            return True
        return False

    def wait_and_tap(self, words, name, timeout=40, exact=True, avoid_popup=(), bottom_half=False):
        end = time.time() + timeout
        last = []
        while time.time() < end:
            nodes = self.dump()
            last = nodes
            cand = [n for n in nodes if not bottom_half or n.y1 > self.h * 0.5]
            n = self.find(cand, words, exact=exact)
            if n:
                self.tap_node(n)
                return n
            if not self.dismiss_popups(nodes, avoid_popup):
                time.sleep(2)
        self.save_dump(last, name)
        self.shot(f"gagal_{name}")
        raise StepError(f"Tombol '{words[0]}' tidak ditemukan ({name})")

    # ---------- langkah ----------
    def find_file(self, name):
        """Cari file di DCIM berdasarkan nama dasar (VSPhone bisa mengganti ekstensi / menambah (1))."""
        base = os.path.splitext(name)[0]
        out = self.sh(f"cd {DCIM} 2>/dev/null && ls -l | grep -F '{base}'")
        best = None
        for line in out.splitlines():
            parts = line.split()
            if len(parts) < 6 or not parts[4].isdigit() or int(parts[4]) <= 0:
                continue
            fn = line[line.index(base):].strip()
            if "(" not in fn:
                return DCIM + fn
            best = best or DCIM + fn
        return best

    def upload_video(self, url, file_name, quiet=False):
        url = drive_direct(url)
        if not quiet:
            self.log("1. Upload ke HP…")
        # bersihkan file lama bot (>1 hari) & duplikat "(1)" supaya memori HP tidak penuh
        self.sh(f"find {DCIM} -name 'orna_*' -mtime +1 -delete 2>/dev/null; rm -f {DCIM}orna_*'('*')'* 2>/dev/null")
        self.vs.upload_url([self.pad], url, file_name, "/DCIM/Camera/")
        path, last = None, -1
        for _ in range(150):  # ≤ 12,5 menit; tunggu file muncul & ukurannya stabil
            time.sleep(5)
            f = self.find_file(file_name)
            if f:
                size = self.sh(f"stat -c %s '{f}' 2>/dev/null").strip()
                if size and size == last:
                    path = f
                    break
                last = size
        if not path:
            raise StepError(f"File {file_name} tidak masuk ke HP")
        if not quiet:
            self.log(f"   file: {path}")
        self.sh(f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d 'file://{path}' >/dev/null")
        time.sleep(2)
        return path

    def focus(self):
        out = self.sh("dumpsys window | grep -E 'mCurrentFocus|mFocusedApp' | head -2")
        return out

    def tiktok_on_top(self):
        return PKG in self.focus()

    def launch_tiktok(self):
        for i in range(3):
            if "com.android.vending" in self.focus():  # jendela Play Store (minta update) menutupi TikTok
                self.log("   tutup jendela Play Store")
                self.sh("am force-stop com.android.vending; input keyevent 4")
                time.sleep(2)
            self.sh(f"input keyevent 3; am start -n $(cmd package resolve-activity --brief {PKG} | tail -1) >/dev/null 2>&1 "
                    f"|| monkey -p {PKG} -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1")
            for _ in range(6):
                time.sleep(4)
                if self.tiktok_on_top():
                    time.sleep(6)  # tunggu beranda selesai dimuat
                    return True
            self.log(f"   TikTok belum terbuka (coba {i + 1}): {self.focus().strip()[:120]}")
        raise StepError("TikTok tidak mau terbuka")

    HELPER_URL = "https://raw.githubusercontent.com/afriyoe/ornakuy-poster-bot/main/vsphone/sharehelper/orna_share.dex"
    HELPER = "/data/local/tmp/orna_share.dex"

    def ensure_helper(self):
        """Pasang share helper (dex) di HP sekali saja."""
        if "orna_share" in self.sh(f"ls {self.HELPER} 2>/dev/null"):
            return self.HELPER
        self.log("   pasang share helper di HP…")
        self.vs.upload_url([self.pad], self.HELPER_URL + "?t=" + str(int(time.time())), "orna_share.dex", "/Download/")
        for _ in range(40):
            time.sleep(3)
            found = self.sh("ls -t /sdcard/Download/ 2>/dev/null | grep -m1 orna_share").strip()
            if found:
                self.sh(f"cp '/sdcard/Download/{found}' {self.HELPER}; chmod 644 {self.HELPER}; rm -f /sdcard/Download/orna_share*")
                if "orna_share" in self.sh(f"ls {self.HELPER} 2>/dev/null"):
                    return self.HELPER
        raise StepError("Share helper gagal dipasang di HP")

    def check_idle(self, minutes=10):
        """(TIDAK DIPAKAI LAGI: HP khusus bot. Ketikan caption lewat API VSPhone ikut tercatat sebagai 'sentuhan orang'
        sehingga posting sering tertunda padahal tidak ada yang memakai HP.)
        Sentuhan orang (bukan bot) dalam {minutes} menit terakhir → tunda posting (bot mengalah)."""
        out = self.sh(ACT + "; echo ORNA $n $a $b")
        m = re.search(r"ORNA (\d+) (-?\d+) (\d+)", out or "")
        if not m:
            self.log("   (status pemakaian HP tidak terbaca)")
            return
        n, a, b = map(int, m.groups())
        human = a > b + 15  # aktivitas terakhir bukan dari bot
        idle = n - a
        self.log(f"   HP terakhir disentuh orang: {f'{idle // 60} menit {idle % 60} detik lalu' if human else 'tidak ada (sentuhan terakhir dari bot)'}")
        if human and 0 <= idle < minutes * 60:
            raise HpDipakai(f"HP dipakai {idle // 60} menit lalu — posting ditunda otomatis (dicek ulang tiap ±15 menit)")
        self.guard_since = n  # mulai sekarang, sentuhan orang = bot berhenti

    def media_id(self, path, kind="video"):
        out = self.sh(f"content query --uri content://media/external/{kind}/media --projection _id:_data --where \"_data LIKE '%{path.split('/')[-1]}'\"")
        self.log(f"   media: {out.strip()[:120] or '(kosong)'}")
        m = re.search(r"_id=(\d+)", out)
        return m.group(1) if m else None

    def open_editor(self, path):
        self.log("3. Buka TikTok…")
        self.on_status("posting")
        self.sh(f"am force-stop {PKG}; am force-stop com.android.documentsui; am force-stop com.android.vending; input keyevent 3; "
                + "; ".join(f"pm grant {PKG} android.permission.{x} 2>/dev/null" for x in
                            ("READ_MEDIA_VIDEO", "READ_MEDIA_IMAGES", "READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE",
                             "CAMERA", "RECORD_AUDIO", "POST_NOTIFICATIONS")))
        time.sleep(2)
        paths = path if isinstance(path, list) else [path]
        kind = "images" if paths[0].lower().endswith((".jpg", ".jpeg", ".png", ".webp")) else "video"
        mids = [self.media_id(x, kind) for x in paths]
        if all(mids):
            uris = [f"content://media/external/{kind}/media/{m}" for m in mids]
            mime = "image/*" if kind == "images" else "video/*"
            if len(uris) == 1:
                extra = f"-a android.intent.action.SEND --eu android.intent.extra.STREAM '{uris[0]}'"
                share_cmd = f"am start -W {extra} -t '{mime}' --grant-read-uri-permission -p {PKG} 2>&1 | head -5"
            else:  # carousel: `am` tidak bisa kirim daftar Uri → pakai program kecil (share helper)
                helper = self.ensure_helper()
                share_cmd = (f"CLASSPATH={helper} app_process /system/bin ShareHelper {PKG} '{mime}' '{','.join(uris)}' 2>&1 | tail -3")
            out = self.sh(share_cmd)
            self.log(f"   share: {' '.join(out.split())[:160]}")
            time.sleep(10)
            if not self.tiktok_on_top():  # TikTok belum siap (cold start) → buka dulu lalu share ulang
                self.log("   TikTok belum terbuka, buka dulu lalu share ulang")
                try:
                    self.launch_tiktok()
                except StepError:
                    pass
                out = self.sh(share_cmd)
                time.sleep(10)
            if not self.tiktok_on_top():
                self.log(f"   TikTok tidak di depan setelah share: {self.focus().strip()[:120]}")
            nodes = self.dump()
            for _ in range(5):
                share = self.find(nodes, ["Share on TikTok", "Bagikan ke TikTok", "Kongsi ke TikTok", "Kongsi di TikTok"])
                vbtn = self.find(nodes, ["Video", "Photo", "Photos", "Foto", "Post", "Posting"], exact=True)
                if share and vbtn:  # lembar "Share on TikTok" → pilih Video/Photo (bukan Message)
                    self.log(f"   pilih: Share on TikTok → {vbtn.label()}")
                    self.tap_node(vbtn)
                    time.sleep(8)
                elif not self.dismiss_popups(nodes):
                    break
                nodes = self.dump()
            if not nodes:
                self.log("   layar tidak terbaca (video sedang diputar), anggap sudah di editor")
                self.shot("editor")
                self.editor_blind = True
                return
            if self.find(nodes, T_NEXT, exact=True):
                self.log("   masuk editor lewat Bagikan ✓")
                self.shot("editor")
                return
            if len(nodes) < 6 and self.red_button(0.85):  # editor foto terbuka tapi tidak terbaca (bukti HP 4)
                self.log("   editor terbuka (tombol Next merah terlihat di screenshot) ✓")
                self.shot("editor")
                self.editor_blind = True
                return
            self.log("   Bagikan tidak langsung ke editor, pakai jalur tombol +")
            self.save_dump(nodes, "setelah_share")
            self.shot("setelah_share")
            self.sh(f"am force-stop {PKG}")
            time.sleep(2)
        multi = len(paths) > 1
        # Cadangan (dan foto slide di Android 10): buka TikTok → + → Unggah → pilih dari galeri
        self.launch_tiktok()
        if "com.android.vending" in self.focus():  # popup Play Store (update TikTok) → tutup
            self.sh("input keyevent 4"); time.sleep(2)
        try:
            self.wait_and_tap(T_CREATE, "tombol_plus", bottom_half=True, timeout=25)
        except StepError:
            self.log("   tombol + tidak terbaca, tap tengah bawah layar")
            self.tap(self.w / 2, self.h - self.h * 0.035)
        time.sleep(3)
        try:
            self.wait_and_tap(T_UPLOAD, "unggah", timeout=20)
        except StepError:
            self.log("   tombol Upload tidak terbaca, tap ikon galeri kanan bawah (layar kamera)")
            self.tap(self.w * 0.82, self.h * 0.835)
        time.sleep(4)
        nodes = self.dump()
        if multi:  # tab Foto supaya hanya foto yang tampil
            tab = self.find(nodes, ["Foto", "Photos", "Gambar", "Photo"], exact=True)
            if tab:
                self.tap_node(tab); time.sleep(2); nodes = self.dump()
        grid = [n for n in nodes if n.clickable and n.y1 > self.h * 0.15 and (n.x2 - n.x1) < self.w * 0.4
                and (n.y2 - n.y1) > self.h * 0.08]
        if multi:
            tiles = sorted(grid, key=lambda n: (n.y1, n.x1))[:len(paths)]
            if len(tiles) < len(paths):
                self.save_dump(nodes, "galeri_foto"); self.shot("gagal_galeri_foto")
                raise StepError(f"Galeri hanya menampilkan {len(tiles)} foto")
            # foto terbaru = template (dikirim terakhir) → pilih foto lain dulu, template paling akhir (ke-10)
            order = tiles[1:] + tiles[:1]
            for t in order:  # lingkaran pilih ada di pojok kanan atas tiap kotak
                self.tap(t.x2 - (t.x2 - t.x1) * 0.15, t.y1 + (t.y2 - t.y1) * 0.12)
            self.shot("galeri_foto")
            self.wait_and_tap(T_NEXT, "berikutnya_galeri", timeout=20)
            time.sleep(4)
            return
        if not grid:
            self.save_dump(nodes, "galeri")
            self.shot("gagal_galeri")
            raise StepError("Video di galeri tidak ditemukan")
        first = sorted(grid, key=lambda n: (n.y1, n.x1))[0]
        self.log("   pilih video pertama di galeri")
        self.tap_node(first)
        self.shot("galeri")

    def fill_caption(self, caption):
        self.log("5. Isi caption…")
        nodes = self.dump()
        field = self.find(nodes, T_CAPTION_HINT) or next((n for n in nodes if "EditText" in n.cls), None)
        if field:
            self.tap_node(field)
        elif (any(n.text in ("Preview", "Pratonton", "Pratinjau") for n in nodes) or self.find(nodes, T_POST)
              or len(nodes) < 6):
            # halaman posting foto (Android 10): kolom deskripsi tidak muncul di dump → tap posisi
            self.save_dump(nodes, "caption_posisi")
            self.log("   kolom deskripsi tap posisi (halaman foto)")
            self.tap(self.w * 0.45, self.h * 0.36)
        else:
            self.save_dump(nodes, "caption")
            self.shot("gagal_caption")
            raise StepError("Kolom caption tidak ditemukan")
        time.sleep(1)
        self.guard()
        self.vs.input_text(self.pad, caption.rstrip() + " ")  # spasi di akhir menutup saran hashtag
        self.sh(f"date +%s > {BT}")
        time.sleep(3)
        if "mInputShown=true" in self.sh("dumpsys input_method | grep mInputShown"):
            self.sh("input keyevent 4")  # tutup keyboard / saran hashtag
            time.sleep(1.5)
        self.shot("caption")

    def has_file(self, name):
        out = self.sh(f"ls -l '{DCIM}{name}' 2>/dev/null")
        m = re.match(r"-\S+\s+\S+\s+\S+\s+\S+\s+(\d+)", out.strip())
        return bool(m and int(m.group(1)) > 0)

    def ensure_file(self, name, url_fn):
        """Pakai file yang sudah disiapkan (download jam 03:00) kalau ada; kalau belum, upload sekarang."""
        f = self.find_file(name)
        if f:
            self.log(f"   sudah ada di HP: {f.split('/')[-1]}")
            return f
        return self.upload_video(url_fn(), name)

    # ---------- scrolling otomatis: cari kata kunci → tonton, like sebagian, scroll ----------
    def open_search(self, keyword):
        nodes = self.dump()
        self.dismiss_popups(nodes)
        btn = self.find([n for n in nodes if n.y1 < self.h * 0.15], T_SEARCH)
        self.log(f"   buka pencarian{'' if btn else ' (posisi kanan atas)'}")
        self.tap(*(btn.center if btn else (self.w * 0.92, self.h * 0.06)))
        time.sleep(3)
        nodes = self.dump()
        field = next((n for n in nodes if "EditText" in n.cls), None)
        if field:
            self.tap_node(field)
        self.guard()
        self.vs.input_text(self.pad, keyword)
        time.sleep(2)
        self.sh("input keyevent 66")  # Enter → cari
        time.sleep(6)
        nodes = self.dump()
        if self.dismiss_popups(nodes):
            nodes = self.dump()
        tiles = [n for n in nodes if n.clickable and n.y1 > self.h * 0.18 and (n.x2 - n.x1) < self.w * 0.6 and (n.y2 - n.y1) > self.h * 0.15]
        if not tiles:
            self.save_dump(nodes, "hasil_cari")
            self.shot("hasil_cari")
            raise StepError("Hasil pencarian tidak terbaca")
        self.tap_node(sorted(tiles, key=lambda n: (n.y1, n.x1))[0])
        time.sleep(4)

    def like_current(self):
        """Like video yang sedang diputar lewat tombol hati di kanan. Tidak menekan kalau sudah di-like / layar tidak terbaca."""
        nodes = self.dump(tries=2)
        right = [n for n in nodes if n.x1 > self.w * 0.75 and self.h * 0.25 < n.y1 < self.h * 0.85]
        if not right or self.find(right, T_LIKED):
            return False
        btn = self.find(right, T_LIKE)
        if not btn:
            return False
        self.tap_node(btn)
        return True

    def warm(self, keyword, minutes=10.0, like_rate=0.3, like=True):
        """Tonton hasil pencarian {keyword} selama ±{minutes} menit, like sebagian video, lalu tutup TikTok."""
        self.warm_stats = {"watched": 0, "likes": 0}
        stop = getattr(self, "stop_event", None)  # di-set worker saat ada posting untuk HP ini → berhenti secepatnya
        self.on_status("scrolling")
        self.log(f"Scrolling: cari '{keyword}' ±{minutes:.0f} menit · like {'±' + str(int(like_rate * 100)) + '%' if like else 'mati (dry run)'}")
        self.launch_tiktok()
        try:
            self.open_search(keyword)
            end = time.time() + minutes * 60
            while time.time() < end and not (stop and stop.is_set()):
                watch = random.uniform(4, 14) if random.random() < 0.7 else random.uniform(15, 40)
                if stop and stop.wait(watch):
                    self.log("   dihentikan: ada posting untuk HP ini")
                    break
                if not stop:
                    time.sleep(watch)
                self.warm_stats["watched"] += 1
                if like and random.random() < like_rate and self.like_current():
                    self.warm_stats["likes"] += 1
                    time.sleep(random.uniform(1, 4))
                x = int(self.w * random.uniform(0.4, 0.6))
                self.sh(f"input swipe {x} {int(self.h * random.uniform(0.72, 0.82))} {x + random.randint(-30, 30)} "
                        f"{int(self.h * random.uniform(0.18, 0.28))} {random.randint(220, 450)}")
                time.sleep(random.uniform(1, 2.5))
        finally:
            try:
                self.sh(f"input keyevent 3; am force-stop {PKG}")
            except Exception:
                pass
        self.log(f"   selesai: {self.warm_stats['watched']} video ditonton, {self.warm_stats['likes']} like")
        return self.warm_stats

    # ---------- tarik data Promosi: halaman Promosi → Riwayat pesanan → screenshot sambil digulir ----------
    @staticmethod
    def page_text(nodes):
        return " ".join(f"{n.text} {n.desc}" for n in nodes)

    def open_promote(self):
        # 1) link tiktok.com/promote, dibuka langsung oleh aplikasi TikTok
        self.sh(f"am start -a android.intent.action.VIEW -d 'https://www.tiktok.com/promote' -p {PKG} >/dev/null 2>&1")
        time.sleep(12)
        nodes = self.dump()
        if self.tiktok_on_top() and PROMO_WORDS.search(self.page_text(nodes)):
            self.log("   halaman Promosi terbuka lewat link")
            return nodes
        # 2) Profil → menu ☰ → (Alat kreator) → Promosi
        self.log("   lewat menu Profil → Promosi")
        self.sh(f"am force-stop {PKG}")
        self.launch_tiktok()
        nodes = self.dump()
        prof = self.find([n for n in nodes if n.y1 > self.h * 0.85], ["Profil", "Profile"], exact=True)
        self.tap(*(prof.center if prof else (self.w * 0.9, self.h * 0.965)))
        time.sleep(5)
        nodes = self.dump()
        self.dismiss_popups(nodes)
        menu = self.find([n for n in nodes if n.y1 < self.h * 0.12 and n.x1 > self.w * 0.7],
                         ["Menu", "Lainnya", "More", "Pengaturan", "Settings", "Opsi", "Options"])
        self.tap(*(menu.center if menu else (self.w * 0.93, self.h * 0.06)))
        time.sleep(3)
        for _ in range(3):
            nodes = self.dump()
            p = self.find(nodes, T_PROMO, exact=True)
            if p:
                self.tap_node(p)
                time.sleep(10)
                return self.dump()
            t = self.find(nodes, T_TOOLS)
            if not t:
                break
            self.tap_node(t)
            time.sleep(4)
        self.save_dump(nodes, "menu_promosi")
        self.shot("gagal_menu_promosi")
        raise StepError("Menu Promosi tidak ditemukan di Profil")

    def promo_shots(self, max_pages=15):
        """Screenshot halaman Promosi → Riwayat pesanan dari atas sampai bawah. Kembalikan daftar file screenshot."""
        self.on_status("promosi")
        self.log("Promosi: buka halaman Promosi TikTok…")
        self.sh(f"am force-stop {PKG}")
        time.sleep(2)
        try:
            nodes = self.open_promote()
            for _ in range(2):  # kadang ada popup / tur fitur di halaman Promosi
                if not self.dismiss_popups(nodes):
                    break
                nodes = self.dump()
            o = self.find(nodes, T_ORDERS)
            if o:
                self.log("   buka Riwayat pesanan")
                self.tap_node(o)
                time.sleep(6)
                nodes = self.dump()
            if nodes and not PROMO_WORDS.search(self.page_text(nodes)):
                self.save_dump(nodes, "bukan_promosi")
                self.shot("gagal_bukan_promosi")
                raise StepError("Halaman Promosi tidak terbaca (tidak ada kata Biaya iklan / Riwayat pesanan)")
            shots, prev_sig, prev_size, same = [], None, 0, 0
            for i in range(max_pages):
                path = self.shot(f"promosi_{i + 1:02d}")
                if path:
                    shots.append(path)
                more = self.find(nodes, T_MORE)
                if more and more.y1 > self.h * 0.5:  # tombol "Lihat lainnya" di bawah → muat pesanan berikutnya
                    self.tap_node(more)
                    time.sleep(4)
                x = int(self.w * 0.5)
                self.sh(f"input swipe {x} {int(self.h * 0.78)} {x} {int(self.h * 0.38)} 600")  # geser ±40%: tiap screenshot tumpang tindih
                time.sleep(3)
                nodes = self.dump(tries=2)
                sig = "|".join(sorted(n.text for n in nodes if n.text))
                size = os.path.getsize(path) if path else 0
                if (sig and sig == prev_sig) or (not sig and prev_size and abs(size - prev_size) < prev_size * 0.003):
                    same += 1
                    if same >= 1:
                        self.log("   sudah sampai bawah")
                        break
                else:
                    same = 0
                prev_sig, prev_size = sig or prev_sig, size
            self.log(f"   {len(shots)} screenshot Promosi")
            if not shots:
                raise StepError("Screenshot Promosi gagal diambil")
            return shots
        finally:
            try:
                self.sh(f"input keyevent 3; am force-stop {PKG}")
            except Exception:
                pass

    # ---------- link postingan terbaru (Profil → video pertama → Bagikan → Salin link) ----------
    def read_clipboard(self):
        for cmd in ("service call clipboard 2 s16 com.android.shell i32 0",
                    "service call clipboard 2 s16 com.android.shell s16 null i32 0"):
            out = self.sh(cmd + " 2>/dev/null")
            txt = "".join(re.findall(r"'([^']*)'", out)).replace(".", "")
            hexs = re.findall(r" ([0-9a-f]{8})", out)
            chars = []
            for h in hexs:  # parcel = UTF-16LE, 2 karakter per word
                for v in (int(h[4:], 16), int(h[:4], 16)):
                    chars.append(chr(v) if 32 <= v < 127 else " ")
            raw = "".join(chars)
            m = re.search(r"https?://\S*tiktok\.com/\S+", raw)
            if m:
                return m.group(0).strip()
        return None

    def latest_link(self):
        self.launch_tiktok()
        nodes = self.dump()
        prof = self.find([n for n in nodes if n.y1 > self.h * 0.85], ["Profil", "Profile"], exact=True)
        self.tap(*(prof.center if prof else (self.w * 0.9, self.h * 0.965)))
        time.sleep(5)
        nodes = self.dump()
        self.dismiss_popups(nodes)
        tiles = [n for n in nodes if n.clickable and n.y1 > self.h * 0.3 and (n.x2 - n.x1) < self.w * 0.45 and (n.y2 - n.y1) > self.h * 0.12]
        if not tiles:
            self.save_dump(nodes, "profil")
            raise StepError("video di profil tidak ditemukan")
        self.tap_node(sorted(tiles, key=lambda n: (n.y1, n.x1))[0])
        time.sleep(5)
        nodes = self.dump()
        if self.dismiss_popups(nodes):
            nodes = self.dump()
        sh = self.find([n for n in nodes if n.x1 > self.w * 0.75], ["Kongsi", "Share", "Bagikan"])
        self.tap(*(sh.center if sh else (self.w * 0.92, self.h * 0.80)))
        time.sleep(3)
        nodes = self.dump()
        if self.dismiss_popups(nodes):
            self.tap(*(sh.center if sh else (self.w * 0.92, self.h * 0.80)))
            time.sleep(3)
            nodes = self.dump()
        cp = self.find(nodes, ["Salin pautan", "Copy link", "Salin tautan", "Salin link", "Salin"])
        if not cp:
            self.save_dump(nodes, "bagikan")
            self.shot("bagikan")
            raise StepError("tombol Salin link tidak ditemukan")
        self.tap_node(cp)
        time.sleep(2)
        link = self.read_clipboard()
        self.sh(f"am force-stop {PKG}")
        return link

    def existing_video(self):
        """Video bot yang sudah ada di HP (untuk tes cepat tanpa upload ulang)."""
        out = self.sh(f"ls -t {DCIM}orna_* 2>/dev/null | head -1").strip()
        return out if out.startswith("/") else None

    def post(self, video_url, caption, dry_run=True, file_name=None, reuse=False, url_fn=None):
        if url_fn and file_name:
            return self._publish(self.ensure_file(file_name, url_fn), caption, dry_run, keep=True)
        path = self.existing_video() if reuse else None
        if path:
            self.log(f"1-2. Pakai video yang sudah ada di HP: {path}")
        else:
            if not video_url:
                raise StepError("Tidak ada video di HP dan tidak ada video_url")
            file_name = file_name or f"orna_{int(time.time())}.mp4"
            path = self.upload_video(video_url, file_name)
        return self._publish(path, caption, dry_run, keep=reuse)

    def ensure_many(self, files):
        """Foto slide: kirim satu per satu (VSPhone/VMOS 1 kiriman per HP), pakai yang sudah ada."""
        paths = []
        for idx, (n, fn) in enumerate(files):
            f = self.find_file(n)
            if not f:
                self.log(f"   kirim foto {idx + 1}/{len(files)}")
                for attempt in range(2):
                    try:
                        f = self.upload_video(fn(), n, quiet=True)
                        break
                    except Exception as e:
                        self.log(f"   (foto {idx + 1} gagal: {e})")
            if not f:
                raise StepError(f"Foto {idx + 1} dari {len(files)} tidak masuk ke HP")
            paths.append(f)
        self.log(f"   {len(paths)} foto siap di HP")
        return paths

    def post_slides(self, files, caption, dry_run=True):
        """Foto slide: [(nama_file, url_fn)] 9 foto acak + template → DCIM → share ke TikTok sebagai postingan foto."""
        self.log("1. Kirim foto slide ke HP…")
        paths = self.ensure_many(files)
        return self._publish(paths, caption, dry_run, keep=True)

    def _publish(self, path, caption, dry_run, keep=False):
        posted = False
        try:
            self.open_editor(path)
            self.log("4. Berikutnya…")
            if getattr(self, "editor_blind", False):
                try:
                    self.wait_and_tap(T_NEXT, "berikutnya_1", timeout=12)
                except StepError:
                    self.shot("editor_sebelum_next")
                    pos = self.red_button()
                    if not pos:
                        self.log("   tap tombol Next di kanan bawah (posisi)")
                    self.tap(*(pos or (self.w * 0.86, self.h * 0.95)))
                    time.sleep(4)
                    self.shot("setelah_next")
            else:
                self.wait_and_tap(T_NEXT, "berikutnya_1")
            time.sleep(4)
            nodes = self.dump()
            # Kadang ada 2x "Berikutnya" (editor → efek/teks) sebelum halaman posting
            if self.find(nodes, T_NEXT, exact=True) and not self.find(nodes, T_CAPTION_HINT):
                self.wait_and_tap(T_NEXT, "berikutnya_2")
                time.sleep(4)
            self.fill_caption(caption)
            btn, nodes = None, []
            for _ in range(5):  # layar posting kadang belum selesai dimuat → coba beberapa kali
                time.sleep(3)
                nodes = self.dump()
                btn = self.find([n for n in nodes if n.y1 > self.h * 0.6], T_POST, exact=True)
                if btn:
                    break
            if not btn:
                self.save_dump(nodes, "tombol_posting")
                self.shot("layar_posting")
                if dry_run:
                    self.log("6. DRY RUN: tombol Post tidak terbaca di data layar (cek screenshot), TIDAK ditekan")
                    return "dry_run_ok"
                pos = self.red_button(0.75)
                if pos:
                    x, y = int(pos[0]), int(pos[1])
                    btn = Node("Post(warna)", "", "", "", "true", f"[{x - 5},{y - 5}][{x + 5},{y + 5}]")
                else:
                    self.log("   tombol Post tidak terbaca, tap posisi kanan bawah")
                    btn = Node("Post(posisi)", "", "", "", "true", f"[{int(self.w * .66)},{int(self.h * .92)}][{int(self.w * .96)},{int(self.h * .97)}]")
            if dry_run:
                self.log(f"6. DRY RUN: tombol '{btn.label()}' ditemukan, TIDAK ditekan ✓")
                self.shot("dry_run_siap_posting")
                return "dry_run_ok"
            self.log("6. Posting…")
            self.tap_node(btn)
            time.sleep(15)
            posted = True   # tombol Post sudah ditekan = postingan final; jangan pernah diulang lagi
            try:
                self.dismiss_popups(self.dump())
                self.shot("setelah_posting")
            except Exception as e:
                self.log(f"   (konfirmasi setelah posting gagal, diabaikan: {e})")
            return "posted"
        finally:
            # dry run → video disimpan untuk tes cepat berikutnya; posting → TikTok masih upload di latar
            try:
                if not posted:
                    self.sh(f"am force-stop {PKG}")
                if not (posted or keep or dry_run):
                    for x in (path if isinstance(path, list) else [path]):
                        self.sh(f"rm -f '{x}'; am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d 'file://{x}' >/dev/null")
            except Exception:
                pass
