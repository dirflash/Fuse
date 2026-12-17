"""Checks for the manager allow-list, RSVP failure notice, and CSV names.

MongoDB and Webex are stubbed. These tests do not use real credentials.
"""

import ast
import json
import os
import runpy
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Collection:
    def __init__(self, docs):
        self.docs = docs

    def find(self):
        return self

    def sort(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return iter(self.docs)

    def count_documents(self, query):
        return 0

    def find_one(self, query):
        return None

    def insert_one(self, doc):
        class Inserted:
            inserted_id = "bridge-id"

        return Inserted()

    def update_one(self, *args, **kwargs):
        return None


def run_script(script, env, docs):
    posts = []

    def request(method, url, headers=None, data=None, timeout=None):
        if data:
            posts.append(json.loads(data))
        response = mock.Mock()
        response.status_code = 200
        response.text = ""
        response.headers = {}
        response.raise_for_status = mock.Mock()
        return response

    def factory(*args, **kwargs):
        db = {
            name: Collection(docs if name == "date" else [])
            for name in (
                "bridge",
                "response",
                "date",
                "survey",
                "rsvp",
                "status",
            )
        }
        client = mock.Mock()
        client.__getitem__ = mock.Mock(return_value=db)
        return client

    script_env = {
        "CI": "true",
        "webex_bearer": "Bearer test-not-a-secret",
        "person_email": "manager@example.com",
        "person_id": "manager@example.com",
        "person_guid": "session-check",
        "auth_mgrs": "manager@example.com",
        "msg_txt": "session-check",
        "MONGO_ADDR": "cluster.example.net",
        "MONGO_DB": "fuse",
        "MONGO_UN": "testuser",
        "MONGO_PW": "testpass",
        "BRIDGE_COLLECT": "bridge",
        "RESPONSE_COLLECT": "response",
        "DATE_COLLECT": "date",
        "RSVP_COLLECT": "rsvp",
        "ts": "2026-12-18T17:00:00.000000Z",
        "attachment": "",
        "rsvp_list": "['Missing Person']",
    }
    script_env.update(env)

    with mock.patch.dict(os.environ, script_env, clear=True):
        with mock.patch("pymongo.MongoClient", factory):
            with mock.patch("requests.request", request):
                with mock.patch("os._exit", side_effect=SystemExit):
                    try:
                        runpy.run_path(
                            os.path.join(ROOT, script), run_name="__main__"
                        )
                    except SystemExit:
                        pass
    return posts


def load_function(script, name):
    path = os.path.join(ROOT, script)
    with open(path, encoding="utf-8") as source:
        tree = ast.parse(source.read())
    found = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    module = ast.Module(body=[found], type_ignores=[])
    namespace = {"os": os}
    exec(compile(module, path, "exec"), namespace)
    return namespace[name]


class RemainingPathTests(unittest.TestCase):
    def test_exact_manager_receives_the_manager_card(self):
        posts = run_script(
            "fuse-mgr.py",
            {},
            [{"_id": "date-id", "date": "2026-12-18"}],
        )
        self.assertEqual(len(posts), 1)
        body = json.dumps(posts[0])
        self.assertIn("Attendee Report", body)
        self.assertEqual(posts[0]["toPersonEmail"], "manager@example.com")

    def test_substring_email_is_not_a_manager(self):
        posts = run_script(
            "fuse-mgr.py",
            {
                "person_email": "anager@example.com",
                "auth_mgrs": "manager@example.com",
            },
            [{"_id": "date-id", "date": "2026-12-18"}],
        )
        self.assertEqual(len(posts), 1)
        body = json.dumps(posts[0])
        self.assertIn("authorized manager", body)
        self.assertNotIn("Attendee Report", body)
        self.assertEqual(posts[0]["toPersonEmail"], "anager@example.com")

    def test_allow_list_accepts_a_quoted_list(self):
        allowed = load_function("fuse-mgr.py", "manager_is_authorized")
        managers = "['manager@example.com', 'other@example.com']"
        self.assertTrue(allowed("other@example.com", managers))
        self.assertFalse(allowed("anager@example.com", managers))

    def test_missing_rsvp_notifies_the_manager(self):
        posts = run_script("rsvp.py", {}, [])
        self.assertEqual(len(posts), 1)
        body = json.dumps(posts[0])
        self.assertIn("sending rsvp messages", body)
        self.assertEqual(posts[0]["toPersonEmail"], "manager@example.com")

    def test_attachment_name_stays_inside_the_work_directory(self):
        name_of = load_function("fuse-mgr-respond.py", "safe_attachment_name")
        self.assertEqual(name_of("230210 - FUSE.csv"), "230210 - FUSE.csv")
        self.assertEqual(name_of("../../etc/passwd"), "passwd")
        self.assertEqual(name_of("..\\..\\windows\\system.ini"), "system.ini")
        self.assertEqual(name_of(""), "csv.csv")
        self.assertEqual(name_of(".."), "csv.csv")
