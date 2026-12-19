FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_DATA_DIR=/data

WORKDIR /app
COPY requirements.txt requirements-production.txt ./
RUN python -m pip install --no-cache-dir -r requirements-production.txt && python -m pip check

RUN useradd --system --create-home shopnews \
    && mkdir /data /app/staticfiles /app/media \
    && chown shopnews:shopnews /data /app/staticfiles /app/media
COPY . .
RUN chown -R shopnews:shopnews /app/media

USER shopnews
EXPOSE 8000
CMD ["sh", "docker/start.sh"]
