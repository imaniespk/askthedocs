import os
from io import BytesIO
from pathlib import Path
from tempfile import SpooledTemporaryFile
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from zipfile import ZipFile

from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from config_fixture import TEST_ENV

with patch.dict(os.environ, TEST_ENV):
    from app.routes import documents
    from app.config import settings
    from app.worker import processor


class UploadTests(TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(documents.router)
        self.app.dependency_overrides[documents.get_current_user] = lambda: uuid4()
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(documents, "UPLOAD_DIR", self.folder))
        self.enterContext(patch.object(settings, "max_upload_size_mb", 1))
        self.pool = AsyncMock()
        self.enterContext(patch.object(documents, "get_pool", return_value=self.pool))
        self.process = self.enterContext(patch.object(documents, "process_document"))

        def fetch(query, *args):
            if "INSERT" in query:
                return dict(id=args[0], filename=args[1], size_bytes=args[3],
                            status="pending", created_at="now")

        self.pool.fetchrow.side_effect = fetch

    def upload(self, name, data):
        return self.client.post("/documents/", files={"file": (name, data)})

    def test_valid_files(self):
        pdf, word = BytesIO(), BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=72, height=72)
        writer.write(pdf)
        doc = Document()
        doc.add_paragraph("test")
        doc.save(word)
        for name, data in [("a.PDF", pdf.getvalue()), ("b.docx", word.getvalue()),
                           ("c.txt", b"a" * 1048576)]:
            response = self.upload(name, data)
            self.assertEqual(response.status_code, 201, response.text)
            path = self.folder / (response.json()["id"] + Path(name).suffix.lower())
            self.assertEqual(path.read_bytes(), data)
        self.assertEqual(self.process.await_count, 3)

    def test_invalid_files(self):
        for name, data in [("empty.txt", b""), ("bad.txt", b"abc\x00"),
                           ("a.txt", b"\xff"), ("a.pdf", b"%PDF-broken"),
                           ("b.docx", b"PKbroken"), ("../bad.txt", b"text"),
                           ("a.pdf", b"text"), ("file.exe", b"binary")]:
            with self.subTest(name=name):
                self.assertEqual(self.upload(name, data).status_code, 400)
        self.assertFalse(any(self.folder.iterdir()))
        self.process.assert_not_awaited()

    def test_file_and_request_limits(self):
        for size in (1048577, 1200000):
            self.assertEqual(self.upload("a.txt", b"a" * size).status_code, 413)
        response = self.client.post("/documents/", content=iter([b"a" * 1200000]),
                                    headers={"Content-Type": "multipart/form-data; boundary=test"})
        self.assertEqual(response.status_code, 413)
        self.pool.fetchrow.assert_not_awaited()

    def test_truncated_request_closes_spooled_file(self):
        stream = SpooledTemporaryFile()
        self.addCleanup(stream.close)
        with patch("starlette.formparsers.SpooledTemporaryFile", return_value=stream):
            response = self.client.post(
                "/documents/",
                headers={"Content-Type": "multipart/form-data; boundary=test"},
                content=b'--test\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\ntext',
            )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(stream.closed)
        self.pool.fetchrow.assert_not_awaited()

    def test_docx_entry_limit(self):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            for i in range(1001):
                archive.writestr(str(i), b"")
        self.assertEqual(self.upload("big.docx", data.getvalue()).status_code, 413)

    def test_insert_failure_removes_file(self):
        self.pool.fetchrow.side_effect = [None, RuntimeError("insert failed")]
        with self.assertRaisesRegex(RuntimeError, "insert failed"):
            self.upload("a.txt", b"hello")
        self.assertFalse(any(self.folder.iterdir()))
        self.process.assert_not_awaited()

    def test_authentication_precedes_parsing(self):
        self.app.dependency_overrides.clear()
        response = self.client.post("/documents/", content=b"invalid")
        self.assertIn(response.status_code, (401, 403))

    def test_upload_limit_precedes_parsing(self):
        user = uuid4()
        self.app.dependency_overrides[documents.get_current_user] = lambda: user
        with patch.object(settings, "uploads_per_hour", 1):
            self.assertEqual(self.upload("a.txt", b"hello").status_code, 201)
            self.assertEqual(self.client.post("/documents/").status_code, 429)
        self.process.assert_awaited_once()

    def test_excess_chunks_skip_embeddings(self):
        import asyncio

        self.pool.fetchrow.side_effect = None
        self.pool.fetchrow.return_value = {"storage_path": "test.txt"}
        self.enterContext(patch.object(processor, "get_pool", return_value=self.pool))
        self.enterContext(patch.object(settings, "max_chunks_per_document", 1))
        self.enterContext(patch.object(processor, "_extract_text", return_value=[("a", 1), ("b", 1)]))
        embed = self.enterContext(patch.object(processor._openai.embeddings, "create", AsyncMock()))
        asyncio.run(processor.process_document(uuid4()))
        embed.assert_not_awaited()
        self.assertIn("status = 'error'", self.pool.execute.call_args.args[0])
