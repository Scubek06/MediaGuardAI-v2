"""Run from the repository root after starting the production Compose stack."""
import json
import subprocess
from urllib.request import urlopen


def main():
    compose = ["docker", "compose", "-f", "docker-compose.yml",
               "-f", "docker-compose.production.yml"]
    subprocess.run([*compose, "config", "--quiet"], check=True)
    query = """
        SELECT version_num, extversion,
               (SELECT count(*) FROM pg_indexes
                 WHERE schemaname='public' AND indexdef ILIKE '% USING hnsw %')
        FROM alembic_version CROSS JOIN pg_extension WHERE extname='vector'
    """
    result = subprocess.check_output([
        *compose, "exec", "-T", "postgres", "sh", "-ec",
        'psql -XAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"',
        "smoke", query,
    ], text=True)
    revision, vector, indexes = result.strip().split("|")
    if revision != "0006_project_shares" or not vector or int(indexes) < 2:
        raise RuntimeError("Check the schema, pgvector extension and HNSW indexes.")
    base = "http://127.0.0.1:5173"
    with urlopen(base + "/api/system/ready", timeout=10) as response:
        if json.load(response).get("ready") is not True:
            raise RuntimeError("API is not ready.")
    with urlopen(base + "/api/system/health", timeout=10) as response:
        health = json.load(response)
        if health.get("environment") != "production" or health.get("capabilities"):
            raise RuntimeError("Check production settings.")
    with urlopen(base + "/login", timeout=10) as response:
        if b'id="root"' not in response.read() or not response.headers.get("Content-Security-Policy"):
            raise RuntimeError("Frontend or proxy headers missing.")
    print("Production smoke checks passed.")


if __name__ == "__main__":
    main()
