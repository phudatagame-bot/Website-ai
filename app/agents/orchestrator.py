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


FUSION_SYSTEM = (
    "You are the SYNTHESIZER agent. You receive a user request and independent draft answers written by "
    "different AI models (A, B, C). Compare them: keep what is correct, resolve disagreements by reasoning "
    "carefully, fix bugs, and merge the best parts into ONE final answer. For code, return one complete, "
    "consistent, runnable solution. Reply in the user's language. Output ONLY the final answer; never mention "
    "the drafts, the models or this process; never invent facts or test results."
)
PREFERRED_SYNTH = ("claude", "openai", "gemini")


async def run_fusion(prompt, system, providers, *, force=False, has_attachments=False,
                     original_message=None, gen_one=None, fallback_gen=None) -> dict:
    """Plan -> parallel drafts from ALL configured providers -> synthesize one best answer."""
    gen_one = gen_one or base.generate_reliable
    request_text = original_message or prompt
    if len(providers) < 2:
        return await run_smart(providers[0] if providers else "auto", prompt, system, force=force,
                               has_attachments=has_attachments, original_message=original_message,
                               gen=fallback_gen)
    if not (force or is_complex(request_text, has_attachments)):
        return await run_smart("auto", prompt, system, original_message=request_text, gen=fallback_gen)

    trace: list[dict] = []
    plan = ""
    try:
        p = await gen_one(providers[0], prompt, PLANNER_SYSTEM)
        plan = p.text.strip()[:1800]
        trace.append({"step": "plan", "provider": p.provider, "model": p.model, "ok": True})
    except Exception as exc:  # noqa: BLE001
        trace.append({"step": "plan", "ok": False, "error": type(exc).__name__})
    solver_system = system + (("\n\n## Internal plan (guidance for you; do not quote it)\n" + plan) if plan else "")

    results = await asyncio.gather(*[gen_one(p, prompt, solver_system) for p in providers],
                                   return_exceptions=True)
    drafts = []
    for name, r in zip(providers, results):
        if isinstance(r, Exception):
            trace.append({"step": f"draft:{name}", "provider": name, "ok": False, "error": type(r).__name__})
        elif r.text.strip():
            drafts.append(r)
            trace.append({"step": f"draft:{name}", "provider": r.provider, "model": r.model, "ok": True})
    if not drafts:
        raise RuntimeError("All providers failed to produce a draft.")
    if len(drafts) == 1:
        d = drafts[0]
        return {"answer": d.text, "provider": d.provider, "model": d.model, "trace": trace,
                "plan": plan, "notes": ["Only one provider answered; synthesis skipped."], "pipeline": "fusion-1"}

    labels = "ABC"
    body = "\n\n".join(f"===== DRAFT {labels[i]} =====\n{d.text}" for i, d in enumerate(drafts))
    synth_prompt = f"USER REQUEST:\n{prompt}\n\n{body}\n\nWrite the final merged answer now."
    ok = [d.provider for d in drafts]
    order = [p for p in PREFERRED_SYNTH if p in ok] + [p for p in ok if p not in PREFERRED_SYNTH]
    for name in order:
        try:
            r = await gen_one(name, synth_prompt, FUSION_SYSTEM + "\n\n" + system)
            if r.text.strip():
                trace.append({"step": "merge", "provider": r.provider, "model": r.model, "ok": True})
                return {"answer": r.text, "provider": "fusion(" + "+".join(ok) + ")", "model": r.model,
                        "trace": trace, "plan": plan, "notes": [], "pipeline": "fusion"}
        except Exception as exc:  # noqa: BLE001
            trace.append({"step": "merge", "provider": name, "ok": False, "error": type(exc).__name__})
    d = drafts[0]  # every synthesizer failed -> best raw draft
    return {"answer": d.text, "provider": d.provider, "model": d.model, "trace": trace, "plan": plan,
            "notes": ["Merge failed; showing the first draft."], "pipeline": "fusion-draft"}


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
