import hashlib
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

WEB = Path(r'D:\appfilate\tool\data')
DESK = Path(os.environ['LOCALAPPDATA']) / 'AFFtool'
STAMP = datetime.now().strftime('%Y%m%d-%H%M%S')


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def table_columns(conn, table):
    return [r[1] for r in conn.execute(f'pragma table_info({table})')]


def table_rows(conn, table):
    cols = table_columns(conn, table)
    return cols, [tuple(r) for r in conn.execute(f'select * from {table}')]


def identity(row, cols):
    d = dict(zip(cols, row))
    for key in ('request_id', 'result_id', 'id', 'task_id'):
        if d.get(key):
            return key, str(d[key])
    return None, None


for root in (WEB, DESK):
    path = root / 'affiliate.db'
    shutil.copy2(path, root / f'affiliate.db.bak-{STAMP}-migration')
    print('BACKUP', path.name, digest(path)[:16])

web = sqlite3.connect(f'file:{WEB / "affiliate.db"}?mode=ro', uri=True)
desk = sqlite3.connect(f'file:{DESK / "affiliate.db"}?mode=rw', uri=True)
assert web.execute('pragma integrity_check').fetchone()[0] == 'ok'
assert desk.execute('pragma integrity_check').fetchone()[0] == 'ok'

# 1. Existing valid credential: copy encrypted blob only. Never decrypt/output it.
src_key = WEB / 'secrets' / 'genzshop_api_key.bin'
dst_key = DESK / 'secrets' / 'genzshop_api_key.bin'
if src_key.is_file() and (not dst_key.is_file() or digest(src_key) != digest(dst_key)):
    if dst_key.is_file():
        shutil.copy2(dst_key, dst_key.with_name(dst_key.name + f'.bak-{STAMP}'))
    dst_key.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_key, dst_key)
    print('CREDENTIAL migrated (encrypted blob; value not inspected/output)')
else:
    print('CREDENTIAL unchanged')

# 2. AI configuration settings: only missing desktop keys are inserted.
web_settings = dict(web.execute('select key, value from settings'))
desk_settings = dict(desk.execute('select key, value from settings'))
config_prefixes = ('ai_', 'ai.', 'gateway_', 'provider_')  # explicit AI settings only
added_settings = 0
for key, value in sorted(web_settings.items()):
    if key.startswith(config_prefixes) and key not in desk_settings:
        desk.execute('insert into settings(key,value,updated_at) values(?,?,?)',
                     (key, value, datetime.now(timezone.utc).isoformat()))
        added_settings += 1
print('SETTINGS added', added_settings)

# 3. Conversation history and messages: dedupe by explicit IDs.
added_convs = added_msgs = 0
for cols, rows in [table_rows(web, 'ai_conversations')]:
    for row in rows:
        d = dict(zip(cols, row))
        exists = desk.execute('select 1 from ai_conversations where id=?', (d['id'],)).fetchone()
        if not exists:
            desk.execute('insert into ai_conversations(id,title,created_at,updated_at,archived,pinned) values(?,?,?,?,?,?)',
                         (d['id'], d['title'], d.get('created_at', ''), d.get('updated_at', ''),
                          d.get('archived', 0), d.get('pinned', 0)))
            added_convs += 1
cols, rows = table_rows(web, 'ai_messages')
for row in rows:
    d = dict(zip(cols, row))
    exists = desk.execute('select 1 from ai_messages where id=?', (d['id'],)).fetchone()
    if not exists:
        desk.execute('insert into ai_messages(id,conversation_id,role,content,model,input_tokens,output_tokens,created_at) values(?,?,?,?,?,?,?,?)',
                     tuple(d.get(c) for c in ['id', 'conversation_id', 'role', 'content', 'model',
                                              'input_tokens', 'output_tokens', 'created_at']))
        added_msgs += 1
print('CONVERSATIONS added', added_convs, 'MESSAGES added', added_msgs)

# 4. Usage records: dedupe by request_id, then by natural key.
added_usage = 0
cols, rows = table_rows(web, 'ai_usage')
for row in rows:
    d = dict(zip(cols, row))
    if d.get('request_id') and desk.execute('select 1 from ai_usage where request_id=?', (d['request_id'],)).fetchone():
        continue
    key = (d.get('day'), d.get('provider'), d.get('model'), d.get('ts_local'),
           d.get('input_tokens'), d.get('output_tokens'))
    if desk.execute('select 1 from ai_usage where day=? and provider=? and model=? and ts_local=? and input_tokens=? and output_tokens=?', key).fetchone():
        continue
    placeholders = ','.join('?' for _ in cols)
    desk.execute(f'insert into ai_usage({",".join(cols)}) values({placeholders})', row)
    added_usage += 1
print('USAGE added', added_usage)

# 5. Product records: dedupe by canonical product_id / URL / name+platform.
added_products = 0
cols, rows = table_rows(web, 'products')
for row in rows:
    d = dict(zip(cols, row))
    duplicate = False
    if d.get('product_id') and desk.execute('select 1 from products where product_id=?', (d['product_id'],)).fetchone():
        duplicate = True
    elif d.get('product_url') and desk.execute('select 1 from products where product_url=?', (d['product_url'],)).fetchone():
        duplicate = True
    elif desk.execute('select 1 from products where name=? and platform=? and price=?',
                      (d.get('name'), d.get('platform'), d.get('price'))).fetchone():
        duplicate = True
    if duplicate:
        continue
    placeholders = ','.join('?' for _ in cols)
    desk.execute(f'insert into products({",".join(cols)}) values({placeholders})', row)
    added_products += 1
print('PRODUCTS added', added_products)

desk.commit()
print('DESKTOP integrity after migration:', desk.execute('pragma integrity_check').fetchone()[0])
web.close()
desk.close()
