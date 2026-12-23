"""Finds the library question a message is closest to.

`worded_as` reads the phrasebook word for word. `nearest` compares meaning and shared words with every wording in it. Meaning alone picks
the right question first only about a third of the time, so a message is answered through it only when the two are worded alike.
Otherwise the closest questions are offered for the reader to choose.
"""
import logging
import re
import threading
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import pairwise
from math import log, sqrt
from typing import NamedTuple

from .core_subject import searches_left
from .everyday import _core
from .rag_service import normalize
from .service_questions import phrases

logger = logging.getLogger(__name__)
_WORD = re.compile(r'\w+')
_LIGHT = frozenset('em mình tôi bạn thì là có không ạ cho của và ở trong thư viện được bị ra vào này đó nào gì sao thế một cái những các với à mà nên'.split())  # noqa: SIM905
_LIGHT_FOLDED = frozenset(normalize(word) for word in _LIGHT)
_WORDS_WEIGH = 0.5
_ALIKE = 0.93  # cosine from which two short questions say the same thing
_CLEAR = 0.8  # with _AHEAD of the next question, the first one is right about four times in five
_AHEAD = 0.25
_CLOSE = 0.6
_FAR = 0.45
_UNRELATED = 0.35
_OUTSIDE = 0.75
_SURE_ENTRY = 0.7  # a guide entry this close answers, whatever the phrasebook holds
_BEATS = 0.1
_WORDS_ONLY = 1.35  # brings the score from shared words alone to the scale used with vectors
_FEW_WORDS = 0.34  # shared with a guide entry, when the message asks for books
_BATCH = 16
_lock = threading.Lock()


UNDERSTOOD = 'Mình hiểu bạn muốn hỏi: '
NOT_SURE_WHICH = ('Mình chưa chắc bạn cần việc nào. Có phải bạn muốn hỏi một trong các câu bên dưới? '
                  'Nếu không, bạn viết lại trong một câu ngắn, kèm tên sách hoặc dịch vụ cần hỏi nhé.')


class Near(NamedTuple):
    question: str | None  # None: an everyday remark no service answers
    score: float
    alike: float


def _accents(text):
    return [word for word in _WORD.findall(unicodedata.normalize('NFC', text).lower()) if not word.isascii()]


@lru_cache(maxsize=1)
def _wordings():
    held = {}
    for text, question in phrases():
        if question:
            held.setdefault(normalize(text), (text, question))
    return held


def worded_as(text):
    """The question whose wording this is, or None. Accents that were typed must agree, so "bận" is not read as "bẩn"."""
    if len(text) > 120 or '\n' in text.strip() or '://' in text or re.search(r'["“”«»]', text):
        return None
    folded = normalize(text)
    core = _core(folded)
    # "Mượn" alone asks how to borrow; "mượn luôn" asks to borrow something.
    wording, question = _wordings().get(folded) or (_wordings().get(core) if ' ' in core else None) or (None, None)
    if not question or normalize(question) == folded:
        return None
    spelled = defaultdict(set)
    for word in _WORD.findall(unicodedata.normalize('NFC', wording).lower()):
        spelled[normalize(word)].add(_toneless_place(word))
    return question if all(_toneless_place(word) in spelled[normalize(word)] for word in _accents(text) if normalize(word) in spelled) else None


def is_remark(text):
    """Whether this is, word for word, an everyday remark outside the library."""
    folded = _core(normalize(text))
    return any(question is None and _core(normalize(wording)) == folded and set(_accents(text)) <= set(_accents(wording)) for wording, question in phrases())


def ready(state):
    """Whether meaning can be compared, not only shared words."""
    return _prepared(state) is not None


def _toneless_place(word):
    """ "Hủy" and "huỷ" are one word: the marks count, not the letter that carries the tone."""
    return ''.join(sorted(unicodedata.normalize('NFD', word)))


def _tokens(text, folded):
    words = _WORD.findall(normalize(text) if folded else unicodedata.normalize('NFC', text).lower())
    light = _LIGHT_FOLDED if folded else _LIGHT
    return ([word for word in words if word not in light] or words) + [f'{first} {second}' for first, second in pairwise(words)]


@lru_cache(maxsize=2)
def _word_index(folded):
    texts = [set(_tokens(text, folded)) for text, _ in phrases()]
    common = Counter(token for tokens in texts for token in tokens)
    holders = defaultdict(list)
    for place, tokens in enumerate(texts):
        weights = {token: _weight(token, common, len(texts)) for token in tokens}
        length = sqrt(sum(weight * weight for weight in weights.values()))
        for token, weight in weights.items():
            holders[token].append((place, weight / length))
    return holders, common, len(texts)


def _weight(token, common, count):
    return log((count + 1) / (common[token] + 0.5)) * (0.6 if ' ' in token else 1)


def _shared_words(text):
    """How alike each wording is by its words, 0 to 1."""
    folded = text.isascii()
    holders, common, count = _word_index(folded)
    weights = {token: _weight(token, common, count) for token in set(_tokens(text, folded))}
    length = sqrt(sum(weight * weight for weight in weights.values())) or 1
    shared = [0.0] * count
    for token, weight in weights.items():
        for place, held in holders.get(token, ()):
            shared[place] += weight * held / length
    return shared


@lru_cache(maxsize=1)
def _wording_habits():
    """How often each word, and each word after another, stands in the phrasebook, and the words behind each folded form."""
    alone, after, spelled = Counter(), Counter(), defaultdict(set)
    for text, _ in phrases():
        words = ['', *_WORD.findall(unicodedata.normalize('NFC', text).lower()), '']
        alone.update(words)
        after.update(pairwise(words))
        for word in words[1:-1]:
            spelled[normalize(word)].add(word)
    return alone, after, spelled


@lru_cache(maxsize=2048)
def with_accents(text):
    """ "The lam mat bao lau" as the phrasebook would write it: "thẻ làm mất bao lâu". Words it does not hold stay as typed.

    Only the comparison of meaning reads this. The model places a sentence without accents far from the same one with them.
    """
    alone, after, spelled = _wording_habits()
    paths = {'': (0.0, ())}
    for typed in [*_WORD.findall(text.lower()), None]:
        forms = [''] if typed is None else spelled.get(typed) or [typed]
        reached = {}
        for form in forms:
            rare = 0.02 * max(alone[form], 0.1) / len(phrases()) + 1e-7
            reached[form] = max((score + log(0.9 * after[before, form] / max(alone[before], 1) + rare), (*path, form)) for before, (score, path) in paths.items())
        paths = reached
    return ' '.join(paths[''][1][:-1])


def _model(state):
    vectors = getattr(state, 'vectors', None)
    return None if vectors is None or getattr(state.settings, 'testing', False) else getattr(vectors, 'model', None)


def prepare(state):
    """Embed the phrasebook once for the model in use. Returns None until both are there."""
    import numpy as np

    model = _model(state)
    if model is None:
        return None
    held = getattr(state, 'phrase_vectors', None)
    if held is not None and held[0] is model:
        return held[1:]
    with _lock:
        held = getattr(state, 'phrase_vectors', None)
        if held is None or held[0] is not model:
            texts = [text for text, _ in phrases()]
            rows = [vector for start in range(0, len(texts), _BATCH) for vector in model.query_embed(texts[start:start + _BATCH])]
            meanings = np.asarray(rows, dtype='float32')
            meanings /= np.linalg.norm(meanings, axis=1, keepdims=True)
            # Every library question points much the same way. What sets them apart is the distance from that middle.
            middle = meanings.mean(axis=0)
            apart = meanings - middle
            apart /= np.linalg.norm(apart, axis=1, keepdims=True)
            state.phrase_vectors = held = (model, meanings, apart, middle)
    return held[1:]


def _prepared(state):
    """The phrase vectors if they are ready. The first ask starts the work and does not wait for it."""
    held = getattr(state, 'phrase_vectors', None)
    model = _model(state)
    if model is None:
        return None
    if held is not None and held[0] is model:
        return held[1:]
    if not _lock.locked():
        threading.Thread(target=_prepare_quietly, args=(state,), name='phrasebook', daemon=True).start()
    return None


def _prepare_quietly(state):
    try:
        prepare(state)
    except Exception as exc:  # noqa: BLE001 - shared words still work without the vectors
        logger.warning('Phrasebook vectors failed: %s', type(exc).__name__)


def prepare_when_ready(state, seconds=600):
    """Startup work: wait for the embedding model, then embed the phrasebook."""
    for _ in range(seconds // 2):
        if _model(state) is not None:
            _prepare_quietly(state)
            return
        if state.vectors.closing.wait(2):
            return


def _meaning(state, text):
    import numpy as np

    vector = np.asarray(state.vectors.query_vector(with_accents(text) if text.isascii() else text), dtype='float32')
    return vector / (np.linalg.norm(vector) or 1)


def nearest(state, text, limit=4):
    """The closest questions, best first. A question counts by its best wording and by how many others agree."""
    if not _WORD.search(text) or len(text) > 200:
        return []
    shared = _shared_words(text)
    ready = _prepared(state)
    if ready is None:
        scores, alike = [_WORDS_ONLY * share for share in shared], shared
    else:
        import numpy as np

        meanings, apart, middle = ready
        vector = _meaning(state, text)
        away = vector - middle
        away /= np.linalg.norm(away) or 1
        alike = (meanings @ vector).tolist()
        scores = [near + _WORDS_WEIGH * share for near, share in zip((apart @ away).tolist(), shared, strict=True)]
    held = defaultdict(list)
    for place, (_, question) in enumerate(phrases()):
        held[question].append((scores[place], alike[place]))
    found = []
    for question, wordings in held.items():
        best = sorted((score for score, _ in wordings), reverse=True)[:3]
        found.append(Near(question, 0.7 * best[0] + 0.3 * sum(best) / len(best), max(near for _, near in wordings)))
    return sorted(found, key=lambda near: -near.score)[:limit]


def same_question(near):
    """The question the message asks in almost the same words, or None."""
    if not near or near[0].question is None or near[0].alike < _ALIKE:
        return None
    return near[0].question


def clear_question(near):
    """The question that stands well ahead of the others. Say which one was understood when answering it."""
    if len(near) < 2 or near[0].question is None or near[0].score < _CLEAR or near[0].score < near[1].score + _AHEAD:
        return None
    return near[0].question


def understood(reply, question, near=()):
    """The reply to `question`, opened with what was understood and followed by the other close questions."""
    others = [other for other in choices(near, limit=4) if other != question][:2]
    return {**reply, 'answer': f'{UNDERSTOOD}**{question}**\n\n{reply["answer"]}',
            'suggestions': list(dict.fromkeys([*others, *(reply.get('suggestions') or [])]))[:4]}


def choices(near, floor=_CLOSE, limit=3):
    """Questions worth offering. None when the message is closest to a remark outside the library."""
    if not near or near[0].question is None or near[0].score < floor:
        return []
    return [found.question for found in near if found.question and found.score >= max(0.45, near[0].score - 0.45)][:limit]


def outside(near):
    """Whether the message is closest to an everyday remark no service answers."""
    return bool(near) and near[0].question is None and near[0].score >= _OUTSIDE and near[0].score >= near[1].score + 0.05


@lru_cache(maxsize=512)
def _apart(model, wordings, middle):
    """The meanings of a guide entry's wordings, placed like those of the phrasebook. `middle` is the phrasebook's, as bytes."""
    import numpy as np

    rows = np.asarray(list(model.query_embed(list(wordings))), dtype='float32')
    rows /= np.linalg.norm(rows, axis=1, keepdims=True)
    rows -= np.frombuffer(middle, dtype='float32')
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def _words_alike(text, wording):
    """Shared words of two texts, weighed like those of the phrasebook."""
    folded = text.isascii() or wording.isascii()
    _, common, count = _word_index(folded)
    one, other = ({token: _weight(token, common, count) for token in set(_tokens(each, folded))} for each in (text, wording))
    shared = sum(weight * other[token] for token, weight in one.items() if token in other)
    return shared / (sqrt(sum(weight * weight for weight in one.values())) * sqrt(sum(weight * weight for weight in other.values())) or 1)


def entry_score(state, text, wordings):
    """How close a guide entry is, on the scale of `nearest`, or None without the vectors."""
    import numpy as np

    held = _prepared(state)
    if held is None:
        return None
    middle = held[2]
    away = _meaning(state, text) - middle
    away /= np.linalg.norm(away) or 1
    meanings = (_apart(_model(state), tuple(wordings), middle.tobytes()) @ away).tolist()
    best = sorted((meaning + _WORDS_WEIGH * _words_alike(text, wording) for meaning, wording in zip(meanings, wordings, strict=True)), reverse=True)[:3]
    return 0.7 * best[0] + 0.3 * sum(best) / len(best)


def off_the_mark(state, text, answered, near):
    """Whether the guide entry about to answer is far from the message while the phrasebook is close."""
    if same_question(near):
        return False
    if _prepared(state) is None:
        # Without the vectors only the words can tell. A short request for books that shares next to none with the entry is not about it.
        if len(text.split()) > 16 or not searches_left(text) or clear_question(near) or near and near[0].score >= _CLOSE:
            return False
        return max(_words_alike(text, wording) for wording in answered) < _FEW_WORDS
    if not near:
        return False
    offered = choices(near)
    if offered and near[0].question not in answered:
        scored = entry_score(state, text, answered)
        if scored < _SURE_ENTRY and near[0].score >= scored + _BEATS:
            return True
    meant = _meaning(state, text)
    alike = max(float(meant @ _meaning(state, wording)) for wording in answered)
    return alike < min(_FAR, near[0].alike - 0.1) if offered else alike < _UNRELATED
