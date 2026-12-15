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
        email, r = self.ask(name=name)
        self.assertEqual(r.status_code, 200)
        k, csrf = self.keeper()
        r = k.post('/keeper/make', data={'csrf': csrf, 'id': self.row(email)['id']})
        self.assertEqual(r.status_code, 201)
        html = r.get_data(as_text=True)
        mine = re.search(r'https://my\.example\.test(/my/[A-Za-z0-9_-]+)', html).group(1)
        house = '/' + self.row(email)['house']
        self.assertIn('https://my.example.test' + house + '/door.md', html)
        return email, house, mine, k, csrf

    def test_signup_list(self):
        email, r = self.ask()
        self.assertTrue(r.get_json()['ok'])
        self.assertEqual(r.headers['Access-Control-Allow-Origin'], 'https://board.house')
        self.assertEqual(self.row(email)['status'], 'asked')
        self.ask(email=email)                                           # asked twice: one row
        with hosted.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM people WHERE email=?", (email,)).fetchone()[0], 1)
        self.ask(email=email, which='agents')                           # the wait list is its own list
        self.assertEqual(self.row(email, 'agents')['status'], 'asked')
        self.assertEqual(self.ask(email='not an address')[1].status_code, 400)
        bot, r = self.ask(website='http://spam.example')                # the unseen field: answered, not kept
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.row(bot))
        r = self.c.post('/signup', data={'email': 'x@example.test'}, headers={'Origin': 'https://elsewhere.example'})
        self.assertEqual(r.status_code, 403)
        self.assertNotIn('Access-Control-Allow-Origin', r.headers)
        with hosted.db() as c:
            c.execute("DELETE FROM hits")
        r = self.c.post('/signup', data={'email': 'page@example.test', 'list': 'memory'}, headers={'Accept': 'text/html'})
        self.assertIn(b'We make each house by hand', r.data)
        for _ in range(6):
            last = self.ask()[1]
        self.assertEqual(last.status_code, 429)                         # five an hour from one address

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

    def test_fifty_places(self):
        email, _ = self.ask()
        k, csrf = self.keeper()
        old = hosted.PLACES
        with hosted.db() as c:
            hosted.PLACES = c.execute("SELECT COUNT(*) FROM people WHERE house IS NOT NULL").fetchone()[0]
        try:
            self.assertEqual(k.post('/keeper/make', data={'csrf': csrf, 'id': self.row(email)['id']}).status_code, 409)
            self.assertIsNone(self.row(email)['house'])
        finally:
            hosted.PLACES = old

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
