import os
import time
import uuid
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from openai import AsyncOpenAI
from anthropic import AsyncAnthropic
from pydantic import BaseModel, Field

load_dotenv()

app = FastAPI(title="Tomato AI Gateway", version="0.1.0")

TOMATO_API_KEY = os.getenv("TOMATO_API_KEY", "dev-tomato-key")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-3-5-haiku-latest")

openai_client = AsyncOpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
anthropic_client = AsyncAnthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None


class ChatRequest(BaseModel):
    model: str = "auto"
    messages: list[dict[str, Any]] = Field(min_length=1)
    temperature: float | None = 0.2
    max_tokens: int | None = 512
    stream: bool = False


def authenticate(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer API key")
    supplied_key = authorization.removeprefix("Bearer ").strip()
    if supplied_key != TOMATO_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")
    # Day 1 uses one development key. Day 3 replaces this with team/key records.
    return "local-dev-team"


def normalize_messages(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    allowed_roles = {"system", "user", "assistant"}
    normalized = []
    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role not in allowed_roles or not isinstance(content, str):
            raise HTTPException(
                status_code=400,
                detail="Day 1 supports system, user and assistant messages with text content",
            )
        normalized.append({"role": role, "content": content})
    return normalized


async def call_openai(messages: list[dict[str, str]], request: ChatRequest):
    if not openai_client:
        raise RuntimeError("OPENAI_API_KEY is not configured")
    result = await openai_client.chat.completions.create(
        model=OPENAI_MODEL,
        messages=messages,
        temperature=request.temperature,
        max_tokens=request.max_tokens,
    )
    choice = result.choices[0]
    return {
        "provider": "openai",
        "model": result.model,
        "content": choice.message.content or "",
        "finish_reason": choice.finish_reason or "stop",
        "prompt_tokens": result.usage.prompt_tokens if result.usage else 0,
        "completion_tokens": result.usage.completion_tokens if result.usage else 0,
    }


async def call_anthropic(messages: list[dict[str, str]], request: ChatRequest):
    if not anthropic_client:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured")

    system_parts = [m["content"] for m in messages if m["role"] == "system"]
    conversation = [
        {"role": m["role"], "content": m["content"]}
        for m in messages if m["role"] != "system"
    ]
    if not conversation:
        raise HTTPException(status_code=400, detail="At least one user or assistant message is required")

    result = await anthropic_client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=request.max_tokens or 512,
        temperature=request.temperature,
        system="\n".join(system_parts),
        messages=conversation,
    )
    text_content = "".join(
        block.text for block in result.content if getattr(block, "type", None) == "text"
    )
    return {
        "provider": "anthropic",
        "model": result.model,
        "content": text_content,
        "finish_reason": result.stop_reason or "stop",
        "prompt_tokens": result.usage.input_tokens,
        "completion_tokens": result.usage.output_tokens,
    }


def openai_compatible_response(result: dict[str, Any], request_id: str, requested_model: str):
    return {
        "id": request_id,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": requested_model,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": result["content"]},
            "finish_reason": result["finish_reason"],
        }],
        "usage": {
            "prompt_tokens": result["prompt_tokens"],
            "completion_tokens": result["completion_tokens"],
            "total_tokens": result["prompt_tokens"] + result["completion_tokens"],
        },
        # Temporary development metadata; remove or move to traces before production.
        "_tomato": {"provider": result["provider"], "upstream_model": result["model"]},
    }


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "tomato-gateway",
        "providers_configured": {
            "openai": openai_client is not None,
            "anthropic": anthropic_client is not None,
        },
    }



async def chat_completions(
    body: ChatRequest,
    authorization: str | None = Header(default=None),
    x_tomato_chaos: str | None = Header(default=None, alias="X-Tomato-Chaos"),
):
    team_id = authenticate(authorization)
    messages = normalize_messages(body.messages)
    request_id = f"chatcmpl-{uuid.uuid4().hex[:unavailable] if False else uuid.uuid4().hex[:16]}"

    if body.stream:
        raise HTTPException(
            status_code=501,
            detail="Streaming is the next implementation milestone; use stream=false for Day 1.",
        )

    # Day 1 policy: auto prefers OpenAI and falls back to Anthropic.
    # Day 2 will replace this with persisted per-team routing policies and the chaos hook.
    requested_model = body.model
    if requested_model not in {"auto", "openai", "anthropic"}:
        raise HTTPException(
            status_code=400,
            detail="Day 1 accepts model='auto', 'openai', or 'anthropic'.",
        )

    providers = (
        ["openai", "anthropic"] if requested_model in {"auto", "openai"}
        else ["anthropic", "openai"]
    )
    errors = []
    started = time.perf_counter()

            for provider in providers:
              if x_tomato_chaos == f"fail-provider={provider}":
                errors.append(f"{provider}: Chaos failure injected")
                continue
                

            try:
                if provider == "openai":
                    result = await call_openai(messages, body)
                else:
                    result = await call_anthropic(messages, body)

                response = openai_compatible_response(result, request_id, requested_model)
                response["_tomato"]["team_id"] = team_id
                response["_tomato"]["latency_ms"] = round((time.perf_counter() - started) * 1000, 2)
                return JSONResponse(response)
        except HTTPException:
            raise
        except Exception as exc:
            # Do not expose provider error bodies, prompts, or credentials to callers.
            errors.append(f"{provider}: {type(exc).__name__}")

    raise HTTPException(
        status_code=502,
        detail={"message": "All configured providers failed", "attempts": errors},
    )

@app.get("/api/eval/providers")
def get_eval_providers():
    return {"providers": ["openai", "anthropic"]}


@app.post("/api/eval/team")
def create_eval_team(payload: dict = {}):
    import uuid
    api_key = "tomato-" + str(uuid.uuid4())
    return {"api_key": api_key}