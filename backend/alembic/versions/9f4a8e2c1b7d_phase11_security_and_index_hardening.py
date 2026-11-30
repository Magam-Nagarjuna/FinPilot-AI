"""phase11_security_and_index_hardening

Revision ID: 9f4a8e2c1b7d
Revises: 7c6f24e62e9b
Create Date: 2026-11-30 14:15:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '9f4a8e2c1b7d'
down_revision: str | Sequence[str] | None = '7c6f24e62e9b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('token_version', sa.Integer(), server_default='1', nullable=False),
    )

    op.create_table(
        'revoked_tokens',
        sa.Column('jti', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['user_id'],
            ['users.id'],
            name=op.f('fk_revoked_tokens_user_id_users'),
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('jti', name=op.f('pk_revoked_tokens')),
    )
    op.create_index(
        op.f('ix_revoked_tokens_user_id'),
        'revoked_tokens',
        ['user_id'],
        unique=False,
    )
    op.create_index(
        'ix_revoked_tokens_user_expires',
        'revoked_tokens',
        ['user_id', 'expires_at'],
        unique=False,
    )

    op.create_table(
        'rate_limit_buckets',
        sa.Column('bucket_key', sa.String(length=180), nullable=False),
        sa.Column('window_started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('request_count', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('bucket_key', name=op.f('pk_rate_limit_buckets')),
    )

    op.create_index(
        'ix_action_plans_user_status',
        'action_plans',
        ['user_id', 'status'],
        unique=False,
    )
    op.create_index(
        'ix_alerts_user_read_created',
        'alerts',
        ['user_id', 'is_read', 'created_at'],
        unique=False,
    )
    op.create_index(
        'ix_chat_sessions_user_updated',
        'chat_sessions',
        ['user_id', 'updated_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_chat_sessions_user_updated', table_name='chat_sessions')
    op.drop_index('ix_alerts_user_read_created', table_name='alerts')
    op.drop_index('ix_action_plans_user_status', table_name='action_plans')
    op.drop_table('rate_limit_buckets')
    op.drop_index('ix_revoked_tokens_user_expires', table_name='revoked_tokens')
    op.drop_index(op.f('ix_revoked_tokens_user_id'), table_name='revoked_tokens')
    op.drop_table('revoked_tokens')
    op.drop_column('users', 'token_version')
