"""Session-path checks for the manager workflows.

These run the entry-point scripts with a fake MongoDB and a fake Webex
client. They do not use Atlas, Webex, or GitHub credentials.
"""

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

    def insert_one(self, doc):
        class Inserted:
            inserted_id = "bridge-id"

        return Inserted()

    def update_one(self, *args, **kwargs):
        return None


def mongo_factory(docs):
    names = (
        "bridge",
        "response",
        "date",
        "survey",
        "rsvp",
        "status",
    )

    def factory(*args, **kwargs):
        db = {
            name: Collection(docs if name == "date" else [])
            for name in names
        }
        client = mock.Mock()
        client.__getitem__ = mock.Mock(return_value=db)
        return client

    return factory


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

    script_env = {
        "CI": "true",
        "webex_bearer": "Bearer test-not-a-secret",
        "person_email": "manager@example.com",
        "person_id": "manager@example.com",
        "person_name": "Session Check",
        "first_name": "Session",
        "person_guid": "session-check",
        "auth_mgrs": "manager@example.com",
        "msg_txt": "session-check",
        "action": "fuse_date",
        "survey_url": "https://example.invalid/survey",
        "session_date": "2026-12-18",
        "MONGO_ADDR": "cluster.example.net",
        "MONGO_DB": "fuse",
        "MONGO_UN": "testuser",
        "MONGO_PW": "testpass",
        "BRIDGE_COLLECT": "bridge",
        "RESPONSE_COLLECT": "response",
        "DATE_COLLECT": "date",
        "SURVEY_COLLECT": "survey",
        "RSVP_COLLECT": "rsvp",
        "STATUS_COLLECT": "status",
        "ts": "2026-12-18T17:00:00.000000Z",
        "attachment": "",
        "FUSE_DATE": "NA",
        "GITHUB_PAT": "test-not-a-secret",
        "rsvp_response": "",
        "fuse_rsvp_date": "",
    }
    script_env.update(env)
    with mock.patch.dict(os.environ, script_env, clear=True):
        with mock.patch("pymongo.MongoClient", mongo_factory(docs)):
            with mock.patch("requests.request", request):
                with mock.patch("os._exit", side_effect=SystemExit):
                    try:
                        runpy.run_path(
                            os.path.join(ROOT, script), run_name="__main__"
                        )
                    except SystemExit:
                        pass
    return posts


def card_text(post):
    return json.dumps(post)


class SessionPathTests(unittest.TestCase):
    def test_date_card_asks_for_the_next_fuse(self):
        posts = run_script("fuse-date.py", {}, [])
        self.assertEqual(len(posts), 1)
        body = card_text(posts[0])
        self.assertIn("When is the next Fuse?", body)
        self.assertIn("fuse_date", body)
        self.assertEqual(posts[0]["toPersonEmail"], "manager@example.com")

    def test_empty_date_sends_the_date_card(self):
        posts = run_script("fuse-mgr.py", {"msg_txt": "session-check"}, [])
        self.assertEqual(len(posts), 1)
        body = card_text(posts[0])
        self.assertIn("Date not set", body)
        self.assertIn("When is the next Fuse?", body)
        self.assertNotIn("Attendee Report", body)

    def test_stored_date_sends_the_manager_card(self):
        posts = run_script(
            "fuse-mgr.py",
            {"msg_txt": "session-check"},
            [{"_id": "date-id", "date": "2026-12-18"}],
        )
        self.assertEqual(len(posts), 1)
        body = card_text(posts[0])
        self.assertIn("Next Fuse Date: 12-18-2026", body)
        self.assertIn("Set Date", body)
        self.assertIn("Attendee Report", body)
        self.assertIn("RSVP Requests", body)
        self.assertEqual(posts[0]["toPersonEmail"], "manager@example.com")

    def test_text_request_with_no_date_sends_the_date_card(self):
        posts = run_script("fuse-mgr-respond.py", {"msg_txt": "session-check"}, [])
        self.assertEqual(len(posts), 1)
        body = card_text(posts[0])
        self.assertIn("Fuse date not set.", body)
        self.assertIn("When is the next Fuse?", body)

    def test_text_request_with_a_date_sends_the_manager_card(self):
        posts = run_script(
            "fuse-mgr-respond.py",
            {"msg_txt": "session-check"},
            [{"_id": "date-id", "date": "2026-12-18"}],
        )
        self.assertEqual(len(posts), 1)
        body = card_text(posts[0])
        self.assertIn("Next Fuse date: 12-18-2026", body)
        self.assertIn("What can I do for you?", body)
