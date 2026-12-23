"""Puts what the library wrote before a general reply.

The chatbot has a general reply for many services: "Mình chưa có thông tin về việc bán sách cũ". Once staff publish an entry for that very
question, readers must get the entry. A general reply that does answer, such as the opening hours, gives way only to an entry the library
has confirmed. A question worded in another way gets the entry too when nothing else answers it, and the reply says how it was understood.
"""
import logging
from functools import lru_cache

from . import nearest_question
from .faq_replies import reviewed_reply
from .knowledge import published_rows
from .rag_service import normalize
from .reader_help import reviewed_word_for_word
from .service_questions import phrases

logger = logging.getLogger(__name__)
MANY_CLOSE = 'Có nhiều nội dung có thể liên quan.'
_REFUSED = 'Mình không thể'  # other readers' data, passwords and orders to the AI are refused whatever an entry says
_NOT_OURS = 'Mình chỉ hỗ trợ việc của thư viện'  # timetables, marks, tuition: only an entry written in those words replaces it
_NEEDS_CONFIRMING = ('fees', 'policy', 'hours')
# Measured on 56 other ways to ask 14 entries and 50 questions about something else.
_CLOSE, _AHEAD = 0.75, 0.2  # by meaning and words
_CLOSE_ALONE, _AHEAD_ALONE = 0.7, 0.25  # when no question of the phrasebook is nearer
_CLOSE_SAME_SERVICE, _AHEAD_SAME_SERVICE = 0.6, 0.05  # when both are closest to the same question of the phrasebook
_CLOSE_WORDS = 0.58  # by shared words alone, without the embedding model


def _in_use(reply, row, rows):
    """Whether the reply already reads this entry, or cites it while asking readers to confirm a rule nobody has verified yet."""
    if row['answer'][:80] in reply['answer']:
        return True
    return row['status'] != 'verified' and any(ref.get('url') == row['source_url'] for ref in reply.get('sources') or ()) and not any(
        other['source_url'] == row['source_url'] for other in rows if other['id'] != row['id'])


def _checked(row):
    return row['status'] == 'verified' or row['status'] == 'reviewed_public' and row['category'] not in _NEEDS_CONFIRMING


def _may_give_way(reply):
    """A reader's own loans, a step to confirm and a refusal always stand."""
    return not (reply.get('circulation_action') or reply.get('mode') == 'circulation' and reply['status'] != 'not_found' or reply['answer'].startswith(_REFUSED))


def as_written(state, message, reply):
    """The entry asked for in its own words, when it should be read instead of `reply`. None leaves the reply as it is."""
    if not _may_give_way(reply):
        return None
    rows = published_rows(state.db)
    asked = reviewed_word_for_word(' '.join(message.split()), rows)
    # An entry still to be confirmed says so itself, which helps more than "Mình chưa tìm thấy".
    found = [row for row in asked if _checked(row)] or (
        [row for row in asked if row['category'] not in _NEEDS_CONFIRMING] if _lacks_an_answer(reply) else [])
    # Books that only share words with the question are no answer to it.
    answers = reply['status'] == 'answered' and not reply.get('unsure') and not reply.get('books')
    found = [row for row in found if row['status'] == 'verified'] or ([] if answers else found)
    if not found or len(found) > 3 or any(_in_use(reply, row, rows) for row in found):
        return None
    return reviewed_reply(found)


def _wordings(row):
    return (row['question'], *row['aliases'])


def _closeness(state, message, row):
    scored = nearest_question.entry_score(state, message, _wordings(row))
    return scored if scored is not None else max(nearest_question._words_alike(message, wording) for wording in _wordings(row))


def _service(state, text):
    near = nearest_question.nearest(state, text, limit=1)
    return near[0] if near and near[0].question and near[0].score >= nearest_question._CLOSE else None


def _lacks_an_answer(reply):
    if reply.get('books') or not _may_give_way(reply) or reply['answer'].startswith(_NOT_OURS):
        return False
    # A rule nobody has confirmed yet is still an answer. Only "Mình chưa có thông tin…" leaves the reader without one.
    unknown = reply['status'] == 'not_found' or reply['status'] == 'needs_confirmation' and reply['answer'].lstrip('*').startswith('Mình chưa')
    return bool(reply.get('unsure')) or unknown or any(choose in reply['answer'] for choose in (MANY_CLOSE, nearest_question.NOT_SURE_WHICH))


@lru_cache(maxsize=1)
def _known_questions():
    return frozenset(normalize(question) for _, question in phrases() if question)


def close_to(state, message, reply):
    """The entry that answers a question worded in another way, when `reply` has no answer. None when no entry stands out."""
    if not _lacks_an_answer(reply) or not 2 <= len(message.split()) <= 30 or len(message) > 200:
        return None
    rows = [row for row in published_rows(state.db) if _checked(row)]
    scored = sorted(((_closeness(state, message, row), row['id'], row) for row in rows), key=lambda item: (-item[0], item[1]))
    if not scored:
        return None
    best, _, row = scored[0]
    if normalize(row['question']) in _known_questions():
        return None  # the phrasebook already weighed this question
    ahead = best - (scored[1][0] if len(scored) > 1 else 0)
    if nearest_question.ready(state):
        asked = _service(state, message)
        rival = asked.score if asked else 0
        sure = best >= _CLOSE and ahead >= _AHEAD and best >= rival - _AHEAD or best >= max(_CLOSE_ALONE, rival) and ahead >= _AHEAD_ALONE
        if not sure and best >= _CLOSE_SAME_SERVICE and ahead >= _AHEAD_SAME_SERVICE and asked:
            written = _service(state, row['question'])
            sure = written is not None and written.question == asked.question
    else:
        # "Tác giả là ai?" shares half its words with the guide on searching by author.
        sure = best >= _CLOSE_WORDS and ahead >= _AHEAD and len(message.split()) >= 5
    if not sure or _in_use(reply, row, rows):
        return None
    found = reviewed_reply([row])
    return {**found, 'answer': f'{nearest_question.UNDERSTOOD}**{row["question"]}**\n\n{found["answer"]}'}


def prepare_when_ready(state):
    """Startup work: read the phrasebook and the entries once, so the first reader does not wait for it."""
    nearest_question.prepare_when_ready(state)
    try:
        for row in published_rows(state.db):
            if _checked(row):
                nearest_question.entry_score(state, row['question'], _wordings(row))
    except Exception as exc:  # noqa: BLE001 - the first reader's question reads them instead
        logger.warning('Entry vectors failed: %s', type(exc).__name__)
