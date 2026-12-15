# Billing PS — Timer Rental PS (Universal)

Timer rental PS untuk **berapa pun jumlah TV**, dikendalikan dari **satu
dashboard** di PC (bisa juga dibuka dari HP, selama satu WiFi yang sama).
Harga per jam diatur sekali saat pertama dibuka — software yang sama bisa
dipakai rental mana pun, tinggal ganti harga dan jumlah TV.

> **Baca ini dulu.** Dokumen ini menjelaskan cara pasang, cara pakai,
> dan cara tes. Semua langkah pakai bahasa sehari-hari.

---

## 1. Cara kerja (arsitektur)

```
 TV1 (Android TV) ──┐
 TV2 (Android TV) ──┤
 TV3 (Android TV) ──┼── HTTP polling (WiFi/LAN) ──▶ Server PC (Python)
 TV4 ... dst        │                                 │
                    │                                 ▼
                    │                          Dashboard web
                    │                     (PC atau HP — browser)
```

- **Timer tetap di TV, bukan di PC.** Tiap TV menjalankan timernya sendiri
  (CountDownTimer + shutdown TV). Kalau WiFi mati atau PC mati, sesi tetap
  berakhir tepat waktu — **tidak ada main gratis**. Ini juga alasan kenapa
  tetap butuh aplikasi di TV: PC tidak punya cara standar untuk menyuruh TV
  tidur lewat jaringan; yang menidurkan TV adalah aplikasi di TV itu sendiri.
- **Dashboard hanya remote control + pantauan.** Operator bisa melihat status
  semua TV, mulai timer, tambah waktu, dan stop — dari PC atau HP.
- **Konfigurasi tersimpan di PC.** Tarif per jam dan daftar TV disimpan server
  di `dashboard/config.json`. Pertama kali dashboard dibuka, muncul layar
  **Pengaturan Awal** untuk mengisi harga per jam.
- **Transport: HTTP polling** (TV bertanya ke server tiap 3 detik:
  "ada perintah?"). Dipilih karena:
  - tanpa broker/server tambahan (MQTT butuh broker yang harus selalu jalan),
  - cuma pakai library bawaan (Python stdlib di PC, HttpURLConnection di TV),
  - beban nol, dan delay maks 3 detik tidak masalah karena timernya lokal —
    perintah start/stop tidak butuh real-time.
  - Kalau server tidak bisa dihubungi, TV **tidak crash dan timer tetap jalan**.
    TV akan coba lagi sendiri.

## 2. Yang dibutuhkan

| Barang | Keterangan |
|---|---|
| TV Android / Google TV | Sebanyak TV rentalnya; APK diinstal di tiap TV |
| 1 PC Windows | Menjalankan server dashboard (tidak perlu spek tinggi) |
| Router + WiFi/LAN | TV dan PC harus **satu jaringan lokal** |
| Kabel HDMI + PS | Seperti biasa; game jalan di PS, TV hanya layar |

**Tidak butuh internet.** Semua jalan di jaringan lokal. Internet hanya
dibutuhkan sekali saat build APK (bukan saat pemakaian).

## 3. Cara pasang — langkah demi langkah

### 3.1 IP statis / DHCP reservation (PENTING — lakukan dulu)

Supaya alamat tidak berubah-ubah:

1. Buka halaman admin router (biasanya `http://192.168.1.1` atau
   `http://192.168.0.1`).
2. Cari menu **DHCP Reservation / Static Lease / Alamat IP Statis**.
3. Buat reservasi untuk **PC server** (wajib) dan tiap TV (disarankan).
   Contoh:
   - PC server → `192.168.1.50`
   - TV1 → `192.168.1.101`, TV2 → `192.168.1.102`, TV3 → `192.168.1.103`, dst.
4. Restart TV & PC (atau putus-sambung WiFi) supaya IP baru dipakai.

> Kalau IP PC berubah, alamat dashboard ikut berubah dan TV kehilangan
> server. Dengan reservasi, alamat dashboard **tetap** dan bisa di-bookmark
> di HP operator. IP TV yang berubah tidak fatal — dashboard mengikuti IP
> asli TV setiap TV melapor.

### 3.2 Jalankan server di PC

1. Copy folder `dashboard/` ke PC (mis. `C:\billing-ps\dashboard\`).
2. Pastikan Python 3 terinstal (cek: buka Command Prompt, ketik
   `python --version`). Kalau belum ada, instal dari
   https://www.python.org/downloads/ (centang "Add Python to PATH").
3. Double-click **`start-dashboard.bat`**. Jendela hitam akan muncul dan
   menampilkan alamat dashboard, contoh:
   ```
   Dashboard (HP/PC lain, satu WiFi) : http://192.168.1.50:8080
   ```
   **Biarkan jendela ini tetap terbuka** selama rental buka. Tutup jendela
   = server mati (timer TV tetap jalan, tapi dashboard tidak bisa dipakai).
4. (Opsional) Supaya server jalan otomatis tiap PC nyala: buat shortcut
   `start-dashboard.bat` lalu taruh di folder Startup Windows
   (`Win+R` → `shell:startup`).
5. Kalau dashboard tidak bisa dibuka dari HP, cek Windows Firewall di PC
   mengizinkan port 8080 (jalankan sekali di Command Prompt sebagai
   Administrator):
   `netsh advfirewall firewall add rule name="Billing PS" dir=in action=allow protocol=TCP localport=8080`

### 3.3 Buka dashboard + atur harga (pertama kali)

1. Di browser PC atau HP (satu WiFi), buka alamat dari langkah 3.2,
   mis. `http://192.168.1.50:8080`. **Bookmark** alamat itu di HP operator.
2. Pertama kali dibuka, muncul layar **⚙ Pengaturan Awal**:
   - Isi **Harga sewa per 1 jam** (mis. `6000` untuk Rp6.000/jam).
   - Di bawahnya ada preview paket 1/2/3/4 jam yang berubah langsung
     mengikuti harga yang diketik.
   - Tekan **Simpan & Mulai**.
3. Layar ini hanya muncul sekali. Harga bisa diubah kapan pun lewat
   tombol **⚙ Pengaturan** di dashboard.

### 3.4 Instal APK di tiap TV

1. Ambil file APK dari paket ini: **`billing-ps.apk`** (di folder utama paket).
2. Instal di tiap TV, salah satu cara:
   - **USB flashdisk:** copy APK ke flashdisk, buka file manager di TV,
     instal (izinkan "Install unknown apps" untuk file manager itu).
   - **Kirim file via aplikasi** (mis. Send Files to TV) lalu instal.
   - **ADB:** `adb connect <IP-TV>:5555` lalu `adb install billing-ps.apk`
     (perlu Developer Options + USB/wireless debugging di TV).
3. Buka aplikasi **PS3 Timer** di TV.

### 3.5 Atur ID TV + alamat server (di tiap TV)

Di aplikasi, bagian **PENGATURAN RENTAL (DASHBOARD)**:

1. **Pilih ID TV** — tekan tombol **−** / **+** sampai ID-nya sesuai:
   TV pertama **TV 1**, TV kedua **TV 2**, dan seterusnya (sampai TV 99).
   Satu TV satu ID; jangan ada yang sama.
2. **Isi alamat server** — ketik alamat PC server, contoh:
   `http://192.168.1.50:8080` (IP PC dari langkah 3.1, port `8080`).
   Tekan **Simpan**.
3. Baris status di bawahnya harus berubah jadi
   `Dashboard: Terhubung ✓ (TV1 • http://192.168.1.50:8080)`.
   Kalau masih `Tidak terhubung`, cek: PC server sudah jalan? (langkah 3.2)
   Satu WiFi? IP server benar?

### 3.6 Daftarkan TV di dashboard

Ada dua cara, pilih yang enak:

- **Otomatis (paling gampang):** setelah langkah 3.5, TV yang terhubung tapi
  belum terdaftar muncul sebagai banner biru di dashboard:
  "📺 TV baru terdeteksi: TV1 (192.168.1.101)". Tekan **Daftarkan** —
  kartu TV langsung muncul, IP terisi sendiri.
- **Manual:** buka **⚙ Pengaturan** → bagian **＋ Tambah TV Manual** →
  isi **Nama TV** (bebas, mis. "TV Pojok") dan **IP TV** → **Tambah TV**.
  ID dibuat otomatis (TV1, TV2, …) — set ID yang sama di aplikasi TV-nya
  (langkah 3.5). IP boleh dikosongkan, nanti terisi sendiri saat TV terhubung.

Nama TV bisa diganti kapan pun di **⚙ Pengaturan** (mis. "TV VIP",
"TV Kamar"), begitu juga IP-nya. TV yang sudah tidak dipakai bisa dihapus
dari daftar di panel yang sama.

### 3.7 Aktifkan Auto-Shutdown TV (wajib)

Supaya TV bisa tidur sendiri saat waktu habis:

1. Di aplikasi TV, tekan **Auto-Shutdown TV** → setujui **Admin Perangkat**
   (Device Admin).
2. Izin **Overlay** ("Tampil di atas aplikasi lain") **tidak wajib**
   (HUD overlay dimatikan) — boleh diaktifkan, boleh tidak.

Selesai. Ulangi langkah 3.4–3.7 untuk tiap TV. Nambah TV di kemudian hari
tinggal ulangi langkah yang sama — tidak ada batas jumlah.

## 4. Cara pakai (operator)

Dashboard menampilkan kartu untuk tiap TV terdaftar.

- **Mulai sesi:** di kartu TV yang masih kosong, tekan paket
  (1–4 jam). Timer mulai di TV itu, kartu berubah jadi **● Aktif** +
  hitung mundur.
- **Tambah waktu:** di kartu yang aktif, tekan **+30 mnt** atau **+1 jam**
  (harga mengikuti tarif).
- **Stop:** tekan **⏹ Stop Timer** (ada konfirmasi) — timer berhenti,
  TV kembali ke menu. Sesi juga bisa di-stop langsung dari aplikasi di TV.
- **Waktu custom:** buka **⏱ Waktu custom** di kartu, isi menit
  (min. 10 menit). Harga dihitung proporsional dari tarif per jam,
  dibulatkan ke Rp500 terdekat.
- **TV offline:** kartu menampilkan **Offline** kalau TV tidak melapor
  > 15 detik. Timer di TV tetap jalan — yang hilang hanya pantauannya.
- **Ganti harga:** **⚙ Pengaturan** → ubah harga per jam → **Simpan Tarif**.
  Semua tombol paket langsung menyesuaikan. Sesi yang sedang jalan tidak
  berubah harganya.

> **Penting:** TV yang sedang **tidur** (habis waktu) tidak bisa dibangunkan
> dari dashboard — nyalakan lagi dengan tombol power remote TV.
>
> **Catatan harga:** mulai sesi **dari dashboard** supaya harga mengikuti
> tarif yang diatur. Paket bawaan di aplikasi TV (kalau sesi dimulai
> langsung dari TV) masih harga default Rp6.000/jam.

## 5. Tarif & paket

Semua harga dihitung otomatis dari **tarif per jam** yang diatur di
Pengaturan Awal / panel Pengaturan. Contoh dengan tarif Rp6.000/jam:

| Paket | Rumus | Contoh (tarif Rp6.000) |
|---|---|---|
| 1 jam | 1× tarif | Rp6.000 |
| 2 jam | 2× tarif | Rp12.000 |
| 3 jam | 2,5× tarif (hemat) | Rp15.000 |
| 4 jam | 4× tarif | Rp24.000 |
| +30 menit | 0,5× tarif | Rp3.000 |
| +1 jam | 1× tarif | Rp6.000 |
| Waktu custom | menit/60 × tarif | proporsional |

Semua dibulatkan ke Rp500 terdekat. Tarif dan daftar TV tersimpan di
`dashboard/config.json` — file itu jangan dihapus, kecuali memang mau
mengulang Pengaturan Awal dari nol (harga + daftar TV ikut terhapus).

## 6. Cara tes (sebelum dipakai pelanggan)

1. Jalankan server (3.2), buka dashboard, atur harga (3.3).
2. Di satu TV, instal APK (3.4), atur ID + alamat server (3.5),
   pastikan status "Terhubung ✓", lalu daftarkan dari banner dashboard (3.6).
3. Di dashboard, mulai **Waktu custom 1 menit** di TV itu.
   - Kartu TV berubah **● Aktif**, hitung mundur 00:01:00 → 00:00:00.
4. Tunggu 1 menit. TV harus **tidur** (layar mati) tanpa bunyi alarm,
   tanpa popup. Kartu TV kembali **Idle**.
5. Nyalakan TV dengan remote → kembali ke menu aplikasi, game PS tetap di
   tempatnya (PS tidak mati — yang mati hanya layar TV).
6. Ulangi untuk TV lainnya.

Kalau TV tidak tidur: cek **Auto-Shutdown TV** (Device Admin) aktif
di aplikasi TV (3.7). Kalau dashboard tidak update: cek server jalan
dan TV terhubung (3.5).

## 7. Keamanan & privasi

- Semua komunikasi **lokal** (WiFi/LAN sendiri). Tidak ada server luar,
  tidak ada akun, tidak ada internet.
- Aplikasi TV **tidak** mengirim data apa pun ke internet.
  Izin internet dipakai hanya untuk bicara dengan server PC di jaringan lokal.
- Tidak ada iklan, analitik, atau pelacakan.
- **Catatan dari aplikasi asli:** layar bayar/QRIS di aplikasi asli memakai
  gambar QRIS statis milik penulis repo — di versi ini layar bayar sudah
  dihapus (timer habis → TV langsung tidur, pembayaran manual ke operator).

## 8. Struktur file

```
billing-ps/
├── START_HERE.md            ← dokumen ini (tutorial pasang + pakai)
├── README.md                ← ringkasan + catatan mod
├── billing-ps.apk           ← aplikasi TV, siap instal (kalau ada di paket)
├── dashboard/               ← server + dashboard web (jalan di PC)
│   ├── server.py            ← server Python (stdlib saja, port 8080)
│   ├── index.html           ← dashboard (Pastel Pop, mobile-responsive)
│   ├── config.json          ← tarif + daftar TV (dibuat otomatis, jangan dihapus)
│   ├── fonts/Baloo2.ttf     ← font Baloo 2 (bundled, tanpa Google Fonts)
│   ├── start-dashboard.bat  ← jalankan server (Windows, double-click)
│   └── start-dashboard.sh   ← jalankan server (Linux/Mac)
└── app/                     ← source aplikasi Android (Kotlin)
    └── src/main/
        ├── AndroidManifest.xml
        ├── java/com/ps3timer/nemo/
        │   ├── service/TimerOverlayService.kt   ← timer + shutdown + remote
        │   ├── service/RemoteSync.kt            ← klien HTTP polling
        │   ├── receiver/BootReceiver.kt         ← nyalakan service saat boot
        │   ├── util/TvSettings.kt               ← ID TV (TV1–TV99) + alamat server
        │   └── ui/MainActivity.kt               ← menu + pengaturan rental
        └── res/font/baloo2.ttf                  ← font Baloo 2 (bundled)
```

## 9. Troubleshooting

| Gejala | Periksa |
|---|---|
| Dashboard tidak bisa dibuka | Server jalan? (jendela hitam masih terbuka) — IP PC benar? — satu WiFi? — Firewall port 8080? |
| Layar Pengaturan Awal muncul lagi | File `dashboard/config.json` terhapus/berpindah. Isi harga lagi, daftarkan ulang TV-nya. |
| TV tidak muncul di dashboard | Aplikasi TV sudah diatur ID + alamat server? — status "Terhubung ✓"? — banner terdeteksi sudah ditekan **Daftarkan**? |
| TV "Tidak terhubung" | Alamat server di aplikasi TV benar? — server jalan? — TV satu WiFi dengan PC? |
| Kartu TV Offline | TV mati/tidur? — WiFi TV putus? — server jalan? (timer TV tetap jalan) |
| Dua kartu TV bertingkah sama | Ada dua TV dengan ID yang sama. Ganti ID salah satunya di aplikasi TV (tombol − / +). |
| TV tidak tidur saat waktu habis | Device Admin (Auto-Shutdown TV) aktif? — TV di-root? (stock TV = sleep, bukan power-off penuh) |
| Server mati / PC restart | Timer TV tetap jalan & berakhir tepat waktu. Nyalakan lagi servernya; TV akan lapor lagi sendiri. Tarif + daftar TV tetap tersimpan. |
| Dashboard di HP tampil aneh | Pakai browser modern (Chrome/Safari terbaru); refresh halaman. |

## 10. Batasan yang perlu diketahui

- "TV mati" di TV stock (non-root) = **sleep / layar mati**, bukan
  power-off total. Game di PS **aman** (PS tetap jalan, progres tidak
  hilang). TV nyala lagi → game lanjut dari tempatnya.
- Tidak ada deteksi HDMI otomatis — operator yang mulai timer (dari
  dashboard atau dari TV), lalu pindah ke HDMI PS.
- Popup "tambah waktu / scan QR" saat waktu habis **belum ada** (ide v2):
  butuh backend pembayaran (QRIS dinamis + webhook) supaya pembayaran
  otomatis menambah waktu. Untuk sekarang: pemain bayar manual ke operator,
  operator tambah waktu dari dashboard.
- Status sesi disimpan di memori server (RAM) saja — kalau server di-restart,
  status TV kembali kosong sampai TV melapor lagi (maks. 3 detik).
  Timer di TV tidak terpengaruh. Tarif + daftar TV aman di `config.json`.
- IP TV di dashboard sifatnya label — komunikasi tetap TV yang melapor ke
  PC. Kalau IP TV berubah (DHCP), dashboard mengikutinya sendiri.

---

*Fork dari [8XPLOIT/PS3-TimerTV](https://github.com/8XPLOIT/PS3-TimerTV)
(v1.2.1, MIT). Mod: silent (tanpa alarm/HUD/popup) + hybrid dashboard
v1.3.0 + universal v1.4.0 (jumlah TV bebas, tarif diatur saat pertama dibuka).*
