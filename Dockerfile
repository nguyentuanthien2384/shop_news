FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_DATA_DIR=/data

WORKDIR /app
ARG WITH_MYSQL=0
COPY requirements.txt requirements-production.txt requirements-mysql.txt ./
RUN python -m pip install --no-cache-dir -r requirements-production.txt \
    && if [ "$WITH_MYSQL" = "1" ]; then \
        apt-get update && apt-get install -y --no-install-recommends build-essential pkg-config default-libmysqlclient-dev default-mysql-client \
        && python -m pip install --no-cache-dir -r requirements-mysql.txt \
        && python -c "import MySQLdb" && (command -v mysqldump || command -v mariadb-dump) \
        && apt-get clean; \
    fi && python -m pip check

RUN useradd --system --create-home shopnews \
    && mkdir /data /app/staticfiles /app/media \
    && chown shopnews:shopnews /data /app/staticfiles /app/media
COPY . .
RUN chown -R shopnews:shopnews /app/media

USER shopnews
EXPOSE 8000
CMD ["sh", "docker/start.sh"]
