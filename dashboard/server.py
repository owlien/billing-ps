#!/usr/bin/env python3
"""
Billing PS — Dashboard Server v2 (universal: TV + konsol bebas).

Sistem rental PS hybrid:
- Tiap TV punya daftar konsol sendiri (PS3/PS4/PS5, bisa lebih dari satu).
  Tarif per jam diatur per tipe konsol.
- Dua mode sesi:
  * Paket (countdown): pilih TV -> pilih konsol -> pilih paket waktu.
    Timer hitung mundur jalan LOKAL di TV; waktu habis TV tidur sendiri.
  * Count Up (stopwatch): pilih TV -> pilih konsol -> Start. Waktu jalan
    naik; pelanggan selesai -> Stop -> total bayar keluar (prorata per
    menit, dibulatkan ke atas ke Rp500 terdekat).
- Log sesi persisten (log.jsonl + log.csv bisa diunduh): waktu mulai,
  waktu selesai, TV, konsol, mode, durasi, nominal, alasan berakhir.
  Sesi aktif disimpan ke sessions.json + heartbeat berkala, jadi kalau
  mati lampu / server crash di tengah sesi, saat server nyala lagi sesi
  itu tercatat "terputus" dengan waktu heartbeat terakhir dan tagihan
  dihitung sampai titik itu — tidak hilang, tidak nebak.
- TV (aplikasi client) poll ke server tiap ~3 detik: POST /api/poll
  sambil melaporkan status dan mengambil perintah. TV baru yang poll
  muncul otomatis di dashboard sebagai "terdeteksi" (IP terisi sendiri),
  operator tinggal mendaftarkan + mengatur konsolnya sekali.
- Dashboard (HP/PC satu WiFi) poll GET /api/status tiap ~2 detik.

Konfigurasi (tarif per konsol + daftar TV/konsol) di config.json.
Pertama kali dibuka (tarif belum diatur), dashboard menampilkan layar
Pengaturan Awal. Config format lama (tariff_per_hour) dimigrasi otomatis.

Cara jalanin (di PC operator):
    python3 server.py [--host 0.0.0.0] [--port 8080]
Terus buka di browser (PC atau HP, satu WiFi yang sama):
    http://<IP-PC>:8080

Hanya Python standar (tanpa dependensi). Tidak butuh internet — semua lokal.
"""
import argparse
import csv
import io
import json
import math
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
SESSIONS_PATH = HERE / "sessions.json"
LOG_PATH = HERE / "log.jsonl"
COMMAND_TTL_S = 60        # perintah yang tidak diambil TV dalam 60 detik hangus
OFFLINE_AFTER_S = 15      # TV dianggap offline kalau tidak ada kabar > 15 detik
HEARTBEAT_WRITE_S = 5     # sessions.json ditulis ulang paling sering tiap 5 detik
CONSOLE_TYPES = ("PS3", "PS4", "PS5")
IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def now_s():
    return time.time()


def fmt_clock(total_seconds):
    total_seconds = max(0, int(total_seconds))
    h = total_seconds // 3600
    m = (total_seconds % 3600) // 60
    s = total_seconds % 60
    return "%02d:%02d:%02d" % (h, m, s)


def fmt_ts(epoch):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(epoch))


def valid_ip(ip):
    if not ip:
        return True  # IP boleh kosong (terisi otomatis saat TV poll)
    if not IP_RE.match(ip):
        return False
    return all(int(part) <= 255 for part in ip.split("."))


def tv_sort_key(tv):
    tv_id = tv["id"]
    if tv_id.startswith("TV") and tv_id[2:].isdigit():
        return (0, int(tv_id[2:]), tv_id)
    return (1, 0, tv_id)


def countup_nominal(price_per_hour, elapsed_seconds):
    """Prorata per menit, dibulatkan ke atas ke Rp500 terdekat."""
    minutes = math.ceil(max(0, elapsed_seconds) / 60.0)
    raw = price_per_hour * minutes / 60.0
    return int(math.ceil(raw / 500.0) * 500)


class Store:
    """State server. Config + sesi aktif + log persisten di disk;
    status runtime TV in-memory (TV lapor ulang tiap ~3 detik)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.config = self._load_config()
        self.runtime = {}    # tv_id -> status terakhir dari TV
        self.detected = {}   # tv_id -> TV yang poll tapi belum terdaftar
        self.pending = {}    # tv_id -> command dict
        self.sessions = {}   # tv_id -> sesi aktif (persisten di sessions.json)
        self.recovered = []  # sesi terputus hasil pemulihan startup
        self._last_session_write = 0.0
        self._console_seq = 0
        for tv in self.config["tvs"]:
            self.runtime[tv["id"]] = self._blank(tv["id"])
            for c in tv["consoles"]:
                self._console_seq = max(self._console_seq, self._seq_of(c["id"]))
        self._recover_sessions()

    @staticmethod
    def _seq_of(console_id):
        m = re.match(r"c(\d+)$", str(console_id))
        return int(m.group(1)) if m else 0

    # ---------- konfigurasi ----------
    def _load_config(self):
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {"tariffs": None, "tvs": []}
        tariffs = data.get("tariffs")
        if not isinstance(tariffs, dict):
            # Migrasi format lama: satu tarif untuk semua tipe konsol.
            old = data.get("tariff_per_hour")
            tariffs = {t: int(old) for t in CONSOLE_TYPES} if old else None
        else:
            tariffs = {t: int(tariffs.get(t) or 0) for t in CONSOLE_TYPES}
            if not any(tariffs.values()):
                tariffs = None
        tvs = []
        for tv in data.get("tvs", []):
            tv_id = str(tv["id"]).strip().upper()
            consoles = []
            for c in tv.get("consoles", []):
                ctype = str(c.get("type") or "").strip().upper()
                if ctype in CONSOLE_TYPES:
                    consoles.append({"id": str(c.get("id") or ""), "type": ctype})
            if "consoles" not in tv:
                # TV dari format lama: beri satu konsol PS4 supaya langsung
                # bisa dipakai; operator bisa ubah di Pengaturan.
                consoles = [{"id": "", "type": "PS4"}]
            tvs.append({
                "id": tv_id,
                "name": str(tv.get("name") or tv_id),
                "ip": str(tv.get("ip") or ""),
                "consoles": consoles,
            })
        seq = 0
        for tv in tvs:
            for c in tv["consoles"]:
                seq = max(seq, self._seq_of(c["id"]))
        for tv in tvs:
            for c in tv["consoles"]:
                if not c["id"]:
                    seq += 1
                    c["id"] = "c%d" % seq
        return {"tariffs": tariffs, "tvs": tvs}

    def _save_config(self):
        CONFIG_PATH.write_text(
            json.dumps(self.config, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def _config_tv(self, tv_id):
        for tv in self.config["tvs"]:
            if tv["id"] == tv_id:
                return tv
        return None

    def set_tariffs(self, tariffs):
        with self.lock:
            self.config["tariffs"] = {t: int(tariffs[t]) for t in CONSOLE_TYPES}
            self._save_config()
            return dict(self.config["tariffs"])

    def add_tv(self, name, ip, tv_id=None):
        with self.lock:
            if tv_id:
                tv_id = tv_id.strip().upper()
            else:
                used = {t["id"] for t in self.config["tvs"]} | set(self.detected)
                n = 1
                while "TV%d" % n in used:
                    n += 1
                tv_id = "TV%d" % n
            tv = self._config_tv(tv_id)
            if tv is None:
                default_name = "TV " + tv_id[2:] if tv_id.startswith("TV") else tv_id
                tv = {"id": tv_id, "name": name or default_name,
                      "ip": ip or "", "consoles": []}
                self.config["tvs"].append(tv)
            else:
                if name:
                    tv["name"] = name
                if ip:
                    tv["ip"] = ip
            self.detected.pop(tv_id, None)
            if tv_id not in self.runtime:
                self.runtime[tv_id] = self._blank(tv_id)
            self._save_config()
            return json.loads(json.dumps(tv))

    def update_tv(self, tv_id, name, ip):
        with self.lock:
            tv = self._config_tv(tv_id)
            if tv is None:
                return False
            if name:
                tv["name"] = name
            tv["ip"] = ip or ""
            self._save_config()
            return True

    def delete_tv(self, tv_id):
        with self.lock:
            if tv_id in self.sessions:
                return "sesi_aktif"
            before = len(self.config["tvs"])
            self.config["tvs"] = [t for t in self.config["tvs"] if t["id"] != tv_id]
            if len(self.config["tvs"]) == before:
                return False
            self.runtime.pop(tv_id, None)
            self.pending.pop(tv_id, None)
            self._save_config()
            return True

    def add_console(self, tv_id, ctype):
        with self.lock:
            tv = self._config_tv(tv_id)
            if tv is None or ctype not in CONSOLE_TYPES:
                return None
            self._console_seq += 1
            console = {"id": "c%d" % self._console_seq, "type": ctype}
            tv["consoles"].append(console)
            self._save_config()
            return dict(console)

    def delete_console(self, tv_id, console_id):
        with self.lock:
            tv = self._config_tv(tv_id)
            if tv is None:
                return False
            sess = self.sessions.get(tv_id)
            if sess and sess.get("console_id") == console_id:
                return "sesi_aktif"
            before = len(tv["consoles"])
            tv["consoles"] = [c for c in tv["consoles"] if c["id"] != console_id]
            if len(tv["consoles"]) == before:
                return False
            self._save_config()
            return True

    # ---------- sesi + log ----------
    def _save_sessions(self, force=False):
        now = now_s()
        if not force and now - self._last_session_write < HEARTBEAT_WRITE_S:
            return
        self._last_session_write = now
        tmp = SESSIONS_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.sessions, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(SESSIONS_PATH)

    def _append_log(self, record):
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _finish_session(self, tv_id, end_reason, ended_at=None):
        sess = self.sessions.pop(tv_id, None)
        if sess is None:
            return None
        ended_at = ended_at or now_s()
        elapsed = max(0, int(ended_at - sess["started_at"]))
        if sess["mode"] == "countup":
            nominal = countup_nominal(sess["price_per_hour"], elapsed)
        else:
            nominal = int(sess.get("nominal") or 0)
        record = {
            "session_id": sess["id"],
            "tv_id": tv_id,
            "tv_name": sess.get("tv_name", tv_id),
            "console_type": sess.get("console_type", ""),
            "mode": sess["mode"],
            "package": sess.get("package_title", ""),
            "started_at": fmt_ts(sess["started_at"]),
            "ended_at": fmt_ts(ended_at),
            "duration_seconds": elapsed,
            "duration": fmt_clock(elapsed),
            "nominal": nominal,
            "end_reason": end_reason,
        }
        self._append_log(record)
        self._save_sessions(force=True)
        return record

    def _recover_sessions(self):
        """Startup: sesi tercatat aktif = server mati di tengah sesi
        (mati lampu/crash). Tutup 'terputus' di heartbeat terakhir."""
        try:
            data = json.loads(SESSIONS_PATH.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(data, dict) or not data:
            return
        with self.lock:
            self.sessions = data
            for tv_id in list(data.keys()):
                sess = data[tv_id]
                ended = sess.get("last_heartbeat") or sess.get("started_at") or now_s()
                record = self._finish_session(tv_id, "terputus", ended_at=ended)
                if record:
                    self.recovered.append(record)
            self._save_sessions(force=True)

    def dismiss_recovered(self):
        with self.lock:
            self.recovered = []

    def recent_log(self, limit=50):
        try:
            lines = LOG_PATH.read_text(encoding="utf-8").strip().splitlines()
        except Exception:
            return []
        out = []
        for line in lines[-limit:]:
            try:
                out.append(json.loads(line))
            except Exception:
                continue
        out.reverse()
        return out

    def log_csv(self):
        rows = []
        try:
            for line in LOG_PATH.read_text(encoding="utf-8").strip().splitlines():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
        except Exception:
            pass
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Mulai", "Selesai", "TV", "Konsol", "Mode", "Paket",
                    "Durasi", "Nominal (Rp)", "Keterangan"])
        reason_label = {"selesai": "Selesai", "stop_manual": "Berhenti manual",
                        "terputus": "Terputus (mati lampu/crash)",
                        "diganti": "Diganti sesi baru"}
        for r in rows:
            w.writerow([r.get("started_at", ""), r.get("ended_at", ""),
                        r.get("tv_name", ""), r.get("console_type", ""),
                        "Count Up" if r.get("mode") == "countup" else "Paket",
                        r.get("package", ""), r.get("duration", ""),
                        r.get("nominal", 0),
                        reason_label.get(r.get("end_reason", ""),
                                         r.get("end_reason", ""))])
        return buf.getvalue()

    # ---------- runtime TV ----------
    @staticmethod
    def _blank(tv_id):
        return {
            "tv_id": tv_id, "state": "offline", "mode": "",
            "remaining_seconds": 0, "elapsed_seconds": 0, "total_seconds": 0,
            "package": "", "nominal": 0, "console_type": "", "last_seen": 0.0,
        }

    def report(self, tv_id, body, client_ip):
        with self.lock:
            cfg = self._config_tv(tv_id)
            if cfg is None:
                self.detected[tv_id] = {
                    "tv_id": tv_id, "ip": client_ip, "last_seen": now_s(),
                }
                return
            if client_ip and cfg["ip"] != client_ip:
                cfg["ip"] = client_ip
                self._save_config()
            tv = self.runtime.setdefault(tv_id, self._blank(tv_id))
            state = str(body.get("state") or "idle")
            was_active = tv["state"] == "active"
            tv["state"] = state if state in ("idle", "active") else "idle"
            tv["mode"] = str(body.get("mode") or "")
            tv["remaining_seconds"] = max(0, int(body.get("remaining_seconds") or 0))
            tv["elapsed_seconds"] = max(0, int(body.get("elapsed_seconds") or 0))
            tv["total_seconds"] = max(0, int(body.get("total_seconds") or 0))
            tv["package"] = str(body.get("package") or "")
            tv["nominal"] = int(body.get("nominal") or 0)
            tv["console_type"] = str(body.get("console_type") or "")
            tv["last_seen"] = now_s()
            sess = self.sessions.get(tv_id)
            if sess is not None:
                sess["last_heartbeat"] = now_s()
                self._save_sessions()
                if was_active and tv["state"] == "idle" and sess["mode"] == "package":
                    self._finish_session(tv_id, "selesai")

    def take_command(self, tv_id):
        with self.lock:
            cmd = self.pending.pop(tv_id, None)
        if cmd is None:
            return None
        if now_s() - cmd["created_at"] > COMMAND_TTL_S:
            return None
        return cmd

    def _queue(self, tv_id, action, **kw):
        cmd = {"id": "cmd-%d" % int(now_s() * 1000), "tv_id": tv_id,
               "action": action, "created_at": now_s()}
        cmd.update(kw)
        self.pending[tv_id] = cmd
        return cmd

    def command(self, tv_id, action, console_id="", duration=0, nominal=0,
                title=""):
        with self.lock:
            cfg = self._config_tv(tv_id)
            if cfg is None:
                return None, "TV belum terdaftar"
            tariffs = self.config["tariffs"] or {}
            if action in ("start", "start_countup"):
                console = next((c for c in cfg["consoles"]
                                if c["id"] == console_id), None)
                if console is None:
                    return None, "Pilih konsol dulu (TV ini belum punya konsol?)"
                price = int(tariffs.get(console["type"]) or 0)
                if price <= 0:
                    return None, "Tarif %s belum diatur" % console["type"]
                if tv_id in self.sessions:
                    self._finish_session(tv_id, "diganti")
                mode = "countup" if action == "start_countup" else "package"
                sess = {
                    "id": "s-%d" % int(now_s() * 1000),
                    "tv_id": tv_id, "tv_name": cfg["name"],
                    "console_id": console["id"],
                    "console_type": console["type"],
                    "mode": mode, "package_title": title,
                    "duration_seconds": int(duration or 0),
                    "nominal": int(nominal or 0),
                    "price_per_hour": price,
                    "started_at": now_s(), "last_heartbeat": now_s(),
                }
                self.sessions[tv_id] = sess
                self._save_sessions(force=True)
                cmd = self._queue(
                    tv_id, action,
                    duration_seconds=int(duration or 0),
                    nominal_rupiah=int(nominal or 0),
                    title=title, console_type=console["type"],
                    started_at=int(sess["started_at"]),
                )
                return cmd, None
            if action == "extend":
                sess = self.sessions.get(tv_id)
                if sess is None or sess["mode"] != "package":
                    return None, "Tidak ada sesi paket aktif di TV ini"
                sess["duration_seconds"] = int(sess.get("duration_seconds") or 0) + int(duration)
                sess["nominal"] = int(sess.get("nominal") or 0) + int(nominal)
                sess["last_heartbeat"] = now_s()
                self._save_sessions(force=True)
                cmd = self._queue(tv_id, action,
                                  duration_seconds=int(duration),
                                  nominal_rupiah=int(nominal), title=title)
                return cmd, None
            if action == "stop":
                record = self._finish_session(tv_id, "stop_manual")
                cmd = self._queue(tv_id, action)
                return cmd, record
            return None, "action tidak dikenal"

    def status(self):
        with self.lock:
            now = now_s()
            out = []
            for cfg in sorted(self.config["tvs"], key=tv_sort_key):
                tv = self.runtime.get(cfg["id"], self._blank(cfg["id"]))
                age = now - tv["last_seen"] if tv["last_seen"] else 9999
                online = age <= OFFLINE_AFTER_S
                sess = self.sessions.get(cfg["id"])
                sess_out = None
                if sess is not None:
                    elapsed = max(0, int(now - sess["started_at"]))
                    if sess["mode"] == "countup":
                        nominal_now = countup_nominal(sess["price_per_hour"], elapsed)
                        remaining = 0
                    else:
                        nominal_now = int(sess.get("nominal") or 0)
                        remaining = tv["remaining_seconds"] if online else max(
                            0, int(sess.get("duration_seconds") or 0) - elapsed)
                    sess_out = {
                        "mode": sess["mode"],
                        "console_id": sess.get("console_id", ""),
                        "console_type": sess.get("console_type", ""),
                        "package": sess.get("package_title", ""),
                        "started_at": int(sess["started_at"]),
                        "elapsed_seconds": elapsed,
                        "remaining_seconds": remaining,
                        "nominal": nominal_now,
                        "price_per_hour": sess.get("price_per_hour", 0),
                    }
                out.append({
                    "tv_id": cfg["id"], "name": cfg["name"], "ip": cfg["ip"],
                    "consoles": cfg["consoles"],
                    "state": tv["state"] if online else "offline",
                    "online": online,
                    "last_seen_s": int(age) if age < 9999 else -1,
                    "session": sess_out,
                })
            detected = [
                {"tv_id": d["tv_id"], "ip": d["ip"]}
                for d in sorted(self.detected.values(), key=lambda d: d["tv_id"])
                if now - d["last_seen"] <= OFFLINE_AFTER_S
            ]
            tariffs = self.config["tariffs"]
            return {
                "setup_done": bool(tariffs), "tariffs": tariffs,
                "tvs": out, "detected": detected,
                "recovered": self.recovered, "server_time": int(now),
            }


STORE = Store()


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (time.strftime("%H:%M:%S"), fmt % args), flush=True)

    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path, content_type):
        try:
            data = path.read_bytes()
        except OSError:
            self.send_error(404, "Tidak ditemukan")
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_text(self, text, content_type, filename=None):
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition",
                             'attachment; filename="%s"' % filename)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._send_file(HERE / "index.html", "text/html; charset=utf-8")
        elif path == "/api/status":
            self._send_json(STORE.status())
        elif path == "/api/health":
            self._send_json({"ok": True})
        elif path == "/api/log":
            self._send_json({"ok": True, "log": STORE.recent_log(50)})
        elif path == "/api/log.csv":
            self._send_text(STORE.log_csv(), "text/csv; charset=utf-8",
                            filename="log-billing-ps.csv")
        elif path.startswith("/fonts/"):
            name = path[len("/fonts/"):]
            if ".." in name or "/" in name:
                self.send_error(404, "Tidak ditemukan")
                return
            self._send_file(HERE / "fonts" / name, "font/ttf")
        else:
            self.send_error(404, "Tidak ditemukan")

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        try:
            body = self._read_json()
        except Exception:
            self._send_json({"ok": False, "error": "Body bukan JSON"}, 400)
            return

        if path == "/api/poll":
            tv_id = str(body.get("tv_id") or "").strip().upper()
            if not tv_id:
                self._send_json({"ok": False, "error": "tv_id kosong"}, 400)
                return
            STORE.report(tv_id, body, self.client_address[0])
            cmd = STORE.take_command(tv_id)
            self._send_json({"ok": True, "command": cmd})
            return

        if path == "/api/command":
            tv_id = str(body.get("tv_id") or "").strip().upper()
            action = str(body.get("action") or "").strip().lower()
            if not tv_id:
                self._send_json({"ok": False, "error": "tv_id kosong"}, 400)
                return
            if action not in ("start", "start_countup", "extend", "stop"):
                self._send_json({"ok": False, "error": "action tidak dikenal"}, 400)
                return
            duration = int(body.get("duration_seconds") or 0)
            nominal = int(body.get("nominal_rupiah") or 0)
            title = str(body.get("title") or "")
            console_id = str(body.get("console_id") or "")
            if action in ("start", "extend") and duration <= 0:
                self._send_json({"ok": False,
                                 "error": "duration_seconds harus > 0"}, 400)
                return
            cmd, extra = STORE.command(tv_id, action, console_id, duration,
                                       nominal, title)
            if cmd is None:
                self._send_json({"ok": False, "error": extra}, 400)
                return
            print("[%s] Perintah %s -> %s (%s, %s, Rp%s)"
                  % (time.strftime("%H:%M:%S"), action, tv_id, title or "-",
                     fmt_clock(duration), "{:,}".format(nominal)), flush=True)
            resp = {"ok": True, "command_id": cmd["id"]}
            if isinstance(extra, dict):
                resp["finished"] = extra
            self._send_json(resp)
            return

        if path == "/api/settings":
            raw = body.get("tariffs") or {}
            tariffs = {}
            for t in CONSOLE_TYPES:
                try:
                    tariffs[t] = int(raw.get(t) or 0)
                except (TypeError, ValueError):
                    tariffs[t] = 0
            if any(v <= 0 for v in tariffs.values()):
                self._send_json({"ok": False,
                                 "error": "Tarif PS3, PS4, PS5 harus lebih dari 0"},
                                400)
                return
            saved = STORE.set_tariffs(tariffs)
            print("[%s] Tarif disimpan: %s"
                  % (time.strftime("%H:%M:%S"),
                     ", ".join("%s Rp%s/jam" % (t, "{:,}".format(saved[t]))
                               for t in CONSOLE_TYPES)), flush=True)
            self._send_json({"ok": True, "tariffs": saved})
            return

        if path == "/api/tvs":
            name = str(body.get("name") or "").strip()
            ip = str(body.get("ip") or "").strip()
            tv_id = str(body.get("tv_id") or "").strip().upper() or None
            if not valid_ip(ip):
                self._send_json({"ok": False, "error": "Format IP tidak valid"}, 400)
                return
            tv = STORE.add_tv(name, ip, tv_id)
            print("[%s] TV terdaftar: %s (%s, %s)"
                  % (time.strftime("%H:%M:%S"), tv["id"], tv["name"],
                     tv["ip"] or "-"), flush=True)
            self._send_json({"ok": True, "tv": tv})
            return

        if path == "/api/tvs/update":
            tv_id = str(body.get("tv_id") or "").strip().upper()
            name = str(body.get("name") or "").strip()
            ip = str(body.get("ip") or "").strip()
            if not tv_id:
                self._send_json({"ok": False, "error": "tv_id kosong"}, 400)
                return
            if not valid_ip(ip):
                self._send_json({"ok": False, "error": "Format IP tidak valid"}, 400)
                return
            if not STORE.update_tv(tv_id, name, ip):
                self._send_json({"ok": False, "error": "TV tidak ditemukan"}, 404)
                return
            self._send_json({"ok": True})
            return

        if path == "/api/tvs/delete":
            tv_id = str(body.get("tv_id") or "").strip().upper()
            if not tv_id:
                self._send_json({"ok": False, "error": "tv_id kosong"}, 400)
                return
            result = STORE.delete_tv(tv_id)
            if result == "sesi_aktif":
                self._send_json({"ok": False,
                                 "error": "TV sedang ada sesi aktif — stop dulu"},
                                400)
                return
            if not result:
                self._send_json({"ok": False, "error": "TV tidak ditemukan"}, 404)
                return
            print("[%s] TV dihapus: %s" % (time.strftime("%H:%M:%S"), tv_id),
                  flush=True)
            self._send_json({"ok": True})
            return

        if path == "/api/consoles/add":
            tv_id = str(body.get("tv_id") or "").strip().upper()
            ctype = str(body.get("type") or "").strip().upper()
            console = STORE.add_console(tv_id, ctype)
            if console is None:
                self._send_json({"ok": False,
                                 "error": "TV tidak ditemukan / tipe konsol salah"},
                                400)
                return
            self._send_json({"ok": True, "console": console})
            return

        if path == "/api/consoles/delete":
            tv_id = str(body.get("tv_id") or "").strip().upper()
            console_id = str(body.get("console_id") or "")
            result = STORE.delete_console(tv_id, console_id)
            if result == "sesi_aktif":
                self._send_json({"ok": False,
                                 "error": "Konsol sedang dipakai sesi aktif"}, 400)
                return
            if not result:
                self._send_json({"ok": False,
                                 "error": "Konsol tidak ditemukan"}, 404)
                return
            self._send_json({"ok": True})
            return

        if path == "/api/recovered/dismiss":
            STORE.dismiss_recovered()
            self._send_json({"ok": True})
            return

        self.send_error(404, "Tidak ditemukan")


def main():
    ap = argparse.ArgumentParser(description="Billing PS — Dashboard Server v2")
    ap.add_argument("--host", default="0.0.0.0",
                    help="Alamat bind (default 0.0.0.0 = bisa diakses dari HP satu WiFi)")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print("=" * 60)
    print("Billing PS — Dashboard Server v2 jalan.")
    print("  Dashboard (PC ini) : http://127.0.0.1:%d" % args.port)
    print("  Dashboard (HP/PC lain, satu WiFi) : http://%s:%d"
          % (lan_ip(), args.port))
    print("  Bookmark alamat di atas di HP operator.")
    if not STORE.config["tariffs"]:
        print("  Pertama kali: buka dashboard untuk mengatur tarif PS3/PS4/PS5.")
    if STORE.recovered:
        print("  PERHATIAN: %d sesi terputus dipulihkan ke log "
              "(mati lampu/crash sebelumnya)." % len(STORE.recovered))
    print("  Log sesi: log.jsonl (unduh CSV dari dashboard).")
    print("  Supaya alamat tidak berubah: set IP statis / DHCP reservation")
    print("  untuk PC ini di router (lihat START_HERE.md).")
    print("  Berhenti: Ctrl+C. Semua lokal, tanpa internet.")
    print("=" * 60, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer berhenti.")
        server.shutdown()


if __name__ == "__main__":
    main()
