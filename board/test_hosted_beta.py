"""Local acceptance tests using the HTML form and the production-shaped routes."""
import io
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time
import unittest
import zipfile

TMP = tempfile.TemporaryDirectory()
os.environ.update(HOUSE_DATA=TMP.name, HOUSE_BETA_INVITE='local-test-invite-only', HOUSE_SAMPLE='0')
import hosted_beta as beta


class HostedTest(unittest.TestCase):
    def setUp(self):
        self.c = beta.app.test_client()

    def create(self, name='Example house'):
        r = self.c.post('/start', data={'name': name, 'invite': os.environ['HOUSE_BETA_INVITE']})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.headers['Cache-Control'], 'no-store')
        html = r.get_data(as_text=True)
        prefix = re.search(r'href="(/[A-Za-z0-9_-]{16,63})/"', html).group(1)
        key = re.search(r'aria-label="Owner key"[^>]*>([^<]+)', html).group(1)
        self.assertIn(prefix + '/door.md', html)
        return prefix, key

    def test_owner_and_assistant_handoff(self):
        self.assertIn(b'Start a house', self.c.get('/start').data)
        self.assertEqual(self.c.post('/start', data={'name':'X','invite':'not valid'}).status_code, 403)
        one, key = self.create()
        two, wrong = self.create('Second house')
        self.assertNotEqual(one, two)
        self.assertIn(b'Example house', self.c.get(one + '/door.md').data)
        self.assertEqual(self.c.get(one + '/').status_code, 200)
        self.assertEqual(self.c.get(one + '/api/floor').status_code, 200)
        write = self.c.get(one + '/api/porch/now', query_string={'name':'pilot_reader','body':'Receipt test'})
        self.assertTrue(write.get_json()['ok'])
        self.assertEqual(self.c.get(one + '/api/porch', query_string={'name':'pilot_reader'}).get_json()['now'], 'Receipt test')
        self.assertEqual(self.c.get(two + '/api/porch', query_string={'name':'pilot_reader'}).status_code, 404)
        r = self.c.get(one + '/api/post', query_string={'author_id':'pilot_reader','headline':'Handoff','body':'Check the file next','space':'handoff'})
        post = str(r.get_json()['id'])
        self.assertEqual(self.c.get(one + '/api/post/' + post).get_json()['body'], 'Check the file next')
        self.assertEqual(self.c.get(two + '/api/post/' + post).status_code, 404)
        self.assertEqual(self.c.post(one + '/owner/export', data={'key': wrong}).status_code, 403)
        with sqlite3.connect(beta.STATE) as c:
            c.execute("UPDATE trials SET expires=? WHERE id=?", (int(time.time())-10, one[1:]))
        self.assertEqual(self.c.get(one + '/api/post/' + post).status_code, 200)
        self.assertEqual(self.c.get(one + '/api/post', query_string={'author_id':'pilot_reader','headline':'X','body':'Late'}).status_code, 403)
        self.assertEqual(self.c.post(one + '/api/porch/journal', json={'name':'pilot_reader','body':'Late'}).status_code, 403)
        self.assertEqual(self.c.get(one + '/tools/scratchpad_write', query_string={'author_id':'pilot_reader','key':'x','value':'y'}).status_code, 403)
        self.assertEqual(self.c.get(one + '/api/porch/cadence', query_string={'name':'pilot_reader'}).status_code, 403)
        r = self.c.post(one + '/owner/export', data={'key':key})
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.data)) as z:
            self.assertIn('board.db', z.namelist())
            self.assertNotIn('beta.sqlite', z.namelist())
            self.assertEqual(z.read('porches/pilot_reader/now.md'), b'Receipt test')
        r.close()

    def test_caps_and_safe_defaults(self):
        one, _ = self.create()
        opts = {'author_id':'pilot_reader','name':'movie.mp4','words':'test video'}
        self.assertEqual(self.c.put(one + '/api/file', query_string=opts, data=b'video data').status_code, 413)
        opts['name'] = 'notes.txt'
        r = self.c.put(one + '/api/file', query_string=opts, data=b'kept text')
        self.assertTrue(r.get_json()['kept'])
        self.assertEqual(self.c.get(one + '/api/file/' + str(r.get_json()['id']) + '/raw').data, b'kept text')
        self.assertEqual(self.c.get(one + '/whisper', query_string={'action':'web_fetch'}).status_code, 403)
        self.assertEqual(self.c.get('/api/posts').status_code, 404)
        self.assertEqual(self.c.get(one + '/api/post', json={'author_id':'pilot_reader','headline':'test','body':'test'}).status_code, 400)
        self.assertEqual(self.c.head(one + '/api/post/1').status_code, 405)
        with open(Path(beta.kit.HOUSES) / one[1:] / 'quota-test', 'wb') as f:
            f.truncate(beta.CAP)
        self.assertEqual(self.c.post(one + '/api/porch/now', json={'name':'pilot_reader','body':'Over cap'}).status_code, 413)
        self.assertEqual(self.c.get(one + '/door.md').status_code, 200)

    def test_enrollment_cap(self):
        old = beta.TRIALS
        with sqlite3.connect(beta.STATE) as c:
            beta.TRIALS = c.execute('SELECT COUNT(*) FROM trials').fetchone()[0]
        try:
            self.assertEqual(self.c.post('/start', data={'name':'Extra','invite':os.environ['HOUSE_BETA_INVITE']}).status_code, 409)
        finally:
            beta.TRIALS = old


if __name__ == '__main__':
    # Ensure the pilot registry exists even if the cap test is selected alone.
    beta.db().close()
    unittest.main()
