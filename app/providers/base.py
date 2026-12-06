"""Provider adapters (OpenAI / Claude / Gemini) with retry and automatic fallback."""
import asyncio
import os
from dataclasses import dataclass, field

from app.config import ALLOW_FALLBACK, REQUEST_TIMEOUT, reload_env

PROVIDERS = ("openai", "claude", "gemini")


@dataclass
class ProviderResult:
    provider: str
    model: str
    text: str
    notes: list[str] = field(default_factory=list)  # e.g. fallback messages


def configured_providers() -> dict[str, bool]:
    reload_env()
    return {
        "openai": bool(os.getenv("OPENAI_API_KEY")),
        "claude": bool(os.getenv("ANTHROPIC_API_KEY")),
        "gemini": bool(os.getenv("GEMINI_API_KEY")),
    }


def default_model(provider: str) -> str:
    reload_env()
    defaults = {
        "openai": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        "claude": os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
        "gemini": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    }
    return defaults[provider]


def pick_provider(requested: str = "auto") -> str:
    """Return the requested provider if configured, else the first configured one."""
    ready = configured_providers()
    if requested in ready and ready[requested]:
        return requested
    for name in PROVIDERS:
        if ready[name]:
            return name
    raise ValueError("No provider configured. Add at least one API key to api_keys.py.")


async def generate(provider: str, prompt: str, system: str, model: str | None = None) -> ProviderResult:
    model = model or default_model(provider)
    if provider == "openai":
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=os.environ["OPENAI_API_KEY"])
        response = await client.responses.create(model=model, instructions=system, input=prompt)
        return ProviderResult(provider, model, response.output_text or "")
    if provider == "claude":
        from anthropic import AsyncAnthropic
        client = AsyncAnthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        response = await client.messages.create(
            model=model, max_tokens=4096, system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "\n".join(b.text for b in response.content if getattr(b, "type", "") == "text")
        return ProviderResult(provider, model, text)
    if provider == "gemini":
        from google import genai
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        response = await client.aio.models.generate_content(
            model=model, contents=prompt,
            config={"system_instruction": system, "max_output_tokens": 4096},
        )
        return ProviderResult(provider, model, response.text or "")
    raise ValueError("Unsupported provider.")


async def generate_reliable(provider: str, prompt: str, system: str, model: str | None = None,
                            retries: int = 1) -> ProviderResult:
    """One provider, with a timeout and a short retry for transient errors."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return await asyncio.wait_for(generate(provider, prompt, system, model), REQUEST_TIMEOUT)
        except Exception as exc:  # noqa: BLE001 - provider SDKs raise many types
            last = exc
            if attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
    assert last is not None
    raise last


async def generate_with_fallback(provider: str, prompt: str, system: str,
                                 model: str | None = None) -> ProviderResult:
    """Try `provider` first (auto = first configured), then the other configured providers."""
    first = pick_provider(provider)
    order = [first]
    if ALLOW_FALLBACK:
        ready = configured_providers()
        order += [p for p in PROVIDERS if p != first and ready[p]]
    notes: list[str] = []
    last: Exception | None = None
    for i, name in enumerate(order):
        try:
            # a custom model name only applies to the provider the user picked
            result = await generate_reliable(name, prompt, system, model if i == 0 else None)
            result.notes = notes
            return result
        except Exception as exc:  # noqa: BLE001
            last = exc
            notes.append(f"{name} failed ({type(exc).__name__}); trying next provider.")
    assert last is not None
    raise last
