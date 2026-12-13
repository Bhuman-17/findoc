from __future__ import annotations

import uuid
from datetime import datetime, timezone
from sqlalchemy import select

from app.db.models import Conversation, Message
from app.db.session import SessionLocal


class ConversationService:
    def create(self, user_sub: str, title: str | None = None, company_name: str = "TechVision Corporation") -> Conversation:
        uid = uuid.uuid4().hex
        with SessionLocal() as db:
            row = Conversation(conversation_uid=uid, user_sub=user_sub, title=title or "New financial analysis", company_name=company_name)
            db.add(row); db.commit(); db.refresh(row); db.expunge(row)
            return row

    def get_or_create(self, user_sub: str, uid: str | None, company_name: str) -> Conversation:
        if uid:
            with SessionLocal() as db:
                row = db.scalar(select(Conversation).where(Conversation.conversation_uid == uid, Conversation.user_sub == user_sub))
                if row:
                    db.expunge(row); return row
        return self.create(user_sub, company_name=company_name)

    def add_message(self, conversation_uid: str, role: str, content: str, route: str | None = None, payload: dict | None = None) -> None:
        with SessionLocal() as db:
            conv = db.scalar(select(Conversation).where(Conversation.conversation_uid == conversation_uid))
            if not conv: return
            if role == "assistant":
                payload = self._with_chat_state(db, conv.id, payload, route)
            db.add(Message(conversation_id=conv.id, role=role, content=content, route=route, payload=payload))
            conv.updated_at = datetime.now(timezone.utc)
            if role == "user" and conv.title == "New financial analysis":
                conv.title = content[:70] + ("…" if len(content) > 70 else "")
            db.commit()
            owner = conv.user_sub
        if role == "assistant":
            self._checkpoint(owner, conversation_uid, content, route, payload)

    @staticmethod
    def _checkpoint(owner: str, conversation_uid: str, content: str, route: str | None, payload: dict | None) -> None:
        """v1.1 M-01: one LangGraph memory step per answer, saved as an owner-scoped Postgres checkpoint (safe-off)."""
        try:
            from app.chat import checkpoint
            audit = (payload or {}).get("audit") or {} if isinstance(payload, dict) else {}
            question = str(audit.get("original_query") or (payload or {}).get("_question") or "")
            subject = str((audit.get("conversation_context") or {}).get("subject") or "")
            if not question:
                with SessionLocal() as db:
                    conv = db.scalar(select(Conversation).where(Conversation.conversation_uid == conversation_uid))
                    last = db.scalar(select(Message).where(Message.conversation_id == conv.id, Message.role == "user")
                                     .order_by(Message.id.desc()).limit(1)) if conv else None
                    question = last.content if last else ""
            result = checkpoint.record_turn(owner, conversation_uid, question, content or "", route=route or "", subject=subject,
                                            sessions=SessionLocal)   # same database session factory as the messages
            if isinstance(audit, dict):
                audit.setdefault("memory_checkpoint", result)
        except Exception:
            pass

    @staticmethod
    def _with_chat_state(db, conversation_pk: int, payload: dict | None, route: str | None) -> dict:
        """Every assistant answer carries the chat's memory (subjects, period, tool, numbers, summary),
        built from the previous state and the question it answers. Memory never blocks saving."""
        payload = dict(payload) if isinstance(payload, dict) else {}
        try:
            from app.chat import memory
            recent = list(db.scalars(select(Message).where(Message.conversation_id == conversation_pk)
                                     .order_by(Message.id.desc()).limit(40)).all())
            question = next((m.content for m in recent if m.role == "user"), "")
            prev = next((m.payload["chat_state"] for m in recent if m.role == "assistant" and isinstance(m.payload, dict)
                         and isinstance(m.payload.get("chat_state"), dict)), {})
            payload["chat_state"] = memory.next_state(prev, question, payload, route)
        except Exception:
            pass
        return payload

    def rename(self, user_sub: str, uid: str, title: str) -> bool:
        with SessionLocal() as db:
            conv=db.scalar(select(Conversation).where(Conversation.conversation_uid==uid,Conversation.user_sub==user_sub))
            if conv is None:return False
            conv.title=title.strip();conv.updated_at=datetime.now(timezone.utc);db.commit()
            return True

    def save_report(self, user_sub: str, title: str, report: dict, document_ids: list[str]) -> str:
        """Persist a generated report/exchange atomically in the existing owned history."""
        uid=uuid.uuid4().hex
        payload={'route':'HYBRID','answer':report['conclusion'],'financial_report':report,
            'conversation_id':uid,'citations':[],'evidence':[],'audit':{
                'scope_mode':'CURRENT','document_scope':document_ids,'research_kind':'saved-local-analytics',
                'route_reason':'Explicit saved local calculation; public context is not inferred.',
                'trace_id':report['skill_results'][0]['trace_id'] if report['skill_results'] else ''}}
        with SessionLocal() as db:
            conv=Conversation(conversation_uid=uid,user_sub=user_sub,title=title[:70],company_name='User financial research')
            db.add(conv);db.flush()
            db.add_all([Message(conversation_id=conv.id,role='user',content=title),
                Message(conversation_id=conv.id,role='assistant',content=report['conclusion'],route='HYBRID',payload=payload)])
            db.commit()
        return uid

    def history(self, conversation_uid: str, limit: int = 8) -> list[dict]:
        with SessionLocal() as db:
            conv = db.scalar(select(Conversation).where(Conversation.conversation_uid == conversation_uid))
            if not conv: return []
            rows = list(db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()).limit(limit)).all())
            return [{"role": r.role, "content": r.content, "route": r.route, "payload": r.payload} for r in reversed(rows)]

    def list(self, user_sub: str) -> list[dict]:
        with SessionLocal() as db:
            rows = list(db.scalars(select(Conversation).where(Conversation.user_sub == user_sub).order_by(Conversation.updated_at.desc())).all())
            return [{"conversation_id": r.conversation_uid, "title": r.title, "company_name": r.company_name, "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat()} for r in rows]

    def messages(self, user_sub: str, uid: str) -> dict | None:
        with SessionLocal() as db:
            conv = db.scalar(select(Conversation).where(Conversation.conversation_uid == uid, Conversation.user_sub == user_sub))
            if not conv: return None
            msgs = list(db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all())
            from copy import deepcopy
            from app.services.financial_insights import report_insights
            messages=[]
            for m in msgs:
                payload=deepcopy(m.payload)
                if isinstance(payload,dict) and isinstance(payload.get('financial_report'),dict):
                    report=payload['financial_report']
                    if not report.get('analyst_observations'):
                        insights=report_insights(report)
                        if insights:report['analyst_observations']=insights
                messages.append({'role':m.role,'content':m.content,'route':m.route,'payload':payload,'created_at':m.created_at.isoformat()})
            return {'conversation_id':uid,'title':conv.title,'messages':messages}

    def delete(self, user_sub: str, uid: str) -> bool:
        with SessionLocal() as db:
            conv = db.scalar(select(Conversation).where(Conversation.conversation_uid == uid, Conversation.user_sub == user_sub))
            if not conv: return False
            db.delete(conv); db.commit(); return True


conversation_service = ConversationService()
