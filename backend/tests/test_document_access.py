"""Exercise route authorization with synthetic data and no external services."""

import os
import re
import sqlite3
from datetime import datetime
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

from fastapi import HTTPException

from config_fixture import TEST_ENV

with patch.dict(os.environ, TEST_ENV):
    from app.routes import conversations as chat
    from app.routes import documents


class LocalPool:
    """Run the real permission predicates in SQLite, omitting vector ranking."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE documents(id, user_id, filename, storage_path, size_bytes, status, created_at);
            CREATE TABLE group_members(group_id, user_id);
            CREATE TABLE group_documents(group_id, document_id);
            CREATE TABLE chunks(id, document_id, content, page_number, chunk_index);
            CREATE TABLE conversations(id, user_id, title);
            CREATE TABLE messages(id DEFAULT (lower(hex(randomblob(16)))), conversation_id,
                                  role, content, source_chunks, created_at DEFAULT CURRENT_TIMESTAMP);
        """)

    def run(self, query, *args):
        query = re.sub(r"c.embedding <=> \$\d+::vector", "c.chunk_index", query)
        params = {}
        for i, value in enumerate(args, 1):
            if isinstance(value, list) and f"ANY(${i}::uuid[])" in query:
                keys = [f"v{j}" for j in range(len(value))]
                params.update(zip(keys, map(str, value)))
                names = ", ".join(":" + key for key in keys)
                query = query.replace(f"= ANY(${i}::uuid[])", f"IN ({names})")
            else:
                params[str(i)] = str(value) if isinstance(value, (UUID, list)) else value
        return self.db.execute(query, params)

    async def execute(self, query, *args):
        self.run(query, *args)

    async def fetch(self, query, *args):
        return self.run(query, *args).fetchall()

    async def fetchrow(self, query, *args):
        return self.run(query, *args).fetchone()

    async def fetchval(self, query, *args):
        return self.run(query, *args).fetchone()[0]


class DocumentAccessTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.pool = LocalPool()
        self.addCleanup(self.pool.db.close)
        self.user, self.group, self.conv = uuid4(), uuid4(), uuid4()
        self.own, self.shared, self.private = uuid4(), uuid4(), uuid4()
        run = self.pool.run
        run("INSERT INTO conversations VALUES ($1, $2, NULL)", self.conv, self.user)
        run("INSERT INTO group_members VALUES ($1, $2)", self.group, self.user)
        run("INSERT INTO group_documents VALUES ($1, $2)", self.group, self.shared)
        for doc, owner, name in [(self.own, self.user, "own"), (self.shared, uuid4(), "shared"),
                                 (self.private, uuid4(), "private")]:
            run("INSERT INTO documents VALUES ($1,$2,$3,'path',1,'ready',0)", doc, owner, name)
            run("INSERT INTO chunks VALUES ($1,$1,$2,1,0)", doc, name)
        self.enterContext(patch.object(chat, "get_pool", return_value=self.pool))
        self.enterContext(patch.object(documents, "get_pool", return_value=self.pool))
        self.embed = AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(embedding=[1.0])]))
        self.enterContext(patch.object(chat._openai.embeddings, "create", self.embed))
        self.generate = self.enterContext(patch.object(chat, "_generate_answer", return_value="answer"))

    async def ask(self, ids=None, group=None):
        body = chat.MessageIn(question="test", document_ids=ids, group_id=group)
        return await chat.ask_question(self.conv, body, self.user)

    async def test_denied_before_embedding(self):
        for ids in ([self.private], [self.own, self.private], [uuid4()]):
            with self.assertRaises(HTTPException) as error:
                await self.ask(ids)
            self.assertEqual(error.exception.status_code, 404)
        with self.assertRaises(HTTPException) as error:
            await self.ask(group=uuid4())
        self.assertEqual(error.exception.status_code, 403)
        self.embed.assert_not_awaited()
        self.generate.assert_not_awaited()

    async def test_authorized_scopes(self):
        for ids, group, expected in [
            (None, None, {"own"}),
            ([self.shared], None, {"shared"}),
            ([self.own, self.shared], None, {"own", "shared"}),
            (None, self.group, {"shared"}),
        ]:
            result = await self.ask(ids, group)
            self.assertEqual({s.filename for s in result.sources}, expected)

    async def test_question_limits_precede_provider_calls(self):
        await self.ask([self.own])
        for field in ("questions_per_minute", "questions_per_day"):
            with patch.object(chat.settings, field, 1):
                with self.assertRaises(HTTPException) as error:
                    await self.ask([self.own])
                self.assertEqual(error.exception.status_code, 429)
        self.embed.assert_awaited_once()
        self.generate.assert_awaited_once()

    async def test_unbounded_inputs_rejected_before_embedding(self):
        for body in [chat.MessageIn(question=" "), chat.MessageIn(question="x" * 4001),
                     chat.MessageIn(question="test", document_ids=[uuid4() for _ in range(6)])]:
            with self.assertRaises(HTTPException) as error:
                await chat.ask_question(self.conv, body, self.user)
            self.assertEqual(error.exception.status_code, 422)
        self.embed.assert_not_awaited()

    async def test_revocation_during_embedding(self):
        async def revoke(**kwargs):
            self.pool.db.execute("DELETE FROM group_members")
            return self.embed.return_value

        self.embed.side_effect = revoke
        result = await self.ask([self.own, self.shared])
        self.assertEqual([s.filename for s in result.sources], ["own"])
        self.assertEqual(result.sources[0].document_id, self.own)
        self.assertNotIn("shared", self.generate.call_args.args[0])

    async def test_listing_preview_and_history_after_unshare(self):
        visible = await documents.list_documents(self.user)
        self.assertEqual({d.id for d in visible}, {self.own, self.shared})
        self.pool.db.execute("DELETE FROM group_documents")
        with self.assertRaises(HTTPException) as error:
            await documents.serve_file(self.shared, self.user)
        self.assertEqual(error.exception.status_code, 404)
        message = dict(id=uuid4(), role="assistant", content="answer", created_at=datetime.now(),
                       source_chunks=[self.own, self.shared])
        original = self.pool.fetch

        async def with_history(query, *args):
            if "FROM messages" in query:
                return [message]
            return await original(query, *args)

        self.pool.fetch = with_history
        history = await chat.get_messages(self.conv, self.user)
        self.assertEqual([s.filename for s in history[0].sources], ["own"])
        self.assertEqual(history[0].sources[0].document_id, self.own)
