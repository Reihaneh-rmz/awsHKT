"""Export/import one case's state so the SAME harness can run remotely (AgentCore Runtime) on a copy.
The backend SQLite stays the source of truth; results are imported back after the run."""
CASE_TABLES = ["tasks", "documents", "requirements", "approvals", "drafts"]


def export_case(repo, case_id: str) -> dict:
    snap = {"cases": repo._q("SELECT * FROM cases WHERE id=?", (case_id,))}
    for t in CASE_TABLES:
        snap[t] = repo._q(f"SELECT * FROM {t} WHERE case_id=?", (case_id,))
    return snap


def import_case(repo, snap: dict, case_id: str):
    """Replace this case's rows with the snapshot (events/context log are handled separately)."""
    with repo.lock:
        for t in CASE_TABLES:
            repo._x(f"DELETE FROM {t} WHERE case_id=?", (case_id,))
        for t in ["cases"] + CASE_TABLES:
            for row in snap.get(t, []):
                cols = list(row)
                repo._x(f"INSERT OR REPLACE INTO {t}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                        [row[c] for c in cols])
