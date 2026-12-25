import io
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path

from quality import reviews


class ReviewTest(unittest.TestCase):
    def test_reviewer_version_and_mode(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            path = Path(tmp) / "test.sqlite"
            self.assertIsNone(reviews("v", 5, 1, path))
            self.assertFalse(path.exists())
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE ratings(version, reviewer, ticket, shots, accuracy, coverage, clarity)")
                db.executemany("INSERT INTO ratings VALUES (?,?,?,?,?,?,?)", [
                    ("v", "Даниил", 1, 5, 3, 4, 5),
                    ("old", "Станислав", 1, 5, 1, 1, 1),
                    ("v", "Станислав", 1, 0, 2, 2, 2),
                ])
                db.commit()
                self.assertIsNone(reviews("v", 5, 1, path))
                db.execute("INSERT INTO ratings VALUES ('v','Станислав',1,5,5,2,5)")
                db.commit()
                self.assertEqual(reviews("v", 5, 1, path), {"Точность": 4, "Полнота": 3, "Ясность": 5})
                db.execute("UPDATE ratings SET accuracy=0")
                db.commit()
                with self.assertRaises(ValueError):
                    reviews("v", 5, 1, path)
