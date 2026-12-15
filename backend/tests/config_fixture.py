from secrets import token_hex

TEST_ENV = {
    "DATABASE_URL": "postgresql://localhost/askthedocs_test",
    "OPENAI_API_KEY": "test-only-key",
    "GEMINI_API_KEY": "",
    "JWT_SECRET": token_hex(32),
}
