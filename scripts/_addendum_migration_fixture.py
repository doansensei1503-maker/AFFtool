import os
import sqlite3
from pathlib import Path

root = Path(r"D:\appfilate\tool")
web = root / ".tmp" / "add-web"
desk = root / ".tmp" / "add-desk"


def fill(path: Path, marker: str) -> None:
    c = sqlite3.connect(path)
    c.execute(
        "INSERT INTO products(id,name,product_id,platform,price,collected_at,last_updated) VALUES(1,?,?,?,?,?,?)",
        (f"SP {marker}", f"SKU-{marker}", "shopee", 100000, "2026-01-01", "2026-01-01"),
    )
    c.execute(
        "INSERT INTO ai_conversations(id,title,created_at,updated_at) VALUES(1,?,?,?)",
        ("Same title", "2026-01-01", "2026-01-01"),
    )
    c.execute(
        "INSERT INTO ai_messages(id,conversation_id,role,content,created_at) VALUES(1,1,'user',?,?)",
        (f"Message {marker}", "2026-01-01"),
    )
    c.execute(
        "INSERT INTO ai_usage(id,day,provider,model,ok,input_tokens,output_tokens) "
        "VALUES(1,'2026-01-01','test','m',1,10,5)"
    )
    c.execute(
        "INSERT INTO reviews(id,product_id,rating,review_text,collected_at) VALUES(1,1,5,?,?)",
        (f"Review {marker}", "2026-01-01"),
    )
    c.commit()
    c.close()


fill(web / "affiliate.db", "WEB")
fill(desk / "affiliate.db", "DESK")
(web / "secrets" / "genzshop_api_key.bin").write_bytes(b"web-old-credential")
(desk / "secrets" / "genzshop_api_key.bin").write_bytes(b"desk-new-credential")
print("fixtures seeded")
