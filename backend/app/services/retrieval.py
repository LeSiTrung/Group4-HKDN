"""Hybrid retrieval over current library sources; excerpts remain source substrings."""
import hashlib
import itertools
import logging
import math
import os
import re
import threading
import unicodedata
from collections import Counter
from functools import lru_cache

from .catalog import _rrf_float, normalize_catalog
from .faq_bm25 import bm25
from .multi_source import related_guide
from .rag_service import (
    SERVICE_CATEGORIES,
    chunk_text,
    keyword_search,
    normalize,
    sentence_aware_chunks,
    tokens,
)

_SHORT = {'csdl': 'cơ sở dữ liệu', 'sv': 'sinh viên', 'mk': 'mật khẩu', 'tv': 'thư viện',
          'thư viên': 'thư viện', 'thu vienn': 'thư viện', 'opca': 'OPAC', 'tra cúu': 'tra cứu'}
_SHORT_PATTERN = re.compile(r'\b(?:' + '|'.join(map(re.escape, _SHORT)) + r')\b', re.IGNORECASE)

# Match complete support requests only. A title or a second intent must survive.
_OPAC_PASSWORD = re.compile(
    r'(?:(?:how (?:do|can) i|how to|please|i|em|toi|minh) )?'
    r'(?:opac (?:forgot|reset|recover|quen) (?:my )?(?:password|pass|mk)|'
    r'(?:forgot|reset|recover|quen) (?:my )?(?:opac (?:password|pass|mk)|(?:password|pass|mk) (?:on |for )?opac)|'
    r'opac password (?:reset|recovery))'
)
_OPAC_EMPTY = re.compile(
    r'(?:opac (?:search )?(?:returns? |shows? )?(?:no|zero|0) results?|'
    r'no results? (?:found )?(?:on |in |from )?opac)'
)
_EN_HOURS = re.compile(
    r'(?:what (?:are|is) (?:the )?(?:uth )?library (?:opening |service |working )?hours(?: today)?'
    r'|when (?:does|is) (?:the )?(?:uth )?library open(?: today)?'
    r'|(?:uth )?library (?:opening |service )?hours(?: today)?)'
)
_EN_LOCATION = re.compile(
    r'(?:where is (?:the )?(?:uth )?library(?: located)?'
    r'|what is (?:the )?(?:uth )?library (?:address|location)'
    r'|(?:uth )?library (?:address|location))'
)
_EN_OPAC_GUIDE = re.compile(
    r'(?:how (?:do i|can i|to) (?:search|find|look up) (?:books?|materials?|documents?) (?:on|in) opac'
    r'|opac search guide)'
)
_EN_BOOK_SEARCH = re.compile(
    r'(?:please )?(?:find|search(?: for)?|recommend) (?:me )?(?:some )?(?:books?|materials?|textbooks?) '
    r'(?:about|on|for(?: learning)?) ([a-z0-9+#][a-z0-9+# -]{1,80})'
)
_SUPPLEMENT_GENERIC = frozenset({
    'o', 'dau', 'thi', 'sao', 'hoac', 'vay', 'nhi', 'nhe', 'nha', 'a',
    'em', 'cac', 'cung', 'ma', 'roi', 'voi', 'bang', 'phai', 'se',
    'khi', 'truoc', 'sau', 'vao', 'ra', 'tu', 'do', 'cho', 'dich', 'vu',
    'mien', 'phi',
})
# Closed-class Vietnamese function/discourse words that must not dominate rerank BM25 or body-only boosts.
_RERANK_FUNCTION_WORDS = frozenset({
    'a', 'bi', 'cac', 'chi', 'chua', 'con', 'cung', 'da', 'de', 'do',
    'em', 'gi', 'hay', 'hoac', 'khi', 'lai', 'ma', 'nen', 'neu', 'nha',
    'nhe', 'nhi', 'o', 'phai', 'ra', 'roi', 'sao', 'sau', 'se', 'thi',
    'trong', 'truoc', 'tu', 'vao', 'vay', 'vi', 'voi',
})


_WHEN = (
    r'(?:hom nay|ngay mai|mai|bay gio|gio nay|luc nay|hien gio|hien tai|(?:sang|trua|chieu|toi)(?: nay| mai)?|cuoi tuan|buoi|'
    r'thu (?:hai|ba|tu|nam|sau|bay|[2-7])|t[2-7]|chu nhat|cn|luc|tam|khoang|sau|\d{1,2}(?:(?:h|g)(?:\d{2})?|(?: \d{2})?(?: gio)?)(?: ruoi| \d{2})?)'
)
_STILL_OPEN = re.compile(
    rf'^(?:(?:{_WHEN}|thu vien|tv|uth|vay|the|thi|ad|oi|cho hoi) ){{0,8}}(?:(?:co|con|van|da) )*mo (?:khong|ko|k|hong|chua|nua)(?: (?:khong|a|ad|vay|nhi|ban|em|the))*$'
)
_E_LIBRARY = re.compile(r'\b(?:thư viện|thu vien) (?:điện tử|dien tu)\b', re.IGNORECASE)


def expand_library_terms(text):
    normalized = normalize(text)
    if _STILL_OPEN.fullmatch(normalized):
        # "17h còn mở không" leaves out what is open. Here it can only be the library.
        text = re.sub(r'\b(mở|mo)\b', r'\1 cửa', unicodedata.normalize('NFC', text), count=1, flags=re.IGNORECASE)
    if _OPAC_PASSWORD.fullmatch(normalized):
        return 'Quên mật khẩu OPAC thì làm sao?'
    if _OPAC_EMPTY.fullmatch(normalized):
        return 'OPAC không có kết quả thì làm sao?'
    if _EN_HOURS.fullmatch(normalized):
        return 'Thư viện mở cửa lúc mấy giờ hôm nay?' if 'today' in normalized.split() else 'Thư viện mở cửa lúc mấy giờ?'
    if _EN_LOCATION.fullmatch(normalized):
        return 'Thư viện UTH ở đâu?'
    if _EN_OPAC_GUIDE.fullmatch(normalized):
        return 'Hướng dẫn tra cứu OPAC'
    if not any(ch in text for ch in ('"', '“', '”', '?', ';', '\n')):
        catalog_norm = normalize_catalog(text)
        en_book = _EN_BOOK_SEARCH.fullmatch(catalog_norm)
        if en_book and not re.search(r'\b(?:opac|password|renew|hours|address)\b', en_book[1]):
            lead = 'Gợi ý sách ' if catalog_norm.startswith(('recommend ', 'please recommend ')) else 'Tìm sách '
            return lead + en_book[1].strip()
    if not re.search(r'\b(?:opac|opca|csdl|thu vien|sach|muon|phong doc|gia han|thu vienn|tv|tai lieu)\b', normalized):
        return text
    text = _SHORT_PATTERN.sub(lambda match: _SHORT[match[0].lower()], text)
    if 'thu vien so' in normalized:
        return text
    # Readers also call the digital library "thư viện điện tử". The guides only say "thư viện số".
    return _E_LIBRARY.sub('thư viện số', unicodedata.normalize('NFC', text))


@lru_cache(maxsize=1024)
def _metadata_words(question, aliases, keywords):
    return tuple(normalize(' '.join((question, *aliases, *keywords))).split())


def _words(row):
    return _metadata_words(row['question'], tuple(row['aliases']), tuple(row['keywords']))


@lru_cache(maxsize=256)
def _answer_terms(text):
    # Cache only lexical features by exact text, never a row, status or ranking.
    return frozenset(tokens(text))


@lru_cache(maxsize=8)
def _cached_bm25(snapshot):
    rows = [
        {'id': rid, 'question': q, 'aliases': list(aliases), 'keywords': list(keywords), 'answer': ans}
        for rid, q, aliases, keywords, ans in snapshot
    ]
    return bm25(rows)


def _bm25_rank(question, rows):
    snapshot = tuple(
        (r['id'], r['question'], tuple(r['aliases']), tuple(r['keywords']), r['answer'])
        for r in rows
    )
    return _cached_bm25(snapshot)(question)


def _rerank(question, ranked, rows):
    """Calibrated metadata BM25, phrase overlap, and rare body-only resource boost."""
    if len(ranked) < 2 or ranked[0][1] >= 1:
        return ranked
    raw_query = tokens(question)
    if len(raw_query) < 2:
        return ranked
    specific_query = raw_query - _RERANK_FUNCTION_WORDS
    query = specific_query if len(specific_query) >= 2 else raw_query

    documents = {r['id']: _words(r) for r in rows}
    frequency = Counter(word for doc in documents.values() for word in query.intersection(doc))
    average = sum(map(len, documents.values())) / len(documents) or 1
    weights = {w: math.log(1 + (len(rows) - frequency[w] + 0.5) / (frequency[w] + 0.5)) for w in query}
    weight_total = sum(weights.values()) or 1.0
    words = normalize(question).split()
    phrases = set(zip(words, words[1:], words[2:], strict=False))
    long_phrases = set(zip(words, words[1:], words[2:], words[3:], strict=False))

    # Only rare non-function terms absent from all metadata can identify a named resource in a passage.
    body_candidates = {w for w in specific_query if not frequency[w] and len(w) >= 3}
    rare_body = set()
    answer_terms = {}
    if body_candidates:
        answer_terms = {r['id']: _answer_terms(r['answer']) for r in rows}
        answer_freq = Counter(w for terms in answer_terms.values() for w in body_candidates.intersection(terms))
        max_rare_df = max(1, len(rows) // 10)
        rare_body = {w for w in body_candidates if 1 <= answer_freq[w] <= max_rare_df}

    def relevance(pair):
        row, original = pair
        doc = documents[row['id']]
        counts = Counter(doc)
        penalty = 1.2 * (0.25 + 0.75 * len(doc) / average)
        bm25_score = sum(weight * counts[w] * 2.2 / (counts[w] + penalty) for w, weight in weights.items())
        canonical = normalize(row['question']).split()
        overlap = len(phrases.intersection(zip(canonical, canonical[1:], canonical[2:], strict=False)))
        precise = bool(long_phrases.intersection(zip(canonical, canonical[1:], canonical[2:], canonical[3:], strict=False)))
        if rare_body:
            matched_body = rare_body.intersection(answer_terms[row['id']])
            body_ratio = sum(weights[w] for w in matched_body) / weight_total
        else:
            body_ratio = 0.0
        return (
            original
            + 0.36 * bm25_score / weight_total
            + 0.08 * min(3, overlap)
            + 0.10 * precise
            + 0.40 * body_ratio
        )

    ordered = sorted(((row, relevance((row, score))) for row, score in ranked), key=lambda p: p[1], reverse=True)
    # Do not promote a weak match into the strong FAQ band due to BM25 units.
    best = ordered[0][1]
    ceiling = max(score for _, score in ranked)
    return [(row, max(0, ceiling - (best - score))) for row, score in ordered]

logger = logging.getLogger(__name__)
_DEFAULT_CHUNK_TEXT = chunk_text


def hybrid_search_enabled() -> bool:
    return os.getenv('ENABLE_HYBRID_SEARCH', 'true').strip().lower() not in ('0', 'false', 'no')


class RetrievalMetrics:
    """Thread-safe in-process counters for hybrid retrieval vs fallback ratios."""

    def __init__(self):
        self._lock = threading.Lock()
        self.knowledge = Counter()
        self.catalog = Counter()

    def record_knowledge(self, method: str, *, degraded: bool = False) -> None:
        with self._lock:
            self.knowledge['total'] += 1
            self.knowledge[method or 'none'] += 1
            if degraded:
                self.knowledge['degraded'] += 1

    def record_catalog(self, method: str, *, degraded: bool = False) -> None:
        with self._lock:
            self.catalog['total'] += 1
            self.catalog[method or 'none'] += 1
            if degraded:
                self.catalog['degraded'] += 1

    def snapshot(self) -> dict:
        with self._lock:
            k_total = self.knowledge['total']
            c_total = self.catalog['total']
            k_hybrid = self.knowledge['hybrid']
            c_hybrid = self.catalog['hybrid']
            return {
                'hybrid_enabled': hybrid_search_enabled(),
                'knowledge': {
                    'total': k_total,
                    'hybrid': k_hybrid,
                    'semantic': self.knowledge['semantic'],
                    'keyword': self.knowledge['keyword'],
                    'none': self.knowledge['none'],
                    'degraded': self.knowledge['degraded'],
                    'hybrid_rate_pct': round((k_hybrid / k_total) * 100.0, 1) if k_total else None,
                    'degraded_rate_pct': round((self.knowledge['degraded'] / k_total) * 100.0, 1) if k_total else None,
                },
                'catalog': {
                    'total': c_total,
                    'hybrid': c_hybrid,
                    'semantic': self.catalog['semantic'],
                    'synonym': self.catalog['synonym'],
                    'lexical': self.catalog['lexical'],
                    'none': self.catalog['none'],
                    'degraded': self.catalog['degraded'],
                    'hybrid_rate_pct': round((c_hybrid / c_total) * 100.0, 1) if c_total else None,
                    'degraded_rate_pct': round((self.catalog['degraded'] / c_total) * 100.0, 1) if c_total else None,
                },
            }


_CLAUSE_BREAK = re.compile(r'[,;?!\n]+|\s+(?:và|va|với|voi|còn|con)\s+', re.IGNORECASE)


def supported_guide(text, rows):
    """Check the best full-text match against both the topic and the actual passage."""
    terms = tokens(text) - _RERANK_FUNCTION_WORDS - _SUPPLEMENT_GENERIC
    if len(terms) < 4:
        return None
    hits = _bm25_rank(text, rows)
    if not hits:
        return None
    row = next(r for r in rows if r['id'] == hits[0])
    if (row['category'] not in ('opac', 'web_resources', 'about', 'publishing')
            or row['status'] not in ('verified', 'reviewed_public') or not row.get('source_url')):
        return None
    metadata = terms.intersection(_words(row))
    shared = metadata | terms.intersection(_answer_terms(row['answer']))
    if len(metadata) < 2 or len(shared) < max(4, len(terms) * 0.5):
        return None

    def pairs(value):
        words = normalize(value).split()
        return {(a, b) for a, b in itertools.pairwise(words) if a in terms or b in terms}

    # A lone phrase repeated in the answer and aliases is still a single clue.
    asked = pairs(text)
    topics = set().union(*(pairs(s) for s in (row['question'], *row['aliases'], *row['keywords'])))
    body = asked & pairs(row['answer'])
    if not any(set(a).isdisjoint(b) for a in asked & topics for b in body):
        return None
    if any(r['id'] != row['id'] and normalize(r['question']) == normalize(row['question']) for r in rows):
        return None
    return row


def _eligible_guide(row, rows, *, any_topic=False):
    if (not any_topic and row['category'] not in ('opac', 'resources', 'web_resources', 'digital_library', 'orientation',
                                'about', 'support', 'library_rules', 'desk_rules', 'reading_room', 'computers', 'publishing',
                                'facilities', 'borrowing_guide')
            or row['status'] not in ('verified', 'reviewed_public', 'needs_confirmation') or not row.get('source_url')
            or any(r['id'] != row['id'] and normalize(r['question']) == normalize(row['question']) for r in rows)):
        return None
    return row


def clause_guide(text, rows, *, independent=False):
    """Check a topical phrase and content coverage without another embedding."""
    terms = tokens(text) - _RERANK_FUNCTION_WORDS - _SUPPLEMENT_GENERIC
    if len(terms) < 2:
        return None
    hits = _bm25_rank(text, rows)
    if not hits:
        return None
    row = next(r for r in rows if r['id'] == hits[0])
    meta = terms.intersection(_words(row))
    covered = meta | terms.intersection(_answer_terms(row['answer']))
    if len(meta) < 2 or len(covered) < len(terms) * 0.4:
        return None
    pairs = set(itertools.pairwise(normalize(text).split()))
    topics = {pair for field in (row['question'], *row['aliases'], *row['keywords'])
              for pair in itertools.pairwise(normalize(field).split())
              if pair in pairs and set(pair) <= meta}
    if not topics:
        return None
    if independent:
        # Generic pairs (e.g. a request for help) can occur in unrelated guides.
        padded = f' {normalize(text)} '
        if row['keywords'] and not any(f' {normalize(k)} ' in padded for k in row['keywords']):
            return None
        body = pairs.intersection(itertools.pairwise(normalize(row['answer']).split()))
        if not any(set(a).isdisjoint(b) and set(b) <= terms for a in topics for b in body):
            return None
    return _eligible_guide(row, rows)


_MIN_GUIDE_SUPPORT = 4


@lru_cache(maxsize=2048)
def _pairs(text):
    return frozenset(itertools.pairwise(normalize(text).split()))


def corroborated_guide(question, rows, retrieval=None, *, previous='', strict=False):
    """Check the lead against unfiltered full text and the reader's wording.

    Early intent routes have no vector result. In that case require a phrase
    in the topic and stronger support than the existing answer.
    """
    if retrieval and retrieval['degraded']:
        return None
    hits = _bm25_rank(question, rows)
    if not hits:
        return None
    ranked = retrieval['ranked'] if retrieval else []
    semantic = retrieval.get('semantic_leads', ()) if retrieval else ()
    key = ranked[0][0]['id'] if ranked else hits[0]
    row = next((r for r in rows if r['id'] == key), None)
    if not row or not _eligible_guide(row, rows, any_topic=strict):
        return None
    terms = tokens(question) - _RERANK_FUNCTION_WORDS - _SUPPLEMENT_GENERIC
    pairs = {p for p in itertools.pairwise(normalize(question).split()) if terms.intersection(p)}
    topic = set().union(*(_pairs(s) for s in (row['question'], *row['aliases'], *row['keywords'])))
    phrases = pairs & topic
    meta = terms.intersection(_words(row))
    shared = meta | terms.intersection(_answer_terms(row['answer']))
    if not meta or len(shared) < 2:
        return None
    vector = bool(semantic and semantic[0][0]['id'] == key and semantic[0][1] >= 0.5)
    if strict and not (vector and key == hits[0] and phrases):
        return None
    if key != hits[0] and not (vector and key in hits[:3]):
        return None
    if not phrases and not vector and not (ranked and len(meta) >= 3):
        return None
    # Count independent clues, not repeated occurrences or fused RRF scores.
    support = len(meta) + len(phrases) + int(vector) + int(bool(ranked))
    if support < _MIN_GUIDE_SUPPORT or len(shared) * 3 < len(terms) and not vector:
        return None
    if previous:
        prior = terms.intersection(tokens(previous))
        if len(shared) <= len(prior) or not phrases - _pairs(previous):
            return None
    return row


def agreed_guide(question, rows, retrieval, *, dead_end):
    """The guide that search by meaning puts first and the word searches support.

    On 700 labelled questions the three searches naming one guide was right more than nine times in ten.
    A reply that already says something needs all three and a clear lead before it gives way.
    """
    semantic = retrieval.get('semantic_leads', ())
    words = _bm25_rank(question, rows)[:3]
    if retrieval['degraded'] or not retrieval['ranked'] or not semantic or not words:
        return None
    lead, score = semantic[0]
    margin = score - (semantic[1][1] if len(semantic) > 1 else 0)
    first = retrieval['ranked'][0][0]
    agreed = score >= 0.6 and first['id'] == lead['id'] == words[0] and margin >= 0.05
    if dead_end and not agreed:
        agreed = score >= 0.6 and lead['id'] in words and (first['id'] == lead['id'] or margin >= 0.15)
        if not agreed and first['id'] == words[0] and any(row['id'] == first['id'] for row, _ in semantic):
            lead, agreed = first, True
    return _eligible_guide(lead, rows, any_topic=dead_end) if agreed else None


def closest_guide(question, rows, retrieval, suggestions=()):
    """Suggest a passage after abstention. Fused scores are not semantic margins."""
    if retrieval['degraded'] or not retrieval['ranked']:
        return None
    full_text = _bm25_rank(question, rows)
    if not full_text:
        return None
    semantic = retrieval.get('semantic_leads', ())
    row = retrieval['ranked'][0][0]
    terms = tokens(question) - _RERANK_FUNCTION_WORDS - _SUPPLEMENT_GENERIC
    supported = False
    if semantic:
        lead, score = semantic[0]
        agree = score >= 0.5 and lead['id'] == full_text[0]
        clear = score >= 0.65 and (len(semantic) == 1 or score - semantic[1][1] >= 0.1)
        if agree or clear:
            row, supported = lead, True
    metadata = terms.intersection(_words(row))
    matched = metadata | terms.intersection(_answer_terms(row['answer']))
    if not supported and len(metadata) >= 3 and row['id'] == full_text[0] and clause_guide(question, rows):
        supported = True
    if len(matched) < 2:
        return None
    # A short, competing intent can explain the action the guide missed.
    if len(metadata) <= 2 and not (semantic and semantic[0][1] >= 0.65):
        for suggestion in suggestions:
            intent = tokens(suggestion) - _RERANK_FUNCTION_WORDS - _SUPPLEMENT_GENERIC
            if len(intent) >= 2 and intent <= terms - metadata:
                return None
    if not supported:
        # Weak or missing vector evidence: require agreement with full text,
        # substantial overlap and an actual phrase in the passage.
        if row['id'] != full_text[0]:
            return None
        if len(matched) < 4 or (len(metadata) < 4 and len(matched) < len(terms) * 0.5):
            return None
        pairs = set(itertools.pairwise(normalize(row['answer']).split()))
        if not any(a in matched and b in matched and (a, b) in pairs
                   for a, b in itertools.pairwise(normalize(question).split())):
            return None
    return _eligible_guide(row, rows)


def _clause_sources(question, rows, by_id):
    """Consider only a clause's best hit, with two specific terms in its metadata."""
    clauses = []
    for part in _CLAUSE_BREAK.split(question):
        words = tokens(part) - _RERANK_FUNCTION_WORDS
        if len(words) >= 2:
            clauses.append((part, words))
    if len(clauses) > 1:
        for part, words in clauses[:3]:
            hits = _bm25_rank(part, rows)
            if hits and len(words.intersection(_words(by_id[hits[0]]))) >= 2:
                yield hits[0]


def _rank_evidence(question, current, terms, ranked, semantic, lexical, guide):
    """Keep the answer anchor in the shortlist and cover independent sources."""
    terms = terms - _RERANK_FUNCTION_WORDS
    if not ranked or len(terms) < 2:
        return ranked
    rows = list(current.values())
    order = [ranked[0][0]['id']]
    if guide:
        order.append(guide['id'])
    # Only reserve space for a semantic channel with a supported lead.
    if semantic and next(iter(semantic.values()))[1] >= 0.5:
        order.extend(list(semantic)[:2])
    order.extend(_clause_sources(question, rows, current))
    if semantic:
        lexical = _rerank(question, lexical, rows)
    order.extend(row['id'] for row, score in lexical[:2] if score >= 0.5)
    full_text = _bm25_rank(question, rows)[:3]
    for key in full_text:
        row = current[key]
        meta = terms.intersection(_words(row))
        if meta and len(meta | terms.intersection(_answer_terms(row['answer']))) >= 2:
            order.append(key)
    scores = {row['id']: score for row, score in ranked}
    order = list(dict.fromkeys([*order, *scores]))
    # Preserve the original runner-up if it still made the shortlist. Swapping
    # it with a different category can introduce a spurious near tie.
    if len(ranked) > 1 and len(order) > 2 and order[2] == ranked[1][0]['id']:
        order[1], order[2] = order[2], order[1]
    if semantic:
        lead = next(iter(semantic))
        if order.index(lead) > 4:
            order.remove(lead)
            order.insert(4, lead)
        # RRF can put lexical-only supplements above a source that both
        # full-text and vector search rank first. Reorder within the same
        # shortlist, never changing the separate confidence ranking.
        if (order[0] not in semantic and semantic[lead][1] >= 0.5 and (not guide or guide['id'] != lead)
                and full_text and full_text[0] == lead and lead in order[:3]):
            order.remove(lead)
            order.insert(0, lead)

    # BM25 has no confidence scale. Never increase an existing source's score.
    ceiling = ranked[0][1]
    supplemental = min(0.4, ceiling * 0.5)
    result = []
    for key in order:
        ceiling = min(ceiling, scores.get(key, supplemental))
        result.append((current[key], ceiling))
    return result


def retrieve_knowledge(question, rows, vectors=None, *, index_rows=None):
    question = expand_library_terms(question)
    ranked = keyword_search(question, rows)
    current = {row['id']: row for row in rows}
    query_tokens = tokens(question)
    lexical = {row['id']: (row, score) for row, score in ranked}
    strong = bool(ranked and ranked[0][1] >= 0.85)
    # Supplement missing intent without making incidental body text compete with a complete FAQ match.
    if not strong:
        metadata = {row['id']: query_tokens.intersection(_words(row)) for row in rows}
        answers = {row['id']: query_tokens.intersection(_answer_terms(row['answer'])) for row in rows}
        content = {row_id: terms | answers[row_id] for row_id, terms in metadata.items()}
        frequency = Counter(token for terms in content.values() for token in terms)
        missing = query_tokens - content[ranked[0][0]['id']] if ranked else query_tokens
        terms = missing & frequency.keys()
        weights = {token: 1 + math.log((len(rows) + 1) / (frequency[token] + 1)) for token in terms}
        total = sum(weights.values()) or 1
        supp_cap = min(0.84, ranked[0][1] - 0.01) if ranked else 0.84
        # Shared everyday words must not pull in an entry about one narrow subject.
        broad = [row for row in rows if row.get('category') not in SERVICE_CATEGORIES]
        for row in broad:
            row_id = row['id']
            matched = terms & content[row_id]
            specific = matched - _SUPPLEMENT_GENERIC
            if row_id not in lexical and len(matched) >= 2 and len(specific) >= 2:
                intent = sum(weights[token] for token in terms & metadata[row_id]) / total
                body = sum(weights[token] for token in terms & answers[row_id]) / total
                if intent == 0 and len(specific) < 3 and body < 0.75:
                    continue
                score = min(supp_cap, 0.2 + intent * 0.5 + body * 0.4)
                if score >= 0.45:
                    lexical[row_id] = (row, score)
        if not lexical and len(query_tokens) >= 6:
            # Long natural paraphrase with no tight lexical hit: gate BM25 candidates by
            # >=3 specific domain tokens and >=1 metadata token to preserve abstention safety.
            for pos, row_id in enumerate(_bm25_rank(question, broad)[:5]):
                matched = terms & content[row_id]
                specific = matched - _SUPPLEMENT_GENERIC
                if len(specific) >= 3 and len(terms & metadata[row_id]) >= 1:
                    lexical[row_id] = (current[row_id], round(0.55 - pos * 0.03, 4))
        ranked = sorted(lexical.values(), key=lambda pair: (-pair[1], pair[0]['id']))
    try:
        query_fits = len(question.encode('utf-8')) <= 384
    except UnicodeEncodeError:
        query_fits = False
    effective_vectors = vectors if (vectors is not None and hybrid_search_enabled()) else None
    if effective_vectors is not None:
        rrf_k = max(1.0, _rrf_float('RRF_K', 60.0))
        w_sem = _rrf_float('RRF_WEIGHT_SEMANTIC', 0.85)
        # A disabled channel (including floating-point underflow at rank 1)
        # cannot contribute evidence. Keep the normal lexical path instead.
        if w_sem / (rrf_k + 1) == 0:
            effective_vectors = None
    semantic, degraded = [], bool(effective_vectors is not None and not strong and not query_fits)
    if effective_vectors is not None and not strong and query_fits:
        try:
            hits = (effective_vectors.search_chunks(question, rows) if index_rows is None else
                    effective_vectors.search_chunks(question, index_rows, source_ids=set(current)))
            for hit in hits:
                row = current.get(hit['row']['id'])
                if row is not None and row == hit['row']:
                    semantic.append(hit)
        except Exception as exc:  # noqa: BLE001 - degrade semantic retrieval cleanly to lexical evidence
            logger.warning(
                'Semantic knowledge retrieval degraded (%s); using lexical evidence',
                type(exc).__name__,
                extra={'error_type': type(exc).__name__},
            )
            degraded = True
    semantic_rows = {}
    semantic_excerpts = {}
    for hit in semantic:
        row = hit['row']
        semantic_rows.setdefault(row['id'], (row, hit['score']))
        # Metadata hits may rank a source, but only its actual answer is evidence.
        if hit['text'] in row['answer']:
            semantic_excerpts.setdefault(row['id'], []).append(hit['text'])
    lexical_count = len(ranked)
    lexical_ranked = ranked
    semantic_count = len(semantic_rows)
    method = 'hybrid' if ranked and semantic_rows else 'semantic' if semantic_rows else 'keyword' if ranked else 'none'
    w_lex = 1.0
    if semantic_rows:
        w_lex = _rrf_float('RRF_WEIGHT_LEXICAL', 1.0)
        if w_lex == 0:
            method = 'semantic'
        fused, scores = {}, {}
        for channel, weight in ((ranked, w_lex), (list(semantic_rows.values()), w_sem)):
            if weight <= 0:
                continue
            for rank, (row, score) in enumerate(channel, 1):
                fused[row['id']] = fused.get(row['id'], 0.0) + weight / (rrf_k + rank)
                scores[row['id']] = max(scores.get(row['id'], 0.0), score)
        best_fused = max(fused.values())
        ceiling = max(scores.values())
        ranked = [
            (current[row_id], round(ceiling * (fused[row_id] / best_fused), 6))
            for row_id in sorted(fused, key=lambda row_id: (-fused[row_id], row_id))
        ]
    if not strong and not semantic_rows:
        ranked = _rerank(question, ranked, rows)
        lexical_ranked = ranked
    # A reviewed troubleshooting guide can supplement the first two matches,
    # but must never become the primary answer or create a confidence tie.
    guide = None
    if ranked and len(query_tokens) >= 6 and all('category' in row and 'status' in row for row in rows):
        guide = related_guide(question, rows, [row for row, _ in ranked[:2]])
        if guide and guide['id'] not in {row['id'] for row, _ in ranked}:
            score = ranked[2][1] if len(ranked) > 2 else min(0.4, ranked[-1][1] * 0.5)
            ranked.insert(2, (guide, score))
    # Five keyword matches can push the best semantic match out of the first five.
    # Keep the fifth place for it; the first four places do not change.
    if semantic_rows and w_sem > 0:
        lead = next(iter(semantic_rows))
        place = next(i for i, (row, _) in enumerate(ranked) if row['id'] == lead)
        if place > 4:
            ranked.insert(4, (ranked.pop(place)[0], ranked[4][1]))
    decision_ranked = ranked
    if not strong and query_fits and w_lex > 0:
        ranked = _rank_evidence(question, current, query_tokens, ranked, semantic_rows, lexical_ranked, guide)
    evidence = []
    chunker = chunk_text if chunk_text is not _DEFAULT_CHUNK_TEXT else sentence_aware_chunks
    for row, _ in ranked[:3]:
        seen = set()
        if len(row['answer'].encode('utf-8')) <= 1400:
            available = [row['answer']]
        else:
            scored = []
            for text in chunker(row['answer']):
                overlap = len(query_tokens & tokens(text))
                scored.append((text, overlap if overlap >= 2 else 0))
            available = semantic_excerpts.get(row['id'], []) + [text for text, _ in sorted(scored, key=lambda pair: -pair[1])]
        for text in available:
            if text in seen:
                continue
            seen.add(text)
            evidence.append({'source_id': row['id'], 'text': text,
                             'chunk_id': hashlib.sha256(f"{row['id']}:{text}".encode()).hexdigest()})
            if len(seen) == 2:
                break
    return {
        'ranked': ranked,
        'decision_ranked': decision_ranked,
        'semantic_leads': tuple(itertools.islice(semantic_rows.values(), 2)),
        'evidence': evidence,
        'method': method,
        'degraded': degraded,
        'channels': {'lexical': lexical_count, 'semantic': semantic_count},
    }
