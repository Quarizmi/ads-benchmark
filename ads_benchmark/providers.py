"""Minimal model clients using only the standard library."""
import json
import os
import time
import urllib.error
import urllib.request


def _post(url, headers, body, retries=4):
    data = json.dumps(body).encode()
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data, {"content-type": "application/json", **headers})
        try:
            with urllib.request.urlopen(req, timeout=900) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code not in (408, 409, 429, 500, 502, 503, 504, 529) or attempt == retries:
                raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:500]}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries:
                raise
        time.sleep(2 ** (attempt + 1))


def _key(name):
    if not os.environ.get(name):
        raise SystemExit(f"Set the {name} environment variable first.")
    return os.environ[name]


USAGE = {"input": 0, "output": 0}


def anthropic(model, messages, max_tokens, base_url=None):
    # Mark the latest message so that a long conversation is not charged in full at every turn.
    last = messages[-1]
    sent = messages[:-1] + [{"role": last["role"], "content": [{"type": "text", "text": last["content"], "cache_control": {"type": "ephemeral"}}]}]
    out = _post((base_url or "https://api.anthropic.com") + "/v1/messages",
                {"x-api-key": _key("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01"},
                {"model": model, "max_tokens": max_tokens, "messages": sent})
    u = out.get("usage", {})
    USAGE["input"] += sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    USAGE["output"] += u.get("output_tokens") or 0
    return "".join(b.get("text", "") for b in out["content"] if b.get("type") == "text")


def openai(model, messages, max_tokens, base_url=None):
    """OpenAI, or any server with a compatible /chat/completions endpoint via --base-url."""
    limit = "max_tokens" if base_url else "max_completion_tokens"
    out = _post((base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions",
                {"authorization": f"Bearer {_key('OPENAI_API_KEY')}"},
                {"model": model, limit: max_tokens, "messages": messages})
    u = out.get("usage") or {}
    USAGE["input"] += u.get("prompt_tokens") or 0
    USAGE["output"] += u.get("completion_tokens") or 0
    return out["choices"][0]["message"].get("content") or ""


PROVIDERS = {"anthropic": anthropic, "openai": openai}
