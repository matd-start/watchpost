"""Pruebas de retención: borrar lo viejo sin tocar lo nuevo ni los metadatos."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from server.app.models import AlertState, Host, MetricPoint
from server.app.services.retention import purge_expired, purge_old_points

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def seed_points(
    session: Session,
    moments: list[datetime],
    *,
    values: list[float] | None = None,
    host_name: str = "laptop-01",
) -> Host:
    host = session.exec(select(Host).where(Host.name == host_name)).first()
    if host is None:
        host = Host(name=host_name)
        session.add(host)
        session.commit()
        session.refresh(host)
    for index, moment in enumerate(moments):
        value = values[index] if values else 50.0
        session.add(
            MetricPoint(host_id=host.id, metric="cpu.percent", value=value, ts=moment)
        )
    session.commit()
    return host


def point_values(session: Session) -> list[float]:
    return list(session.exec(select(MetricPoint.value).order_by(MetricPoint.value)).all())


def test_purge_respects_the_cutoff_strictly(client: TestClient, session: Session) -> None:
    cutoff = BASE + timedelta(days=30)
    seed_points(
        session,
        [cutoff - timedelta(seconds=1), cutoff, cutoff + timedelta(seconds=1)],
        values=[10.0, 20.0, 30.0],
    )

    deleted = purge_old_points(session, cutoff)

    assert deleted == 1
    assert point_values(session) == [20.0, 30.0]


def test_purge_expired_uses_the_retention_window(
    client: TestClient, session: Session
) -> None:
    now = BASE + timedelta(days=40)
    seed_points(
        session,
        [now - timedelta(days=31), now - timedelta(days=30), now - timedelta(days=29)],
        values=[10.0, 20.0, 30.0],
    )

    deleted = purge_expired(session, retention_days=30, now=now)

    assert deleted == 1
    assert point_values(session) == [20.0, 30.0]


def test_retention_zero_disables_cleanup(client: TestClient, session: Session) -> None:
    seed_points(session, [BASE], values=[10.0])

    assert purge_expired(session, retention_days=0, now=BASE + timedelta(days=365)) == 0
    assert point_values(session) == [10.0]


def test_purge_deletes_in_batches(client: TestClient, session: Session) -> None:
    cutoff = BASE + timedelta(days=1)
    moments = [BASE + timedelta(seconds=index) for index in range(5)]
    seed_points(session, moments, values=[float(index) for index in range(5)])

    deleted = purge_old_points(session, cutoff, batch_size=2)

    assert deleted == 5
    assert point_values(session) == []


def test_purge_is_idempotent(client: TestClient, session: Session) -> None:
    seed_points(session, [BASE], values=[10.0])
    cutoff = BASE + timedelta(days=1)

    assert purge_old_points(session, cutoff) == 1
    assert purge_old_points(session, cutoff) == 0


def test_purge_keeps_hosts_and_alert_states(client: TestClient, session: Session) -> None:
    host = seed_points(session, [BASE], values=[10.0])
    session.add(AlertState(rule_name="CPU alta", host_id=host.id))
    session.commit()

    assert purge_old_points(session, BASE + timedelta(days=1)) == 1

    assert len(session.exec(select(Host)).all()) == 1
    assert len(session.exec(select(AlertState)).all()) == 1


def test_batch_size_must_be_positive(client: TestClient, session: Session) -> None:
    with pytest.raises(ValueError, match="batch_size"):
        purge_old_points(session, BASE, batch_size=0)
