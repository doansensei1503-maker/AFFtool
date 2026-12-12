"""Controlled, redacted diagnostic for the gateway's HTTP 400 on Carbon.

Sends a MINIMAL live probe ONLY when run explicitly by the operator. Prints no
credential, no prompt containing business data — only status, error body (with
any key redacted) and parsed usage. Each hypothesis is a separate request.
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.ai import secrets as ai_secrets
from app.ai.manager import GenzShopProvider, _opener, _error_detail  # noqa

BASE = "https://1gw.gwai.cloud"
MODEL = os.environ.get("PROBE_MODEL", "gemini-4-carbon")
KEY = ai_secrets.load_api_key("data/secrets/genzshop_api_key.bin")


def raw_post(label, path, body, extra_headers=None, key=KEY):
    import urllib.request
    headers = {"Content-Type": "application/json",
               "anthropic-version": "2023-06-01",
               "User-Agent": "afftool/0.3 (+https://github.com/doansensei1503-maker/AFFtool)",
               "Authorization": f"Bearer {key}"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers=headers, method="POST")
    t0 = time.time()
    try:
        with _opener.open(req, timeout=45) as r:
            raw = r.read(64000).decode(errors="replace")
            print(f"[{label}] HTTP {r.status} latency={int((time.time()-t0)*1000)}ms")
            try:
                d = json.loads(raw)
                if d.get("error"):
                    print("  error:", json.dumps(d["error"], ensure_ascii=False)[:220])
                else:
                    print("  content:", [b.get("text", "")[:60] for b in d.get("content", []) if b.get("type") == "text"])
                    print("  model:", d.get("model"), "usage:", d.get("usage"))
            except ValueError:
                print("  body(not json):", raw[:150])
    except Exception as e:
        detail = _error_detail(e, secret=key) if hasattr(e, "code") else str(e)[:200]
        print(f"[{label}] FAIL {detail[:220]}")


def main():
    if not KEY:
        print("NO KEY — abort"); return 1
    print(f"model={MODEL} key_present=True base={BASE}")
    # H1: canonical Anthropic Messages (current client)
    raw_post("H1-canonical", "/v1/messages",
             {"model": MODEL, "max_tokens": 16,
              "messages": [{"role": "user", "content": "Reply exactly: OK"}]})
    # H2: explicit system field + user turn
    raw_post("H2-with-system", "/v1/messages",
             {"model": MODEL, "max_tokens": 16, "system": "Reply with OK only.",
              "messages": [{"role": "user", "content": "ping"}]})
    # H3: larger max_tokens (some gateways reject very small values)
    raw_post("H3-max64", "/v1/messages",
             {"model": MODEL, "max_tokens": 64,
              "messages": [{"role": "user", "content": "Reply exactly: OK"}]})
    # H4: no anthropic-version header
    import urllib.request
    body = json.dumps({"model": MODEL, "max_tokens": 16,
                       "messages": [{"role": "user", "content": "Reply exactly: OK"}]}).encode()
    req = urllib.request.Request(BASE + "/v1/messages", data=body,
        headers={"Content-Type": "application/json",
                 "User-Agent": "afftool/0.3",
                 "Authorization": f"Bearer {KEY}"}, method="POST")
    try:
        with _opener.open(req, timeout=45) as r:
            print(f"[H4-no-version] HTTP {r.status} body={r.read(200).decode(errors='replace')[:150]}")
    except Exception as e:
        print("[H4-no-version] FAIL", (_error_detail(e, secret=KEY) if hasattr(e, "code") else str(e))[:220])
    return 0


if __name__ == "__main__":
    sys.exit(main())
