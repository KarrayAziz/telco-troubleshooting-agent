import time


_LLM_CALLS = 0


def reset_llm_call_count() -> None:
    global _LLM_CALLS
    _LLM_CALLS = 0


def get_llm_call_count() -> int:
    return _LLM_CALLS


def invoke_with_rate_limit_retry(runnable, value, *, attempts: int = 4):
    """Retry transient provider quota errors with bounded backoff."""

    for attempt in range(attempts):
        try:
            global _LLM_CALLS
            _LLM_CALLS += 1
            return runnable.invoke(value)
        except Exception as exc:
            message = str(exc)
            if (
                "RESOURCE_EXHAUSTED" not in message
                and "429" not in message
            ) or attempt == attempts - 1:
                raise
            time.sleep(20)
    raise RuntimeError("LLM retry loop exhausted")
