"""The AI that reads replies: Claude with ANTHROPIC_API_KEY, or Groq's free open models with GROQ_API_KEY and GROQ_MODELS.
Groq allows about 100 requests a day for each model, so when one is used up the next takes over, and after the last the fixed rules do."""
import json, os, time
import requests

explain = False     # the reply check sets this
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
            else: print("AI model failed:", model, type(e).__name__, *why(r), flush=True)
    if wrong: raise wrong
    raise Busy

def why(r):
    """Groq's reason for refusing. Its message can repeat what a person wrote, so only the reply check logs that."""
    if r is None: return []
    try: e = r.json()["error"]; return [r.status_code, e.get("code") or e.get("type"), str(e.get("message"))[:300] if explain else ""]
    except (ValueError, KeyError, TypeError, AttributeError): return [r.status_code]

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

def strict(schema):
    """Groq's strict format wants every field present, so the optional ones may be null."""
    must = schema["required"]
    return {"type": "object", "additionalProperties": False, "required": list(schema["properties"]),
            "properties": {k: v if k in must else {**v, "type": [v["type"], "null"]} for k, v in schema["properties"].items()}}

def groq(model, messages, system, tool):
    think = {"reasoning_effort": "low", "include_reasoning": False} if "gpt-oss" in model else {"reasoning_effort": "none"} if "qwen" in model else {}
    r = requests.post(os.environ.get("GROQ_API", "https://api.groq.com/openai/v1") + "/chat/completions", timeout=12, headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
                      json={"model": model, "temperature": 0, "max_completion_tokens": 1000, **think,
                            "messages": [{"role": "system", "content": f"{system}\nAnswer only with the JSON for {tool['name']}. Use null for a field that does not apply."}, *messages],
                            "response_format": {"type": "json_schema", "json_schema": {"name": tool["name"], "strict": True, "schema": strict(tool["input_schema"])}}})
    r.raise_for_status()
    found = json.loads(r.json()["choices"][0]["message"]["content"])
    if not isinstance(found, dict): raise ValueError("not an object")
    return {k: v for k, v in found.items() if v is not None}
