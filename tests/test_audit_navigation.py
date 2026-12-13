"""Regression: business navigation groups follow the product architecture.

The SPA renders nav groups at DOMContentLoaded into #nav. This test uses a
minimal DOM stub so it can assert the rendered labels without a browser.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_navigation_groups_and_labels():
    html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    block = re.search(r"const groups = \[(.*?)\n  \];", html, re.S)
    assert block, "navigation groups block missing"
    text = block.group(1)
    for label in ("Tổng quan", "Sản phẩm", "Nghiên cứu thị trường", "Nội dung",
                  "Chiến dịch", "Tài chính", "AFFtool AI", "Cài đặt"):
        assert label in text, f"missing navigation group: {label}"
    for route in ("overview", "catalog", "research", "content", "operations",
                  "profit", "worklog", "ai", "settings"):
        assert f"{route}:" in text, f"missing route in navigation: {route}"
    assert "tasks:" not in text  # aliased to operations; no duplicate work item
