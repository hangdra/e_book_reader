# -*- coding: utf-8 -*-
"""书库阅读器的一符号一句末停顿设置：持久化、校验与 boot 注入。"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


class ReaderPauseSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        (ROOT / ".tmp").mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(prefix="ebook-pause-", dir=str(ROOT / ".tmp")))
        self.library = server.Library(self.tmp)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_update_settings_normalizes_reader_pauses(self) -> None:
        doc = self.library.update_settings({
            "reader": {
                "pause_source": "custom",
                "pauses": {"。": 123, "！": -5, "…": 99999, "unknown": 10},
            }
        })
        reader = doc["reader"]
        assert reader["pause_source"] == "custom"
        pauses = reader["pauses"]
        assert pauses["。"] == 123
        assert pauses["！"] == 0
        assert pauses["…"] == 10000
        assert "unknown" not in pauses
        # 未提交的符号填默认值
        assert pauses["；"] == server.PAUSE_DEFAULTS["；"]
        assert pauses["default"] == 220
        assert pauses["empty"] == 200

    def test_invalid_pause_source_falls_back_to_server(self) -> None:
        doc = self.library.update_settings({
            "reader": {"pause_source": "other", "pauses": {"。": 300}}
        })
        assert doc["reader"]["pause_source"] == "server"
        assert doc["reader"]["pauses"]["。"] == 300
        assert not any(doc["reader"]["pause_overrides"].values())

    def test_pause_overrides_per_symbol(self) -> None:
        doc = self.library.update_settings({
            "reader": {
                "pause_source": "custom",
                "pauses": {"。": 510, "！": 290},
                "pause_overrides": {"。": True, "！": False, "，": True},
            }
        })
        reader = doc["reader"]
        overrides = reader["pause_overrides"]
        assert set(overrides) == set(server.PAUSE_KEYS)
        assert overrides["。"] is True
        assert overrides["！"] is False
        assert overrides["，"] is True
        # 未显式给出的符号沿用旧版 pause_source=custom 的默认（全部打开）
        assert overrides["？"] is True
        assert reader["pauses"]["。"] == 510
        # 全部关闭时 pause_source 归一为 server
        doc = self.library.update_settings({
            "reader": {
                "pause_overrides": {key: False for key in server.PAUSE_KEYS},
            }
        })
        assert doc["reader"]["pause_source"] == "server"

    def test_pause_overrides_default_from_legacy_source(self) -> None:
        server_default = server.normalize_reader_settings({"pause_source": "server"})
        assert not any(server_default["pause_overrides"].values())
        custom = server.normalize_reader_settings({"pause_source": "custom"})
        assert all(custom["pause_overrides"].values())

    def test_boot_and_reader_html_expose_settings(self) -> None:
        self.library.update_settings({
            "reader": {"pause_source": "custom", "pauses": {"。": 222}}
        })
        state = self.library.state()
        assert state["settings"]["reader"]["pauses"]["。"] == 222
        boot = self.library.boot()
        assert boot["settings"]["reader"]["pause_source"] == "custom"
        html = self.library.reader_html("127.0.0.1:8000").decode("utf-8")
        match = re.search(r"window\.__LIBRARY_BOOT__=(\{.*?\});</script>", html, re.S)
        assert match is not None
        data = json.loads(match.group(1))
        assert data["settings"]["reader"]["pauses"]["。"] == 222
        assert "pause-settings.js" in html
        assert "pauseCfg" in html

    def test_pause_js_defaults_match_server_and_compute_pauses(self) -> None:
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("没有 Node")
        script = (
            "const P=require(" + json.dumps(str(ROOT / "web" / "pause-settings.js")) + ");"
            "console.log(JSON.stringify({defaults:P.DEFAULTS,"
            "symbols:P.SYMBOLS.map(x=>x.key),"
            "norm:P.normalize({'。':123,'bad':1,'！':-8}),"
            "ovServer:P.normalizeOverrides(null,'server'),"
            "ovCustom:P.normalizeOverrides(null,'custom'),"
            "ovMix:P.normalizeOverrides({'。':true,'！':false},'server'),"
            "isOn:P.isOverridden('你好。',P.normalizeOverrides({'。':true,'！':false},'server')),"
            "isOff:P.isOverridden('你好！',P.normalizeOverrides({'。':true,'！':false},'server')),"
            "isDefault:P.isOverridden('你好',P.normalizeOverrides({'。':true,'！':false},'server')),"
            "p1:P.pauseMs('你好。'),"
            "p2:P.pauseMs('“你好。”'),"
            "p3:P.pauseMs('”'),"
            "p4:P.pauseMs('某', {'default': 77})}));"
        )
        out = subprocess.check_output([node, "-e", script], text=True, encoding="utf-8")
        data = json.loads(out)
        assert data["defaults"] == server.PAUSE_DEFAULTS
        assert set(data["symbols"]) == set(server.PAUSE_KEYS)
        assert data["norm"]["。"] == 123
        assert data["norm"]["！"] == 0
        assert "bad" not in data["norm"]
        assert data["p1"] == server.PAUSE_DEFAULTS["。"]
        assert data["p2"] == server.PAUSE_DEFAULTS["。"]
        assert data["p3"] == server.PAUSE_DEFAULTS["empty"]
        assert data["p4"] == 77
        assert not any(data["ovServer"].values())
        assert all(data["ovCustom"].values())
        assert data["ovMix"]["。"] is True
        assert data["ovMix"]["！"] is False
        assert data["isOn"] is True
        assert data["isOff"] is False
        assert data["isDefault"] is False


if __name__ == "__main__":
    unittest.main()
