"""Regression: image mode must never send a normal chat generation request."""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_image_mode_is_explicitly_blocked_before_chat():
    html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    guard = re.search(
        r'async function sendChat\([\s\S]{0,800}?if \(CHAT\.mode === "image"\)\{([\s\S]{0,500}?)\}', html)
    assert guard, "image mode guard missing in sendChat"
    body = guard.group(1)
    assert "IMAGE_NOT_SUPPORTED" in body
    assert "return;" in body
    # The guard must appear before any /api/ai/chat call in the function.
    fn = html.split("async function sendChat(", 1)[1].split("\nasync function ", 1)[0]
    assert fn.index("CHAT.mode === \"image\"") < fn.index("/api/ai/chat")
