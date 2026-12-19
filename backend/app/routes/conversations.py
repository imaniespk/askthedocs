import asyncio
from uuid import UUID

from google import genai
from fastapi import APIRouter, Depends, HTTPException
from openai import APIConnectionError, APIStatusError, AsyncOpenAI
from pydantic import BaseModel

from app import limits
from app.config import settings
from app.db.database import get_pool
from app.db.document_access import CAN_READ_DOCUMENT
from app.dependencies import get_current_user

router = APIRouter(prefix="/conversations", tags=["conversations"])

_openai = AsyncOpenAI(api_key=settings.openai_api_key)
ANSWER_UNAVAILABLE = "Unable to generate an answer. Please try again later."


async def _gemini_answer(prompt: str) -> str:
    try:
        async with asyncio.timeout(30):
            async with genai.Client(api_key=settings.gemini_api_key).aio as client:
                response = await client.models.generate_content(
                    model=settings.gemini_model,
                    contents=prompt,
                    config={"max_output_tokens": 1024},
                )
                answer = (response.text or "").strip()
    except Exception:
        # Provider errors can contain sensitive request details.
        raise HTTPException(503, ANSWER_UNAVAILABLE) from None
    if not answer:
        raise HTTPException(502, ANSWER_UNAVAILABLE)
    return answer


async def _generate_answer(prompt: str) -> str:
    try:
        async with asyncio.timeout(30):
            completion = await _openai.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=1024,
            )
    except APIStatusError as exc:
        if exc.status_code not in (408, 429) and exc.status_code < 500:
            raise HTTPException(502, ANSWER_UNAVAILABLE) from None
    except (APIConnectionError, TimeoutError):
        pass
    else:
        answer = completion.choices[0].message.content if completion.choices else None
        if not answer or not answer.strip():
            raise HTTPException(502, ANSWER_UNAVAILABLE)
        return answer.strip()

    if not settings.gemini_api_key.strip():
        raise HTTPException(503, ANSWER_UNAVAILABLE)
    return await _gemini_answer(prompt)

TOP_K = 3

DOCUMENT_MATCHES = f"""
    SELECT c.id, c.document_id, c.content, c.page_number, d.filename
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE {CAN_READ_DOCUMENT} AND d.id = $2
    ORDER BY c.embedding <=> $3::vector
    LIMIT $4
"""


class TitleIn(BaseModel):
    title: str


class ConversationOut(BaseModel):
    id: UUID
    title: str | None
    created_at: str


class MessageIn(BaseModel):
    question: str
    document_ids: list[UUID] | None = None
    group_id: UUID | None = None


class SourceChunk(BaseModel):
    chunk_id: UUID
    document_id: UUID
    filename: str
    page_number: int | None
    content: str


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    sources: list[SourceChunk]
    created_at: str


@router.get("/", response_model=list[ConversationOut])
async def list_conversations(user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    rows = await pool.fetch(
        """
        SELECT id, title, created_at
        FROM conversations
        WHERE user_id = $1
        ORDER BY created_at DESC
        """,
        user_id,
    )
    return [
        ConversationOut(id=r["id"], title=r["title"], created_at=str(r["created_at"]))
        for r in rows
    ]


@router.post("/", response_model=ConversationOut, status_code=201)
async def create_conversation(user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    row = await pool.fetchrow(
        "INSERT INTO conversations (user_id) VALUES ($1) RETURNING id, title, created_at",
        user_id,
    )
    return ConversationOut(
        id=row["id"],
        title=row["title"],
        created_at=str(row["created_at"]),
    )


@router.patch("/{conversation_id}/title", response_model=ConversationOut)
async def update_title(
    conversation_id: UUID,
    body: TitleIn,
    user_id: UUID = Depends(get_current_user),
):
    pool = await get_pool()
    row = await pool.fetchrow(
        """
        UPDATE conversations SET title = $1
        WHERE id = $2 AND user_id = $3
        RETURNING id, title, created_at
        """,
        body.title[:60],
        conversation_id,
        user_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return ConversationOut(id=row["id"], title=row["title"], created_at=str(row["created_at"]))


@router.get("/{conversation_id}/export")
async def export_conversation(conversation_id: UUID, user_id: UUID = Depends(get_current_user)):
    from fastapi.responses import PlainTextResponse
    pool = await get_pool()
    conv = await pool.fetchrow(
        "SELECT id, title, created_at FROM conversations WHERE id = $1 AND user_id = $2",
        conversation_id,
        user_id,
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    messages = await pool.fetch(
        "SELECT role, content, created_at FROM messages WHERE conversation_id = $1 ORDER BY created_at ASC",
        conversation_id,
    )
    title = conv["title"] or f"Chat {conv['created_at'].strftime('%Y-%m-%d')}"
    lines = [f"AskTheDocs — {title}", f"Exported: {conv['created_at'].strftime('%Y-%m-%d %H:%M UTC')}", "=" * 60, ""]
    for m in messages:
        speaker = "You" if m["role"] == "user" else "Assistant"
        lines.append(f"{speaker}:")
        lines.append(m["content"])
        lines.append("")
    content = "\n".join(lines)
    filename = title.replace(" ", "_")[:50] + ".txt"
    return PlainTextResponse(
        content=content,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: UUID, user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    row = await pool.fetchrow(
        "SELECT id FROM conversations WHERE id = $1 AND user_id = $2",
        conversation_id,
        user_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    await pool.execute("DELETE FROM conversations WHERE id = $1", conversation_id)


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def get_messages(conversation_id: UUID, user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    conv = await pool.fetchrow(
        "SELECT id FROM conversations WHERE id = $1 AND user_id = $2",
        conversation_id,
        user_id,
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    rows = await pool.fetch(
        """
        SELECT id, role, content, source_chunks, created_at
        FROM messages
        WHERE conversation_id = $1
        ORDER BY created_at ASC
        """,
        conversation_id,
    )

    result = []
    for r in rows:
        sources = []
        if r["source_chunks"]:
            chunk_rows = await pool.fetch(
                f"""
                SELECT c.id, c.document_id, c.content, c.page_number, d.filename
                FROM chunks c
                JOIN documents d ON d.id = c.document_id
                WHERE {CAN_READ_DOCUMENT} AND c.id = ANY($2::uuid[])
                """,
                user_id,
                r["source_chunks"],
            )
            sources = [
                SourceChunk(
                    chunk_id=cr["id"],
                    document_id=cr["document_id"],
                    filename=cr["filename"],
                    page_number=cr["page_number"],
                    content=cr["content"],
                )
                for cr in chunk_rows
            ]
        result.append(
            MessageOut(
                id=r["id"],
                role=r["role"],
                content=r["content"],
                sources=sources,
                created_at=str(r["created_at"]),
            )
        )
    return result


@router.post("/{conversation_id}/messages", response_model=MessageOut, status_code=201)
async def ask_question(
    conversation_id: UUID,
    body: MessageIn,
    user_id: UUID = Depends(get_current_user),
):
    if not body.question.strip() or len(body.question) > 4000:
        raise HTTPException(422, "Enter a question of 1 to 4,000 characters.")
    if body.document_ids and len(body.document_ids) > 5:
        raise HTTPException(422, "Select at most 5 documents per question.")
    pool = await get_pool()

    conv = await pool.fetchrow(
        "SELECT id FROM conversations WHERE id = $1 AND user_id = $2",
        conversation_id,
        user_id,
    )
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    # Reject inaccessible selections before embedding. Recheck on read in case access changes.
    document_ids = list(dict.fromkeys(body.document_ids or []))
    if body.group_id:
        member = await pool.fetchrow(
            "SELECT 1 FROM group_members WHERE group_id = $1 AND user_id = $2",
            body.group_id,
            user_id,
        )
        if not member:
            raise HTTPException(status_code=403, detail="You are not a member of this group.")
    elif document_ids:
        count = await pool.fetchval(
            f"SELECT COUNT(*) FROM documents d WHERE {CAN_READ_DOCUMENT} AND d.id = ANY($2::uuid[])",
            user_id,
            document_ids,
        )
        if count != len(document_ids):
            raise HTTPException(status_code=404, detail="Document not found.")

    limits.questions.check(user_id, settings.questions_per_minute)
    limits.daily_questions.check(user_id, settings.questions_per_day)
    embed_resp = await _openai.embeddings.create(
        model="text-embedding-3-small",
        input=body.question,
    )
    q_vector = embed_resp.data[0].embedding
    q_vector_str = f"[{','.join(str(x) for x in q_vector)}]"

    if body.group_id:
        chunk_rows = await pool.fetch(
            """
            SELECT c.id, c.document_id, c.content, c.page_number, d.filename
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            JOIN group_documents gd ON gd.document_id = d.id
            JOIN group_members gm ON gm.group_id = gd.group_id
            WHERE gd.group_id = $2 AND gm.user_id = $4
            ORDER BY c.embedding <=> $1::vector
            LIMIT $3
            """,
            q_vector_str,
            body.group_id,
            TOP_K,
            user_id,
        )
    elif document_ids:
        if len(document_ids) == 1:
            chunk_rows = await pool.fetch(
                DOCUMENT_MATCHES, user_id, document_ids[0], q_vector_str, TOP_K,
            )
        else:
            # Per document: always include first chunk (title/author info)
            # plus top similarity matches, then interleave across docs
            per_doc_k = max(2, TOP_K)
            per_doc_rows = []
            for doc_id in document_ids:
                first_chunk = await pool.fetchrow(
                    f"""
                    SELECT c.id, c.document_id, c.content, c.page_number, d.filename
                    FROM chunks c
                    JOIN documents d ON d.id = c.document_id
                    WHERE {CAN_READ_DOCUMENT} AND d.id = $2
                    ORDER BY c.chunk_index ASC
                    LIMIT 1
                    """,
                    user_id, doc_id,
                )
                similar = await pool.fetch(
                    DOCUMENT_MATCHES, user_id, doc_id, q_vector_str, per_doc_k,
                )
                doc_chunks = []
                seen_in_doc: set = set()
                if first_chunk:
                    doc_chunks.append(first_chunk)
                    seen_in_doc.add(first_chunk["id"])
                for r in similar:
                    if r["id"] not in seen_in_doc:
                        seen_in_doc.add(r["id"])
                        doc_chunks.append(r)
                per_doc_rows.append(doc_chunks)
            # Interleave: take one chunk from each doc in round-robin order
            seen = set()
            all_chunks = []
            max_len = max(len(r) for r in per_doc_rows)
            for i in range(max_len):
                for doc_rows in per_doc_rows:
                    if i < len(doc_rows) and doc_rows[i]["id"] not in seen:
                        seen.add(doc_rows[i]["id"])
                        all_chunks.append(doc_rows[i])
            chunk_rows = all_chunks
    else:
        chunk_rows = await pool.fetch(
            """
            SELECT c.id, c.document_id, c.content, c.page_number, d.filename
            FROM chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE d.user_id = $2
            ORDER BY c.embedding <=> $1::vector
            LIMIT $3
            """,
            q_vector_str,
            user_id,
            TOP_K,
        )

    if not chunk_rows:
        raise HTTPException(
            status_code=422,
            detail="No documents uploaded yet. Please upload a document first.",
        )

    if sum(len(r["content"].encode()) for r in chunk_rows) > 100_000:
        raise HTTPException(422, "Too much source text. Narrow your document selection.")
    context = "\n\n---\n\n".join(
        f"[From: {r['filename']}, page {r['page_number']}]\n{r['content']}"
        for r in chunk_rows
    )

    prompt = f"""You are a helpful assistant that answers questions based only on the provided document excerpts.
If the answer is not found in the excerpts, say "I couldn't find that information in the uploaded documents."

Document excerpts:
{context}

Question: {body.question}

Answer:"""

    answer = await _generate_answer(prompt)
    found_in_docs = "couldn't find" not in answer.lower()

    await pool.execute(
        "INSERT INTO messages (conversation_id, role, content) VALUES ($1, 'user', $2)",
        conversation_id,
        body.question,
    )

    # Set conversation title from first question
    await pool.execute(
        "UPDATE conversations SET title = $1 WHERE id = $2 AND title IS NULL",
        body.question[:60],
        conversation_id,
    )

    source_ids = [r["id"] for r in chunk_rows] if found_in_docs else []
    msg_row = await pool.fetchrow(
        """
        INSERT INTO messages (conversation_id, role, content, source_chunks)
        VALUES ($1, 'assistant', $2, $3)
        RETURNING id, role, content, created_at
        """,
        conversation_id,
        answer,
        source_ids,
    )

    sources = (
        [
            SourceChunk(
                chunk_id=r["id"],
                document_id=r["document_id"],
                filename=r["filename"],
                page_number=r["page_number"],
                content=r["content"],
            )
            for r in chunk_rows
        ]
        if found_in_docs
        else []
    )

    return MessageOut(
        id=msg_row["id"],
        role=msg_row["role"],
        content=msg_row["content"],
        sources=sources,
        created_at=str(msg_row["created_at"]),
    )
