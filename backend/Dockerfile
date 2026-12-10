FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    # Native libs WeasyPrint needs at runtime
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libcairo2 \
    libgdk-pixbuf-2.0-0 \
    libffi-dev \
    shared-mime-info \
    # A font with the ₹ glyph for PDF exports, and one for Hindi
    # category names (the bundled PDF font is Latin only)
    fonts-dejavu-core \
    fonts-lohit-deva \
    && rm -rf /var/lib/apt/lists/*

# Exact versions from requirements.lock, so a deploy installs what was
# tested: on 1 Dec 2026 an unpinned sentry-sdk 3.0 broke startup. After
# changing dependencies in pyproject.toml, regenerate it:
#   uv pip compile pyproject.toml --universal --python-version 3.12 \
#     --no-header -o requirements.lock
COPY pyproject.toml requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
# Imports that only run on a request path and need an optional extra:
# check them here, so a missing package fails the build (the old version
# keeps serving) instead of failing users' requests. Google sign-in broke
# that way on 7 Dec 2026 when `requests` stopped arriving indirectly.
RUN python -c "from google.auth.transport import requests"

COPY . .
RUN pip install --no-cache-dir --no-deps -e .

EXPOSE 8000

# Apply any pending DB migrations before starting the API. `alembic upgrade
# head` is idempotent — it no-ops when the DB is already at head, so this is
# safe on every container start. Render's `preDeployCommand` (configured in
# render.yaml) is not honored on the free tier, hence wrapping into CMD.
# Local docker-compose has its own command override and ignores this.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
