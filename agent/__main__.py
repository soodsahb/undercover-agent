"""Run the UnderCover Agent: uv run -m agent [--cap 5] [CLM-1001]

This file is what runs when you type `uv run -m agent`. Python runs a package's
__main__.py when you run the package with -m.

  uv run -m agent             one run of the queue agent over every waiting claim
  uv run -m agent --cap 5     the same, but at most five claims
  uv run -m agent CLM-1001    just that one claim, with a worker and no manager
"""

import argparse
import io
import sys
import uuid

from agent.main import run
from agent.queue_agent import work_queue


def main(args: list[str]) -> None:
    """Work the claim named on the command line, or the waiting claims in a run."""
    # argparse reads the words typed after the command. A claim id is optional
    # (nargs="?") and so is --cap.
    parser = argparse.ArgumentParser(prog="uv run -m agent")
    parser.add_argument("claim_id", nargs="?", help="work only this claim")
    parser.add_argument("--cap", type=int, help="work at most this many claims")
    options = parser.parse_args(args)
    if options.claim_id:
        # Every run gets a fresh random thread id (a uuid) to label its messages.
        print(run(options.claim_id, str(uuid.uuid4())))
    else:
        work_queue(options.cap)


# This block runs only when started from the command line, not when imported.
if __name__ == "__main__":
    # On Windows the terminal can use an old text encoding that cannot print
    # characters like the long dash the model likes to write. Force UTF-8.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
