"""CLI: run the matching engine over the database. python -m app.matching"""

from app.db.session import session_scope
from app.matching.service import run_matching


def main() -> None:
    with session_scope() as session:
        summary = run_matching(session)
    touchless = summary.posted / max(summary.invoices - summary.skipped_decided, 1)
    print(
        f"Matched {summary.invoices} invoices: {summary.posted} posted, "
        f"{summary.blocked} blocked, {summary.skipped_decided} already decided by a person. "
        f"Touchless rate {touchless:.1%}."
    )
    for code, n in sorted(summary.by_code.items(), key=lambda kv: -kv[1]):
        print(f"  {code:<26} {n}")


if __name__ == "__main__":
    main()
