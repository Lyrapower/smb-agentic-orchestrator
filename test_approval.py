"""Loopback-only integration checks. All state lives in a temporary directory."""
import concurrent.futures
import os
import http.client
from unittest.mock import patch
from operator_console import sign, Ed25519PrivateKey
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
        self.operator = subprocess.Popen(
            [sys.executable, '-u', str(ROOT/'operator_console.py')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=self.work)
        self.addCleanup(self.operator.stdout.close)
        self.addCleanup(self.operator.stdin.close)
        self.addCleanup(self.operator.wait, timeout=5)
        self.addCleanup(self.operator.terminate)
        self.pin = self.operator.stdout.readline().strip()
        self.assertEqual(len(self.pin), 64)
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        # Only this child installs interruption points. No production fault flags.
        shim = """
import os, sys, uvicorn
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import approval
append, consume = approval._append, approval.consume
def interrupt(phase):
    marker = Path('interrupt')
    if marker.exists() and marker.read_text() == phase:
        os._exit(77)
def insert(*args):
    interrupt('spent')
    append(*args)
    interrupt('audit')
def execute(*args):
    result = consume(*args)
    interrupt('commit')
    return result
approval._append, approval.consume = insert, execute
uvicorn.run('main:app', host='127.0.0.1', port=int(sys.argv[2]), log_level='warning')
"""
        self.api = subprocess.Popen([
            sys.executable, '-c', shim, str(ROOT), str(self.port)
        ], cwd=self.work, env=dict(os.environ, SIM_OPERATOR_PUBLIC=self.pin))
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
        self.operator.stdin.write(f"{action}\n{text}\n{action}\n")
        self.operator.stdin.flush()
        self.operator.stdout.readline()
        return self.operator.stdout.readline().split()[-1]

    def test_crash_recovery(self):
        path = self.work/'data/spent.sqlite3'

        def counts():
            with sqlite3.connect(path) as db:
                return tuple(db.execute("SELECT count(*) FROM "+t).fetchone()[0]
                             for t in ('spent', 'events'))

        legacy = self.work/'data/audit_log.jsonl'
        legacy.write_text('{"result":"forged"}\n')
        self.assertEqual(self.request('/audit'), (200, []))
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TRIGGER fail BEFORE INSERT ON events
                       BEGIN SELECT RAISE(ABORT, 'disk fault'); END""")
        body = dict(ACTION, approval_token=self.grant())
        self.assertEqual(self.request('/execute', body)[0], 503)
        self.assertEqual(counts(), (0, 0))
        with sqlite3.connect(path) as db:
            db.execute("DROP TRIGGER fail")
        self.assertEqual(self.request('/execute', body)[0], 200)
        for n, phase in enumerate(('spent', 'audit', 'commit'), 1):
            body = dict(ACTION, approval_token=self.grant())
            (self.work/'interrupt').write_text(phase)
            with self.assertRaises((http.client.RemoteDisconnected, ConnectionResetError)):
                self.request('/execute', body)
            self.assertEqual(self.api.wait(timeout=10), 77)
            (self.work/'interrupt').unlink()
            self.start()
            expected = n + int(phase == 'commit')
            self.assertEqual(counts(), (expected, expected))
            self.assertEqual(len(self.request('/audit')[1]), expected)
            retry = self.request('/execute', body)[0]
            self.assertEqual(retry, 403 if phase == 'commit' else 200)
            self.assertEqual(self.request('/execute', body)[0], 403)
            self.assertEqual(counts(), (n+1, n+1))
            print(phase, 'exit 77, recovered pairs', expected, 'retry', retry)
        self.assertEqual(legacy.read_text(), '{"result":"forged"}\n')

    def test_simulator(self):
        def execute(**changes):
            return self.request('/execute', {**ACTION, **changes})[0]

        self.assertEqual(self.request('/chat', dict(text=TEXT))[1]['intent'], 'cancel')
        self.assertEqual(execute(), 403)
        self.assertEqual(execute(approved=True), 422)
        self.assertEqual(execute(approval_token='x'*43), 422)
        self.assertEqual(execute(approval_token='x'*118), 403)
        other = Ed25519PrivateKey.generate()
        forged = sign(other, 'cancel', TEXT)
        self.assertEqual(execute(approval_token=forged), 403)
        self.assertEqual(execute(approval_token=forged, public_key=self.pin), 422)
        self.assertEqual(self.request('/approve', ACTION)[0], 404)
        from approval import consume
        import approval
        with patch.object(approval, 'KEY', None):
            self.assertFalse(consume(self.grant(), 'cancel', TEXT))
        for offset in (-121, 120):
            with patch('operator_console.time.time', return_value=time.time()+offset):
                dated = sign(other, 'cancel', TEXT)
            with patch.object(approval, 'KEY', other.public_key()):
                self.assertFalse(consume(dated, 'cancel', TEXT))
        self.assertEqual(execute(approval_token=self.grant('schedule')), 403)
        refused = "Don't cancel or book or reschedule"
        self.assertEqual(execute(text=refused, approval_token=self.grant(text=refused)), 403)
        import hashlib
        (self.work/'data').mkdir(exist_ok=True)
        with sqlite3.connect(self.work/'data/approvals.sqlite3') as db:
            db.execute("CREATE TABLE approvals(id BLOB PRIMARY KEY,action TEXT,message TEXT,issued REAL)")
            db.execute("INSERT INTO approvals VALUES(?,?,?,?)",
                       (hashlib.sha256(forged.encode()).digest(),'cancel',TEXT,time.time()))
        self.assertEqual(execute(approval_token=forged),403)
        token = self.grant()
        self.assertEqual(execute(approval_token=('A' if token[0]!='A' else 'B')+token[1:]),403)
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
        (self.work/'data/spent.sqlite3').write_bytes(b'broken database')
        self.assertEqual(execute(approval_token=bad),503)


if __name__ == '__main__':
    unittest.main()
