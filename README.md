# Billing PS

> **English summary:** Billing PS is a free, open-source PlayStation rental billing system for small rental shops in Indonesia. An Android/Google TV client runs the session timer locally on each TV, while a lightweight Python dashboard on a PC or phone lets the operator start packages, add time, stop sessions, and monitor every TV over the local network. No cloud, no subscription, no account. Built and maintained by zweitzn, with Izupy & Hermes.

# Billing PS — Timer Rental PS (universal)

> **Sistem hybrid v1.4.0 — timer lokal di TV + dashboard PC.**
> Jumlah TV bebas, harga per jam diatur sekali saat pertama dibuka.
> Panduan lengkap ada di **[START_HERE.md](START_HERE.md)**.
> Dashboard (PC/HP): jalankan `dashboard/start-dashboard.bat`, buka
> `http://<IP-PC>:8080`.

Modifikasi dari [8XPLOIT/PS3-TimerTV](https://github.com/8XPLOIT/PS3-TimerTV) (v1.2.1, MIT). Perubahan:

1. **Tanpa overlay timer** — timer pojok kanan atas dimatikan, pemain tidak terganggu. Timer tetap jalan di background (foreground service). Nyalakan lagi dengan ubah `SHOW_HUD_OVERLAY = true` di `TimerOverlayService.kt` (companion object).
2. **Timer habis → TV langsung tidur, tanpa popup** — tidak ada lagi popup YA/TIDAK, layar bayar, atau QRIS. Alurnya: timer 0 → TV langsung dimatikan via `TvShutdownManager` → service kembali ke status siap. Pembayaran jadi manual ke operator.
3. **Alarm MATI** — `SHUTDOWN_WARNING_SECONDS = 0` (silent, tanpa suara). File `app/src/main/res/raw/alarm.mp3` masih ada tapi tidak dipakai (alarm hanya bunyi kalau nilai di atas diubah > 0). Kalau mau alarm lagi, ubah nilai itu; ganti file mp3-nya dengan mp3 lain (nama tetap `alarm.mp3`) lalu rebuild.
4. **Hybrid (v1.3.0)** — tiap TV bisa dikendalikan dari dashboard PC/HP: mulai paket, tambah waktu, stop, plus pantau status TV. Transport: **HTTP polling** (TV bertanya ke server tiap 3 detik) — tanpa broker, tanpa dependensi baru. **Timer tetap lokal**: server mati / WiFi putus = timer TV tetap jalan dan berakhir tepat waktu. Server: `dashboard/server.py` (Python stdlib, port 8080). Detail: [START_HERE.md](START_HERE.md).
5. **Universal (v1.4.0)** — jumlah TV tidak dibatasi: tambah TV manual (nama + IP) dari panel Pengaturan dashboard, atau daftarkan TV yang terdeteksi otomatis saat aplikasi TV terhubung. Harga per jam diatur di layar Pengaturan Awal saat dashboard pertama dibuka (tersimpan di `dashboard/config.json`); paket 1–4 jam, tambah waktu, dan waktu custom dihitung otomatis dari tarif itu. ID TV di aplikasi dipilih dengan tombol − / + (TV1–TV99).
6. **Tema Pastel Pop** — krem/hitam/kuning/pink/mint/biru muda, font Baloo 2 (bundled di `res/font/baloo2.ttf` dan `dashboard/fonts/Baloo2.ttf`).
7. **Build**: AGP 8.7.3 + Kotlin 2.0.21 + lifecycle-runtime-ktx 2.8.7 (versi yang tersedia di cache; aslinya AGP 8.5.2 / Kotlin 1.9.24 / lifecycle 2.8.4). Build: `./build-apk.sh` (butuh JDK 17 + Android SDK).

Catatan: "TV mati" di TV stock (non-root) umumnya berarti layar mati/sleep/lock — matikan daya total (`reboot -p` / `svc power shutdown`) butuh root. Tarif dashboard diatur dari Pengaturan Awal / panel Pengaturan (default contoh Rp6.000/jam, paket 3 jam hemat 2,5× tarif). Catatan: paket bawaan di aplikasi TV (kalau sesi dimulai langsung dari TV) masih harga default penulis — mulai sesi dari dashboard supaya harga mengikuti tarif yang diatur.


## Cara pakai singkat

1. Jalankan dashboard di PC operator: `dashboard/start-dashboard.bat` (Windows) atau `dashboard/start-dashboard.sh`, lalu buka `http://<IP-PC>:8080`.
2. Pasang APK client di tiap Google TV / Android TV, isi alamat server dashboard dan nomor TV.
3. Atur tarif per jam di Pengaturan Awal dashboard. Paket 1 sampai 4 jam, tambah waktu, dan waktu custom dihitung otomatis.
4. Mulai sesi dari dashboard. Timer berjalan lokal di TV, jadi sesi tetap berakhir tepat waktu walau server atau WiFi putus. Saat waktu habis, TV langsung tidur.

Panduan lengkap: [START_HERE.md](START_HERE.md). Source lengkap ada di zip release v1.0.0.

## Lisensi dan atribusi

MIT. Modifikasi dari [8XPLOIT/PS3-TimerTV](https://github.com/8XPLOIT/PS3-TimerTV) (MIT). Billing PS dibangun dan dirawat oleh zweitzn, dengan Izupy & Hermes.
