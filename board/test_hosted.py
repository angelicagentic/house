"""Acceptance tests for hosted houses, through the forms and the routes a server would serve.
Fid's three pilot tests are kept in shape; the list, the keeper's page, the owner's page and Stripe are added."""
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
import unittest
import zipfile

TMP = tempfile.TemporaryDirectory()
os.environ.update(HOUSE_DATA=TMP.name, HOUSE_KEEPER_KEY='local-test-keeper-key', HOUSE_SAMPLE='0',
                  STRIPE_WEBHOOK_SECRET='whsec_local_test_secret_only', HOUSE_URL='https://my.example.test')
import hosted

N = [0]


class HostedTest(unittest.TestCase):
    def setUp(self):
        self.c = hosted.app.test_client()
        with hosted.db() as c:
            c.execute("DELETE FROM hits")

    def ask(self, email=None, name='Example Person', which='memory', **kw):
        N[0] += 1
        email = email or 'person%d@example.test' % N[0]
        r = self.c.post('/signup', data=dict(email=email, name=name, list=which, **kw), headers={'Origin': 'https://board.house'})
        return email, r

    def keeper(self):
        k = hosted.app.test_client()
        r = k.post('/keeper/login', data={'key': os.environ['HOUSE_KEEPER_KEY']})
        self.assertEqual(r.status_code, 303)
        csrf = re.search(r'name="csrf" value="([^"]+)"', k.get('/keeper').get_data(as_text=True))
        return k, (csrf.group(1) if csrf else '')

    def row(self, email, which='memory'):
        with hosted.db() as c:
            return c.execute("SELECT * FROM people WHERE email=? AND list=?", (email, which)).fetchone()

    def make(self, name='Example Person'):
        """A sign-up makes the house. The owner's page comes back in the answer."""
        email, r = self.ask(name=name)
        self.assertEqual(r.status_code, 201)
        mine = r.get_json()['mine']
        self.assertTrue(mine.startswith('https://my.example.test/my/'))
        mine = mine[len('https://my.example.test'):]
        house = '/' + self.row(email)['house']
        self.assertIn('https://my.example.test' + house + '/door.md', self.c.get(mine).get_data(as_text=True))
        k, csrf = self.keeper()
        return email, house, mine, k, csrf

    def full(self):
        """Every place of the round taken, for the length of a with-block."""
        test = self
        class Full:
            def __enter__(s):
                s.old = hosted.PLACES
                with hosted.db() as c:
                    hosted.PLACES = c.execute("SELECT COUNT(*) FROM people WHERE house IS NOT NULL").fetchone()[0]
            def __exit__(s, *a):
                hosted.PLACES = s.old
        return Full()

    def test_signup_makes_the_house(self):
        email, r = self.ask()
        j = r.get_json()
        self.assertEqual((r.status_code, j['ok']), (201, True))
        self.assertEqual(r.headers['Access-Control-Allow-Origin'], 'https://board.house')
        p = self.row(email)
        self.assertEqual(p['status'], 'live')
        page = self.c.get(j['mine'][len('https://my.example.test'):])
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'Keep this page', page.data)
        again = self.ask(email=email)[1]                                # asked twice: one row, one house, and no second link
        self.assertEqual(again.status_code, 200)
        self.assertNotIn('mine', again.get_json())
        self.assertIn('already exists', again.get_json()['said'])
        self.assertEqual(self.row(email)['owner_digest'], p['owner_digest'])
        with hosted.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM people WHERE email=?", (email,)).fetchone()[0], 1)
        self.ask(email=email, which='agents')                           # the wait list is its own list, and makes nothing
        self.assertEqual((self.row(email, 'agents')['status'], self.row(email, 'agents')['house']), ('asked', None))
        self.assertEqual(self.ask(email='not an address')[1].status_code, 400)
        bot, r = self.ask(website='http://spam.example')                # the unseen field: answered, not kept, nothing made
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('mine', r.get_json())
        self.assertIsNone(self.row(bot))
        r = self.c.post('/signup', data={'email': 'x@example.test'}, headers={'Origin': 'https://elsewhere.example'})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn('Access-Control-Allow-Origin', r.headers)
        self.assertIsNone(self.row('x@example.test'))
        with hosted.db() as c:
            c.execute("DELETE FROM hits")
        r = self.c.post('/signup', data={'email': 'page@example.test', 'list': 'memory'}, headers={'Accept': 'text/html'})
        self.assertEqual(r.status_code, 303)                            # the form posted the ordinary way: sent to the owner's page
        self.assertIn('/my/', r.headers['Location'])
        self.assertEqual(self.c.get(r.headers['Location'][len('https://my.example.test'):]).status_code, 200)
        for _ in range(6):
            last = self.ask()[1]
        self.assertEqual(last.status_code, 429)                         # five an hour from one address

    def test_the_keeper_is_told(self):
        sent, old = [], (hosted.BELL_URL, hosted.bell_send, hosted.ring)
        def send(headline, body):
            if sent and sent[-1] == 'fail':
                sent.pop()
                raise OSError('the board is away')
            sent.append((headline, body))
            return 9000 + len(sent)
        hosted.BELL_URL, hosted.bell_send, hosted.ring = 'https://board.example.test/post', send, hosted.ring_now
        try:
            with hosted.db() as c:
                c.execute("UPDATE people SET told=0 WHERE told IS NULL OR told<0")
            email, r = self.ask(name='Private Name')
            self.assertEqual(r.status_code, 201)
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0][0], '[SIGN-UP] 1 new house made')
            self.assertNotIn(email, ''.join(sent[0]))                    # no address and no name leaves the server
            self.assertNotIn('Private', ''.join(sent[0]))
            self.assertEqual(self.row(email)['told'], 9001)
            self.ask(email=email)                                       # the same address again is not news
            self.assertEqual(len(sent), 1)
            sent.append('fail')
            lost, r = self.ask()                                        # the board is away: the house is still made
            self.assertEqual(r.status_code, 201)
            self.assertIsNone(self.row(lost)['told'])
            k, _ = self.keeper()
            self.assertIn(b'not yet announced', k.get('/keeper').data)   # opening the list tries again
            self.assertEqual(self.row(lost)['told'], 9002)
            with self.full():
                late, r = self.ask()
                self.ask(which='agents')
            self.assertEqual(sent[-2][0], '[SIGN-UP] 1 new person waiting for a house')
            self.assertEqual(sent[-1][0], '[SIGN-UP] 1 new name on the wait list for A House with Agents')
            n = len(sent)
            with hosted.db() as c:                                      # a claim another worker took a moment ago is left alone
                c.execute("UPDATE people SET told=? WHERE email=?", (-int(time.time()), late))
            self.assertIsNone(hosted.ring_now())
            with hosted.db() as c:                                      # and one from long ago is taken as lost and sent
                c.execute("UPDATE people SET told=? WHERE email=?", (-int(time.time()) + 3600, late))
            self.assertIsNotNone(hosted.ring_now())
            self.assertEqual(len(sent), n + 1)
        finally:
            hosted.BELL_URL, hosted.bell_send, hosted.ring = old

    def test_keeper_key(self):
        self.assertIn(b'Keeper key', self.c.get('/keeper').data)
        self.assertEqual(self.c.post('/keeper/login', data={'key': 'not the key at all'}).status_code, 403)
        key = os.environ['HOUSE_KEEPER_KEY']
        for pasted in ('HOUSE_KEEPER_KEY=' + key, '  ' + key + ' \n', 'HOUSE_KEEPER_KEY=' + key + '\r\n', '"' + key + '"'):    # as a person pastes it
            self.assertEqual(hosted.app.test_client().post('/keeper/login', data={'key': pasted}).status_code, 303)
        self.assertEqual(self.c.post('/keeper/login', data={'key': key + 'x'}).status_code, 403)
        self.assertEqual(self.c.post('/keeper/login', data={'key': 'HOUSE_KEEPER_KEY='}).status_code, 403)
        self.assertEqual(self.c.get('/keeper/list.csv').status_code, 403)
        email, _ = self.ask()
        self.assertEqual(self.c.post('/keeper/make', data={'id': self.row(email)['id']}).status_code, 403)
        k, csrf = self.keeper()
        self.assertEqual(k.post('/keeper/make', data={'csrf': 'wrong', 'id': self.row(email)['id']}).status_code, 403)
        self.assertIn(email.encode(), k.get('/keeper').data)
        sheet = k.get('/keeper/list.csv').get_data(as_text=True)
        self.assertIn(email, sheet)
        self.assertNotIn('owner_digest', sheet)

    def test_owner_and_assistant_handoff(self):
        _, one, mine, k, csrf = self.make()
        _, two, other, _, _ = self.make('Second Person')
        self.assertNotEqual(one, two)
        self.assertIn('Example Person', self.c.get(one + '/door.md').get_data(as_text=True))
        self.assertEqual(self.c.get(one + '/').status_code, 200)
        self.assertEqual(self.c.get(one + '/api/floor').status_code, 200)
        write = self.c.get(one + '/api/porch/now', query_string={'name': 'pilot_reader', 'body': 'Receipt test'})
        self.assertTrue(write.get_json()['ok'])
        self.assertEqual(self.c.get(one + '/api/porch', query_string={'name': 'pilot_reader'}).get_json()['now'], 'Receipt test')
        self.assertEqual(self.c.get(two + '/api/porch', query_string={'name': 'pilot_reader'}).status_code, 404)
        r = self.c.get(one + '/api/post', query_string={'author_id': 'pilot_reader', 'headline': 'Handoff', 'body': 'Check the file next', 'space': 'handoff'})
        post = str(r.get_json()['id'])
        self.assertEqual(self.c.get(one + '/api/post/' + post).get_json()['body'], 'Check the file next')
        self.assertEqual(self.c.get(two + '/api/post/' + post).status_code, 404)
        page = self.c.get(mine).get_data(as_text=True)
        self.assertIn('Live', page)
        self.assertIn('https://my.example.test' + one + '/door.md', page)
        self.assertEqual(self.c.get('/my/' + 'A' * 43).status_code, 404)
        self.assertEqual(self.c.post(mine + '/cancel', data={}).status_code, 403)      # the box was not ticked
        self.assertEqual(self.c.post(mine + '/cancel', data={'sure': 'yes'}).status_code, 303)
        self.assertEqual(self.c.get(one + '/api/post/' + post).status_code, 200)       # cancelled: reads stay
        self.assertEqual(self.c.get(one + '/api/post', query_string={'author_id': 'pilot_reader', 'headline': 'X', 'body': 'Late'}).status_code, 403)
        self.assertEqual(self.c.post(one + '/api/porch/journal', json={'name': 'pilot_reader', 'body': 'Late'}).status_code, 403)
        self.assertEqual(self.c.get(one + '/tools/scratchpad_write', query_string={'author_id': 'pilot_reader', 'key': 'x', 'value': 'y'}).status_code, 403)
        self.assertEqual(self.c.get(one + '/api/porch/cadence', query_string={'name': 'pilot_reader'}).status_code, 403)
        self.assertIn('kept days left', self.c.get(mine).get_data(as_text=True))
        r = self.c.post(mine + '/download')
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            self.assertIn('board.db', z.namelist())
            self.assertNotIn('hosted.sqlite', z.namelist())
            self.assertEqual(z.read('porches/pilot_reader/now.md'), b'Receipt test')
        r.close()
        with zipfile.ZipFile(io.BytesIO(self.c.post(other + '/download').data)) as z:   # the other owner's download is the other house
            self.assertNotIn('porches/pilot_reader/now.md', z.namelist())
        row = [x for x in (self.row(e) for e in [self.row_email(one)])][0]
        self.assertEqual(k.post('/keeper/restore', data={'csrf': csrf, 'id': row['id']}).status_code, 303)
        self.assertTrue(self.c.get(one + '/api/porch/now', query_string={'name': 'pilot_reader', 'body': 'Back'}).get_json()['ok'])
        r = k.post('/keeper/newlink', data={'csrf': csrf, 'id': row['id']})             # a lost link: a new one, the old one stops
        new = re.search(r'https://my\.example\.test(/my/[A-Za-z0-9_-]+)', r.get_data(as_text=True)).group(1)
        self.assertEqual(self.c.get(mine).status_code, 404)
        self.assertEqual(self.c.get(new).status_code, 200)

    def row_email(self, house):
        with hosted.db() as c:
            return c.execute("SELECT email FROM people WHERE house=?", (house[1:],)).fetchone()[0]

    def test_caps_and_safe_defaults(self):
        _, one, _, _, _ = self.make()
        opts = {'author_id': 'pilot_reader', 'name': 'movie.mp4', 'words': 'test video'}
        self.assertEqual(self.c.put(one + '/api/file', query_string=opts, data=b'video data').status_code, 413)
        opts['name'] = 'notes.txt'
        r = self.c.put(one + '/api/file', query_string=opts, data=b'kept text')
        self.assertTrue(r.get_json()['kept'])
        self.assertEqual(self.c.get(one + '/api/file/' + str(r.get_json()['id']) + '/raw').data, b'kept text')
        self.assertEqual(self.c.get(one + '/whisper', query_string={'action': 'web_fetch'}).status_code, 403)
        self.assertEqual(self.c.get('/api/posts').status_code, 404)
        self.assertEqual(self.c.get('/').status_code, 302)
        self.assertEqual(self.c.get(one + '/api/post', json={'author_id': 'pilot_reader', 'headline': 'test', 'body': 'test'}).status_code, 400)
        self.assertEqual(self.c.head(one + '/api/post/1').status_code, 405)
        with open(Path(hosted.kit.HOUSES) / one[1:] / 'quota-test', 'wb') as f:
            f.truncate(hosted.CAP)
        self.assertEqual(self.c.post(one + '/api/porch/now', json={'name': 'pilot_reader', 'body': 'Over cap'}).status_code, 413)
        self.assertEqual(self.c.get(one + '/door.md').status_code, 200)

    def test_house_made_by_hand_is_untouched(self):
        """The houses the keeper made with the provisioning tool are not on the list. They go on as the kit serves them."""
        pid = hosted.kit.new_house('House of Acorn', 'Keeper')
        self.assertEqual(self.c.get('/' + pid + '/door.md').status_code, 200)
        w = self.c.get('/' + pid + '/api/porch/now', query_string={'name': 'old_resident', 'body': 'Still here'})
        self.assertTrue(w.get_json()['ok'])

    def test_notice_is_posted_and_read_back(self):
        """The real sender, against a small board on this machine: one GET to post, one to read it back."""
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from urllib.parse import parse_qs, urlsplit
        seen = []
        class Board(BaseHTTPRequestHandler):
            def do_GET(h):
                u = urlsplit(h.path)
                seen.append((u.path, parse_qs(u.query)))
                out = b'{"ok": true, "id": 4242}' if u.path == '/bulletin/quick_post' else b'---\nid: 4242\nspace: signals\n---\n'
                h.send_response(200); h.send_header('Content-Length', str(len(out))); h.end_headers(); h.wfile.write(out)
            def log_message(h, *a):
                pass
        srv = HTTPServer(('127.0.0.1', 0), Board)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        old = hosted.BELL_URL
        hosted.BELL_URL = 'http://127.0.0.1:%d/bulletin/quick_post' % srv.server_port
        try:
            self.assertEqual(hosted.bell_send('[SIGN-UP] 1 new house made', 'A body.'), 4242)
            hosted.BELL_UNDER = '77'                                    # with a standing post named, the notice is a reply under it
            hosted.bell_send('[SIGN-UP] 1 new house made', 'A body.')
        finally:
            hosted.BELL_URL, hosted.BELL_UNDER = old, ''
            srv.shutdown(); srv.server_close()
        self.assertEqual(seen[0][1]['space'], ['signals'])
        self.assertEqual(seen[0][1]['headline'], ['[SIGN-UP] 1 new house made'])
        self.assertEqual(seen[1][0], '/api/post/4242')
        self.assertNotIn('reply_to', seen[0][1])
        self.assertEqual(seen[2][1]['reply_to'], ['77'])

    def test_a_list_from_before_the_notice(self):
        """A list made by the earlier build gains the new column, and its people are not announced late."""
        import sqlite3 as sq
        old = hosted.STATE
        hosted.STATE = Path(TMP.name) / 'earlier.sqlite'
        try:
            c = sq.connect(hosted.STATE)
            c.executescript("""CREATE TABLE people (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
                list TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'asked', house TEXT, owner_digest TEXT, source TEXT NOT NULL DEFAULT '',
                stripe_customer TEXT, stripe_sub TEXT, asked INTEGER NOT NULL, live INTEGER, cancelled INTEGER, UNIQUE(email, list));
                INSERT INTO people (email, list, asked) VALUES ('early@example.test', 'memory', 1);""")
            c.commit(); c.close()
            with hosted.db() as c:
                self.assertEqual(c.execute("SELECT told FROM people").fetchone()[0], 0)
            self.assertIsNone(hosted.ring_now())
        finally:
            hosted.STATE = old

    def test_fifty_places(self):
        with self.full():
            email, r = self.ask()                                       # the round is full: kept on the list, told so, nothing made
            self.assertEqual(r.status_code, 200)
            self.assertNotIn('mine', r.get_json())
            self.assertIn('on the list', r.get_json()['said'])
            p = self.row(email)
            self.assertEqual((p['status'], p['house']), ('asked', None))
            k, csrf = self.keeper()
            self.assertEqual(k.post('/keeper/make', data={'csrf': csrf, 'id': p['id']}).status_code, 409)
        r = k.post('/keeper/make', data={'csrf': csrf, 'id': p['id']})  # a place opens: the keeper makes it for someone waiting
        self.assertEqual(r.status_code, 201)
        self.assertIn('https://my.example.test/my/', r.get_data(as_text=True))
        self.assertEqual(self.row(email)['status'], 'live')

    def test_the_last_place_goes_to_one(self):
        import threading
        old = hosted.PLACES
        with hosted.db() as c:
            hosted.PLACES = c.execute("SELECT COUNT(*) FROM people WHERE house IS NOT NULL").fetchone()[0] + 1
        got = []
        def one(i):
            r = hosted.app.test_client().post('/signup', data={'email': 'race%d@example.test' % i, 'list': 'memory'},
                                              headers={'Origin': 'https://board.house', 'X-Real-IP': '10.9.9.%d' % i})
            got.append(r.status_code)
        try:
            ts = [threading.Thread(target=one, args=(i,)) for i in range(4)]
            [t.start() for t in ts]; [t.join() for t in ts]
        finally:
            hosted.PLACES = old
        self.assertEqual(sorted(got), [200, 200, 200, 201])

    def stripe(self, kind, obj, eid=None, secret=None, age=0):
        N[0] += 1
        raw = json.dumps({'id': eid or 'evt_test_%d' % N[0], 'type': kind, 'data': {'object': obj}}).encode()
        t = str(int(time.time()) - age)
        sig = hmac.new((secret or os.environ['STRIPE_WEBHOOK_SECRET']).encode(), t.encode() + b'.' + raw, hashlib.sha256).hexdigest()
        return self.c.post('/stripe/hook', data=raw, headers={'Stripe-Signature': 't=%s,v1=%s' % (t, sig), 'Content-Type': 'application/json'})

    def test_stripe_messages(self):
        paid = {'customer': 'cus_test1', 'subscription': 'sub_test1', 'customer_details': {'email': 'Payer@Example.test', 'name': 'Pat Payer'}}
        self.assertEqual(self.stripe('checkout.session.completed', paid, secret='whsec_some_other_secret_x').status_code, 400)
        self.assertEqual(self.stripe('checkout.session.completed', paid, age=3600).status_code, 400)     # an old message replayed
        self.assertEqual(self.c.post('/stripe/hook', data=b'{}').status_code, 400)
        self.assertIsNone(self.row('payer@example.test'))
        self.assertEqual(self.stripe('checkout.session.completed', paid, eid='evt_once').status_code, 200)
        self.assertTrue(self.stripe('checkout.session.completed', paid, eid='evt_once').get_json().get('seen'))
        p = self.row('payer@example.test')
        self.assertEqual((p['status'], p['source'], p['stripe_sub'], p['house']), ('asked', 'stripe', 'sub_test1', None))   # paid: on the list, no house made
        k, csrf = self.keeper()
        self.assertEqual(k.post('/keeper/make', data={'csrf': csrf, 'id': p['id']}).status_code, 201)
        house = '/' + self.row('payer@example.test')['house']
        self.assertTrue(self.c.get(house + '/api/porch/now', query_string={'name': 'a_reader', 'body': 'Paid'}).get_json()['ok'])
        self.assertEqual(self.stripe('invoice.paid', {'customer': 'cus_test1'}).status_code, 200)       # other kinds: heard, nothing changed
        self.assertEqual(self.row('payer@example.test')['status'], 'live')
        self.assertEqual(self.stripe('customer.subscription.deleted', {'id': 'sub_test1', 'customer': 'cus_test1'}).status_code, 200)
        self.assertEqual(self.row('payer@example.test')['status'], 'cancelled')
        self.assertEqual(self.c.get(house + '/api/porch/now', query_string={'name': 'a_reader', 'body': 'Late'}).status_code, 403)
        self.assertEqual(self.c.get(house + '/door.md').status_code, 200)


if __name__ == '__main__':
    hosted.db().close()
    unittest.main()
