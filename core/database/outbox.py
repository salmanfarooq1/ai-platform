"""Write a CloudEvent on the connection that holds its tenant mutation."""

import json
from uuid import UUID

from core.database.tenant import DbConnection
from ports.events import CloudEvent


async def write_outbox(conn: DbConnection, event: CloudEvent) -> None:
    await conn.execute(
        """
        INSERT INTO outbox (tenant_id, event_id, event) VALUES ($1, $2, $3::jsonb)
        ON CONFLICT (tenant_id, event_id) DO NOTHING
        """,
        UUID(event.tenantid), event.id, json.dumps(event.to_dict()),
    )
