"""Sumber video: ambil dari Google Drive (lewat Apps Script dashboard), lalu
taruh sementara sebagai asset GitHub Release supaya punya URL publik untuk uploadFileV3.
Asset dihapus lagi setelah selesai.

Env: APPS_SCRIPT_URL, APPS_SCRIPT_PIN, GITHUB_TOKEN, GITHUB_REPOSITORY
"""
import base64
import os
import re
import time

import requests

TAG = "vsphone-temp"


def drive(body):
    url, pin = os.environ.get("APPS_SCRIPT_URL", ""), os.environ.get("APPS_SCRIPT_PIN", "")
    if not url or not pin:
        raise RuntimeError("APPS_SCRIPT_URL / APPS_SCRIPT_PIN belum diisi di GitHub Secrets")
    r = requests.post(url, data=__import__("json").dumps({"key": pin, **body}),
                      headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=120)
    j = r.json()
    if not j.get("ok"):
        raise RuntimeError("Apps Script: " + str(j.get("error")))
    return j


def latest_video():
    """Video terbaru dari folder Konten Roblox (semua subfolder tanggal)."""
    best = None
    for g in drive({"action": "videos"}).get("groups", []):
        for f in g.get("files", []):
            if f.get("mime", "").startswith("video/") and (not best or f.get("t", 0) > best.get("t", 0)):
                best = {**f, "folder": g.get("folder")}
    if not best:
        raise RuntimeError("Tidak ada video di folder Konten Roblox")
    return best


def download_drive(file_id, path, chunk=6 * 1024 * 1024):
    start, total = 0, None
    with open(path, "wb") as f:
        while total is None or start < total:
            for k in range(3):
                try:
                    j = drive({"action": "chunk", "id": file_id, "start": start, "size": chunk})
                    break
                except Exception:
                    if k == 2:
                        raise
                    time.sleep(3)
            total = j["total"]
            data = base64.b64decode(j.get("data") or "")
            if not data:
                break
            f.write(data)
            start += len(data)
    return path


class TempHost:
    """Asset sementara di GitHub Release (repo publik → URL bisa diunduh VSPhone)."""

    def __init__(self):
        self.repo = os.environ["GITHUB_REPOSITORY"]
        self.h = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}
        r = requests.get(f"https://api.github.com/repos/{self.repo}/releases/tags/{TAG}", headers=self.h, timeout=30)
        if r.status_code == 404:
            r = requests.post(f"https://api.github.com/repos/{self.repo}/releases", headers=self.h, timeout=30,
                              json={"tag_name": TAG, "name": "VSPhone temp (otomatis, jangan dipakai)",
                                    "body": "File sementara untuk dikirim ke cloud phone. Dihapus otomatis.",
                                    "prerelease": True})
        r.raise_for_status()
        self.rel = r.json()
        self.assets = []

    def put(self, path, name):
        base, ext = os.path.splitext(re.sub(r"[^\w.-]", "_", name))
        name = f"{base}_{int(time.time() * 1000) % 10**8}{ext}"  # nama unik → tidak bentrok dengan sisa asset lama
        for a in self.rel.get("assets", []):  # hapus sisa lama dengan nama sama
            if a["name"] == name:
                requests.delete(a["url"], headers=self.h, timeout=30)
        up = self.rel["upload_url"].split("{")[0] + f"?name={name}"
        with open(path, "rb") as f:
            r = requests.post(up, headers={**self.h, "Content-Type": "application/octet-stream"}, data=f, timeout=600)
        r.raise_for_status()
        a = r.json()
        self.assets.append(a)
        return a["browser_download_url"]

    def cleanup(self):
        for a in self.assets:
            try:
                requests.delete(a["url"], headers=self.h, timeout=30)
            except Exception:
                pass
