"""Repeat the last check from the command line, so a scheduler can run it weekly.

It is free. Add --ai to use the Claude API, which costs money.
"""

import sys

from dotenv import load_dotenv

load_dotenv()

import agent  # noqa: E402  (reads CLAUDE_MODEL from the environment)
import store  # noqa: E402
import tracker  # noqa: E402
from fetch import PageError  # noqa: E402
from report_text import to_text  # noqa: E402


def main() -> int:
    saved = store.load_watchlist()
    if not saved:
        print("Run a check in the app first, so there is a list of sites to watch.")
        return 2
    client = None
    try:
        if "--ai" in sys.argv[1:]:
            if not agent.has_credentials():
                raise agent.AgentError(agent.NO_KEY)
            client = agent.make_client()
        report = tracker.run(saved["my_site"], saved["competitors"], client, since_last=True)
    except (PageError, agent.AgentError) as e:
        print(e)
        return 1
    print(to_text(report))
    path = store.save_report(report.day, to_text(report))
    print(f"\nSaved to {path}")
    return 1 if report.ai_problem or not report.compared else 0


if __name__ == "__main__":
    sys.exit(main())
