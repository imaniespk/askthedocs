import codecs
from contextlib import asynccontextmanager
from pathlib import Path
from typing import BinaryIO
from zipfile import ZipFile

import pdfplumber
from docx import Document
from fastapi import HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.config import settings


class RequestTooLarge(MultiPartException):
    """Signal the parser to close any partially spooled files."""


class UploadParser(MultiPartParser):
    complete = False

    def on_end(self):
        self.complete = True

    async def parse(self):
        # Starlette 0.37 only cleans up MultiPartException, not disconnects or EOF.
        try:
            form = await super().parse()
            if not self.complete:
                raise MultiPartException("Incomplete upload")
            return form
        except BaseException:
            for stream in self._files_to_close_on_error:
                stream.close()
            raise


@asynccontextmanager
async def read_upload(request: Request):
    limit = settings.max_upload_size_mb * 1024 * 1024
    request_limit = limit + 64 * 1024  # Allow multipart headers and boundaries.
    too_large = HTTPException(413, f"File exceeds {settings.max_upload_size_mb} MB limit.")
    if request.headers.get("content-type", "").split(";")[0].lower() != "multipart/form-data":
        raise HTTPException(415, "Expected a multipart file upload.")

    async def bounded_stream():
        total = 0
        async for block in request.stream():
            total += len(block)
            if total > request_limit:
                raise RequestTooLarge("Upload too large")
            yield block

    try:
        if int(request.headers.get("content-length", "0")) > request_limit:
            raise too_large
        form = await UploadParser(
            request.headers, bounded_stream(), max_files=1, max_fields=0
        ).parse()
    except RequestTooLarge:
        raise too_large from None
    except (MultiPartException, ValueError, KeyError):
        raise HTTPException(400, "Invalid multipart upload.") from None

    try:
        file = form.get("file")
        if not isinstance(file, UploadFile) or not file.filename or not file.size:
            raise HTTPException(400, "Provide a non-empty file.")
        if file.size > limit:
            raise too_large
        name = file.filename
        if len(name.encode()) > 255 or not name.isprintable() or "/" in name or "\\" in name:
            raise HTTPException(400, "Invalid filename.")
        suffix = Path(name).suffix.lower()
        if suffix not in {".pdf", ".docx", ".txt"}:
            raise HTTPException(400, "Only PDF, DOCX, and TXT files are supported.")
        yield file, suffix
    finally:
        await form.close()


def validate_content(stream: BinaryIO, suffix: str) -> None:
    header = stream.read(5)
    stream.seek(0)
    try:
        if suffix == ".pdf":
            if header != b"%PDF-":
                raise ValueError
            with pdfplumber.open(stream) as pdf:
                if "Pages" not in pdf.doc.catalog:
                    raise ValueError
        elif suffix == ".docx":
            with ZipFile(stream) as archive:
                entries = archive.infolist()
                if len(entries) > 1000 or sum(e.file_size for e in entries) > 50 * 1024 * 1024:
                    raise HTTPException(413, "Word document exceeds unpacking limits.")
                if "word/document.xml" not in archive.namelist():
                    raise ValueError
            stream.seek(0)
            Document(stream)
        else:
            if header == b"%PDF-":
                raise ValueError
            decoder = codecs.getincrementaldecoder("utf-8-sig")()
            has_text = False
            while block := stream.read(65536):
                text = decoder.decode(block)
                if "\x00" in text:
                    raise ValueError
                has_text |= bool(text.strip())
            decoder.decode(b"", final=True)
            if not has_text:
                raise ValueError
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "Invalid or unreadable document.") from exc
    stream.seek(0)
