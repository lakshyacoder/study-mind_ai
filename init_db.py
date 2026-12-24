"""Apply additive local/demo schema changes before starting the service."""
import os
from pathlib import Path
import psycopg
from dotenv import load_dotenv


def main():
    load_dotenv()
    schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        if os.getenv("DEMO_MODE", "false").lower() == "true":
            from demo_seed import require_demo_database
            require_demo_database(conn)
        conn.execute(schema)
    print("Database schema ready", flush=True)


if __name__ == "__main__":
    main()
