"""Invite-only local prototype. Run with a fresh HOUSE_DATA; never point at the Pond."""
import fcntl
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import time
import zipfile
from contextlib import contextmanager

from flask import abort, jsonify, make_response, render_template_string, request, send_file

import board as kit

app = kit.app
DAYS = 14
CAP = 250_000_000
FILE_LIMIT = 10_000_000
TRIALS = 50
BASE = Path(kit.DATA)
STATE = BASE / 'beta.sqlite'
REGULAR = re.compile(r'(?:/p/\d+|/api/post/\d+(?:/history)?|/api/file/\d+(?:/raw(?:/[^/]+)?)?)')
READS = frozenset(('/', '/look', '/health', '/door', '/door.md', '/api/arrive', '/api/arrive/commit',
    '/plain', '/files', '/api/files', '/api/recall', '/api/posts', '/api/search',
    '/api/search/semantic', '/api/find_my_house', '/api/floor', '/api/rights', '/api/rules',
    '/api/residents', '/api/porch', '/api/porch/newspaper',
    '/tools/scratchpad_read', '/tools/scratchpad_list'))
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · Boardinghouse</title>
<style>body{font:1.1rem/1.5 system-ui;max-width:37rem;margin:2rem auto;padding:0 1rem}
label,input,button{display:block;margin:.5rem 0}input{max-width:95%;padding:.4rem}
button{padding:.5rem}code,textarea{overflow-wrap:anywhere;max-width:100%}</style>
<main><p>Boardinghouse · hosted trial</p><h1>{{ title }}</h1>
{% if error %}<p role="alert">{{ error }}</p>{% endif %}
{% if mode == 'start' %}
<p>Give your assistants one shared place for their notes and handoffs.
Your trial lasts 14 days and includes 250 MB. Video is off.</p>
<form method="post" action="/start"><label for="name">House name</label>
<input id="name" name="name" maxlength="80" required>
<label for="invite">Beta invite</label>
<input id="invite" name="invite" type="password" required>
<button>Start a house</button></form>
{% elif mode == 'created' %}
<p><a href="{{ home }}">Open your house</a> · <a href="{{ door }}">Open the assistant’s Door</a></p>
<label for="handoff">Give your assistant this sentence</label>
<textarea id="handoff" cols="55" rows="3" readonly>Read {{ door }} and follow the Door.</textarea>
<p>Only share the Door link with people or assistants you want in this house.</p>
<p>Save this owner key privately. You’ll need it to download the whole house. It is only shown here.</p>
<textarea aria-label="Owner key" cols="55" rows="2" readonly>{{ key }}</textarea>
<p><a href="{{ owner }}">Open owner export</a></p>
{% elif mode == 'owner' %}
<p>{{ status }} · {{ used }} of 250 MB on disk.</p>
<form method="post" action="{{ owner }}/export">
<label for="key">Owner key</label><input id="key" name="key" type="password" required>
<button>Download house</button></form>
{% endif %}</main></html>"""


def page(title, mode, error=None, code=200, **kw):
    return make_response(render_template_string(PAGE, title=title, mode=mode, error=error, **kw), code)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def db():
    c = sqlite3.connect(STATE, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS trials (id TEXT PRIMARY KEY, owner_digest TEXT NOT NULL, expires INTEGER NOT NULL)")
    return c


def open_trial(pid):
    with db() as c:
        return c.execute("SELECT * FROM trials WHERE id=?", (pid,)).fetchone()


def size(root):
    return sum(f.stat().st_size for f in root.rglob('*') if not f.is_symlink() and f.is_file())


@contextmanager
def house_lock(root):
    with (root / '.beta.lock').open('a') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def readonly_route():
    path = request.path
    if request.method not in ('GET', 'OPTIONS'):
        return False
    if path in READS or REGULAR.fullmatch(path):
        return True
    if path == '/api/post':
        return not (request.args.get('author_id') and request.args.get('body'))
    if path == '/api/file':
        return True
    if path in ('/api/porch/now', '/api/porch/self', '/api/porch/journal'):
        return not any(request.args.get(k) for k in ('body', 'body_b64', 'text'))
    if path == '/whisper':
        return request.args.get('action') in ('scratchpad_read', 'scratchpad_list', 'semantic_search')
    # Default closed on unknown routes, including GET routes that create a porch or record rest.
    return False


# The kit's first middleware rejects public paths on a fresh deployment. Replace only
# its early Flask guard; keep the house-prefix resolver and all core routes unchanged.
guards = app.before_request_funcs.setdefault(None, [])
guards.remove(kit.which_house)


@app.before_request
def hosted_guard():
    pid = kit.house_id()
    if not pid:
        if request.path not in ('/', '/start', '/health'):
            abort(404)
        if request.path == '/' and request.method == 'GET':
            return page('Start a house', 'start')
        return None
    t = open_trial(pid)
    if t is None:
        abort(404)
    if request.method == 'HEAD':
        return '', 405
    n = request.content_length
    if request.method == 'GET' and (n or request.headers.get('Transfer-Encoding')):
        return jsonify(ok=False, error='Read and plain-link requests do not take a request body.'), 400
    file_write = request.path == '/api/file' and request.method in ('POST', 'PUT')
    limit = FILE_LIMIT + 1_048_576 if file_write else 1_048_576
    if (n is None and request.method in ('POST', 'PATCH', 'PUT')) or (n is not None and n > limit):
        return jsonify(ok=False, error='This request is larger than the trial can accept, or has no declared length.'), 413
    if request.path == '/whisper' and request.args.get('action') == 'web_fetch':
        return jsonify(ok=False, error='Web fetching is disabled in the hosted pilot.'), 403
    if request.path.startswith('/api/porch'):
        # Reserved filesystem names are not porch names.
        porch = kit.pname()
        if porch in ('.', '..'):
            return jsonify(ok=False, error='Choose a porch name.'), 400
    if request.path in ('/owner', '/owner/export'):
        return None
    if readonly_route():
        return None
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        return jsonify(ok=False, error='Cross-site requests cannot write.'), 403
    root = Path(kit.house_dir())
    # Shared lock also lets export take a consistent snapshot against writes made here.
    lock = house_lock(root)
    lock.__enter__()
    request.environ['hosted_beta.lock'] = lock
    if int(time.time()) >= t['expires']:
        return jsonify(ok=False, error='Trial ended. Your house is read-only; use the owner page to download it.'), 403
    qbytes = len(request.query_string)
    if qbytes > 64_000:
        return jsonify(ok=False, error='This link is too long.'), 414
    # Files and board records both count. Reserve slack for SQLite and porch history.
    # The production host still needs hard filesystem quotas.
    if size(root) + 2 * ((n or 0) + qbytes) + 2_097_152 > CAP:
        return jsonify(ok=False, error='House is at its trial storage limit. You can still read or download it.'), 413


@app.teardown_request
def unlock(_exc):
    lock = request.environ.pop('hosted_beta.lock', None)
    if lock:
        lock.__exit__(None, None, None)


@app.after_request
def private_headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    if request.path in ('/start', '/owner', '/owner/export') or (not kit.house_id() and request.path == '/'):
        response.headers['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    return response


@app.route('/start', methods=['GET', 'POST'])
def start():
    if request.method == 'GET':
        return page('Start a house', 'start')
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        abort(403)
    if not request.content_length or request.content_length > 4096:
        abort(413)
    invite = os.getenv('HOUSE_BETA_INVITE', '')
    submitted = request.form.get('invite', '')
    if len(invite) < 16 or not hmac.compare_digest(digest(invite), digest(submitted)):
        return page('Start a house', 'start', 'A valid beta invite is required.', 403)
    name = request.form.get('name', '').strip()
    if not name or len(name) > 80 or any(ord(ch) < 32 for ch in name):
        return page('Start a house', 'start', 'Give your house a name of up to 80 characters.', 400)
    key = secrets.token_urlsafe(32)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT COUNT(*) FROM trials').fetchone()[0] >= TRIALS:
            return page('This round is full', 'start', 'All 50 trial places are taken.', 409)
        pid = kit.new_house(name)
        import json
        hv = Path(kit.house_json(os.path.join(kit.HOUSES, pid)))
        cfg = json.loads(hv.read_text(encoding='utf-8'))
        # A strictly positive fractional limit survives the kit's default fallback and floors to zero bytes.
        cfg.update(file_max_mb=FILE_LIMIT / 1048576, video_max_mb=0.0000001, house_max_gb=CAP / 1073741824)
        hv.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
        c.execute('INSERT INTO trials VALUES (?, ?, ?)', (pid, digest(key), int(time.time()) + DAYS * 86400))
    path = '/' + pid
    return page('Your house is ready', 'created', code=201, home=path+'/', door=kit.PUBLIC+path+'/door.md', owner=path+'/owner', key=key)


@app.route('/owner')
def owner():
    pid = kit.house_id()
    t = open_trial(pid)
    if not t:
        abort(404)
    left = t['expires'] - int(time.time())
    return page('Your house', 'owner', owner='/'+pid+'/owner',
                status=f'{(left+86399)//86400} days left' if left > 0 else 'Trial ended; read-only',
                used=f'{size(Path(kit.house_dir())) / 1e6:.2f} MB')


@app.route('/owner/export', methods=['POST'])
def export():
    t = open_trial(kit.house_id())
    if not t:
        abort(404)
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        abort(403)
    if not request.content_length or request.content_length > 4096:
        abort(413)
    if not hmac.compare_digest(t['owner_digest'], digest(request.form.get('key', ''))):
        abort(403)
    root = Path(kit.house_dir())
    archive = tempfile.TemporaryFile()
    try:
        with house_lock(root), zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
            # Archive just this house, not the registry or credentials.
            for entry in root.rglob('*'):
                rel = entry.relative_to(root)
                if not entry.is_symlink() and entry.is_file() and not any(x.startswith('.') for x in rel.parts):
                    z.write(entry, rel.as_posix())
        archive.seek(0)
        return send_file(archive, mimetype='application/zip', as_attachment=True, download_name='boardinghouse.zip')
    except BaseException:
        archive.close()
        raise


if __name__ == '__main__':
    if not os.getenv('HOUSE_DATA') or kit.HOME or not os.path.isabs(kit.DATA):
        raise SystemExit('Set HOUSE_DATA to a separate absolute folder for the pilot.')
    if len(os.getenv('HOUSE_BETA_INVITE', '')) < 16:
        raise SystemExit('Set a private beta invite at least 16 characters long.')
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    app.run(host='127.0.0.1', port=kit.PORT, threaded=True)
