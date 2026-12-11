"""Shared by the client tests: the application with Alice signed in, and her list."""

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.clients.models import Client


def db(web) -> Session:
    return Session(create_engine(web.db_url.replace("+aiosqlite", "")), expire_on_commit=False)


def all_of(web, model) -> list:
    with db(web) as session:
        return list(session.scalars(select(model).order_by(model.id)))


def store(web, *rows) -> None:
    with db(web) as session:
        session.add_all(rows)
        session.commit()


def run(web, call, *args):
    """Await a service method on the application's own event loop."""
    return web.blocking_portal.call(call, *args)


def add_client(web, name="Acme", emails="ann@acme.com", amount="20", unit="days", owner="alice") -> Client:
    return run(web, web.app.state.client_service.add, owner, name, emails, amount, unit)
