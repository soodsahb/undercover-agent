"""Rebuild the database from data/, with: uv run -m backend.seed

Run this to put every claim back in the queue as "waiting". It deletes
undercover.db and builds a new one, so it also wipes all decisions, payments,
steps and to-do lists. Stop the backend first (or restart it afterwards).
"""

from backend.database import database_path, seed


def main() -> None:
    """Rebuild the database and say what it holds."""
    path = database_path()
    counts = seed(path)
    print(
        f"Seeded {counts['claims']} claims, {counts['policies']} policies, "
        f"{counts['customers']} customers and {counts['handlers']} handlers "
        f"into {path.name}"
    )


# This block runs only when the file is started directly (uv run -m backend.seed),
# not when another file imports it.
if __name__ == "__main__":
    main()
