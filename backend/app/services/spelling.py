"""What the reader meant to type: "sáhc kế taon" is "sách kế toán", "sachs kees toans" too.

The words and word pairs come from the published catalogue and the library's own questions, so nothing is guessed that the library does not
hold. A word changes only when its neighbours prove the new one: "nuôi mèo" stays, "quản chị kinh doanh" becomes "quản trị kinh doanh".
"""
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache, partial
from itertools import pairwise
from math import log10

from .book_wording import _SHORT
from .catalog import _get_catalog_revision, normalize_catalog
from .catalog_tables import Table
from .everyday import _CHAT_WORDS, plain_chat
from .knowledge import published_rows
from .service_questions import phrases

# Everyday requests at the library. They weigh as much as a common subject.
_SERVICE = '''
giờ mở cửa thư viện, thư viện mở cửa mấy giờ, thư viện đóng cửa mấy giờ, lịch làm việc, lịch nghỉ, hôm nay thư viện mở cửa, cuối tuần thư viện nghỉ
mượn sách, mượn tài liệu, cách mượn sách, mượn tối đa mấy cuốn, mượn được bao lâu, đăng ký mượn sách, hủy đăng ký mượn, phiếu mượn, sách đang mượn
trả sách, trả sách trễ hạn, trễ hạn bị phạt bao nhiêu, phí trễ hạn, phí phạt, tiền phạt, nợ phí, đóng phí, thanh toán phí
gia hạn sách, gia hạn mượn, gia hạn tài liệu, hạn trả sách, quá hạn
thẻ thư viện, làm thẻ thư viện, mất thẻ thư viện, thẻ sinh viên, thẻ bạn đọc, cấp lại thẻ
mật khẩu, quên mật khẩu, đổi mật khẩu, đặt lại mật khẩu, tài khoản, đăng ký tài khoản, tạo tài khoản, đăng nhập tài khoản, đăng nhập không được
địa chỉ thư viện, thư viện ở đâu, cơ sở, liên hệ thư viện, số điện thoại thư viện, gặp thủ thư, nội quy thư viện, quy định thư viện
phòng đọc, phòng tự học, phòng học nhóm, chỗ ngồi học, máy tính, máy in, in ấn tài liệu, photo tài liệu, ổ cắm điện, máy lạnh, gửi xe
luận văn, luận văn thạc sĩ, luận án tiến sĩ, khóa luận tốt nghiệp, đồ án tốt nghiệp, bài báo khoa học, tạp chí khoa học, giáo trình, tài liệu tham khảo, tác giả, nhà xuất bản, năm xuất bản, phát hành, phí phát hành
cộng tác viên, tình nguyện viên, cổng tra cứu, cổng thông tin, tư vấn sách, giới thiệu sách, đề xuất sách, chọn sách, so sánh sách, tóm tắt sách, đặt sách, giữ sách, nhận sách, đánh giá sách, dùng thẻ, dùng được bao lâu, sử dụng máy tính, thư viện đông quá, đông người, dán lại sách, tự dán sách rách, làm bẩn sách, sách bị bẩn, làm rách sách, sách bị rách, làm ướt sách, sách bị ướt, làm hỏng sách, thư viện nằm ở đâu, cơ sở nằm ở đâu, trường nằm ở đâu, nằm ở tầng mấy, lao động, an toàn lao động
đọc sách online, tải ebook, tài liệu số, tài liệu điện tử, thư viện số, bản mềm, tra cứu OPAC, trích dẫn sách, trích dẫn tài liệu, trích dẫn APA
đề nghị mua sách, bổ sung sách, mất sách, làm mất sách, hỏng sách, sách mới, sách hay, sách nào hay, gợi ý sách, tìm sách, chủ đề
mang đồ ăn vào thư viện, đồ ăn nước uống, ăn uống trong phòng đọc, nấu ăn, dạy nấu ăn, món ăn, cựu sinh viên, sinh viên năm nhất, sinh viên năm cuối, sinh viên năm hai, giảng viên, cán bộ, thầy dặn đọc, cô dặn đọc, thầy cô yêu cầu đọc
nghỉ hè, mùa hè, hè thư viện có mở không, nghỉ tết, tết nguyên đán, nghỉ lễ, cuối tuần, thứ hai, thứ bảy, chủ nhật, thứ mấy, buổi sáng, buổi chiều, buổi tối, ngày mai, hôm nay, tuần sau, ngoài giờ hành chính, trời mưa, trời nắng, trời mưa to
gọi điện thoại, nói chuyện, giữ trật tự, mặc quần áo, mặc đồ, ngủ trong thư viện, đặt chỗ, đặt phòng, phòng họp nhóm, sạc điện thoại, mang laptop, mang nước, để quên đồ, tủ gửi đồ, thang máy, nhà vệ sinh, bãi giữ xe
ôn thi, sắp thi, mai em thi, thi cuối kỳ, đề thi, bài tập, mất gốc, học mãi không vào, học mãi không hiểu, học không vô, tự học, học nhóm, làm đồ án, làm khóa luận, viết luận văn, viết báo cáo, thuyết trình, thực tập, xin việc, đi làm, người mới bắt đầu, dễ hiểu, nâng cao, cơ bản
bán hàng qua mạng, bán hàng online, kiếm tiền, làm giàu, đầu tư, tiết kiệm, kẹt xe, tắc đường, lái xe, sửa xe, nuôi mèo, nuôi chó, trồng cây, làm vườn, làm đẹp, làm bánh, pha chế, cắm hoa, chơi cờ, đánh đàn, học đàn, học vẽ, học bơi, tập gym
truyện tranh, truyện ngắn, tiểu thuyết, truyện cổ tích, thơ tình, tử vi, phong thủy, tâm linh, bói bài, chiêm tinh, nhà giả kim, đắc nhân tâm, số đỏ, dế mèn, truyện kiều, chí phèo, tắt đèn, mắt biếc, sức khỏe, giấc ngủ, trầm cảm, tình yêu, gia đình
'''
_NAMES = frozenset('wifi ebook ebooks opac dspace proquest online offline email website web login password chatbot turnitin zotero mendeley doi isbn apa ieee vnpay'.split())  # noqa: SIM905
# Words every request may hold. They say nothing about the word beside them.
_FILLERS = frozenset((  # noqa: SIM905
    'sách về tìm kiếm cho em mình tôi tụi tui có không cuốn quyển các những một vài và hay hoặc của với ở tại trong là gì nào này đó kia thì mà ạ nhé nha ơi giúp hộ cần muốn xin hỏi ad bạn đọc xem mượn ko k được bao nhiêu '
    'rằng vẫn như thế nào sao từ đến để khi nếu đã đang sẽ còn nữa thêm nên phải bị vậy đi ra vào lên xuống dạ vâng ok rồi chưa nhỉ hả đâu mấy dù tuy vì').split())
_PLAIN_FILLERS = frozenset(normalize_catalog(word) for word in _FILLERS) - {'do', 'co', 'the', 'la', 'hay', 'dau', 'den', 'ra'}
# The words a request opens with, so "sáhc" and "timf" are found without a neighbour.
_REQUEST = ('sách', 'tìm', 'mượn', 'giáo', 'thư', 'viện', 'luận', 'tài', 'liệu', 'khóa', 'trình', 'cuốn', 'quyển')
_TONES = {'\u0300': '2', '\u0301': '1', '\u0309': '3', '\u0303': '4', '\u0323': '5'}
_TELEX_TONES = {'s': '1', 'f': '2', 'r': '3', 'x': '4', 'j': '5'}
_VNI = {'6': {'a': 'â', 'e': 'ê', 'o': 'ô'}, '7': {'o': 'ơ', 'u': 'ư'}, '8': {'a': 'ă'}, '9': {'d': 'đ'}}
# Every Vietnamese syllable ends in one of these. "Taon", "trog" and "excel" do not.
_RIMES = (
    'a ac ach ai am an ang anh ao ap at au ay e ec ech em en eng enh eo ep et eu i ia ich iec iem ien ieng iep iet ieu im in inh ip it iu o oa oac oach oai oam oan oang oanh oao oat oay oc oe oen oeo oet '
    'oi om on ong oong op ot u ua uan uang uanh uat uay uc ue uech uenh ui um un ung uo uoc uoi uom uon uong uop uot uou up ut uu uy uya uych uyen uyet uynh uyt uyu y yem yen yet yeu')
_SYLLABLE = re.compile(rf'(?:ngh?|nh|gh?|gi|kh?|ph|qu?|th?|tr|ch?|[bdhlmnrsvx])?(?:{"|".join(sorted(_RIMES.split(), key=len, reverse=True))})')
_WORD = re.compile(r'[^\W_]+(?:\+\+|#)?')
_SOUNDS = (('tr', 'ch'), ('s', 'x'), ('d', 'gi'), ('r', 'd'), ('gi', 'r'), ('l', 'n'), ('ngh', 'ng'), ('ng', 'ngh'), ('gh', 'g'), ('k', 'c'), ('v', 'd'), ('ph', 'f'), ('kh', 'k'), ('qu', 'k'))
_ENDS = (('n', 'ng'), ('nh', 'n'), ('t', 'c'), ('ch', 't'), ('ai', 'ay'), ('oi', 'oy'))
# Names written the way they are said abroad.
_KEEP = frozenset('vietnam saigon hanoi danang uth lic tab'.split())  # noqa: SIM905
_PARTS = re.compile(r'[^\w\s+#]|\n')
_CHANGED_RATIO = 20
# A word missing from a few hundred titles is no slip. Below this many words the catalogue proves nothing, and messages stay as typed.
_ENOUGH_WORDS = 20_000
_BOOKS_ABOUT = re.compile(r'^\s*(?:(?:tìm|tìm kiếm|cho mình|cần|có) )?(?:sách|tài liệu|giáo trình) (?:(?:viết|nói) )?về ', re.IGNORECASE)
_COLLECTION = re.compile(r'^(?:TV|TA|LA|KL|ĐA|NCKH|Ebook) (?=\S)')


def _key(word):
    """Letters and tone apart, so "tóan" and "toán" are one word: "toan1"."""
    letters = unicodedata.normalize('NFD', word)
    tone = ''.join(_TONES.get(letter, '') for letter in letters)[:1] or '0'
    return unicodedata.normalize('NFC', ''.join(letter for letter in letters if letter not in _TONES)) + tone


def _plain(word):
    return normalize_catalog(word).replace(' ', '')


def _looks_vietnamese(plain):
    return bool(_SYLLABLE.fullmatch(plain))


def _shortened(word):
    return {word[:place] + word[place + 1:] for place in range(len(word))}


@lru_cache(maxsize=32768)
def _distance(left, right):
    """Slips between two words: a letter missing, added, changed, or two letters swapped."""
    before, row = [], list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        last, before, row = before, row, [i]
        for j, b in enumerate(right, 1):
            best = min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (a != b))
            if i > 1 and j > 1 and a == right[j - 2] and left[i - 2] == b:
                best = min(best, last[j - 2] + 1)
            row.append(best)
    return row[-1]


@lru_cache(maxsize=8192)
def _same_sound(plain):
    """Every spelling of a syllable that some region says the same way."""
    found = {other + plain[len(one):] for pair in _SOUNDS for one, other in (pair, pair[::-1]) if plain.startswith(one)}
    found |= {plain[:-len(one)] + other for pair in _ENDS for one, other in (pair, pair[::-1]) if plain.endswith(one)}
    return frozenset(word for word in found if word != plain and _looks_vietnamese(word))


def _typed_keys(word):
    """The word when the keyboard left its Telex or VNI keys in: "vieenj" and "vie6n5" are "viện"."""
    word = word.lower()
    if not word.isascii() or len(word) < 3:
        return ''
    if re.search(r'\d', word):
        match = re.fullmatch(r'[a-z]+(?:\d[a-z]*){1,3}', word)
        if not match or not _SYLLABLE.fullmatch(re.sub(r'\d', '', word)):
            return ''
        letters, tone = '', '0'
        for letter in word:
            if letter in '12345':
                tone = letter if letter not in '23' else {'2': '2', '3': '3'}[letter]
            elif letter in _VNI:
                marks = _VNI[letter]
                place = next((spot for spot in range(len(letters) - 1, -1, -1) if letters[spot] in marks), -1)
                if place < 0:
                    return ''
                letters = letters[:place] + marks[letters[place]] + letters[place + 1:]
            else:
                letters += letter
        return letters + tone
    tone, letters = '0', word
    vowel = re.search(r'[aeiouyw]', word)
    if not vowel:
        return ''
    marks = [(place, letter) for place, letter in enumerate(word) if place > vowel.start() and letter in _TELEX_TONES]
    if marks:
        place, letter = marks[-1]
        letters, tone = word[:place] + word[place + 1:], _TELEX_TONES[letter]
    for typed, meant in (('dd', 'đ'), ('uow', 'ươ'), ('uwow', 'ươ'), ('uwo', 'ươ'), ('aa', 'â'), ('ee', 'ê'), ('oo', 'ô'), ('aw', 'ă'), ('ow', 'ơ'), ('uw', 'ư')):
        letters = letters.replace(typed, meant)
    letters = re.sub(r'(?<![aeiouyâêôăơư])w', 'ư', letters)
    # The mark may be typed last: "lapaj", "muonwj".
    letters = re.sub(r'([aeo])([^aeiouyâêôăơư]{1,2})\1$', lambda match: _VNI['6'][match[1]] + match[2], letters)
    letters = re.sub(r'(uo|[uoa])([^aeiouyâêôăơưw]{1,2})w$', lambda match: match[1].replace('u', 'ư').replace('o', 'ơ').replace('a', 'ă') + match[2], letters)
    # "Muwonj": one key marks both vowels.
    letters = letters.replace('ưo', 'ươ').replace('uơ', 'ươ') if re.search(r'(?:ưo|uơ)(?=.)', letters) else letters
    key = letters + tone
    return key if key != word + '0' and _looks_vietnamese(_plain(letters)) else ''


@dataclass(frozen=True)
class Reading:
    """What the message says once its slips are repaired, and the words that were changed."""
    text: str
    changed: tuple = ()


class Speller:
    def __init__(self, texts, enough=True, steps=iter, headings=(), added=()):
        """`added` is the part of `texts` that comes from the library's own wording instead of its records."""
        self.enough = enough
        self._added_words, self._added_pairs = Counter(), Counter()
        for text, weight in dict(added).items():
            for part in _PARTS.split(unicodedata.normalize('NFC', text)):
                keys = [_cached_key(word) for word in _WORD.findall(part.lower())]
                for key in keys:
                    self._added_words[key] += weight
                for pair in pairwise(keys):
                    self._added_pairs[pair] += weight
        self._headings = {tuple(map(_cached_key, _WORD.findall(heading.lower()))) for heading in headings}
        self.words, self.pairs, forms, runs = Counter(), Counter(), defaultdict(Counter), Counter()
        for text, weight in steps(texts.items()):
            for part in _PARTS.split(unicodedata.normalize('NFC', text)):
                found = _WORD.findall(part.lower())
                keys = [_cached_key(word) for word in found]
                for key, word in zip(keys, found, strict=True):
                    self.words[key] += weight
                    forms[key][word] += weight
                for pair in pairwise(keys):
                    self.pairs[pair] += weight
                for run in zip(keys, keys[1:], keys[2:], strict=False):
                    runs[run] += weight
        self.forms = {key: max(found, key=found.get) for key, found in steps(forms.items())}
        self.plain_of = {key: _plain(form) for key, form in steps(self.forms.items())}
        self.plain_words, self.plain_pairs, self.spelled = Counter(), Counter(), {}
        for key, count in steps(self.words.items()):
            self.plain_words[self.plain_of[key]] += count
            self.spelled.setdefault(self.plain_of[key], []).append(key)
        for (left, right), count in steps(self.pairs.items()):
            self.plain_pairs[self.plain_of[left], self.plain_of[right]] += count
        for keys in self.spelled.values():
            keys.sort(key=self.words.get, reverse=True)
        self.shorter = {}
        for word, count in steps(self.plain_words.items()):
            if count >= 5 and 3 <= len(word) <= 20 and not word.isdigit():
                for part in {word, *_shortened(word)}:
                    self.shorter.setdefault(part, []).append(word)
        self.after, self.before = self._fixed_phrases(runs, steps)
        self.read = lru_cache(maxsize=2048)(partial(_read, self))

    def _fixed_phrases(self, runs, steps):
        """The word two others nearly always lead to, and the word they nearly always follow: "trí tuệ nhân" leads to "tạo"."""
        after, before = defaultdict(Counter), defaultdict(Counter)
        for (first, second, third), count in steps(runs.items()):
            one, two, three = self.plain_of[first], self.plain_of[second], self.plain_of[third]
            # A triple cannot occur more often than either adjacent pair.
            if self.plain_pairs[one, two] >= 15:
                after[one, two][three] += count
            if self.plain_pairs[two, three] >= 15:
                before[two, three][one] += count
        return tuple({pair: word for pair, found in steps(table.items()) for word, count in found.most_common(1) if count >= 15 and count >= 0.5 * found.total()} for table in (after, before))

    def near(self, plain):
        """Known words one slip away, or two slips in a long word."""
        most = 2 if len(plain) >= 8 or len(plain) >= 5 and not _looks_vietnamese(plain) else 1
        found = {word for part in {plain, *_shortened(plain)} for word in self.shorter.get(part, ()) if word != plain and _distance(plain, word) <= most}
        return found | {word for word in _same_sound(plain) if self.plain_words[word] >= 5}

    def count_as_typed(self, word, after=None):
        """How often the records hold this word, or this word and the one after it."""
        if after:
            pair = _cached_key(word), _cached_key(after)
            return self.pairs[pair] - self._added_pairs[pair]
        return self.words[_cached_key(word)] - self._added_words[_cached_key(word)]

    def is_heading(self, words):
        """Whether these words are one of the subject headings of the catalogue."""
        return tuple(map(_cached_key, words)) in self._headings

    def count(self, left, right, loose):
        return (self.plain_pairs if loose else self.pairs)[left, right]


@lru_cache(maxsize=65536)
def _cached_key(word):
    return _key(word)


def _texts(db_factory, steps=iter):
    """Every distinct line with how often it counts, whether the catalogue is large enough to judge by, its subject headings, and the lines that are no records."""
    texts, headings = Counter(), set()
    with db_factory() as db:
        rows = db.execute('SELECT title, author, subjects, marc_subjects, marc_summary FROM books_discovery WHERE published=TRUE ORDER BY id').fetchall()
    for row in steps(rows):
        for value in tuple(row):
            for line in (value or '').split(';'):
                if line.strip():
                    texts[line.strip()] += 1
        for value in (row['subjects'], row['marc_subjects']):
            # "TV Kỹ thuật điện" is the heading "Kỹ thuật điện" with the mark of the collection.
            headings.update(_COLLECTION.sub('', line.strip()) for line in re.split(r';|,|--| - ', value or ''))
    # A tag on thousands of records proves the spelling no better than fifty do.
    enough = sum(count * len(text.split()) for text, count in texts.items()) >= _ENOUGH_WORDS
    texts = Counter({text: min(count, 50) for text, count in texts.items()})
    added = Counter()
    for row in published_rows(db_factory):
        added[row['question']] += 20
        for line in row['answer'].splitlines():
            added[line] += 5
    for line in re.split(r'[,\n]', _SERVICE):
        if line.strip():
            added[line.strip()] += 200
    for wording, question in phrases():
        added[wording] += 50 if question else 20
    for name in _NAMES:
        added[name] += 20
    texts.update(added)
    return texts, enough, headings, added


def _built(db_factory, steps):
    texts, enough, headings, added = _texts(db_factory, steps)
    return Speller(texts, enough, steps, headings, added)


# A few edits hardly change which words the catalogue holds, so ten minutes may pass before it is read again.
_SPELLERS = Table('spelling', _built, large=lambda known: known.enough, pause=600)


def speller(state):
    """The words of this catalogue."""
    return _SPELLERS.get(state.db, _get_catalog_revision(state.db))


def _split(known, word, loose):
    """"Kếtoán" as "kế toán": every part and every pair of parts must be known."""
    if len(word) < 5 or len(word) > 40 or word in _KEEP:
        return ()
    words, pairs = (known.plain_words, known.plain_pairs) if loose else (known.words, known.pairs)
    best = {0: (0.0, ())}
    for end in range(2, len(word) + 1):
        for start in range(max(0, end - 14), end - 1):
            if start not in best:
                continue
            piece = word[start:end]
            key = piece if loose else _cached_key(piece)
            if words[key] < 20 or len(piece) < 4 and not _looks_vietnamese(_plain(piece)):
                continue
            score, before = best[start]
            if before:
                together = pairs[before[-1] if loose else _cached_key(before[-1]), key]
                if together < 3:
                    continue
                score += log10(together)
            if end not in best or score - len(before) > best[end][0] - len(best[end][1]) + 1:
                best[end] = (score, (*before, piece))
    found = best.get(len(word), (0, ()))[1]
    return found if len(found) > 1 else ()


def _like_typed(typed, form):
    return form.upper() if typed.isupper() and len(typed) > 1 and len(form) <= 6 else form[:1].upper() + form[1:] if typed[:1].isupper() else form


def _is_unknown(known, word):
    """No record holds the word. One typed without accents counts as known when any accented form is."""
    return (known.plain_words[_plain(word)] if word.isascii() else known.words[_cached_key(word)]) < 3


def _options(known, typed, loose, opening, shouted=False):
    """(word as compared, the form to show, its cost) for every word this one may stand for. The word itself comes first."""
    word = typed.lower()
    key, plain = _cached_key(word), _plain(word)
    itself = plain if loose else key
    words = known.plain_words if loose else known.words
    unknown = _is_unknown(known, word)
    # A word nobody wrote before is a poor guess at what was meant.
    options = {itself: (typed, 1.5 if unknown else 0.0)}
    if typed.isupper() and len(typed) > 1 and not shouted:
        # "DDC" and "CNTT" are abbreviations.
        return options
    if word in _FILLERS or loose and word in _PLAIN_FILLERS or word in _KEEP or plain in _SHORT or word in _CHAT_WORDS or any(letter.isdigit() for letter in word) and not _typed_keys(word) or len(plain) < 2:
        return options

    def add(target, cost):
        name = known.plain_of[target] if loose else target
        form = known.plain_of[target] if loose else known.forms[target]
        if form in _FILLERS and not (unknown and opening) or name == itself:
            return
        if form in _REQUEST and opening and unknown:
            cost -= 0.5
        elif form in _FILLERS:
            cost += 1.0
        if name not in options or options[name][1] > cost:
            options[name] = (form, cost)

    decoded = _typed_keys(word)
    if decoded and known.words[decoded] >= 5 and (unknown or known.words[decoded] > 50 * max(1, words[itself])):
        options[known.plain_of[decoded] if loose else decoded] = (known.forms[decoded], 0.2)
    bare = plain == word
    if not loose:
        for other in known.spelled.get(plain, ())[:12]:
            add(other, 0.4 if bare else 1.0)
    if len(plain) >= 3:
        # No syllable ends in "â" or "ă", so "thuậ" lost its last letter.
        syllable = _looks_vietnamese(plain) and key[-2] not in 'âă'
        for near in sorted(known.near(plain), key=known.plain_words.get, reverse=True)[:40]:
            alike = near in _same_sound(plain)
            # A real word is not read as another one with a letter changed: "nấu ăn" is not "tàu ăn". A foreign word keeps its first letter.
            if not alike and (syllable and known.plain_words[plain] >= 3 or not unknown or near[0] != plain[0] and not _looks_vietnamese(near)):
                continue
            slip = (0.8 if alike else 0.8 + 0.5 * _distance(plain, near)) + (0 if unknown else 0.7)
            for other in known.spelled[near][:1 if loose else 6]:
                same = loose or other[-1] == key[-1]
                add(other, slip + (0 if same else 0.3 if bare else 0.6))
    return options


def _is_filler(word):
    return word in _FILLERS or word in _PLAIN_FILLERS


def _best_path(known, typed, options, loose, apart):
    """The likeliest word for every place, judged by how often neighbours stand together in the catalogue."""
    words = known.plain_words if loose else known.words
    layers = []
    for place, choices in enumerate(options):
        layer = {}
        for name, (form, cost) in choices.items():
            alone = 0.25 * log10(words[name] + 0.1) - cost
            if not place or place in apart or _is_filler(typed[place - 1].lower()) or _is_filler(form.lower()):
                before = max(layers[-1].items(), key=lambda found: found[1][0]) if layers else (None, (0.0, None))
                layer[name] = (before[1][0] + alone, before[0])
                continue
            score, best = max(((held[0] + log10(known.count(left, name, loose) + 0.1), left) for left, held in layers[-1].items()), key=lambda found: found[0])
            layer[name] = (score + alone, best)
        layers.append(layer)
    path, name = [], max(layers[-1], key=lambda found: layers[-1][found][0])
    for layer in reversed(layers):
        path.append(name)
        name = layer[name][1]
    return path[::-1]


def _proved(known, typed, names, place, loose, opening, apart):
    """Whether the neighbours, or the word's own fame when it has none, are proof enough to change what was typed."""
    word, name = typed[place].lower(), names[place]
    words = known.plain_words if loose else known.words
    itself = _plain(word) if loose else _cached_key(word)
    unknown = _is_unknown(known, word)
    plain = known.plain_of.get(name, name)
    if word.isascii() and word.endswith('s') and not _looks_vietnamese(word) and known.plain_words[word[:-1]] >= 3 and plain == word[:-1]:
        # "Futures" is the plural of a word the catalogue holds.
        return False
    if word.isascii() and plain == word + 's' and not _looks_vietnamese(word) and known.plain_words[plain] < 50:
        # "Script" is a word although only "scripts" stands in a title.
        return False

    def is_firm(near):
        # Two real words must not prove each other's change: "kính vạn hoa" is not "kinh văn hóa".
        other = typed[near].lower()
        return unknown or names[near] == (_plain(other) if loose else _cached_key(other)) or _is_unknown(known, other) or not loose and other.isascii()

    beside = [near for near in (place - 1, place + 1) if 0 <= near < len(typed) and max(near, place) not in apart and not _is_filler(typed[near].lower()) and is_firm(near)]
    new = [known.count(names[near], name, loose) if near < place else known.count(name, names[near], loose) for near in beside]
    old = [known.count(names[near], itself, loose) if near < place else known.count(itself, names[near], loose) for near in beside]
    english = any(not _looks_vietnamese(known.plain_of.get(names[near], names[near])) for near in beside)
    if english and word.isascii() and not loose and not name[:-1].isascii():
        return False
    if _typed_keys(word) and unknown and words[name] >= 5 and (loose and not english or max(new, default=0) >= 3 or len(typed) == 1):
        return True
    alike = _plain(word) == plain or plain in _same_sound(_plain(word))
    if beside and sum(new) >= (_CHANGED_RATIO / 2 if alike else _CHANGED_RATIO) * (sum(old) + 0.15):
        # "Mía" is a word no title holds, not a slip in "mưa". One letter off a real syllable takes both neighbours.
        real = not word.isascii() and not alike and _looks_vietnamese(_plain(word))
        if real and len(beside) < 2:
            return False
        if unknown and max(new) >= 3:
            return True
        # A common word is common for a reason: the new pair must outweigh every place the typed word stands in.
        fame = words[itself] if not word.isascii() or loose else 0
        if all(count >= 3 for count in new) and len(beside) > 1 and sum(new) >= 0.1 * fame:
            return True
        # "Lao" is nearly always followed by "động", so "lao đông" is a slip.
        whole = max(count / max(1, words[names[near]]) for count, near in zip(new, beside, strict=True))
        if _plain(word) == plain and max(new) >= max(50, 200 * sum(old)) and whole >= 0.5:
            return True
        # "Xe điên": hardly any record holds the typed word, and thousands hold the one with the same letters.
        if _plain(word) == plain and max(new) >= 8 and not any(old) and words[itself] <= 5 and words[name] >= 200 * max(1, words[itself]):
            return True
        if max(new) >= (20 if len(beside) == 1 else 100) and max(new) >= fame and not (len(beside) > 1 and any(old)):
            return True
    if not unknown:
        return False
    # "Cướp" is a word of its own, "sáhc" is not.
    if opening and (alike or not _looks_vietnamese(_plain(word))) and any(_plain(word) != _plain(request) and _distance(_plain(word), _plain(request)) <= 1 and name in (_plain(request), _cached_key(request)) for request in _REQUEST):
        return True
    if any(_is_unknown(known, typed[near].lower()) for near in beside):
        # "Paulo Coelho" is a name the catalogue lacks, not a slip in "Paul".
        return False
    foreign = not _looks_vietnamese(_plain(word)) and not _looks_vietnamese(plain)
    if plain in _NAMES and len(word) >= 4:
        return True
    far = _distance(_plain(word), plain)
    rivals = sorted((known.plain_words[near] for near in known.near(_plain(word)) if not _looks_vietnamese(near) and _distance(_plain(word), near) <= far), reverse=True)[:2]
    clear = len(rivals) < 2 or known.plain_words[plain] >= 3 * rivals[1] or known.plain_words[plain] == rivals[0] and far == 1
    return foreign and len(word) >= 5 and known.plain_words[plain] >= 8 and clear and not typed[place][:1].isupper()


def _completed(known, typed, names, place, loose, apart):
    """The word a fixed phrase wants here, when the typed one is a letter away and never stands in this place: "trí tuệ nhân tạp"."""
    def plain(near):
        return names[near] if loose else known.plain_of.get(names[near], names[near][:-1])
    word = plain(place)
    if typed[place].isupper() or len(word) < 3 or word in _SHORT or word in _KEEP or typed[place].lower() in _FILLERS or any(letter.isdigit() for letter in word):
        return None
    for table, near, far in ((known.after, place - 1, place - 2), (known.before, place + 1, place + 2)):
        if not 0 <= min(near, far) <= max(near, far) < len(typed) or any(edge in apart for edge in range(min(place, far) + 1, max(place, far) + 1)):
            continue
        if _is_filler(typed[near].lower()) or _is_filler(typed[far].lower()):
            # "Sách nào" leads to "hay" and to every other word.
            continue
        wanted = table.get((plain(far), plain(near)) if near < place else (plain(near), plain(far)))
        if not wanted or wanted == word or _distance(word, wanted) > 1:
            continue
        other = 2 * place - near
        seen = known.plain_pairs[(plain(near), word) if near < place else (word, plain(near))]
        # "Kỹ năng giao dịch": the word beside it on the other side may be the reason for it.
        if seen or 0 <= other < len(typed) and max(place, other) not in apart and known.plain_pairs[(word, plain(other)) if near < place else (plain(other), word)] >= 3:
            continue
        if loose:
            return wanted
        return max(known.spelled[wanted], key=lambda key: known.pairs[(names[near], key) if near < place else (key, names[near])])
    return None


def _joined(known, text):
    """"Auto cad" and "block chain" are written as one word."""
    def join(match):
        left, right = match[1], match[2]
        whole = _plain(left + right)
        if (known.plain_words[whole] >= 5 and not _looks_vietnamese(whole) and not (_looks_vietnamese(_plain(left)) and _looks_vietnamese(_plain(right)) and known.plain_words[whole] < 50)
                and known.plain_words[whole] >= 5 * known.plain_pairs[_plain(left), _plain(right)]):
            return left + right.lower()
        return match[0]
    return re.sub(r'\b([a-zA-Z]{2,12})[ -]([a-zA-Z]{2,12})\b', join, text)


# Two accepted spellings of one word, and a tone on the other vowel. The catalogue mostly writes the second way.
_VARIANTS = (
    (re.compile(r'(?<!\w)(quản|nguyên|vật|tâm|địa|pháp|xử|sinh|cơ|hợp|triết|trợ|đạo|dược|bệnh|đại|chân)(\s+)lí(?!\w)', re.IGNORECASE), r'\1\2lý'),
    (re.compile(r'(?<!\w)(cơ\s+)lí(?=\s+thuyết)|(?<!\w)(sách\s+|môn\s+|về\s+)?lí(?=\s+(?:thuyết|luận|do)(?!\w))', re.IGNORECASE), lambda match: f'{match[1] or match[2] or ""}lý'),
    (re.compile(r'(?<!\w)(k)ĩ(?=\s+(?:thuật|năng|sư|xảo|nghệ))', re.IGNORECASE), r'\1ỹ'),
)
_PHRASES = tuple((re.compile(pattern, re.IGNORECASE), plain) for pattern, plain in (
    (r'\bgia\s+hạng\b(?!\s+(?:nặng|nhẹ|mục))', 'gia hạn'), (r'\bgia\s+hang(?=\s+(?:sach|muon|them|tai lieu|giup|gium|online|bao))', 'gia han'),
    (r'\bn(?:ữ|ử)a\s+(?=giá\b)', 'nửa '),
    (r'\bnhưng\s+(?=(?:gì|sách|cuốn|tài liệu|loại|quyển|dịch vụ|ai)\b)', 'những '),
    (r'\b(?:cuống|cuông|cuóng|quốn|cuốm|quyễn|quyễng)\s+(?=(?:sách|này|đó|nào|giáo trình|truyện|tiểu thuyết|về|số|đầu)\b)', 'cuốn '),
    (r'(?<=theo )(?:aap|appa|apaa)\b|(?<=trích dẫn )(?:aap|appa|apaa)\b|(?<=trich dan )(?:aap|appa|apaa)\b', 'APA'),
    (r'\bc\s+(?:plus\s+plus|cộng\s+cộng|cong\s+cong)(?!\w)', 'C++'),
))


def _read(known, message):
    text, repaired = plain_chat(message), []
    for pattern, plain in _VARIANTS:
        text = pattern.sub(plain, text)
    # "Gíao" and "giáo" hold the same letters and the same tone.
    text = _WORD.sub(lambda match: _like_typed(match[0], form) if not match[0].isascii() and match[0].lower() not in _FILLERS and known.words[key := _cached_key(match[0].lower())] >= 20
                     and (form := known.forms[key]) != match[0].lower() else match[0], text)
    plain_text = text
    for pattern, plain in _PHRASES:
        repaired += [(match[0], plain) for match in pattern.finditer(text)]
        text = pattern.sub(plain, text)
    whole = _joined(known, text)
    if whole != text:
        repaired.append((text, whole))
        text = whole
    loose = text.isascii()
    spans = list(_WORD.finditer(text))
    if not spans or len(spans) > 40:
        return Reading(message)
    # Words run together come apart first, so that their parts have neighbours.
    for match in reversed(spans):
        word = match[0].lower()
        # "Ngoanh" is one syllable, however rare.
        name = match[0][:1].isupper() and match.start() and not text.istitle()
        # "Guido" is somebody, not "gửi đồ".
        parts = () if name or _looks_vietnamese(_plain(word)) else _split(known, word, word.isascii())
        if not parts:
            continue
        beside = [_plain(other[0]) for other in spans if other.end() + 1 == match.start() or other.start() == match.end() + 1]
        slip = any(known.plain_pairs[near, other] + known.plain_pairs[other, near] >= 3 for near in known.near(_plain(word)) for other in beside)
        apart = min(known.plain_pairs[_plain(left), _plain(right)] for left, right in pairwise(parts))
        # "Machin learning" is a slip in "machine", not "mạch in". "Bêtông" does stand in a few records, "bê tông" in thousands.
        if known.plain_words[_plain(word)] < 3 and not slip or apart >= 10 * max(1, known.plain_words[_plain(word)]) and apart >= 50:
            text = f"{text[:match.start()]}{' '.join(parts)}{text[match.end():]}"
            repaired.append((match[0], ' '.join(parts)))
    spans = list(_WORD.finditer(text))
    typed = [match[0] for match in spans]
    if sum(bool(_typed_keys(word)) and known.plain_words[_plain(word)] < 3 for word in typed) >= 2 and loose:
        # The keyboard was set wrong for the whole message, so every word carries its keys.
        loose = False
        typed = [known.forms.get(_typed_keys(word), word) if known.words[_typed_keys(word)] >= 5 and known.words[_typed_keys(word)] > known.plain_words[_plain(word)] else word for word in typed]
    apart = {place for place in range(1, len(spans)) if not text[spans[place - 1].end():spans[place].start()].isspace()}
    options = [_options(known, word, loose, place < 6, text.isupper()) for place, word in enumerate(typed)]
    names = _best_path(known, typed, options, loose, apart)
    itself = [_plain(word) if loose else _cached_key(word.lower()) for word in typed]
    for _ in range(2):
        # A change that is not proved goes back, which may take the proof from the one beside it.
        for place in range(len(names)):
            if names[place] != itself[place] and not _proved(known, typed, names, place, loose, place < 6, apart):
                names[place] = itself[place]
    for place in range(len(names)):
        if names[place] == itself[place] and (wanted := _completed(known, typed, names, place, loose, apart)):
            names[place] = wanted
            options[place][wanted] = (known.forms.get(wanted, wanted), 0.0)
    fixed, changed = text, []
    for place in range(len(spans) - 1, -1, -1):
        form = typed[place] if names[place] == itself[place] else _like_typed(typed[place], options[place][names[place]][0])
        if form != spans[place][0]:
            fixed = fixed[:spans[place].start()] + form + fixed[spans[place].end():]
            changed.append((spans[place][0], form))
    changed = (*repaired, *reversed(changed))
    return Reading(fixed, changed) if changed else Reading(plain_text if plain_text != plain_chat(message) else message)


_LEAVE = re.compile(r'["“”«»`{}<>=\\]|://|@|\n')


def without_request(message):
    """"Tìm sách về X" as X."""
    return _BOOKS_ABOUT.sub('', unicodedata.normalize('NFC', message)).strip(' .!?')


def subject_words(message):
    return _WORD.findall(without_request(message).lower())


def read(state, message):
    """The message as meant. Quoted words, addresses and long texts stay as they are."""
    if not message or len(message) > 300 or _LEAVE.search(message):
        return Reading(message)
    if message.isascii() and re.match(r'(?i)^(?:i |we |where can i |how (?:do|can) i |can i )', message) and re.search(r'(?i)\b(?:library|student card|loans|ebooks?|pdf)\b', message):
        return Reading(message)
    known = speller(state)
    if not known.enough:
        return Reading(message)
    reading = known.read(unicodedata.normalize('NFC', message))
    # "Phương pháp bottom-up" and "CO2" are headings as typed. "Khoa luận" stands there once by mistake: its repair is a heading too.
    if reading.changed and known.is_heading(subject_words(message)) and not known.is_heading(subject_words(reading.text)):
        return Reading(message)
    return reading


def guesses(state, text, limit=3):
    """Other readings of a message nothing was found for: each word the catalogue does not hold, as the most common words one slip away."""
    if not text or len(text) > 300 or _LEAVE.search(text):
        return []
    known, found = speller(state), []
    if not known.enough:
        return []
    for match in _WORD.finditer(text):
        word, plain = match[0].lower(), _plain(match[0])
        if match[0].isupper() and not text.isupper():
            continue  # "ETD" is an abbreviation, not a slip
        if len(plain) < 3 or any(letter.isdigit() for letter in word) or word in _FILLERS or word in _CHAT_WORDS or plain in _SHORT or not _is_unknown(known, word):
            continue
        near = sorted(known.near(plain) | ({plain} if known.plain_words[plain] >= 3 else set()), key=lambda other: (_distance(plain, other), -known.plain_words[other]))
        for other in near[:3]:
            form = other if text.isascii() else known.forms[known.spelled[other][0]]
            if known.plain_words[other] >= 5 and form not in _FILLERS:
                found.append((_distance(plain, other) - (form in _REQUEST), -known.plain_words[other], f'{text[:match.start()]}{form}{text[match.end():]}'))
    return list(dict.fromkeys(guess for _, _, guess in sorted(found)))[:limit]
