FROM python:3.13-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data HTTPS=1 BEHIND_PROXY=1 PORT=8080
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY siteyes siteyes
# one worker: two would both answer Telegram
CMD exec gunicorn siteyes.serve:app --workers 1 --threads 8 --timeout 60 --bind 0.0.0.0:$PORT
