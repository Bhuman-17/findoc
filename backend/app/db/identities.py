"""Safe additive identity mapping; legacy owner strings are never reassigned."""
import uuid
from sqlalchemy import Boolean,String,select
from sqlalchemy.orm import Mapped,mapped_column
from app.db.base import Base


class WorkspaceIdentity(Base):
    __tablename__='findoc_workspace_identities'
    id:Mapped[str]=mapped_column(String(36),primary_key=True)
    auth_subject:Mapped[str]=mapped_column(String(255),unique=True,index=True)
    active:Mapped[bool]=mapped_column(Boolean,default=True)


def verified_identity(subject):
    from app.db.session import SessionLocal
    from sqlalchemy.dialects.postgresql import insert
    with SessionLocal() as db:
        row=db.scalar(select(WorkspaceIdentity).where(WorkspaceIdentity.auth_subject==subject))
        if row is None:
            values={'id':str(uuid.uuid4()),'auth_subject':subject,'active':True}
            db.execute(insert(WorkspaceIdentity).values(**values).on_conflict_do_nothing(index_elements=['auth_subject']))
            db.commit()
            row=db.scalar(select(WorkspaceIdentity).where(WorkspaceIdentity.auth_subject==subject))
        if row is None or not row.active:raise PermissionError('Workspace identity is inactive')
        return row.id
