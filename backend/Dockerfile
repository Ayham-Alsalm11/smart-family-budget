# The API image, `api` in docker-compose.yml (docs/ARCHITECTURE.md §1, D4; step 10a).
# Only requirements.txt and app/ go in: backend/.env, the database and every development file stay out
# (backend/.dockerignore). Settings come from the environment at run time, never from the image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
# The requirements first, so that a change in the code does not reinstall them.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
# A user without root rights; /app/data holds the SQLite file (a volume in docker-compose.yml).
RUN useradd --create-home --uid 10001 agent && mkdir -p /app/data && chown agent /app/data
USER agent

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
