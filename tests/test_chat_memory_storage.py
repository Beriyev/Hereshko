import tempfile
import unittest
import gc
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.storage import database


class ChatMemoryStorageTests(unittest.TestCase):
    def test_saved_session_transcript_survives_memory_compression(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(database, "DATABASE_PATH", Path(directory) / "test.db"):
                database.init_db()
                database.save_notebook("nb-2", "Other notebook", "now", "now")
                with closing(database.get_connection()) as connection, connection:
                    connection.execute(
                        """
                        INSERT INTO sources(
                            document_id, notebook_id, title, source_type, source_identifier, ingested_at
                        ) VALUES ('doc-1', 'nb-1', 'Source', 'txt', 'source.txt', 'now')
                        """
                    )

                first = database.create_chat_session("nb-1", "First", ["doc-1"])
                second = database.create_chat_session("nb-1", "Second", [])
                with self.assertRaises(sqlite3.IntegrityError):
                    database.create_chat_session("nb-2", "Invalid source", ["doc-1"])
                with self.assertRaises(sqlite3.IntegrityError):
                    database.save_message("nb-2", first, "user", "Wrong notebook")

                database.save_message("nb-1", first, "user", "Original question")
                database.save_message("nb-1", second, "user", "Other chat")
                metadata = {"sources": [{"marker": 1}], "images": {"image": "doc-1"}}
                database.save_message("nb-1", first, "assistant", "Answer", metadata)

                pair_id = database.save_exchange("nb-1", first, "Resolved question", "Answer")
                database.save_window_summary("nb-1", first, "Summary", [pair_id])
                database.init_db()

                self.assertEqual(database.get_session_source_ids("nb-1", first), ["doc-1"])
                self.assertEqual(database.get_session_source_ids("nb-1", second), [])
                self.assertIsNone(database.get_session_source_ids("nb-2", first))
                self.assertEqual(database.get_window("nb-1", first), [])
                messages = database.get_session_messages("nb-1", first)
                self.assertEqual([message["position"] for message in messages], [1, 2])
                self.assertEqual([message["role"] for message in messages], ["user", "assistant"])
                self.assertEqual(messages[0]["content"], "Original question")
                self.assertEqual(messages[1]["metadata"], metadata)

                database.delete_chat_session("nb-1", first)
                self.assertEqual(database.get_session_messages("nb-1", first), [])
                self.assertEqual(database.get_chat_summaries("nb-1", first), [])
                self.assertEqual(database.get_session_messages("nb-1", second)[0]["position"], 1)
                database.delete_notebook("nb-1")
                self.assertEqual(database.get_session_messages("nb-1", second), [])
                gc.collect()

    def test_session_isolation_and_notebook_cascade(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(database, "DATABASE_PATH", Path(directory) / "test.db"):
                database.init_db()
                database.save_exchange("nb-1", "first", "Question", "Answer")
                database.save_exchange("nb-1", "second", "Other", "Reply")
                with database.get_connection() as connection:
                    connection.execute(
                        "INSERT INTO chat_summaries(notebook_id, session_id, summary) VALUES (?, ?, ?)",
                        ("nb-1", "first", "Summary"),
                    )
                self.assertEqual(database.get_window("nb-1", "first")[0]["question"], "Question")
                self.assertEqual(database.get_chat_summaries("nb-1", "first")[0]["summary"], "Summary")
                pair_id = database.get_window("nb-1", "first")[0]["pair_id"]
                database.save_window_summary("nb-1", "first", "New summary", [pair_id])
                summaries = database.get_chat_summaries("nb-1", "first")
                self.assertEqual(len(summaries), 2)
                database.save_combined_summary(
                    "nb-1", "first", "Combined", [item["summary_id"] for item in summaries]
                )
                self.assertEqual(database.get_chat_summaries("nb-1", "first")[0]["summary"], "Combined")
                with self.assertRaises(RuntimeError):
                    database.save_window_summary("nb-1", "first", "Duplicate", [pair_id])
                self.assertEqual(len(database.get_chat_summaries("nb-1", "first")), 1)
                database.delete_chat_session("nb-1", "first")
                self.assertEqual(database.get_window("nb-1", "first"), [])
                self.assertEqual(database.get_chat_summaries("nb-1", "first"), [])
                self.assertEqual(len(database.get_window("nb-1", "second")), 1)
                database.save_notebook_overview("nb-1", "first", "First title", "First overview")
                database.save_notebook_overview("nb-1", "first", "Updated", "New overview")
                database.save_notebook_overview("nb-1", "second", "Second", "Other overview")
                self.assertEqual(database.get_notebook_overview("nb-1", "first")["summary"], "New overview")
                self.assertEqual(database.get_notebook_overview("nb-1", "second")["summary"], "Other overview")
                with database.get_connection() as connection:
                    connection.execute("DELETE FROM notebooks WHERE notebook_id = ?", ("nb-1",))
                self.assertEqual(database.get_window("nb-1", "second"), [])
                self.assertIsNone(database.get_notebook_overview("nb-1", "first"))
                connection.close()
                gc.collect()


if __name__ == "__main__":
    unittest.main()
