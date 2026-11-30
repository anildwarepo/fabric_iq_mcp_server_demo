import json
import logging
from contextlib import aclosing
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StringConstraints, field_validator

from .agent import answer
from .auth import fabric_token

load_dotenv(Path(__file__).parent.parent / ".env")
app = FastAPI(title="Fabric IQ agent")
logger = logging.getLogger("uvicorn.error")

MAX_HISTORY_CHARS = 60_000


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


class Conversation(BaseModel):
    messages: list[Turn] = Field(min_length=1, max_length=40)

    @field_validator("messages")
    @classmethod
    def ends_with_question(cls, messages: list[Turn]) -> list[Turn]:
        if messages[-1].role != "user" or len(messages[-1].content) > 8000:
            raise ValueError("The last message must be a user question of at most 8000 characters.")
        return messages


def event(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def bounded_history(messages: list[Turn]) -> list[tuple[str, str]]:
    """Keep the newest turns that fit the character budget; always keep the question."""
    kept, used = [], 0
    for turn in reversed(messages):
        used += len(turn.content)
        if kept and used > MAX_HISTORY_CHARS:
            break
        kept.append((turn.role, turn.content))
    return kept[::-1]


@app.post("/api/chat")
async def chat(conversation: Conversation, token: str = Depends(fabric_token)):
    history = bounded_history(conversation.messages)

    async def stream():
        answered = False
        try:
            async with aclosing(answer(history, token)) as updates:
                async for update in updates:
                    answered |= update["type"] == "delta"
                    yield event(update)
        except Exception as exc:
            # Upstream exceptions can contain user data. Log types, not payloads.
            reference = uuid4().hex
            logger.error("Fabric IQ stream failed: %s [%s]", type(exc).__name__, reference)
            yield event({"type": "error", "message": "Fabric MCP or the model failed. Check Fabric "
                         f"access and model configuration. Reference: {reference}"})
            return
        if not answered:
            yield event({"type": "error", "message": "The model returned no answer text."})
            return
        yield event({"type": "done"})

    return StreamingResponse(stream(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
