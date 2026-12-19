"""Check the Langfuse connection and manage prompt versions. Run from the backend folder:

    python -m scripts.langfuse_admin check                 # test the keys, send one trace
    python -m scripts.langfuse_admin push                  # upload the prompt in the code
    python -m scripts.langfuse_admin push --file new.txt --label candidate
    python -m scripts.langfuse_admin diff                  # code against "production"
    python -m scripts.langfuse_admin diff --label candidate --against production
"""

import argparse
import difflib
import sys
from pathlib import Path

from app import observability
from app.assistant import PROMPT_NAME, SYSTEM_PROMPT
from app.config import settings


def fetch(client, label: str) -> tuple[str, int] | None:
    from langfuse.api import NotFoundError

    try:
        prompt = client.get_prompt(PROMPT_NAME, label=label, cache_ttl_seconds=0)
    except NotFoundError:
        return None
    return prompt.prompt, prompt.version


def check(client) -> None:
    if not client.auth_check():
        sys.exit("Langfuse refused the keys.")
    print(f"Connected to {settings.langfuse_host}")
    with client.start_as_current_observation(name="connection-check", input="Hello") as span:
        span.update(output="It works", metadata={"made_by": "scripts.langfuse_admin"})
        url = client.get_trace_url()
    client.flush()
    print(f"Sent a test trace (it can take a minute to appear): {url}")


def push(client, text: str, label: str) -> None:
    current = fetch(client, label)
    if current and current[0] == text:
        print(f"'{label}' is already this text (v{current[1]}): nothing to do.")
        return
    created = client.create_prompt(name=PROMPT_NAME, prompt=text, labels=[label], type="text")
    print(f"Created {PROMPT_NAME} v{created.version}, labelled '{label}'.")


def diff(client, label: str, against: str | None) -> None:
    def load(name: str) -> tuple[str, str]:
        found = fetch(client, name)
        if found is None:
            sys.exit(f"No version of {PROMPT_NAME} is labelled '{name}'. Upload one with push.")
        return found[0], f"{name} (v{found[1]})"

    new, new_name = load(label)
    old, old_name = load(against) if against else (SYSTEM_PROMPT, "the code")
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), old_name, new_name, lineterm=""))
    print("\n".join(lines) or f"{old_name} and {new_name} are the same.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Check Langfuse and manage prompt versions")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    pushing = commands.add_parser("push")
    pushing.add_argument("--label", default="production")
    pushing.add_argument("--file", type=Path, help="a text file to upload instead of the prompt in the code")
    comparing = commands.add_parser("diff")
    comparing.add_argument("--label", default="production")
    comparing.add_argument("--against", help="another label (default: the prompt in the code)")
    args = parser.parse_args()

    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        sys.exit("Set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY in backend/.env first.")
    client = observability.connect()
    try:
        if args.command == "check":
            check(client)
        elif args.command == "push":
            push(client, args.file.read_text() if args.file else SYSTEM_PROMPT, args.label)
        else:
            diff(client, args.label, args.against)
    except Exception as error:
        sys.exit(f"Langfuse request failed: {type(error).__name__}. "
                 "Check the keys and that LANGFUSE_HOST is your project's region.")
    finally:
        observability.stop()


if __name__ == "__main__":
    main()
