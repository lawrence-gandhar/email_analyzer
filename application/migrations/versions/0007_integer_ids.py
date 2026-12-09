"""integer primary keys

Each of these tables keeps its old text key, renamed `uuid` and made unique, and gains a serial integer `id` as the
primary key. Rows already there are numbered oldest first. Other tables refer to a row by its `uuid`.
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"

# Tables that refer to a mailbox by "mailbox_id".
TABLES = ("staff", "mailbox", "filter_rule", "pipeline_result")
CHILDREN = {"mailbox": ("filter_rule", "pipeline_result")}


def _foreign_keys(table: str, column: str) -> list[str]:
    found = sa.inspect(op.get_bind()).get_foreign_keys(table)
    return [fk["name"] for fk in found if fk["constrained_columns"] == [column] and fk["name"]]


def _postgres_up() -> None:
    for parent, children in CHILDREN.items():
        for child in children:
            for name in _foreign_keys(child, "mailbox_id"):
                op.drop_constraint(name, child, type_="foreignkey")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} RENAME COLUMN id TO uuid")
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT pk_{table}")
        op.execute(f"ALTER TABLE {table} ADD COLUMN id integer")
        # Oldest first, so the numbers follow the order the rows were made in.
        op.execute(f"UPDATE {table} AS t SET id = n.number FROM (SELECT uuid, row_number() OVER "
                   f"(ORDER BY created_at, uuid) AS number FROM {table}) AS n WHERE t.uuid = n.uuid")
        op.execute(f"CREATE SEQUENCE {table}_id_seq OWNED BY {table}.id")
        op.execute(f"SELECT setval('{table}_id_seq', COALESCE((SELECT max(id) FROM {table}), 0) + 1, false)")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id SET DEFAULT nextval('{table}_id_seq')")
        op.execute(f"ALTER TABLE {table} ALTER COLUMN id SET NOT NULL")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT pk_{table} PRIMARY KEY (id)")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT uq_{table}_uuid UNIQUE (uuid)")
    for parent, children in CHILDREN.items():
        for child in children:
            op.create_foreign_key(f"fk_{child}_mailbox_id", child, parent, ["mailbox_id"], ["uuid"],
                                  ondelete="CASCADE")


def _postgres_down() -> None:
    for parent, children in CHILDREN.items():
        for child in children:
            op.drop_constraint(f"fk_{child}_mailbox_id", child, type_="foreignkey")
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT uq_{table}_uuid")
        op.execute(f"ALTER TABLE {table} DROP CONSTRAINT pk_{table}")
        op.execute(f"ALTER TABLE {table} DROP COLUMN id")
        op.execute(f"ALTER TABLE {table} RENAME COLUMN uuid TO id")
        op.execute(f"ALTER TABLE {table} ADD CONSTRAINT pk_{table} PRIMARY KEY (id)")
    for parent, children in CHILDREN.items():
        for child in children:
            op.create_foreign_key(f"{child}_mailbox_id_fkey", child, parent, ["mailbox_id"], ["id"],
                                  ondelete="CASCADE")


def _rebuild(table: str, upgrading: bool) -> None:
    """SQLite cannot change a key in place: copy the rows into a table with the new shape."""
    bind = op.get_bind()
    found = [c for c in sa.inspect(bind).get_columns(table) if c["name"] not in ("id", "uuid")]
    names = ", ".join(c["name"] for c in found)
    old = f"{table}_old"
    op.rename_table(table, old)
    key = ([sa.Column("id", sa.Integer(), nullable=False, autoincrement=True),
            sa.Column("uuid", sa.Text(), nullable=False)] if upgrading else [sa.Column("id", sa.Text(), nullable=False)])
    rest = [sa.Column(c["name"], c["type"], nullable=c["nullable"]) for c in found]
    constraints: list = [sa.PrimaryKeyConstraint("id", name=f"pk_{table}")]
    if upgrading:
        constraints.append(sa.UniqueConstraint("uuid", name=f"uq_{table}_uuid"))
    if table == "pipeline_result":
        constraints.append(sa.UniqueConstraint("mailbox_id", "message_id", name="uq_pipeline_result_message"))
    if table == "staff":
        constraints.append(sa.UniqueConstraint("username", name="uq_staff_username"))
    if table in ("filter_rule", "pipeline_result"):
        constraints.append(sa.ForeignKeyConstraint(["mailbox_id"], ["mailbox.uuid" if upgrading else "mailbox.id"],
                                                   ondelete="CASCADE"))
    op.create_table(table, *key, *rest, *constraints)
    if upgrading:
        op.execute(f"INSERT INTO {table} (uuid, {names}) SELECT id, {names} FROM {old} ORDER BY created_at, id")
    else:
        op.execute(f"INSERT INTO {table} (id, {names}) SELECT uuid, {names} FROM {old} ORDER BY id")
    op.drop_table(old)
    if table in ("filter_rule", "pipeline_result"):
        op.create_index(f"ix_{table}_mailbox_id", table, ["mailbox_id"])
    if table == "mailbox":
        op.create_index("ix_mailbox_owner_username", table, ["owner_username"])


def _sqlite(upgrading: bool) -> None:
    # Without this, renaming a table also rewrites the other tables' references to it.
    op.execute("PRAGMA legacy_alter_table=ON")
    for table in TABLES:
        _rebuild(table, upgrading)
    op.execute("PRAGMA legacy_alter_table=OFF")


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        _postgres_up()
    else:
        _sqlite(True)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        _postgres_down()
    else:
        _sqlite(False)
