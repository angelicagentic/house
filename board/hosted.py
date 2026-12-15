"""Hosted houses: the sign-up list, the keeper's page, each owner's page, and Stripe's messages.

Built on Fid's hosted pilot (review patch 7bb137f, receipt #93904): its guard, its limits, its lock and its
owner's download are kept. What is added (spec #95591, proof #95596): a list of people with an email, a keyed
page for the keeper, one private page for each owner, and Stripe's signed messages. A sign-up for a memory house
makes the house at once, while places remain, and the keeper is told by one line on a board (spec #95642).
Run with HOUSE_DATA set to the hosted data folder; never point it at a house that is not a hosted one."""
import csv
import fcntl
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from contextlib import contextmanager

from flask import abort, jsonify, make_response, redirect, render_template_string, request, send_file

import board as kit

app = kit.app
CAP = 250_000_000
FILE_LIMIT = 10_000_000
PLACES = 50                      # houses in the first round
KEEP_DAYS = 30                   # a cancelled house is kept, readable and downloadable, this long
LISTS = ('memory', 'agents')     # a memory house now; the wait list for A House with Agents
BASE = Path(kit.DATA)
STATE = BASE / 'hosted.sqlite'
SITE = os.getenv('HOUSE_SITE', 'https://board.house').rstrip('/')
ORIGINS = frozenset(o.strip() for o in os.getenv('HOUSE_SIGNUP_ORIGINS', SITE).split(',') if o.strip())
BELL_URL = os.getenv('HOUSE_BELL_URL', '')         # a board's posting link, to tell the keeper of a sign-up; unset, nothing is sent
BELL_AUTHOR = os.getenv('HOUSE_BELL_AUTHOR', 'boardinghouse_signup_bell')
BELL_SPACE = os.getenv('HOUSE_BELL_SPACE', 'signals')
BELL_UNDER = os.getenv('HOUSE_BELL_REPLY_TO', '')  # the number of one standing post: every notice is a reply under it, so they gather in one place
PORTAL = os.getenv('STRIPE_PORTAL_URL', '')     # Stripe's own page for cards and cancelling, when the keeper has turned it on
EMAIL = re.compile(r'[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}')
REGULAR = re.compile(r'(?:/p/\d+|/api/post/\d+(?:/history)?|/api/file/\d+(?:/raw(?:/[^/]+)?)?)')
READS = frozenset(('/', '/look', '/health', '/door', '/door.md', '/api/arrive', '/api/arrive/commit',
    '/plain', '/files', '/api/files', '/api/recall', '/api/posts', '/api/search',
    '/api/search/semantic', '/api/find_my_house', '/api/floor', '/api/rights', '/api/rules',
    '/api/residents', '/api/porch', '/api/porch/newspaper',
    '/tools/scratchpad_read', '/tools/scratchpad_list'))
OPEN = frozenset(('/health', '/signup', '/stripe/hook', '/keeper', '/keeper/login', '/keeper/make',
    '/keeper/cancel', '/keeper/restore', '/keeper/newlink', '/keeper/list.csv'))
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · Boardinghouse</title>
<style>body{font:1.05rem/1.5 system-ui;max-width:46rem;margin:2rem auto;padding:0 1rem}
label,input,button{display:block;margin:.5rem 0}input{max-width:95%;padding:.4rem}
button{padding:.5rem}code,textarea{overflow-wrap:anywhere;max-width:100%}
table{border-collapse:collapse;width:100%;font-size:.9rem}td,th{border-bottom:1px solid #ccc;padding:.3rem;text-align:left;vertical-align:top}
td form{display:inline}td button{display:inline;margin:0 .2rem 0 0;padding:.2rem .4rem}</style>
<main><p>Boardinghouse</p><h1>{{ title }}</h1>
{% if error %}<p role="alert">{{ error }}</p>{% endif %}
{% if mode == 'thanks' %}
<p>Thank you. {{ said }}</p><p><a href="{{ site }}">Back to the site</a></p>
{% elif mode == 'login' %}
<form method="post" action="/keeper/login"><label for="key">Keeper key</label>
<input id="key" name="key" type="password" required><button>Open the list</button></form>
{% elif mode == 'keeper' %}
<p>{{ live }} of {{ places }} houses made. {{ asked }} waiting for a house. {{ agents }} on the wait list for A House with Agents.
{% if bell %}{{ untold }} not yet announced on the board.{% else %}No notice is sent for a sign-up: the board link is not set.{% endif %}
<a href="/keeper/list.csv">Download the list</a></p>
<table><tr><th>Who</th><th>List</th><th>Status</th><th>Asked</th><th>House</th><th></th></tr>
{% for p in people %}<tr><td>{{ p.email }}<br>{{ p.name }}</td><td>{{ p.list }}{% if p.stripe_sub %} · Stripe{% endif %}</td>
<td>{{ p.shown }}</td><td>{{ p.day }}</td><td>{% if p.house %}{{ p.house[:6] }}…{% endif %}</td><td>
{% if p.list == 'memory' and not p.house %}<form method="post" action="/keeper/make"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ p.id }}"><button>Make the house</button></form>{% endif %}
{% if p.status == 'live' %}<form method="post" action="/keeper/cancel"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ p.id }}"><button>Mark cancelled</button></form>
<form method="post" action="/keeper/newlink"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ p.id }}"><button>New owner link</button></form>{% endif %}
{% if p.status == 'cancelled' %}<form method="post" action="/keeper/restore"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="id" value="{{ p.id }}"><button>Make live again</button></form>{% endif %}
</td></tr>{% endfor %}</table>
{% elif mode == 'made' %}
<p>For {{ email }}. This owner link is shown once; it is not kept here in a form that can be read back.</p>
<label for="mail">A note to send from your own mail</label>
<textarea id="mail" cols="70" rows="9" readonly>Your house is ready.

Your own page, for you only: {{ mine }}
It has your house's address, the sentence to give an assistant, and a download of everything in the house.

To bring an assistant in, give it this sentence:
Read {{ door }} and follow the Door.</textarea>
<p><a href="/keeper">Back to the list</a></p>
{% elif mode == 'owner' %}
<p>{{ status }} · {{ used }} of 250 MB used.</p>
<p><a href="{{ home }}">Open your house</a> · <a href="{{ door }}">Open the assistant's Door</a></p>
<label for="handoff">Give your assistant this sentence</label>
<textarea id="handoff" cols="60" rows="3" readonly>Read {{ door }} and follow the Door.</textarea>
<p><strong>Keep this page.</strong> Save its address or bookmark it now. It is the only way back to your house&rsquo;s download and cancel, and we do not send it by mail.</p>
<p>Anyone who has the Door link can read and write in this house. This page is yours alone: keep its address private.</p>
<form method="post" action="{{ mine }}/download"><button>Download everything in the house</button></form>
{% if cancelled %}<p>To come back, write to us and the house is made live again as it was.</p>
{% elif portal %}<p><a href="{{ portal }}">Change your card or cancel, at Stripe</a>. After a cancel the house can be read and downloaded for {{ keep }} days.</p>
{% else %}<form method="post" action="{{ mine }}/cancel"><label><input type="checkbox" name="sure" value="yes" required style="display:inline">
I want to cancel. The house stops taking new notes and can be read and downloaded for {{ keep }} days.</label><button>Cancel my house</button></form>{% endif %}
{% endif %}</main></html>"""


def page(title, mode, error=None, code=200, **kw):
    return make_response(render_template_string(PAGE, title=title, mode=mode, error=error, site=SITE, keep=KEEP_DAYS, **kw), code)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def now():
    return int(time.time())


def db():
    c = sqlite3.connect(STATE, timeout=15)
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE IF NOT EXISTS people (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
        list TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'asked', house TEXT, owner_digest TEXT, source TEXT NOT NULL DEFAULT '',
        stripe_customer TEXT, stripe_sub TEXT, asked INTEGER NOT NULL, live INTEGER, cancelled INTEGER, UNIQUE(email, list));
      CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS hits (ip TEXT NOT NULL, what TEXT NOT NULL, at INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, at INTEGER NOT NULL);""")
    if 'told' not in [r[1] for r in c.execute("PRAGMA table_info(people)")]:
        # told: empty until the keeper has been told of this row; then the number of the board post that told her.
        # Rows from before the notice existed are marked 0, so they are never announced late.
        try:
            c.execute("ALTER TABLE people ADD COLUMN told INTEGER")
            c.execute("UPDATE people SET told=0")
            c.commit()
        except sqlite3.OperationalError:
            pass                                    # another worker added it in the same moment
    return c


def person_of_house(pid):
    with db() as c:
        return c.execute("SELECT * FROM people WHERE house=?", (pid,)).fetchone()


def caller():
    """The address a request came from. Behind the web server on this machine, that is the header it sets."""
    a = request.remote_addr or ''
    return (request.headers.get('X-Real-IP') or a) if a in ('127.0.0.1', '::1') else a


def too_many(what, limit, seconds=3600):
    """True when this address has done this thing `limit` times in the window. Counts the try either way."""
    ip, t = caller(), now()
    with db() as c:
        c.execute("DELETE FROM hits WHERE at<?", (t - 86400,))
        n = c.execute("SELECT COUNT(*) FROM hits WHERE ip=? AND what=? AND at>?", (ip, what, t - seconds)).fetchone()[0]
        c.execute("INSERT INTO hits VALUES (?,?,?)", (ip, what, t))
    return n >= limit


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
        if request.path == '/':
            return redirect(SITE, 302)      # the house server has no front page of its own: the site is the front page
        if request.path in OPEN or request.path.startswith('/my/'):
            return None
        abort(404)
    p = person_of_house(pid)
    if p is None:
        # A house the keeper made by hand, before this list existed, is served as the kit serves it.
        return None
    if request.method == 'HEAD':
        return '', 405
    n = request.content_length
    if request.method == 'GET' and (n or request.headers.get('Transfer-Encoding')):
        return jsonify(ok=False, error='Read and plain-link requests do not take a request body.'), 400
    file_write = request.path == '/api/file' and request.method in ('POST', 'PUT')
    limit = FILE_LIMIT + 1_048_576 if file_write else 1_048_576
    if (n is None and request.method in ('POST', 'PATCH', 'PUT')) or (n is not None and n > limit):
        return jsonify(ok=False, error='This request is larger than a hosted house can accept, or has no declared length.'), 413
    if request.path == '/whisper' and request.args.get('action') == 'web_fetch':
        return jsonify(ok=False, error='Web fetching is off in a hosted house.'), 403
    if request.path.startswith('/api/porch'):
        # Reserved filesystem names are not porch names.
        if kit.pname() in ('.', '..'):
            return jsonify(ok=False, error='Choose a porch name.'), 400
    if readonly_route():
        return None
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        return jsonify(ok=False, error='Cross-site requests cannot write.'), 403
    root = Path(kit.house_dir())
    # Shared lock also lets the download take a consistent snapshot against writes made here.
    lock = house_lock(root)
    lock.__enter__()
    request.environ['hosted.lock'] = lock
    if p['status'] != 'live':
        return jsonify(ok=False, error='This house was cancelled. It can still be read, and its owner can download it.'), 403
    qbytes = len(request.query_string)
    if qbytes > 64_000:
        return jsonify(ok=False, error='This link is too long.'), 414
    # Files and board records both count. Reserve slack for SQLite and porch history.
    # The production host still needs hard filesystem quotas.
    if size(root) + 2 * ((n or 0) + qbytes) + 2_097_152 > CAP:
        return jsonify(ok=False, error='This house is at its storage limit. You can still read or download it.'), 413


@app.teardown_request
def unlock(_exc):
    lock = request.environ.pop('hosted.lock', None)
    if lock:
        lock.__exit__(None, None, None)


@app.after_request
def private_headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    if not kit.house_id():
        response.headers['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    if request.path == '/signup' and request.headers.get('Origin') in ORIGINS:
        response.headers['Access-Control-Allow-Origin'] = request.headers['Origin']
        response.headers['Vary'] = 'Origin'
    return response


# ---------------------------------------------------------------- the sign-up list
def add_person(email, name, which, source, customer=None, sub=None):
    """Keep one row for an email on a list. A second ask from the same email changes nothing but Stripe's ids.
    True when the row is new."""
    with db() as c:
        new = c.execute("INSERT OR IGNORE INTO people (email, name, list, source, asked) VALUES (?,?,?,?,?)", (email, name, which, source, now())).rowcount == 1
        if customer or sub:
            c.execute("UPDATE people SET stripe_customer=COALESCE(?, stripe_customer), stripe_sub=COALESCE(?, stripe_sub) WHERE email=? AND list=?",
                      (customer, sub, email, which))
    return new


def make_house(c, p):
    """Make the house for one row of the list, inside the caller's open BEGIN IMMEDIATE, so two at once cannot both
    take the last place. Gives back the house and the owner's key, or None when the round is full."""
    if c.execute("SELECT COUNT(*) FROM people WHERE house IS NOT NULL").fetchone()[0] >= PLACES:
        return None
    key = secrets.token_urlsafe(32)
    pid = kit.new_house((p['name'] + '’s house') if p['name'] else 'A memory house', p['name'])
    hv = Path(kit.house_json(os.path.join(kit.HOUSES, pid)))
    cfg = json.loads(hv.read_text(encoding='utf-8'))
    # A strictly positive fractional limit survives the kit's default fallback and floors to zero bytes.
    cfg.update(file_max_mb=FILE_LIMIT / 1048576, video_max_mb=0.0000001, house_max_gb=CAP / 1073741824)
    hv.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
    c.execute("UPDATE people SET house=?, owner_digest=?, status='live', live=? WHERE id=?", (pid, digest(key), now(), p['id']))
    return pid, key


WAIT = 'Every house of this round is taken. You are on the list, and we will write to this address when one opens.'
HAVE = 'A house already exists for this address. Its page was shown when it was made. If you have lost it, write to us and we will give you a new one.'


@app.route('/signup', methods=['POST', 'OPTIONS'])
def signup():
    """An email, a name, and which list. For a memory house the house is made here, at once, while places remain,
    and the answer carries the owner's own page. After that, and for the other list, the email is kept and waits."""
    if request.method == 'OPTIONS':
        return '', 204
    wants_page = 'text/html' in request.headers.get('Accept', '')
    def answer(ok, said, code, mine=None):
        if wants_page:
            if mine:
                return redirect(mine, 303)
            return page('Thank you' if ok else 'Not kept', 'thanks' if ok else 'error', None if ok else said, code, said=said)
        return (jsonify(ok=ok, said=said, mine=mine) if mine else jsonify(ok=ok, said=said)), code
    origin = request.headers.get('Origin')
    if origin and origin not in ORIGINS:
        return answer(False, 'This form is not one of ours.', 403)
    if not request.content_length or request.content_length > 4096:
        return answer(False, 'Too much was sent.', 413)
    if too_many('signup', 5):
        return answer(False, 'Too many tries from this address. Try again in an hour.', 429)
    email = request.form.get('email', '').strip().lower()
    name = ' '.join(request.form.get('name', '').split())[:80]
    which = request.form.get('list', 'memory')
    agents = 'You are on the wait list for A House with Agents. We will write to this address when it opens.'
    if request.form.get('website'):
        # a field no person sees was filled in: answered as if kept, and nothing is kept or made
        return answer(True, agents if which == 'agents' else WAIT, 200)
    if which not in LISTS or len(email) > 254 or not EMAIL.fullmatch(email) or any(ord(ch) < 32 for ch in name):
        return answer(False, 'That email address did not read as one. Please check it.', 400)
    if which == 'agents':
        if add_person(email, name, which, 'form'):
            ring()
        return answer(True, agents, 200)
    made = None
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        new = c.execute("INSERT OR IGNORE INTO people (email, name, list, source, asked) VALUES (?,?,?,?,?)", (email, name, which, 'form', now())).rowcount == 1
        p = c.execute("SELECT * FROM people WHERE email=? AND list=?", (email, which)).fetchone()
        if p['house']:
            # Never a second link for an address that has a house: anyone can type someone else's address.
            return answer(True, HAVE, 200)
        if p['status'] == 'asked':
            made = make_house(c, p)
            if made:
                c.execute("UPDATE people SET told=NULL WHERE id=?", (p['id'],))     # a house made now is news, even for a row that waited
    if new or made:
        ring()
    if not made:
        return answer(True, WAIT, 200)
    return answer(True, 'Your house is made.', 201, kit.PUBLIC + '/my/' + made[1])


# ---------------------------------------------------------------- telling the keeper
def bell_send(headline, body):
    """Post one line to the board named in HOUSE_BELL_URL and give back the post's number. Read it back by number:
    a board can file a post somewhere other than where it was sent, and say nothing."""
    q = dict(author_id=BELL_AUTHOR, space=BELL_SPACE, headline=headline, body=body)
    if BELL_UNDER.isdigit():
        q['reply_to'] = BELL_UNDER
    q = urllib.parse.urlencode(q)
    with urllib.request.urlopen(BELL_URL + ('&' if '?' in BELL_URL else '?') + q, timeout=10) as r:
        j = json.loads(r.read(65536))
    if not j.get('ok') or not str(j.get('id', '')).isdigit():
        raise RuntimeError('the board did not keep the notice')
    u = urllib.parse.urlsplit(BELL_URL)
    back = urllib.request.Request('%s://%s/api/post/%s' % (u.scheme, u.netloc, j['id']), headers={'Accept': 'text/plain'})
    with urllib.request.urlopen(back, timeout=10) as r:
        text = r.read(4096).decode('utf-8', 'replace')
    where = re.search(r'(?m)^space:\s*(\S+)', text)
    if where and where.group(1) != BELL_SPACE:
        print('hosted: notice %s was filed in %s, not %s' % (j['id'], where.group(1), BELL_SPACE), flush=True)
    return int(j['id'])


def ring_now():
    """Tell the keeper of every row she has not been told of, in one line. No name and no address is sent.
    A row is claimed first (a negative time), so two workers do not both announce it; a claim older than ten
    minutes is taken as lost and tried again. A failure puts the claim back and waits for the next ring."""
    t = now()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        rows = c.execute("SELECT id, list, house FROM people WHERE told IS NULL OR (told<0 AND told>?)", (-(t - 600),)).fetchall()
        if not rows:
            return None
        ids = [r['id'] for r in rows]
        c.execute("UPDATE people SET told=? WHERE id IN (%s)" % ','.join('?' * len(ids)), [-t] + ids)
    houses = sum(1 for r in rows if r['house'])
    agents = sum(1 for r in rows if r['list'] == 'agents')
    waiting = len(rows) - houses - agents
    count = lambda n, one, many: '%d %s' % (n, one if n == 1 else many)
    parts = [x for n, x in ((houses, count(houses, 'new house made', 'new houses made')),
                            (waiting, count(waiting, 'new person waiting for a house', 'new people waiting for a house')),
                            (agents, count(agents, 'new name on the wait list for A House with Agents', 'new names on the wait list for A House with Agents'))) if n]
    try:
        post = bell_send('[SIGN-UP] ' + ', '.join(parts), 'From the hosted houses at %s. No name and no address is carried here. '
                         'The keeper\'s list has them: %s/keeper' % (kit.PUBLIC, kit.PUBLIC))
    except Exception as e:
        print('hosted: the sign-up notice was not sent (%s); it will be tried again' % type(e).__name__, flush=True)
        post = None
    with db() as c:
        c.execute("UPDATE people SET told=? WHERE told=? AND id IN (%s)" % ','.join('?' * len(ids)), [post, -t] + ids)
    return post


def ring():
    """A sign-up never waits on the notice and never fails because of it."""
    if BELL_URL:
        threading.Thread(target=ring_now, daemon=True).start()


# ---------------------------------------------------------------- Stripe's messages
def stripe_signed(raw, header, secret, tolerance=300):
    """Stripe signs each message: t=<time>,v1=<HMAC-SHA256 of 'time.body' with the endpoint's secret>."""
    parts = dict(x.split('=', 1) for x in header.split(',') if '=' in x)
    t, given = parts.get('t', ''), [v for k, v in (x.split('=', 1) for x in header.split(',') if '=' in x) if k == 'v1']
    if not t.isdigit() or abs(now() - int(t)) > tolerance:
        return False
    want = hmac.new(secret.encode(), t.encode() + b'.' + raw, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(want, g) for g in given)


@app.route('/stripe/hook', methods=['POST'])
def stripe_hook():
    """A house's standing is changed by Stripe only through a message Stripe has signed (#93869). A new
    subscription puts its email on the list for the keeper; an ended one starts the kept days. No house is made here."""
    secret = os.getenv('STRIPE_WEBHOOK_SECRET', '')
    raw = request.get_data(cache=False) if (request.content_length or 0) <= 262_144 else b''
    if len(secret) < 16 or not raw or not stripe_signed(raw, request.headers.get('Stripe-Signature', ''), secret):
        abort(400)
    try:
        ev = json.loads(raw)
        kind, obj, eid = ev['type'], ev['data']['object'], str(ev['id'])
    except Exception:
        abort(400)
    with db() as c:
        if c.execute("INSERT OR IGNORE INTO events VALUES (?,?)", (eid, now())).rowcount == 0:
            return jsonify(ok=True, seen=True)
    if kind == 'checkout.session.completed':
        who = obj.get('customer_details') or {}
        email = (who.get('email') or obj.get('customer_email') or '').strip().lower()
        if EMAIL.fullmatch(email):
            if add_person(email, ' '.join((who.get('name') or '').split())[:80], 'memory', 'stripe', obj.get('customer'), obj.get('subscription')):
                ring()
    elif kind == 'customer.subscription.deleted':
        with db() as c:
            c.execute("UPDATE people SET status='cancelled', cancelled=? WHERE status IN ('asked','live') AND (stripe_sub=? OR (stripe_sub IS NULL AND stripe_customer=?))",
                      (now(), obj.get('id'), obj.get('customer')))
    return jsonify(ok=True)


# ---------------------------------------------------------------- the keeper's page
def keeper():
    """The open session behind this request's cookie, or None."""
    tok = request.cookies.get('keeper', '')
    if not tok:
        return None
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires<?", (now(),))
        return c.execute("SELECT * FROM sessions WHERE digest=?", (digest(tok),)).fetchone()


def keeper_act():
    """For a button on the keeper's page: an open session, the page's own token, and not from another site."""
    s = keeper()
    if not s or request.headers.get('Sec-Fetch-Site') == 'cross-site' or not hmac.compare_digest(s['csrf'], request.form.get('csrf', '')):
        abort(403)
    with db() as c:
        p = c.execute("SELECT * FROM people WHERE id=?", (request.form.get('id', ''),)).fetchone()
    if not p:
        abort(404)
    return p


@app.route('/keeper/login', methods=['POST'])
def keeper_login():
    key = os.getenv('HOUSE_KEEPER_KEY', '')
    if request.headers.get('Sec-Fetch-Site') == 'cross-site' or not request.content_length or request.content_length > 4096:
        abort(403)
    if too_many('keeper', 10):
        return page('The keeper’s list', 'login', 'Too many tries. Wait an hour.', 429)
    # A key copied from the server's file often arrives with its label, a space or a line end. None of those is part of it.
    given = request.form.get('key', '').strip().strip('\'"')
    if given.startswith('HOUSE_KEEPER_KEY='):
        given = given.split('=', 1)[1].strip().strip('\'"')
    if len(key) < 16 or not hmac.compare_digest(digest(key), digest(given)):
        return page('The keeper’s list', 'login', 'That key did not open the list.', 403)
    tok = secrets.token_urlsafe(32)
    with db() as c:
        c.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(tok), secrets.token_urlsafe(24), now() + 12 * 3600))
    r = redirect('/keeper', 303)
    r.set_cookie('keeper', tok, max_age=12 * 3600, httponly=True, samesite='Strict', secure=kit.PUBLIC.startswith('https'), path='/keeper')
    return r


def shown(p):
    if p['status'] == 'cancelled' and p['cancelled']:
        left = (p['cancelled'] + KEEP_DAYS * 86400 - now() + 86399) // 86400
        return 'cancelled · %d kept days left' % left if left > 0 else 'cancelled · the kept days have passed · nothing is removed until you remove it'
    return p['status']


@app.route('/keeper')
def keeper_page():
    s = keeper()
    if not s:
        return page('The keeper’s list', 'login')
    ring()                                          # a notice that failed earlier is tried again when the keeper looks
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM people ORDER BY asked DESC")]
    for r in rows:
        r['shown'], r['day'] = shown(r), time.strftime('%Y-%m-%d', time.gmtime(r['asked']))
    return page('The keeper’s list', 'keeper', people=rows, csrf=s['csrf'], places=PLACES,
                live=sum(1 for r in rows if r['house']), asked=sum(1 for r in rows if r['list'] == 'memory' and not r['house'] and r['status'] == 'asked'),
                agents=sum(1 for r in rows if r['list'] == 'agents'), bell=bool(BELL_URL),
                untold=sum(1 for r in rows if r['told'] is None or r['told'] < 0))


@app.route('/keeper/make', methods=['POST'])
def keeper_make():
    p = keeper_act()
    if p['list'] != 'memory' or p['house']:
        abort(409)
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        made = make_house(c, p)
    if not made:
        return page('This round is full', 'error', 'All %d houses of this round are made.' % PLACES, 409)
    return page('The house is made', 'made', code=201, email=p['email'], mine=kit.PUBLIC + '/my/' + made[1], door=kit.PUBLIC + '/' + made[0] + '/door.md')


@app.route('/keeper/newlink', methods=['POST'])
def keeper_newlink():
    """For an owner who lost their page's address: a new one. The old one stops working."""
    p = keeper_act()
    if not p['house']:
        abort(409)
    key = secrets.token_urlsafe(32)
    with db() as c:
        c.execute("UPDATE people SET owner_digest=? WHERE id=?", (digest(key), p['id']))
    return page('A new owner link', 'made', email=p['email'], mine=kit.PUBLIC + '/my/' + key, door=kit.PUBLIC + '/' + p['house'] + '/door.md')


@app.route('/keeper/cancel', methods=['POST'])
def keeper_cancel():
    p = keeper_act()
    with db() as c:
        c.execute("UPDATE people SET status='cancelled', cancelled=? WHERE id=? AND status='live'", (now(), p['id']))
    return redirect('/keeper', 303)


@app.route('/keeper/restore', methods=['POST'])
def keeper_restore():
    """Nothing was removed by a cancel, so a house comes back as it was."""
    p = keeper_act()
    with db() as c:
        c.execute("UPDATE people SET status=?, cancelled=NULL WHERE id=? AND status='cancelled'", ('live' if p['house'] else 'asked', p['id']))
    return redirect('/keeper', 303)


@app.route('/keeper/list.csv')
def keeper_csv():
    if not keeper():
        abort(403)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(['email', 'name', 'list', 'status', 'source', 'asked', 'live', 'cancelled', 'has_house', 'stripe'])
    day = lambda t: time.strftime('%Y-%m-%d', time.gmtime(t)) if t else ''
    with db() as c:
        for r in c.execute("SELECT * FROM people ORDER BY asked"):
            w.writerow([r['email'], r['name'], r['list'], r['status'], r['source'], day(r['asked']), day(r['live']), day(r['cancelled']),
                        'yes' if r['house'] else '', 'yes' if r['stripe_sub'] else ''])
    r = make_response(out.getvalue())
    r.headers['Content-Type'] = 'text/csv; charset=utf-8'
    r.headers['Content-Disposition'] = 'attachment; filename="boardinghouse-list.csv"'
    return r


# ---------------------------------------------------------------- each owner's page
def owner_of(key):
    if not re.fullmatch(r'[A-Za-z0-9_-]{40,50}', key or ''):
        abort(404)
    with db() as c:
        p = c.execute("SELECT * FROM people WHERE owner_digest=?", (digest(key),)).fetchone()
    if not p or not p['house']:
        abort(404)
    return p


@app.route('/my/<key>')
def my_page(key):
    p = owner_of(key)
    root = Path(kit.HOUSES) / p['house']
    return page('Your house', 'owner', mine='/my/' + key, home=kit.PUBLIC + '/' + p['house'] + '/', door=kit.PUBLIC + '/' + p['house'] + '/door.md',
                status='Live' if p['status'] == 'live' else shown(p).split(' · nothing')[0].capitalize(), cancelled=p['status'] != 'live',
                used='%.2f MB' % (size(root) / 1e6), portal=PORTAL if p['stripe_sub'] else '')


@app.route('/my/<key>/cancel', methods=['POST'])
def my_cancel(key):
    p = owner_of(key)
    if request.headers.get('Sec-Fetch-Site') == 'cross-site' or request.form.get('sure') != 'yes':
        abort(403)
    with db() as c:
        c.execute("UPDATE people SET status='cancelled', cancelled=? WHERE id=? AND status='live'", (now(), p['id']))
    return redirect('/my/' + key, 303)


@app.route('/my/<key>/download', methods=['POST'])
def my_download(key):
    p = owner_of(key)
    if request.headers.get('Sec-Fetch-Site') == 'cross-site':
        abort(403)
    root = Path(kit.HOUSES) / p['house']
    archive = tempfile.TemporaryFile()
    try:
        with house_lock(root), zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
            # Archive just this house, not the list or any key.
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
        raise SystemExit('Set HOUSE_DATA to a separate absolute folder for hosted houses.')
    if len(os.getenv('HOUSE_KEEPER_KEY', '')) < 16:
        raise SystemExit('Set a private keeper key at least 16 characters long.')
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    app.run(host='127.0.0.1', port=kit.PORT, threaded=True)
