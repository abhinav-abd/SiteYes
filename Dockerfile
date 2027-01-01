# Telegram's TinyASR turns voice notes into text on our own server (Apache 2.0, see README)
FROM rust:1-slim-bookworm AS ears
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates
WORKDIR /src
RUN git clone --filter=blob:none --no-checkout https://github.com/dkaraush/tinyasr . \
 && git sparse-checkout set --no-cone /src/ /Cargo.toml /README.md /LICENSE /models/hi-mr-ur.tzf.gz /models/silero_vad.onnx.gz /models/tinylid.bin.gz \
 && git checkout caecfc07cc1ebc5cc13337642ae7641c56455a6d \
 && cargo rustc --release --lib --features c-api --crate-type cdylib \
 && mkdir /out && cp target/release/libtinyasr.so LICENSE /out/ \
 && for f in hi-mr-ur.tzf silero_vad.onnx tinylid.bin; do gunzip -c models/$f.gz > /out/$f; done

FROM python:3.13-slim-bookworm
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data HTTPS=1 BEHIND_PROXY=1 PORT=8080
COPY --from=ears /out /opt/tinyasr
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY siteyes siteyes
# one worker: two would both answer Telegram
CMD exec gunicorn siteyes.serve:app --workers 1 --threads 8 --timeout 60 --bind 0.0.0.0:$PORT
