"""Run the UnderCover Agent: uv run -m agent [--cap 5] [CLM-1001]"""

import argparse
import io
import sys
import uuid

from agent.harness import run, work_queue


def main(args: list[str]) -> None:
    """Work the claim named on the command line, or the waiting claims in a run."""
    parser = argparse.ArgumentParser(prog="uv run -m agent")
    parser.add_argument("claim_id", nargs="?", help="work only this claim")
    parser.add_argument("--cap", type=int, help="work at most this many claims")
    options = parser.parse_args(args)
    if options.claim_id:
        print(run(options.claim_id, str(uuid.uuid4())))
    else:
        work_queue(options.cap)


if __name__ == "__main__":
    # The Windows console can't print every character the model writes.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
