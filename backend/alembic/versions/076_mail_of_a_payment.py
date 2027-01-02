"""A payment that came by mail keeps who sent it and when it arrived, so that the same mail is not written down twice.

Going back, the payments stay and that is forgotten.
"""
from alembic import op

revision = "076_mail_of_a_payment"
down_revision = "075_commission_paid_back"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE transactions ADD COLUMN mail_sender VARCHAR(100), ADD COLUMN mail_arrived_at TIMESTAMP")


def downgrade():
    op.execute("ALTER TABLE transactions DROP COLUMN mail_sender, DROP COLUMN mail_arrived_at")
