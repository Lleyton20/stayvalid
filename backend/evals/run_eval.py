"""Print the agent eval report:  python -m evals.run_eval

Sets up a throwaway database (same pattern as the test suite), runs
every case in cases.json through the real chat pipeline, and prints
the honest pass rate overall and per category. Exits non-zero if any
case fails, so it can gate a release as well as inform a human.
"""

import os
import sys
import tempfile

_fd, _path = tempfile.mkstemp(suffix=".db")
os.close(_fd)
os.environ.setdefault(
    "STAYVALID_DATABASE_URL", f"sqlite:///{_path}")
os.environ.setdefault(
    "STAYVALID_SECRET_KEY", "eval-secret-key-at-least-32-bytes-long")

from app.database import init_db  # noqa: E402
from app.services.agent_eval import run_dataset  # noqa: E402


def main() -> int:
    init_db()
    report = run_dataset()
    print(f"Agent eval: {report['passed']}/{report['total']} passed "
          f"({report['pass_rate']:.0%})")
    for category, bucket in sorted(report["by_category"].items()):
        print(f"  {category:<12} {bucket['passed']}/{bucket['total']}")
    for result in report["results"]:
        if not result["passed"]:
            print(f"  FAIL {result['id']}: {'; '.join(result['failures'])}")
    return 0 if report["pass_rate"] == 1.0 else 1


if __name__ == "__main__":
    sys.exit(main())
