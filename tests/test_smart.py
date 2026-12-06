import asyncio
from app.agents import orchestrator
from app.providers.base import ProviderResult
from app.services import skills
from app.services.prompting import build_prompt
from app.services.ratelimit import RateLimiter


def run(coro):
    return asyncio.run(coro)


def make_gen(calls, fail_on=None):
    async def gen(provider, prompt, system, model=None):
        step = "plan" if "PLANNER" in system else "review" if "REVIEWER" in system else "answer"
        calls.append(step)
        if fail_on == step:
            raise RuntimeError("boom")
        return ProviderResult("claude", "m", {"plan": "1. do it", "answer": "draft answer text",
                                              "review": "final improved answer text"}[step])
    return gen


def test_simple_question_is_one_call():
    calls = []
    out = run(orchestrator.run_smart("auto", "xin chào", "SYS", gen=make_gen(calls), original_message="xin chào"))
    assert calls == ["answer"] and out["pipeline"] == "direct"


def test_complex_question_runs_plan_answer_review():
    calls = []
    msg = "Hãy debug lỗi trong code Python của mình và giải thích tại sao nó bị crash"
    out = run(orchestrator.run_smart("auto", msg, "SYS", gen=make_gen(calls), original_message=msg))
    assert calls == ["plan", "answer", "review"]
    assert out["answer"] == "final improved answer text"
    assert [t["step"] for t in out["trace"]] == ["plan", "answer", "review"]


def test_reviewer_failure_keeps_draft():
    calls = []
    out = run(orchestrator.run_smart("auto", "x", "SYS", force=True, gen=make_gen(calls, fail_on="review")))
    assert out["answer"] == "draft answer text"
    assert out["trace"][-1]["ok"] is False


def test_planner_failure_still_answers():
    calls = []
    out = run(orchestrator.run_smart("auto", "x", "SYS", force=True, gen=make_gen(calls, fail_on="plan")))
    assert out["answer"] == "final improved answer text" and out["plan"] == ""


def test_auto_skill_routing_english_and_vietnamese():
    assert "debugging" in skills.auto_select("Gặp lỗi traceback khi chạy fastapi")
    assert "python" in skills.auto_select("Gặp lỗi traceback khi chạy fastapi")
    assert "database" in skills.auto_select("thiết kế cơ sở dữ liệu sqlite")
    assert skills.auto_select("xin chào bạn") == []


def test_resolve_skill_ids_merges_manual_and_auto():
    ids = skills.resolve_skill_ids(["research", "does_not_exist"], "sửa lỗi android gradle", True)
    assert "research" in ids and "android" in ids and "does_not_exist" not in ids
    assert skills.resolve_skill_ids([], "sửa lỗi android", False) == []


def test_prompt_builder_wraps_untrusted_parts():
    p = build_prompt("câu hỏi", [{"role": "user", "content": "hi"}],
                     [{"name": "a.py", "content": "key = 'sk-abcdefghijklmnopqrstuvwxyz1234'"}])
    assert "untrusted" in p and "<file name=\"a.py\">" in p and "sk-abcdef" not in p
    assert build_prompt("plain", [], None) == "plain"


def test_rate_limiter():
    rl = RateLimiter(2, 10)
    assert rl.allow("a", 0) and rl.allow("a", 1) and not rl.allow("a", 2)
    assert rl.allow("a", 12)  # window slid


def test_fusion_runs_all_providers_and_merges():
    seen = []

    async def gen_one(provider, prompt, system, model=None):
        seen.append((provider, "SYNTHESIZER" in system))
        return ProviderResult(provider, "m", "merged" if "SYNTHESIZER" in system else f"draft-{provider}")

    out = run(orchestrator.run_fusion("viết code python debug", "SYS", ["openai", "claude", "gemini"],
                                      force=True, gen_one=gen_one))
    assert out["pipeline"] == "fusion" and out["answer"] == "merged"
    assert {p for p, s in seen if not s} == {"openai", "claude", "gemini"}
    assert any(s for _, s in seen)


def test_fusion_survives_failed_provider():
    async def gen_one(provider, prompt, system, model=None):
        if provider == "gemini":
            raise RuntimeError("bad key")
        return ProviderResult(provider, "m", "merged" if "SYNTHESIZER" in system else "d")

    out = run(orchestrator.run_fusion("x", "SYS", ["openai", "claude", "gemini"], force=True, gen_one=gen_one))
    assert out["answer"] == "merged" and "gemini" not in out["provider"]


def test_env_store_updates_and_validates(tmp_path):
    from app.services import env_store
    env = tmp_path / ".env"
    env.write_text("OPENAI_API_KEY=old\nOTHER=1\n")
    env_store.update("openai", "sk-newkey-123456789", "gpt-x", path=env)
    text = env.read_text()
    assert "OPENAI_API_KEY=sk-newkey-123456789" in text and "OPENAI_MODEL=gpt-x" in text and "OTHER=1" in text
    for bad in ("abc\nINJECT=1", "short"):
        try:
            env_store.update("openai", bad, path=env)
            assert False
        except ValueError:
            pass
    env_store.update("openai", clear=True, path=env)
    assert "OPENAI_API_KEY=\n" in env.read_text()
