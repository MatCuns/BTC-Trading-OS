"""Append-only intelligence records and per-source health."""

from alembic import op

from btc_os.intel.store import metadata

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS intel")
    metadata.create_all(op.get_bind())
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'btc_app') THEN
                GRANT USAGE ON SCHEMA intel TO btc_app;
                GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA intel TO btc_app;
                GRANT UPDATE ON intel.source_health TO btc_app;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade disabled: keep the schema or use an isolated restore")
