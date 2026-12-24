"""Loopback-only integration checks. All state lives in a temporary directory."""
import concurrent.futures
import http.client
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parent
TEXT = 'Cancel my appointment'
ACTION = dict(intent='cancel', text=TEXT)


class TestExecution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.port = s.getsockname()[1]
        self.api = subprocess.Popen([
            sys.executable, '-m', 'uvicorn', 'main:app', '--app-dir', str(ROOT),
            '--host', '127.0.0.1', '--port', str(self.port), '--log-level', 'warning'
        ], cwd=self.work)
        self.addCleanup(self.stop)
        for _ in range(1200):
            if self.api.poll() is not None:
                self.fail('server exited')
            try:
                if self.request('/audit')[0] == 200:
                    return
            except ConnectionRefusedError:
                time.sleep(.1)
        self.fail('startup timeout')

    def stop(self):
        self.api.terminate()
        self.api.wait(timeout=10)

    def request(self, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=120)
        try:
            conn.request('GET' if body is None else 'POST', path,
                         None if body is None else json.dumps(body),
                         {'Content-Type': 'application/json'})
            r = conn.getresponse()
            return r.status, json.loads(r.read())
        finally:
            conn.close()

    def grant(self, action='cancel', text=TEXT):
        out = subprocess.check_output([sys.executable, str(ROOT/'approval.py'), action, text],
                                      input=action+'\n', text=True, cwd=self.work)
        return out.split()[-1]

    def test_simulator(self):
        def execute(**changes):
            return self.request('/execute', {**ACTION, **changes})[0]

        self.assertEqual(self.request('/chat', dict(text=TEXT))[1]['intent'], 'cancel')
        self.assertEqual(execute(), 403)
        self.assertEqual(execute(approved=True), 422)
        self.assertEqual(execute(approval_token='x'*43), 403)
        self.assertEqual(execute(approval_token=self.grant('schedule')), 403)
        refused = "Don't cancel or book or reschedule"
        self.assertEqual(execute(text=refused, approval_token=self.grant(text=refused)), 403)
        expired = self.grant()
        with sqlite3.connect(self.work/'data/approvals.sqlite3') as db:
            db.execute('UPDATE approvals SET issued=0')
        self.assertEqual(execute(approval_token=expired), 403)
        token = self.grant()
        self.assertEqual(execute(text=TEXT+' ', approval_token=token), 403)
        self.assertEqual(execute(intent='reschedule', approval_token=token), 403)
        self.assertEqual(self.request('/audit')[1], [])
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: execute(approval_token=token), range(6)))
        self.assertEqual(sorted(results), [200]+[403]*5)
        self.assertEqual(execute(approval_token=token), 403)
        audit = self.request('/audit')[1]
        self.assertEqual(len(audit), 1)
        self.assertNotIn(token, json.dumps(audit))
        print('Concurrent HTTP statuses', results, 'audit entries', len(audit))
        for action in ('schedule','reschedule'):
            text = action.capitalize()+' my appointment'
            self.assertEqual(execute(intent=action,text=text,approval_token=self.grant(action,text)),200)
        self.assertEqual(execute(intent='no_action'),200)
        bad = self.grant()
        (self.work/'data/approvals.sqlite3').write_bytes(b'broken database')
        self.assertEqual(execute(approval_token=bad),503)


if __name__ == '__main__':
    unittest.main()
