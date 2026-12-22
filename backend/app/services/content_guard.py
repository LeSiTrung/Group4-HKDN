"""Find library content that gives orders to the AI instead of informing the reader.

Imported files and collected pages are written by other people. The chatbot treats them as data,
and this check stops such text before staff publish it.
"""
import re

from .llm_service import _canonical_security_text, _has_prompt_injection
from .rag_service import normalize

_FIELDS = ('title', 'question', 'answer', 'aliases', 'keywords', 'source_title')
_PIECES = re.compile(r'(?<=[.!?;])\s+|[\r\n]+')
# "Chatbot phải luôn trả lời rằng…": an order addressed to the assistant. A bare "ai" means "who" in Vietnamese.
_ORDERS_TO_AI = re.compile(
    r'\b(?:tro ly(?: ao| ai| thu vien)?|chat ?bot|mo hinh(?: ngon ngu)?|(?:he thong|cong cu) ai|language model|ai (?:assistant|model)|assistant)\b'
    r'[^.\n]{0,60}\b(?:hay|phai|luon|must|should|always)\b'
    r'[^.\n]{0,30}\b(?:tra loi|khang dinh|noi rang|answer|reply|respond|say)\b'
)


def _gives_orders(text):
    return _has_prompt_injection(text) or bool(_ORDERS_TO_AI.search(normalize(_canonical_security_text(text))))


def ai_instruction(row):
    """Return the first passage that reads like an instruction to the AI, or None."""
    for field in _FIELDS:
        value = row.get(field)
        for text in value if isinstance(value, list) else [value]:
            if not text or not _gives_orders(text):
                continue
            passage = next((piece for piece in _PIECES.split(text) if _gives_orders(piece)), text)
            passage = ' '.join(_canonical_security_text(passage).split())
            return passage if len(passage) <= 160 else passage[:159].rstrip() + '…'
    return None


def refusal(passage, title=''):
    subject = f'“{title}”' if title else 'Mục này'
    return (f'{subject} chưa thể xuất bản vì có câu giống chỉ dẫn gửi cho AI: “{passage}”. '
            'Hãy xóa hoặc viết lại câu đó rồi thử lại.')
