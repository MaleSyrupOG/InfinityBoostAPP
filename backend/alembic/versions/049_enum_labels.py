"""Align the original lowercase PostgreSQL labels with ORM enum member names.

Only the types using SQLAlchemy's member-name representation are in scope.
PostgreSQL renames preserve rows, enum sort order, indexes and defaults.
"""
from alembic import op
from sqlalchemy import text

revision = "049_enum_labels"
down_revision = "048_add_missing_idx"
branch_labels = None
depends_on = None

NAME_ENUMS = (
    "affiliatetier", "optiontype", "orderstatus", "faction", "region", "booststep",
    "assemblystatus", "boosterrole", "orderboosterstatus", "transactiontype",
    "paymentmethod", "notificationtype", "paymentpreference", "boosterapplicationstatus",
    "shiftstatus", "disputecategory", "disputestatus", "disputeresolution",
    "slabreachstatus", "webhookdeliverystatus", "paymentstatus",
)


def _rename_labels(uppercase):
    connection = op.get_bind()
    for name in NAME_ENUMS:
        labels = connection.execute(text("""
            SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid
            WHERE t.typnamespace = 'public'::regnamespace AND t.typname = :name
        """), {"name": name}).scalars().all()
        targets = [label.upper() if uppercase else label.lower() for label in labels]
        if len(set(targets)) != len(labels):
            raise RuntimeError(f"Ambiguous labels in {name}. Reconcile before migrating.")
        for label, target in zip(labels, targets):
            if label == target:
                continue
            ddl = connection.scalar(text("""
                SELECT format('ALTER TYPE public.%I RENAME VALUE %L TO %L',
                              CAST(:name AS text), CAST(:source AS text), CAST(:target AS text))
            """), {"name": name, "source": label, "target": target})
            connection.exec_driver_sql(ddl)


def upgrade():
    _rename_labels(True)


def downgrade():
    _rename_labels(False)
