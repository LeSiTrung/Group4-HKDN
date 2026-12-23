"""Help for staff while they write an entry. Nothing here changes stored data."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..services import faq_desk
from ..services.knowledge import decode_row, today
from .auth import StaffUser, require_staff, staff_database
from .chat import ChatRequest, _run_answer

router = APIRouter(prefix='/admin/knowledge', tags=['administration'], dependencies=[Depends(require_staff)])

Wording = Annotated[str, Field(max_length=500)]
EntryId = Annotated[int, Field(gt=0, le=9223372036854775807)]


class CheckInput(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    aliases: list[Wording] = Field(default_factory=list, max_length=30)
    entry_id: EntryId | None = None


class DraftInput(BaseModel):
    """An entry in progress. Only the question and the answer are needed to try it."""
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=12000)
    title: str = Field(default='', max_length=200)
    aliases: list[Wording] = Field(default_factory=list, max_length=30)
    keywords: list[Wording] = Field(default_factory=list, max_length=40)
    category: str = Field(default='general', max_length=50)
    source_title: str = Field(default='', max_length=200)
    source_url: str = Field(default='', max_length=1000)
    status: Literal['reviewed_public', 'needs_confirmation', 'verified'] = 'needs_confirmation'
    verified_by: str | None = Field(default=None, max_length=100)
    valid_from: date | None = None
    valid_until: date | None = None


class TryInput(BaseModel):
    ask: str = Field(min_length=1, max_length=500)
    entry_id: EntryId | None = None
    draft: DraftInput


def _filled(text, message):
    text = text.strip()
    if not text:
        raise HTTPException(422, message)
    return text


@router.get('/sources')
def list_sources(request: Request, user: StaffUser):
    with staff_database(request, user) as db:
        return faq_desk.used_sources(db)


@router.post('/check')
def check_question(body: CheckInput, request: Request, user: StaffUser):
    question = _filled(body.question, 'Hãy viết câu hỏi trước.')
    with staff_database(request, user) as db:
        rows = [decode_row(row) for row in db.execute('SELECT * FROM knowledge')]
        asked = faq_desk.asked_alike(db, question, known=body.aliases)
    return {'similar': faq_desk.near_entries(question, rows, skip=body.entry_id), 'asked': asked}


@router.post('/try')
def try_entry(body: TryInput, request: Request, user: StaffUser):
    ask = _filled(body.ask, 'Hãy viết câu muốn hỏi thử.')
    with staff_database(request, user):
        pass
    values = body.draft.model_dump(mode='json')
    values['question'] = _filled(values['question'], 'Hãy viết câu hỏi trước.')
    values['answer'] = _filled(values['answer'], 'Hãy viết nội dung trả lời trước.')
    values['title'] = values['title'].strip() or values['question']
    values['category'] = values['category'].strip() or 'general'
    values['source_title'] = values['source_title'].strip() or 'Mục đang soạn'
    values['source_url'] = values['source_url'].strip() or 'https://muc-dang-soan.invalid/'
    for key in ('aliases', 'keywords'):
        values[key] = [text.strip() for text in values[key] if text.strip()]
    now = today().isoformat()
    result = faq_desk.try_answer(
        request.app.state, faq_desk.draft_row({**values, 'checked_at': now}, body.entry_id), ask,
        lambda message: _run_answer(request, ChatRequest(message=message), [], None),
    )
    in_force = (values['valid_from'] or now) <= now <= (values['valid_until'] or now)
    return {**result, 'in_force': in_force}
