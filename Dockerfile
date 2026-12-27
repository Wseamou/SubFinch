FROM python:3.13-slim-bookworm AS runtime
RUN sed -i "s|http://deb.debian.org|https://deb.debian.org|g" /etc/apt/sources.list.d/debian.sources && apt-get update && apt-get install -y --no-install-recommends ffmpeg libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --disable-pip-version-check --no-cache-dir --only-binary=:all: --timeout 120 --retries 5 -r /tmp/requirements.txt && pip check
RUN --mount=type=bind,source=assets,target=/assets --mount=type=bind,source=fetch.py,target=/fetch.py python /fetch.py
ENV PATH="/opt/tools:${PATH}" DATA=/data HOME=/data BIND=0.0.0.0 PORT=8765 LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DENO_NO_UPDATE_CHECK=1
WORKDIR /app
RUN groupadd -g 10001 panther && useradd --no-log-init -u 10001 -g panther -d /data -s /usr/sbin/nologin panther && install -d -m 0700 -o 10001 -g 10001 /data && mkdir -p /app/inbox /config /app/fonts
COPY LICENSE NOTICE.md /usr/share/doc/subfinch/
COPY licenses/ /usr/share/doc/subfinch/licenses/
COPY --chmod=0644 app/subfinch.svg app/video_rules.py app/filters.html app/setup.html app/access.py app/app.py app/bili_login.py app/glossary.py app/local_speech.py app/media_filter.py app/pipeline.py app/public_config.py app/smart.py app/subtitle_review.py app/task_progress.py app/white_subtitles.py app/index.html app/glossary.html app/glossary.tsv /app/
COPY app/fonts/NotoSansCJKsc-Medium.otf app/fonts/LICENSE /app/fonts/
RUN chmod 0755 /app/fonts && chmod 0644 /app/fonts/*
USER 10001:10001
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=12s --retries=3 CMD ["python","-c","import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/healthz',timeout=3)"]
CMD ["python","app.py"]

FROM runtime AS verify
COPY tests/ /tests/
RUN DATA=/tmp/tests python -B -m unittest discover -s /tests -v && python -B /tests/check_image.py

FROM runtime AS release
