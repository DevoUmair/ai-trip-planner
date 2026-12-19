"""Request bodies."""
from pydantic import BaseModel, Field


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=128)


class ChatIn(BaseModel):
    message: str = Field(max_length=5000)   # hard cap; the input guard enforces the tighter product limit
    run_id: str | None = Field(None, pattern=r"^[A-Za-z0-9-]{8,40}$")   # lets the UI poll agent activity


class ResumeIn(BaseModel):
    thread_id: str = Field(max_length=100)
    value: dict
    run_id: str | None = Field(None, pattern=r"^[A-Za-z0-9-]{8,40}$")
