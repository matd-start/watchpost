"""Limpieza manual de la retención: `python -m server.retention`.

El worker ya lo hace solo al arrancar y cada 6 horas; este comando sirve para
limpiar a demanda sin esperar al siguiente ciclo.
"""

import logging

from sqlmodel import Session

from .app.config import get_settings
from .app.db import engine, init_db
from .app.services.retention import purge_expired

logger = logging.getLogger("watchpost.retention")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    settings = get_settings()
    if settings.retention_days <= 0:
        logger.info("Retención desactivada (WATCHPOST_RETENTION_DAYS=0)")
        return

    init_db()
    with Session(engine) as session:
        deleted = purge_expired(session, settings.retention_days)
    logger.info(
        "Retención (%s días): %s puntos borrados",
        settings.retention_days,
        deleted,
    )


if __name__ == "__main__":
    main()
