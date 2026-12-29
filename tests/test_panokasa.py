"""Unit & API integration tests for PanoKasa."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path

os.environ["PANOKASA_NO_SEED"] = "1"

import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.classifier import apply_transform, classify_text
from core.clipboard_win import ClipboardMonitor
from core.server import start_server
from core.storage import Storage
from core.tray import parse_hotkey


class ClassifierTests(unittest.TestCase):
    def test_color_url_code_detection(self) -> None:
        c = classify_text("#38bdf8")
        self.assertEqual(c.kind, "color")

        u = classify_text("https://ardakaya.tr/pricelens/")
        self.assertEqual(u.kind, "url")
        self.assertEqual(u.domain_or_meta, "ardakaya.tr")

        py = classify_text("from fastapi import FastAPI\ndef health():\n    return {'ok': True}")
        self.assertEqual(py.kind, "code")
        self.assertEqual(py.lang, "python")

    def test_sensitive_masking(self) -> None:
        sec = classify_text("AIzaSyD1234567890ABCDEFGHIJKLMNOPQ")
        self.assertTrue(sec.is_sensitive)
        self.assertEqual(sec.kind, "sensitive")
        self.assertIn("••••••••", sec.preview)
        self.assertNotIn("ABCDEFGHIJKLMNOPQ", sec.preview)

        iban = classify_text("TR33 0006 1005 1978 6457 8413 26")
        self.assertTrue(iban.is_sensitive)

    def test_transforms(self) -> None:
        ok, pretty = apply_transform('{"a":1,"b":2}', "json_pretty")
        self.assertTrue(ok)
        self.assertIn("\n", pretty)

        ok_bad, _ = apply_transform("{not json", "json_pretty")
        self.assertFalse(ok_bad)

        ok_b64, dec = apply_transform("UGFub0thc2E=", "b64_decode")
        self.assertTrue(ok_b64)
        self.assertEqual(dec, "PanoKasa")

        ok_tr, ascii_txt = apply_transform("Şeker Çağı Öğrenci Üzüm", "ascii_tr")
        self.assertTrue(ok_tr)
        self.assertEqual(ascii_txt, "Seker Cagi Ogrenci Uzum")


class HotkeyTests(unittest.TestCase):
    def test_parse_hotkey(self) -> None:
        mods, vk, norm = parse_hotkey("alt+s")
        self.assertEqual(norm, "Alt+S")
        self.assertEqual(vk, ord("S"))
        self.assertTrue(mods & 0x0001)

        _, vk2, norm2 = parse_hotkey("ctrl + shift + v")
        self.assertEqual(norm2, "Ctrl+Shift+V")
        self.assertEqual(vk2, ord("V"))

        with self.assertRaises(ValueError):
            parse_hotkey("S")


class StorageAndServerTests(unittest.TestCase):
    def test_storage_fts_ocr_and_pin(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = Storage(Path(td))
            id1 = st.add_clip(kind="text", content="fastapi websocket sunucusu", preview="fastapi websocket", meta="text")
            id2 = st.add_clip(kind="image", preview="Ekran Görüntüsü", image_file="x.png", meta="100x100 PNG")
            st.update_ocr_text(id2, "Hata kodu 404 odeme basarisiz")

            # Dedup copy increments copy_count instead of duplicating row
            id1_dup = st.add_clip(kind="text", content="fastapi websocket sunucusu", preview="fastapi websocket")
            self.assertEqual(id1, id1_dup)
            self.assertEqual(st.get_clip(id1)["copy_count"], 2)

            # Search screenshot by OCR text
            hits = st.search_clips("404")
            self.assertEqual([h["id"] for h in hits], [id2])

            st.toggle_pin(id1)
            removed = st.clear_unpinned()
            self.assertEqual(removed, 1)
            self.assertIsNotNone(st.get_clip(id1))
            self.assertIsNone(st.get_clip(id2))

    def test_http_server_api(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = Storage(Path(td))
            st.add_clip(
                kind="sensitive",
                content="AIzaSySecretTokenValue1234567890",
                preview="AIzaS••••••••7890",
                is_sensitive=1,
            )
            mon = ClipboardMonitor(st)
            srv, url = start_server(
                ui_dir=ROOT / "ui",
                storage=st,
                monitor=mon,
                rebind_hotkey=lambda s: (True, parse_hotkey(s)[2]),
                on_hide_window=lambda: None,
            )
            try:
                with urllib.request.urlopen(f"{url}/api/clips") as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(data["items"]), 1)
                self.assertEqual(data["items"][0]["content"], "")
                self.assertTrue(data["items"][0]["masked"])

                clip_id = data["items"][0]["id"]
                req = urllib.request.Request(
                    f"{url}/api/reveal",
                    data=json.dumps({"id": clip_id}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    rev = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(rev["content"], "AIzaSySecretTokenValue1234567890")
            finally:
                srv.shutdown()


if __name__ == "__main__":
    unittest.main()
