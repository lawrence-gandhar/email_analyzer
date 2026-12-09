---
name: database-migrations
description: Use after changing a SQLAlchemy model, table, column, index or constraint in this repository, when adding or editing an Alembic migration, or when the database is behind the code. Writes the migration, tests it, and applies it to the running database.
---

# Database migrations

Models live in `application/app/<feature>/models.py`; migrations in `application/migrations/versions/` (numbered
`0001`, `0002`, ..., one chain, no branches). The compose `migrate` service runs `alembic upgrade head`; web, worker and
beat wait for it. The app never creates tables itself.

## The flow, in this order

Run this whenever a model changes, without being asked again.

1. **Register the model.** A new models module must be imported in `application/migrations/env.py`
   (`# noqa: F401`), or Alembic cannot see it.
2. **Write the next revision** by hand in `application/migrations/versions/NNNN_<topic>.py`:
   `revision = "NNNN"`, `down_revision = <previous>`. Autogenerate only as a starting point and read what it wrote.
   - Name every constraint and index as the models do: `pk_<table>`, `uq_<table>_<column>`, `ix_<table>_<column>`,
     `fk_<child>_<column>`.
   - Give new NOT NULL columns on existing tables a `server_default` or fill them first. Rows already exist.
   - Write `downgrade()`. Anything that cannot be undone, say so in the docstring.
   - Postgres is the live database, SQLite is what the tests use. Plain `op.*` calls work on both. For `ALTER` that
     SQLite lacks (drop/alter column, constraints), follow the two paths in `0007_integer_ids.py`.
3. **Test it.** `./.venv/bin/python -m pytest application/tests/test_migrations.py -q`, then the whole suite. Fix the
   migration, never the test, when it fails.
4. **Apply it to the running database** (see below), then confirm.
5. **Tell the owner** the revision number, what it changes, and that web and worker need a restart if the code
   needs the new schema.

## Applying

First check what is running: `docker compose ps`.

- **Compose stack is up (the normal case):** rebuild so the image has the new revision, then migrate:
  ```bash
  docker compose run --rm --build migrate
  docker compose up -d web worker beat      # so they run the new code
  ```
- **Stack is down:** `docker compose up -d postgres redis`, then the same `run --rm --build migrate`.
- **Local alembic** (only when `DATABASE_URL` is set for you): `cd application && ../.venv/bin/alembic upgrade head`.

A migration that rewrites or drops data (like `0007`) is tried on a copy first: dump with
`docker compose exec postgres pg_dump -U <user> <db> > <scratchpad>/before.sql`, restore into a throwaway database,
run it there, and only then apply to the live one. Say so before applying anything destructive; never run
`down -v` or drop the volume.

## Confirm

```bash
docker compose run --rm migrate alembic current     # must print the new revision and "(head)"
docker compose run --rm migrate alembic heads       # exactly one head
```

Report the result plainly. If `upgrade` fails, show the error and stop: do not edit an already-applied revision.
Fix forward with a new one.

## Rules

- Never edit a revision that has been applied anywhere; add a new one.
- One head only. If `alembic heads` shows two, a revision number was reused: renumber the newer one.
- Commit the migration with the model change that needs it (see the git-workflow skill), and update `README.md` if
  an upgrade step is needed.
