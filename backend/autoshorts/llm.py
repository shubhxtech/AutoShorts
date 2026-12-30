"""On-device LLM. No API keys, nothing leaves the machine.

Backends:
  mlx     Apple Silicon (mlx-lm), loaded in-process
  server  any local OpenAI-compatible server: Ollama (default http://localhost:11434/v1), LM Studio,
          llama.cpp server, vLLM. This is how Windows and Linux run the LLM on NVIDIA, AMD or CPU.

One model is kept in memory at a time and dropped after a few idle minutes
(or explicitly, before Whisper or rendering needs the RAM). Every call asks for
JSON matching a Pydantic schema; malformed output is retried with the parse
error fed back to the model.
"""

from __future__ import annotations

import gc
import json
import re
import threading
import time
from importlib.util import find_spec
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from . import logs, settings

log = logs.get("llm")
T = TypeVar("T", bound=BaseModel)

_lock = threading.RLock()
_state: dict = {"name": None, "model": None, "tokenizer": None, "last_used": 0.0}
IDLE_UNLOAD_S = 300


class LLMUnavailable(Exception):
    pass


def backend() -> str:
    b = (settings.get("llm_backend") or "auto").lower()
    if b in ("mlx", "server"):
        return b
    return "mlx" if _has_mlx() else "server"


def _has_mlx() -> bool:
    # Look without importing: the web server asks this too, and importing MLX there would load Metal for nothing.
    return find_spec("mlx_lm") is not None


def available() -> bool:
    return status()["ok"]


def status() -> dict:
    """Can the LLM be used right now, and if not, what exactly fixes it: {ok, detail, fix, command}."""
    def no(detail: str, fix: str, command: str = "") -> dict:
        return {"ok": False, "detail": detail, "fix": fix, "command": command}

    if not settings.get("llm_enabled"):
        return no("turned off in Settings", "Turn on “Use the local LLM” in Settings.")
    if backend() == "mlx":
        if not _has_mlx():
            return no("mlx-lm is not installed", "Reinstall AutoShorts, or pick a local server such as Ollama in Settings.")
        return {"ok": True, "detail": settings.get("llm_model"), "fix": "", "command": ""}
    url, model = settings.get("llm_server_url"), settings.get("llm_server_model")
    models = _server_models()
    in_docker = "//ollama:" in url                       # the bundled docker-compose.yml
    pull = f"docker compose exec ollama ollama pull {model}" if in_docker else f"ollama pull {model}"
    if models is None and in_docker:
        return no(f"the Ollama container isn't answering at {url}", "Start it from the AutoShorts folder.",
                  "docker compose up -d ollama")
    if models is None:
        return no(f"no LLM server is answering at {url}",
                  "Install and start Ollama (ollama.com/download), then download the model.", pull)
    if not _has_model(model, models):
        return no(f"the server at {url} is running, but the model “{model}” isn't installed",
                  "Download the model (it may still be downloading), or pick an installed one in Settings.", pull)
    return {"ok": True, "detail": f"{model} via {url}", "fix": "", "command": ""}


_server_check: dict = {"at": 0.0, "url": "", "models": None}


def _server_models() -> list[dict] | None:
    """What the local server offers, or None when it isn't answering. Cached briefly: this is asked before every call."""
    import httpx

    url = settings.get("llm_server_url").rstrip("/")
    if _server_check["url"] == url and time.time() - _server_check["at"] < 20:
        return _server_check["models"]
    try:
        r = httpx.get(url + "/models", timeout=3)
        models = (r.json().get("data") or []) if r.status_code == 200 else None
    except Exception:
        models = None
    _server_check.update(at=time.time(), url=url, models=models)
    return models


def _has_model(name: str, models: list[dict]) -> bool:
    # llama.cpp serves the one model it was started with, whatever name the request uses.
    if any(m.get("owned_by") == "llamacpp" for m in models):
        return True
    ids = {str(m.get("id", "")).lower() for m in models}
    return name.lower() in ids or f"{name.lower()}:latest" in ids


def _server_complete(system: str, user: str, max_tokens: int, temperature: float, json_mode: bool) -> str:
    import httpx

    body = {"model": settings.get("llm_server_model"), "temperature": temperature, "top_p": 0.9,
            "max_tokens": max_tokens, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    r = httpx.post(settings.get("llm_server_url").rstrip("/") + "/chat/completions", json=body, timeout=600)
    if r.status_code >= 400:
        raise LLMUnavailable(f"LLM server error {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"] or ""


def _load(name: str):
    with _lock:
        if _state["name"] == name and _state["model"] is not None:
            return _state["model"], _state["tokenizer"]
        unload()
        from mlx_lm import load

        log.info("loading local model %s (first run downloads it)", name)
        t0 = time.time()
        model, tokenizer = load(name)
        log.info("model ready in %.1fs", time.time() - t0)
        _state.update(name=name, model=model, tokenizer=tokenizer, last_used=time.time())
        _start_reaper()
        return model, tokenizer


def unload() -> None:
    if backend() == "server":
        _server_unload()
        return
    with _lock:
        if _state["model"] is None:
            return
        log.info("unloading %s", _state["name"])
        _state.update(name=None, model=None, tokenizer=None)
        gc.collect()
        try:
            import mlx.core as mx

            mx.clear_cache()
        except Exception:  # noqa: S110 - best-effort cleanup, nothing to recover
            pass


def _server_unload() -> None:
    """Free the GPU for Whisper and image models: Ollama drops a model on keep_alive=0."""
    import httpx

    url = settings.get("llm_server_url").rstrip("/")
    if ":11434" not in url:
        return
    try:
        httpx.post(url.rsplit("/v1", 1)[0] + "/api/generate",
                   json={"model": settings.get("llm_server_model"), "keep_alive": 0}, timeout=10)
    except Exception:
        log.debug("Ollama did not accept the unload request", exc_info=True)


_reaper_started = False


def _start_reaper() -> None:
    global _reaper_started
    if _reaper_started:
        return
    _reaper_started = True

    def loop():
        while True:
            time.sleep(30)
            if _state["model"] is not None and time.time() - _state["last_used"] > IDLE_UNLOAD_S:
                unload()

    threading.Thread(target=loop, name="llm-reaper", daemon=True).start()


def _prompt(tokenizer, system: str, user: str) -> str:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        return tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=False,
                                             enable_thinking=False)
    except TypeError:
        return tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)


def complete(system: str, user: str, *, max_tokens: int = 1500, temperature: float = 0.4,
             model: str | None = None, json_mode: bool = False) -> str:
    if not available():
        raise LLMUnavailable("local LLM: " + status()["detail"])
    if backend() == "server":
        with _lock:
            return _strip_thinking(_server_complete(system, user, max_tokens, temperature, json_mode))
    name = model or settings.get("llm_model")
    from mlx_lm import generate
    from mlx_lm.sample_utils import make_sampler

    with _lock:
        mdl, tok = _load(name)
        prompt = _prompt(tok, system, user)
        t0 = time.time()
        out = generate(mdl, tok, prompt=prompt, max_tokens=max_tokens,
                       sampler=make_sampler(temp=temperature, top_p=0.9), verbose=False)
        _state["last_used"] = time.time()
        try:
            n_in, n_out = len(tok.encode(prompt)), len(tok.encode(out))
            log.info("llm call: %d prompt + %d output tokens in %.1fs (%s)", n_in, n_out, time.time() - t0, _task.get(""))
        except Exception:  # noqa: S110 - logging only
            pass
    return _strip_thinking(out)


def _strip_thinking(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    return text.replace("<think>", "").strip()


def extract_json(text: str):
    """Pull the first complete JSON object or array out of model output."""
    text = _strip_thinking(text)
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fence:
        text = fence.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("no JSON found in model output")
    opener = text[start]
    closer = "}" if opener == "{" else "]"
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0 and ch == closer:
                chunk = text[start:i + 1]
                chunk = re.sub(r",\s*([}\]])", r"\1", chunk)   # trailing commas
                return json.loads(chunk)
    raise ValueError("unterminated JSON in model output")


_task: dict = {}


def structured(schema: type[T], system: str, user: str, *, max_tokens: int = 2000, temperature: float = 0.3,
               model: str | None = None, attempts: int = 2) -> T:
    """Ask for JSON matching `schema` and return the validated object."""
    _task[""] = schema.__name__
    shape = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    sys_prompt = (f"{system}\n\nReply with a single JSON object that matches this JSON Schema and nothing else:\n"
                  f"{shape}")
    prompt = user
    last_err: Exception | None = None
    for attempt in range(attempts):
        raw = complete(sys_prompt, prompt, max_tokens=max_tokens, temperature=temperature if attempt == 0 else 0.1,
                       model=model, json_mode=True)
        try:
            return schema.model_validate(extract_json(raw))
        except (ValueError, ValidationError) as exc:
            last_err = exc
            log.warning("model returned invalid JSON (attempt %d): %s", attempt + 1, str(exc)[:300])
            prompt = (f"{user}\n\nYour previous reply could not be parsed: {str(exc)[:400]}\n"
                      "Reply again with only the corrected JSON object.")
    raise ValueError(f"model never produced valid JSON: {last_err}")


BATCH = 8   # prompts generated together (decode is memory-bound, so a batch costs little more than one)


def complete_many(items: list[tuple[str, str]], *, max_tokens: int = 1500, temperature: float = 0.4,
                  model: str | None = None, json_mode: bool = False) -> list[str]:
    """Several independent completions at once: batched on MLX, parallel requests on a local server."""
    if not items:
        return []
    if not available():
        raise LLMUnavailable("local LLM: " + status()["detail"])
    if backend() == "server":
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=min(4, len(items))) as pool:
            return list(pool.map(lambda it: _strip_thinking(_server_complete(it[0], it[1], max_tokens, temperature,
                                                                              json_mode)), items))
    from mlx_lm import batch_generate
    from mlx_lm.sample_utils import make_sampler

    name = model or settings.get("llm_model")
    out: list[str] = []
    with _lock:
        mdl, tok = _load(name)
        for k in range(0, len(items), BATCH):
            chunk = items[k:k + BATCH]
            prompts = [tok.encode(_prompt(tok, s, u)) for s, u in chunk]
            t0 = time.time()
            res = batch_generate(mdl, tok, prompts, max_tokens=max_tokens,
                                 sampler=make_sampler(temp=temperature, top_p=0.9))
            texts = list(getattr(res, "texts", res))
            log.info("llm batch: %d x %s, %d prompt tokens, in %.1fs", len(chunk), _task.get(""),
                     sum(len(p) for p in prompts), time.time() - t0)
            out += [_strip_thinking(x) for x in texts]
        _state["last_used"] = time.time()
    return out


def structured_many(schema: type[T], system: str, users: list[str], *, max_tokens: int = 2000,
                    temperature: float = 0.3, model: str | None = None) -> list[T | None]:
    """structured() for many prompts at once. Replies that don't parse are retried one by one
    (with the error fed back); anything still failing comes back as None."""
    _task[""] = schema.__name__
    shape = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    sys_prompt = (f"{system}\n\nReply with a single JSON object that matches this JSON Schema and nothing else:\n"
                  f"{shape}")
    raws = complete_many([(sys_prompt, u) for u in users], max_tokens=max_tokens, temperature=temperature,
                         model=model, json_mode=True)
    out: list[T | None] = []
    for user, raw in zip(users, raws):
        try:
            out.append(schema.model_validate(extract_json(raw)))
        except (ValueError, ValidationError) as exc:
            log.warning("batched reply for %s didn't parse (%s); retrying it alone", schema.__name__, str(exc)[:200])
            try:
                out.append(structured(schema, system, user, max_tokens=max_tokens, temperature=0.1, model=model,
                                      attempts=1))
            except Exception:
                out.append(None)
    return out

