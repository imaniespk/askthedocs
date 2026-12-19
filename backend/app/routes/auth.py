from uuid import UUID

from asyncpg import UniqueViolationError
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field, field_validator

from app import limits
from app.auth import create_access_token, hash_password, verify_password
from app.config import settings
from app.db.database import get_pool
from app.dependencies import get_current_user

class AuthRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            if request.method == "POST":
                ip = request.client.host if request.client else "unknown"
                limits.auth_attempts.check(ip, settings.auth_attempts_per_minute)
            try:
                return await handler(request)
            except RequestValidationError:
                # FastAPI's default validation payload can include submitted credentials.
                raise HTTPException(422, "Provide a valid email and password.") from None

        return handle


router = APIRouter(prefix="/auth", tags=["auth"], route_class=AuthRoute)


class EmailIn(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        email = value.strip()
        try:
            validate_email(email, check_deliverability=False)
        except EmailNotValidError:
            raise HTTPException(422, "Enter a valid email address.") from None
        return email


class LoginIn(EmailIn):
    password: str = Field(repr=False)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        if not value or "\x00" in value:
            raise HTTPException(422, "Enter a valid password.")
        return value


class PasswordIn(BaseModel):
    password: str = Field(repr=False)

    @field_validator("password")
    @classmethod
    def check_new_password(cls, value: str) -> str:
        if not value.strip() or len(value) < 8 or "\x00" in value:
            raise HTTPException(422, "Use at least 8 characters, including a non-space character.")
        if len(value.encode("utf-8")) > 72:
            raise HTTPException(422, "Password exceeds the 72-byte limit.")
        return value


class RegisterIn(EmailIn, PasswordIn):
    pass


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


@router.post("/register", response_model=TokenOut, status_code=201)
async def register(body: RegisterIn):
    pool = await get_pool()
    email = body.email.lower()
    existing = await pool.fetchrow("SELECT id FROM users WHERE lower(email) = $1", email)
    if existing:
        raise HTTPException(409, "Email already registered.")
    hashed = hash_password(body.password)
    try:
        row = await pool.fetchrow(
            "INSERT INTO users (email, password_hash) VALUES ($1, $2) RETURNING id",
            email,
            hashed,
        )
    except UniqueViolationError:
        raise HTTPException(409, "Email already registered.") from None
    return TokenOut(access_token=create_access_token(row["id"]))


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn):
    pool = await get_pool()
    # Preserve exact matches for legacy accounts that differ only in case.
    rows = await pool.fetch(
        """SELECT id, email, password_hash, password_version FROM users
           WHERE lower(email) = lower($1)
           ORDER BY (email = $1) DESC LIMIT 2""",
        body.email,
    )
    row = rows[0] if rows and (len(rows) == 1 or rows[0]["email"] == body.email) else None
    if not row or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    return TokenOut(access_token=create_access_token(row["id"], row["password_version"]))


class ChangeIn(PasswordIn):
    current_password: str = Field(repr=False, min_length=1)


@router.get("/me")
async def profile(user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    return {"email": await pool.fetchval("SELECT email FROM users WHERE id = $1", user_id)}


async def replace_password(user_id: UUID, version: int, password: str):
    pool = await get_pool()
    hashed = await run_in_threadpool(hash_password, password)
    # Compare and increment atomically so concurrent reset attempts cannot both succeed.
    updated = await pool.fetchval(
        """UPDATE users SET password_hash = $1, password_version = password_version + 1
           WHERE id = $2 AND password_version = $3 RETURNING password_version""",
        hashed, user_id, version,
    )
    if updated is None:
        raise HTTPException(400, "Password already changed. Request a new link or sign in.")
    return updated


@router.post("/change-password", response_model=TokenOut)
async def change_password(body: ChangeIn, user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    row = await pool.fetchrow("SELECT password_hash, password_version FROM users WHERE id = $1", user_id)
    if not row or "\x00" in body.current_password or not await run_in_threadpool(
        verify_password, body.current_password, row["password_hash"]
    ):
        raise HTTPException(400, "Current password is incorrect.")
    if body.password == body.current_password:
        raise HTTPException(400, "Choose a different new password.")
    version = await replace_password(user_id, row["password_version"], body.password)
    return TokenOut(access_token=create_access_token(user_id, version))


class StatsOut(BaseModel):
    documents_uploaded: int
    questions_asked: int
    total_chunks: int
    conversations: int


@router.get("/me/stats", response_model=StatsOut)
async def get_stats(user_id: UUID = Depends(get_current_user)):
    pool = await get_pool()
    row = await pool.fetchrow(
        """
        SELECT
            (SELECT COUNT(*) FROM documents WHERE user_id = $1) AS documents_uploaded,
            (SELECT COUNT(*) FROM messages m
             JOIN conversations c ON c.id = m.conversation_id
             WHERE c.user_id = $1 AND m.role = 'user') AS questions_asked,
            (SELECT COUNT(*) FROM chunks ch
             JOIN documents d ON d.id = ch.document_id
             WHERE d.user_id = $1) AS total_chunks,
            (SELECT COUNT(*) FROM conversations WHERE user_id = $1) AS conversations
        """,
        user_id,
    )
    return StatsOut(
        documents_uploaded=row["documents_uploaded"],
        questions_asked=row["questions_asked"],
        total_chunks=row["total_chunks"],
        conversations=row["conversations"],
    )
