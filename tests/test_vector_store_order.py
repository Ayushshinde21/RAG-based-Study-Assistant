import unittest
from contextlib import contextmanager
from unittest import mock

try:
    from core.vector_store import PostgresVectorStore
    HAS_VECTOR_RUNTIME = True
except ModuleNotFoundError:
    HAS_VECTOR_RUNTIME = False


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, rows):
        self.rows = rows
        self.query = ""

    def execute(self, query, params=()):
        self.query = query
        return FakeCursor(self.rows)


@unittest.skipUnless(HAS_VECTOR_RUNTIME, "LangChain/Postgres vector dependencies are not installed")
class TestPostgresChunkOrder(unittest.TestCase):
    def test_get_orders_chunks_by_explicit_sequence_index(self):
        rows = [
            {"id": "chunk-1", "page_content": "first", "metadata": {}},
            {"id": "chunk-2", "page_content": "second", "metadata": {}},
        ]
        connection = FakeConnection(rows)

        @contextmanager
        def fake_connection():
            yield connection

        store = object.__new__(PostgresVectorStore)
        store.collection_name = "lecture_test"
        store.owner_user_id = 7
        with mock.patch("core.vector_store._pg_connection", fake_connection):
            result = store.get(include=["documents"])

        self.assertIn("ORDER BY sequence_index, id", connection.query)
        self.assertEqual(result["documents"], ["first", "second"])


if __name__ == "__main__":
    unittest.main()
