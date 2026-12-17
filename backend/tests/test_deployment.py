"""Phase C step 1: Docker Compose full-stack packaging.

No Docker daemon exists in CI, so these tests assert the properties
that make the stack safe and runnable — pinned images, non-root
backend, healthchecks, Postgres/Redis wiring, no baked-in secrets —
by reading the shipped files, the same static-validation approach
that is stated honestly in docs/DEPLOYMENT.md. They also cover the
one piece of runtime code this step adds: database-URL
normalization for Postgres hosts.
"""

from pathlib import Path

from app.database import normalize_database_url

ROOT = Path(__file__).resolve().parents[2]
BACKEND_DOCKERFILE = (ROOT / "backend" / "Dockerfile").read_text()
FRONTEND_DOCKERFILE = (ROOT / "frontend" / "Dockerfile").read_text()
NGINX_CONF = (ROOT / "frontend" / "nginx.conf").read_text()
COMPOSE = (ROOT / "docker-compose.yml").read_text()


def test_postgres_scheme_is_normalized():
    assert (
        normalize_database_url("postgres://u:p@host:5432/db")
        == "postgresql://u:p@host:5432/db"
    )


def test_other_database_urls_pass_through():
    assert normalize_database_url("sqlite:///./x.db") == "sqlite:///./x.db"
    assert (
        normalize_database_url("postgresql://u:p@h/db")
        == "postgresql://u:p@h/db"
    )


def test_backend_image_is_pinned_nonroot_and_healthchecked():
    assert "FROM python:3.12-slim" in BACKEND_DOCKERFILE
    assert "USER stayvalid" in BACKEND_DOCKERFILE
    assert "HEALTHCHECK" in BACKEND_DOCKERFILE
    assert "/health" in BACKEND_DOCKERFILE
    assert "STAYVALID_SECRET_KEY=" not in BACKEND_DOCKERFILE


def test_frontend_image_builds_then_serves_with_nginx():
    assert "FROM node:22-alpine AS build" in FRONTEND_DOCKERFILE
    assert "npm run build" in FRONTEND_DOCKERFILE
    assert "FROM nginx:1.27-alpine" in FRONTEND_DOCKERFILE
    # nginx proxies /api/ to the backend, stripping the prefix — the
    # same contract as the Vite dev proxy the frontend was built for.
    assert "proxy_pass http://backend:8000/;" in NGINX_CONF
    assert "try_files" in NGINX_CONF


def test_compose_defines_the_full_stack():
    for service in ("db:", "redis:", "backend:", "worker:", "frontend:"):
        assert service in COMPOSE
    assert "postgres:17-alpine" in COMPOSE
    assert "redis:7-alpine" in COMPOSE
    assert "stayvalid-pgdata" in COMPOSE
    # The worker runs the scheduler module, not the API.
    assert '"python", "-m", "app.worker"' in COMPOSE


def test_compose_wires_postgres_and_redis_into_backend():
    assert "STAYVALID_DATABASE_URL: postgresql://" in COMPOSE
    assert "@db:5432/" in COMPOSE
    assert "STAYVALID_REDIS_URL: redis://redis:6379/0" in COMPOSE
    assert "STAYVALID_QUEUE: redis" in COMPOSE
    # Backend waits for healthy dependencies, not just started ones.
    assert "condition: service_healthy" in COMPOSE
    assert "pg_isready" in COMPOSE


def test_dockerignore_keeps_secrets_and_state_out_of_images():
    backend_ignore = (ROOT / "backend" / ".dockerignore").read_text()
    frontend_ignore = (ROOT / "frontend" / ".dockerignore").read_text()
    assert ".env" in backend_ignore and "*.db" in backend_ignore
    assert "node_modules/" in frontend_ignore
