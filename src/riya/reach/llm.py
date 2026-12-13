"""The local model, for the few places Reach needs words written (a mail summary, a program). Never a cloud model."""

from __future__ import annotations


def ask(prompt: str, want: str = "small", max_tokens: int = 300, timeout: float = 240.0) -> str:
    """Returns the model's answer, or '' when no local model is running."""

    from riya.ai.providers import pick_local_models
    from riya.local.ollama import OllamaClient

    client = OllamaClient(timeout=timeout)

    if not client.running():
        return ""

    names = [m.get("name", "") for m in client.models()]
    model = next((n for n in names if want == "code" and "4b" in n.lower() and n.lower().startswith("qwen")), "") or (pick_local_models(names, small=want == "small") or [""])[0]

    if not model:
        return ""

    reply = client.chat(model, [{"role": "user", "content": prompt}], options={"temperature": 0.2, "num_predict": max_tokens}, keep_alive="2m")

    return ((reply.get("message") or {}).get("content") or "").strip() if isinstance(reply, dict) else ""
