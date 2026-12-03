"""Retención de métricas: la fecha de caducidad de la base.

Se borra por lotes para no mantener el bloqueo de escritura de SQLite durante
mucho tiempo: el agente puede seguir ingiriendo entre lote y lote.
"""

from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlmodel import Session

from ..models import MetricPoint, utcnow
from .metrics import to_utc

DEFAULT_BATCH_SIZE = 5000


def purge_old_points(
    session: Session,
    cutoff: datetime,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> int:
    """Borra los puntos anteriores a `cutoff` y devuelve cuántos borró.

    `cutoff` es exclusivo: un punto exactamente en esa fecha se conserva.
    Si no hay nada que borrar, devuelve 0.
    """
    if batch_size < 1:
        raise ValueError("batch_size debe ser al menos 1")

    total = 0
    while True:
        # La subconsulta elige el lote: el DELETE no necesita una lista enorme
        # de ids en Python ni en los parámetros de SQLite.
        old_ids = select(MetricPoint.id).where(MetricPoint.ts < cutoff).limit(batch_size)
        result = session.execute(
            delete(MetricPoint)
            .where(MetricPoint.id.in_(old_ids))
            .execution_options(synchronize_session=False)
        )
        deleted = result.rowcount or 0
        # Commit por lote: suelta el bloqueo de escritura y deja avanzar al agente.
        session.commit()
        total += deleted
        if deleted < batch_size:
            break
    return total


def purge_expired(
    session: Session,
    retention_days: int,
    now: datetime | None = None,
) -> int:
    """Aplica la ventana de retención. `retention_days=0` desactiva la limpieza."""
    if retention_days <= 0:
        return 0
    cutoff = to_utc(now or utcnow()) - timedelta(days=retention_days)
    return purge_old_points(session, cutoff)
