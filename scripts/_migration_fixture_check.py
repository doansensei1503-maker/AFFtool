import os
import sqlite3
import sys
import tempfile
from importlib import reload
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
from app import db as _app_db  # noqa: F401

schema = Path("app/schema.sql").read_text(encoding="utf-8")
root = Path(tempfile.mkdtemp())
web = root / "web"
desk = root / "desk"
web.mkdir()
desk.mkdir()
w = sqlite3.connect(web / "affiliate.db")
d = sqlite3.connect(desk / "affiliate.db")
w.executescript(schema)
d.executescript(schema)
w.execute("insert into products(id,product_id,name,platform,price,commission_rate,collected_at,last_updated) values(1,'A1','Alpha','shopee',100000,10,'2026-01-01','2026-01-01')")
w.execute("insert into ai_conversations(id,title,created_at) values(1,'Same title','2026-01-01')")
w.execute("insert into ai_messages(id,conversation_id,role,content,created_at) values(1,1,'user','Alpha message','2026-01-01')")
d.execute("insert into products(id,product_id,name,platform,price,commission_rate,collected_at,last_updated) values(1,'B1','Beta','shopee',200000,10,'2026-01-01','2026-01-01')")
d.execute("insert into ai_conversations(id,title,created_at) values(1,'Same title','2026-01-01')")
d.execute("insert into ai_messages(id,conversation_id,role,content,created_at) values(1,1,'user','Beta message','2026-01-01')")
w.commit()
d.commit()
w.close()
d.close()
os.environ["AFFTOOL_WEB_DIR"] = str(web)
os.environ["AFFTOOL_DESK_DIR"] = str(desk)
import scripts.migrate_web_to_desktop as m
m = reload(m)
m.migrate()
m.migrate()  # idempotent rerun must not duplicate or relink existing rows
c = sqlite3.connect(desk / "affiliate.db")
print("PRODUCTS", list(c.execute("select id,product_id,name from products order by id")))
print("CONVS", list(c.execute("select id,title from ai_conversations order by id")))
print("MSGS", list(c.execute("select id,conversation_id,content from ai_messages order by id")))
print("FK", list(c.execute("pragma foreign_key_check")))
c.close()
