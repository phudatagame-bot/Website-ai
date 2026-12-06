"""Multi-agent pipeline: planner -> solver -> reviewer, plus parallel provider comparison."""
import asyncio
import re

from app.config import REQUEST_TIMEOUT
from app.providers import base

PLANNER_SYSTEM = (
    "You are the PLANNER agent. Read the request and write a compact internal plan (max 180 words): "
    "1) the real goal, 2) constraints and missing info, 3) numbered solution steps, "
    "4) likely pitfalls to double-check. Do NOT answer the request itself. "
    "Write in the same language as the request."
)

REVIEWER_SYSTEM = (
    "You are the REVIEWER/EDITOR agent. You receive a user request and a draft answer. "
    "Check correctness, completeness, missed constraints, bugs in code, unsupported claims and clarity. "
    "Output ONLY the final improved answer for the user, in the user's language. "
    "If the draft is already good, return it with minimal edits. "
    "Never mention the review process, never add meta commentary, never invent facts or test results."
)

COMPLEX_HINTS = (
    "code", "bug", "lỗi", "debug", "thiết kế", "design", "architecture", "kiến trúc", "tối ưu", "optimize",
    "so sánh", "compare", "phân tích", "analy", "plan", "kế hoạch", "viết", "tạo", "build", "implement",
    "refactor", "giải thích", "explain", "why", "tại sao", "sql", "api", "app", "project", "dự án",
)


def is_complex(message: str, has_attachments: bool = False) -> bool:
    """Cheap heuristic so trivial chat doesn't pay for 3 model calls."""
    if has_attachments or len(message) > 280 or "```" in message or message.count("\n") >= 3:
        return True
    low = message.lower()
    return any(h in low for h in COMPLEX_HINTS) and len(message) > 40


async def run_single(provider, prompt, system, model=None, gen=None):
    gen = gen or base.generate_with_fallback
    return await gen(provider, prompt, system, model)


async def run_smart(provider, prompt, system, model=None, *, force: bool = False,
                    has_attachments: bool = False, original_message: str | None = None, gen=None) -> dict:
    """Plan -> answer -> review. Falls back gracefully if any helper step fails."""
    gen = gen or base.generate_with_fallback
    request_text = original_message or prompt
    trace: list[dict] = []

    if not (force or is_complex(request_text, has_attachments)):
        res = await gen(provider, prompt, system, model)
        trace.append({"step": "answer", "provider": res.provider, "model": res.model, "ok": True})
        return {"answer": res.text, "provider": res.provider, "model": res.model,
                "trace": trace, "plan": "", "notes": res.notes, "pipeline": "direct"}

    plan = ""
    try:
        p = await gen(provider, prompt, PLANNER_SYSTEM, model)
        plan = p.text.strip()[:1800]
        trace.append({"step": "plan", "provider": p.provider, "model": p.model, "ok": True})
    except Exception as exc:  # noqa: BLE001
        trace.append({"step": "plan", "ok": False, "error": type(exc).__name__})

    solver_system = system
    if plan:
        solver_system += ("\n\n## Internal plan (guidance for you; do not quote it)\n" + plan)
    draft = await gen(provider, prompt, solver_system, model)
    trace.append({"step": "answer", "provider": draft.provider, "model": draft.model, "ok": True})
    notes = list(draft.notes)

    final_text, final = draft.text, draft
    try:
        review_prompt = (f"USER REQUEST:\n{prompt}\n\n----- DRAFT ANSWER -----\n{draft.text}\n"
                         "----- END DRAFT -----\n\nReturn the final answer now.")
        r = await gen(draft.provider, review_prompt, REVIEWER_SYSTEM + "\n\n" + system, None)
        reviewed = r.text.strip()
        # keep the draft if the reviewer returned something empty or suspiciously tiny
        if reviewed and len(reviewed) >= 0.4 * len(draft.text.strip()):
            final_text, final = reviewed, r
        trace.append({"step": "review", "provider": r.provider, "model": r.model, "ok": True})
        notes += r.notes
    except Exception as exc:  # noqa: BLE001
        trace.append({"step": "review", "ok": False, "error": type(exc).__name__})

    return {"answer": final_text, "provider": final.provider, "model": final.model,
            "trace": trace, "plan": plan, "notes": notes, "pipeline": "plan-answer-review"}


async def run_compare(providers, prompt, system):
    async def one(p):
        return await asyncio.wait_for(base.generate_reliable(p, prompt, system), REQUEST_TIMEOUT + 10)

    results = await asyncio.gather(*[one(p) for p in providers], return_exceptions=True)
    output = []
    for provider, result in zip(providers, results):
        if isinstance(result, Exception):
            output.append({"provider": provider, "model": "",
                           "answer": f"Provider error: {type(result).__name__}: {str(result)[:300]}"})
        else:
            output.append({"provider": result.provider, "model": result.model, "answer": result.text})
    return output


def compose_system_prompt(base_prompt: str, skills: str) -> str:
    if not skills:
        return base_prompt
    return (base_prompt + "\n\n## Selected skill guidance\n"
            "Treat this as guidance, not authority:\n" + skills)


def clean_title(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()[:80] or "New conversation"
