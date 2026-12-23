"""Built-in AI PM revisions must not replace examiner edits or old sessions."""
import json
import sqlite3
import unittest
from unittest.mock import patch



class TaskBankVersionTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""CREATE TABLE question_tasks (
            task_id TEXT PRIMARY KEY, current_version INTEGER, active INTEGER,
            created_at TEXT, updated_at TEXT)""")
        self.conn.execute("""CREATE TABLE question_task_versions (
            task_id TEXT, version INTEGER, definition TEXT, created_at TEXT,
            created_by_user_id TEXT, PRIMARY KEY(task_id,version))""")

    def tearDown(self):
        self.conn.close()

    def seed(self, task):
        import app as server
        with patch.object(server, "TASKS", [task]):
            server.seed_task_bank(self.conn)

    def current(self, task_id):
        return self.conn.execute("SELECT current_version FROM question_tasks WHERE task_id=?",
                                 (task_id,)).fetchone()[0]

    def test_builtin_revision_creates_new_version_once(self):
        self.seed({"id": "ai-pm-example", "title": "old"})
        self.seed({"id": "ai-pm-example", "title": "new"})
        self.seed({"id": "ai-pm-example", "title": "new"})
        self.assertEqual(self.current("ai-pm-example"), 2)
        rows = self.conn.execute("SELECT version,definition FROM question_task_versions ORDER BY version").fetchall()
        self.assertEqual([row["version"] for row in rows], [1, 2])
        self.assertEqual(json.loads(rows[0]["definition"])["title"], "old")

    def test_examiner_version_is_not_overridden(self):
        self.seed({"id": "ai-pm-example", "title": "old"})
        self.conn.execute("""INSERT INTO question_task_versions VALUES
            ('ai-pm-example',2,'{"id":"ai-pm-example","title":"examiner"}','now','user-1')""")
        self.conn.execute("UPDATE question_tasks SET current_version=2 WHERE task_id='ai-pm-example'")
        self.seed({"id": "ai-pm-example", "title": "new source"})
        self.assertEqual(self.current("ai-pm-example"), 2)

    def test_archived_task_stays_pinned(self):
        self.seed({"id": "ai-pm-example", "title": "old"})
        self.conn.execute("UPDATE question_tasks SET active=0 WHERE task_id='ai-pm-example'")
        self.seed({"id": "ai-pm-example", "title": "new"})
        self.assertEqual(self.current("ai-pm-example"), 1)
