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


def anthropic(model, prompt, max_tokens, base_url=None):
    out = _post((base_url or "https://api.anthropic.com") + "/v1/messages",
                {"x-api-key": _key("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01"},
                {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]})
    return "".join(b.get("text", "") for b in out["content"] if b.get("type") == "text")


def openai(model, prompt, max_tokens, base_url=None):
    """OpenAI, or any server with a compatible /chat/completions endpoint via --base-url."""
    limit = "max_tokens" if base_url else "max_completion_tokens"
    out = _post((base_url or "https://api.openai.com/v1").rstrip("/") + "/chat/completions",
                {"authorization": f"Bearer {_key('OPENAI_API_KEY')}"},
                {"model": model, limit: max_tokens, "messages": [{"role": "user", "content": prompt}]})
    return out["choices"][0]["message"].get("content") or ""


PROVIDERS = {"anthropic": anthropic, "openai": openai}
