"""Turns one recording into text with Telegram's TinyASR, on our own server. Nothing is sent to another company.
It runs as its own short process: a broken recording cannot stop SiteYes, and the memory is given back.
Use: python -m siteyes.hear < recording. Prints {"text", "lang"} or {"error"}."""
import ctypes as c, io, json, os, resource, sys
from pathlib import Path

RATE, LONGEST = 16000, 5 * 60       # samples a second, and seconds
FILES = ("libtinyasr.so", "hi-mr-ur.tzf", "silero_vad.onnx", "tinylid.bin")       # the Hindi pack also hears English words
SURE = .6        # below this the language guess is not used, and it is heard as Hindi

def home(): return Path(os.environ.get("TINYASR_DIR", "/opt/tinyasr"))
def ready(): return all((home() / f).is_file() for f in FILES)

def sound(data):
    """Any phone recording as 16 kHz mono floats. Half a second of silence on each side stops the first word being missed."""
    import av
    out, size = [bytes(RATE * 2)], 0
    with av.open(io.BytesIO(data)) as f:
        fit = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        for frame in f.decode(audio=0):
            for x in fit.resample(frame):
                out.append(bytes(x.planes[0])[:x.samples * 4]); size += x.samples
            if size > RATE * LONGEST: raise ValueError("too long")
        out += [bytes(x.planes[0])[:x.samples * 4] for x in fit.resample(None)]
    return b"".join(out + [bytes(RATE * 2)])

def words(data):
    pcm = sound(data)
    n, lib = len(pcm) // 4, c.CDLL(str(home() / FILES[0]))
    def fn(name, back, *args):
        f = getattr(lib, name); f.restype, f.argtypes = back, args
        return f
    P, S, Z = c.c_void_p, c.c_char_p, c.c_size_t
    why, vad, lid = c.create_string_buffer(300), (home() / FILES[2]).read_bytes(), (home() / FILES[3]).read_bytes()
    # Hindi, Marathi or English? English goes through the Hindi pack too, because people mix them
    lang, p, guess = c.create_string_buffer(32), c.c_float(), fn("tinylid_load", P, S, Z)(lid, len(lid))
    fn("tinylid_set_vad", c.c_int32, P, S, Z)(guess, vad, len(vad))
    fn("tinylid_detect", c.c_int32, P, S, Z, S, P, Z, P)(guess, pcm, n, b"hi,mr,en", lang, 32, c.byref(p))
    use = b"mr" if lang.value == b"mr" and p.value >= SURE else b"hi"
    model = fn("tinyasr_load_file", P, S, S, P, Z)(str(home() / FILES[1]).encode(), str(home() / FILES[2]).encode(), why, 300)
    job = model and fn("tinyasr_file_new", P, P, S, c.c_uint32, P, Z)(model, use, 0, why, 300)
    if not job: raise RuntimeError(why.value.decode("utf-8", "replace"))
    fn("tinyasr_file_push", None, P, S, Z)(job, pcm, n)
    fn("tinyasr_file_finish", None, P)(job)
    following, said = fn("tinyasr_file_next", S, P), []
    while (part := following(job)) is not None: said += [w["text"] for w in json.loads(part)]
    return {"text": " ".join(" ".join(said).split()), "lang": use.decode()}

if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (90, 90)); resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
    try: out = words(sys.stdin.buffer.read())
    except Exception as e: out = {"error": "too long" if str(e) == "too long" else type(e).__name__}
    print(json.dumps(out))
