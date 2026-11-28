"""Hash-chained audit log.

Every forecast served and every payment received is appended as one
JSON line: {"seq", "ts", "type", "data", "prev", "hash"} where "hash"
is SHA-256 over the canonical JSON of the entry without its own hash,
chained to the previous entry's hash. Anyone who later reads the log
can recompute the chain and detect any edit, deletion or reordering —
the accountability trail the hackathon asks for (in the spirit of EU
AI Act Article 12 record-keeping: what the agent did, when, for whom,
and what it was paid).

The log is append-only by construction: this module only ever appends
and verifies; there is no delete or edit function.
"""

import hashlib
import json
import time
from pathlib import Path


def _entry_hash(entry_without_hash: dict) -> str:
    canonical = json.dumps(entry_without_hash, sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._used_receipts: set = set()
        self._load_used_receipts()

    def _load_used_receipts(self) -> None:
        for entry in self.entries():
            if entry["type"] == "payment_received":
                self._used_receipts.add(entry["data"].get("receiptId"))

    @property
    def used_receipts(self) -> set:
        return set(self._used_receipts)

    def entries(self) -> list:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
        return out

    def _last_hash(self) -> str:
        entries = self.entries()
        return entries[-1]["hash"] if entries else "0" * 64

    def append(self, entry_type: str, data: dict) -> dict:
        entries = self.entries()
        entry = {
            "seq": len(entries) + 1,
            "ts": int(time.time()),
            "type": entry_type,
            "data": data,
            "prev": self._last_hash(),
        }
        entry["hash"] = _entry_hash(entry)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
        if entry_type == "payment_received":
            self._used_receipts.add(data.get("receiptId"))
        return entry

    def verify_chain(self) -> dict:
        """Recompute every hash and link. Returns {ok, checked, error}."""
        prev = "0" * 64
        checked = 0
        for entry in self.entries():
            stored = entry.get("hash")
            stripped = {k: v for k, v in entry.items() if k != "hash"}
            if entry.get("prev") != prev:
                return {"ok": False, "checked": checked,
                        "error": f"entry {entry.get('seq')}: prev link broken"}
            if _entry_hash(stripped) != stored:
                return {"ok": False, "checked": checked,
                        "error": f"entry {entry.get('seq')}: hash mismatch (edited?)"}
            prev = stored
            checked += 1
        return {"ok": True, "checked": checked, "error": None}
