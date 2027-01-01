"""The AI that reads replies: Claude with ANTHROPIC_API_KEY, or Groq's free open models with GROQ_API_KEY and GROQ_MODELS.
Groq allows about 100 requests a day for each model, so when one is used up the next takes over, and after the last the fixed rules do."""
import json, os, time
import requests

resting = {}        # Groq model -> when it may be asked again

class Busy(Exception):
    """Every free model has reached its limit for now. Not a mistake: the fixed rules take over."""

def models(): return [m.strip() for m in os.environ.get("GROQ_MODELS", "").split(",") if m.strip()] if os.environ.get("GROQ_API_KEY") else []
def name(): return "Anthropic's Claude" if os.environ.get("ANTHROPIC_API_KEY") else "an open AI model run by Groq" if models() else ""
def awake(): return [m for m in models() if resting.get(m, 0) <= time.time()]
def ready(): return bool(os.environ.get("ANTHROPIC_API_KEY") or awake())
def free(): return not os.environ.get("ANTHROPIC_API_KEY") and bool(models())

def call(messages, system, tool):
    """One request. Returns what the model filled in for the tool."""
    if os.environ.get("ANTHROPIC_API_KEY"): return claude(messages, system, tool)
    wrong = None
    for model in awake():
        try: return groq(model, messages, system, tool)
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
            wrong = e
            r = getattr(e, "response", None)
            if r is not None and r.status_code == 429: resting[model], wrong = time.time() + pause(r), None
            else: print("AI model failed:", model, type(e).__name__, r.status_code if r is not None else "", flush=True)
    if wrong: raise wrong
    raise Busy

def pause(r):
    """Seconds until the limit opens again, as Groq tells us."""
    try: return min(max(float(r.headers.get("retry-after", 60)), 1), 86400)
    except ValueError: return 60

def claude(messages, system, tool):
    r = requests.post(os.environ.get("ANTHROPIC_API", "https://api.anthropic.com") + "/v1/messages", timeout=25,
                      headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                      json={"model": os.environ.get("MODEL", "claude-haiku-5-5"), "max_tokens": 500, "system": system, "tools": [tool],
                            "tool_choice": {"type": "tool", "name": tool["name"]}, "messages": messages})
    r.raise_for_status()
    return next(b["input"] for b in r.json()["content"] if b.get("type") == "tool_use")

def groq(model, messages, system, tool):
    think = {"reasoning_effort": "low", "include_reasoning": False} if "gpt-oss" in model else {"reasoning_effort": "none"} if "qwen" in model else {}
    r = requests.post(os.environ.get("GROQ_API", "https://api.groq.com/openai/v1") + "/chat/completions", timeout=12, headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
                      json={"model": model, "temperature": 0, "max_completion_tokens": 800, **think, "messages": [{"role": "system", "content": system}, *messages],
                            "tools": [{"type": "function", "function": {"name": tool["name"], "description": tool["description"], "parameters": tool["input_schema"]}}],
                            "tool_choice": {"type": "function", "function": {"name": tool["name"]}}})
    r.raise_for_status()
    found = json.loads(r.json()["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])
    if not isinstance(found, dict): raise ValueError("not an object")
    return found
