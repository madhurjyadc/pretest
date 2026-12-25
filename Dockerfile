# Pretest on a server. It needs one disk mounted at /data and must run as a single copy.
FROM python:3.14-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-core && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 pretest && mkdir /data && chown pretest /data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py known_crowds.json known_headlines.json ./
COPY static static
COPY templates templates
USER pretest
ENV PRETEST_DATA=/data PORT=8080 HOST=0.0.0.0 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8080
HEALTHCHECK CMD python -c "import os,urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=4)"
CMD ["python", "serve.py"]
