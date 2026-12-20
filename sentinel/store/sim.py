"""The snapshots experiment runs showed the models: ``SNAP`` items in the sim table.

Watches and predictions share that table; their store is ``marketpigeon.store.sim``.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from marketpigeon.signals.schema import Snapshot
from marketpigeon.store.sim import _put_new

SNAPSHOT_TTL = timedelta(days=180)


class SnapshotRepo:
    def add(self, snap: Snapshot) -> bool:
        """Store the snapshot an experiment run showed every arm, for 180 days (DynamoDB
        deletes it after ``ttl``); False when one with the same time exists."""
        as_of = datetime.fromisoformat(snap.as_of)
        return _put_new(
            {
                "PK": f"SNAP#{snap.symbol}",
                "SK": snap.as_of,
                "type": "SNAP",
                "created_at": snap.as_of,
                "schema_version": snap.schema_version,
                "payload": snap.model_dump_json(),
                "missing": snap.missing,
                "ttl": int((as_of + SNAPSHOT_TTL).timestamp()),
            }
        )
