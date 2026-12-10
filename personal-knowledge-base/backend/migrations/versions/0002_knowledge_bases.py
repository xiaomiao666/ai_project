"""Add selectable knowledge libraries."""

import sqlalchemy as sa
from alembic import op

revision = "0002_knowledge_bases"
down_revision = "0001_document_library"
branch_labels = None
depends_on = None

DEFAULT_LIBRARY_ID = "00000000-0000-4000-8000-000000000001"


def upgrade() -> None:
    op.create_table(
        "knowledge_bases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("name", name="uq_knowledge_bases_name"),
    )
    knowledge_bases = sa.table(
        "knowledge_bases",
        sa.column("id", sa.String(36)),
        sa.column("name", sa.String(80)),
        sa.column("description", sa.String(255)),
    )
    op.bulk_insert(
        knowledge_bases,
        [
            {
                "id": DEFAULT_LIBRARY_ID,
                "name": "个人知识库",
                "description": "未分类文档的默认知识库。",
            },
            {
                "id": "00000000-0000-4000-8000-000000000002",
                "name": "医学问答",
                "description": "医学资料与学习笔记。",
            },
            {
                "id": "00000000-0000-4000-8000-000000000003",
                "name": "电商问答",
                "description": "电商业务资料与经验。",
            },
            {
                "id": "00000000-0000-4000-8000-000000000004",
                "name": "Agent 开发项目经历沉淀问答",
                "description": "Agent 开发项目、复盘与技术经验。",
            },
        ],
    )
    op.add_column("documents", sa.Column("knowledge_base_id", sa.String(36), nullable=True))
    op.create_index("ix_documents_knowledge_base_id", "documents", ["knowledge_base_id"])
    op.create_foreign_key(
        "fk_documents_knowledge_base_id",
        "documents",
        "knowledge_bases",
        ["knowledge_base_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.execute(
        sa.text("UPDATE documents SET knowledge_base_id = :library_id WHERE knowledge_base_id IS NULL")
        .bindparams(library_id=DEFAULT_LIBRARY_ID)
    )
    op.alter_column(
        "documents",
        "knowledge_base_id",
        existing_type=sa.String(36),
        nullable=False,
    )


def downgrade() -> None:
    op.drop_constraint("fk_documents_knowledge_base_id", "documents", type_="foreignkey")
    op.drop_index("ix_documents_knowledge_base_id", table_name="documents")
    op.drop_column("documents", "knowledge_base_id")
    op.drop_table("knowledge_bases")
