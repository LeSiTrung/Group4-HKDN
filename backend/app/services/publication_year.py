"""Publication years next to a subject: "sách python sau 2020", "giáo trình in từ 2015 đến 2020", "trong 5 năm gần đây"."""
import re
import unicodedata
from dataclasses import dataclass

from .knowledge import today

_Y = r'(?:19|20)\d\d'
_IN = r'(?:(?<!việt )(?<!viet )n[ăa]m\s+)?'
_PRINTED = r'(?:xuất bản|xuat ban|phát hành|phat hanh|ra đời|ra doi|ra mắt|ra mat|công bố|cong bo|biên soạn|bien soan|bảo vệ|bao ve|in|ra|xb)'
_INTRO = (rf'(?:(?:(?:được|duoc|có|co|mà|ma|của|cua)\s+)*(?:n[ăa]m\s+)?{_PRINTED}\s+)?'
          r'(?:(?:vào|vao|trong|khoảng|khoang|giai đoạn|giai doan|khoảng thời gian|khoang thoi gian)\s+)*')
_ONWARDS = (r'(?:trở đi|tro di|trở lại đây|tro lai day|trở lại|tro lai|đến nay|den nay|tới nay|toi nay|trở về sau|tro ve sau|về sau|ve sau|trở lên|tro len|'
            r'đổ lại đây|do lai day|đổ lại|do lai|đến giờ|den gio)')
_COUNT = r'(?P<count>\d{1,2}|một|mot|hai|ba|bốn|bon|năm|nam|mười|muoi)'
_NUMBERS = {'mot': 1, 'hai': 2, 'ba': 3, 'bon': 4, 'nam': 5, 'muoi': 10}
_I = re.IGNORECASE
_RANGE = re.compile(rf'\s+{_INTRO}(?:(?:từ|tu|from|between)\s+)?{_IN}(?P<first>{_Y})\s*(?:-|–|—|đến|den|tới|toi|to|and)\s*(?:hết\s+|het\s+)?{_IN}(?P<last>{_Y})\b', _I)
_RECENT = re.compile(
    rf'\s+{_INTRO}(?:(?:trong vòng|trong vong|vòng|vong)\s+)?{_COUNT}\s+n[ăa]m\s+(?:gần đây nhất|gan day nhat|gần đây|gan day|gần nhất|gan nhat|vừa qua|vua qua|qua|{_ONWARDS})'
    rf'|\s+{_INTRO}(?:không quá|khong qua|không cũ hơn|khong cu hon|dưới|duoi|trong vòng|trong vong)\s+(?P<within>\d{{1,2}})\s+n[ăa]m\b(?!\s+{_Y})'
    r'|\s+(?:published\s+|printed\s+)?(?:in|from|within|over)\s+the\s+(?:last|past)\s+(?P<years>\d{1,2})\s+years', _I)
_SINCE = re.compile(
    rf'\s+{_INTRO}(?P<way>kể từ|ke tu|từ|tu|sau|mới hơn|moi hon)\s+{_IN}(?P<year>{_Y})\b(?:\s+{_ONWARDS})?'
    rf'|\s+{_INTRO}{_IN}(?P<year2>{_Y})\s+{_ONWARDS}'
    rf'|\s+(?:published\s+|printed\s+)?(?P<way2>after|since|newer than)\s+(?P<year3>{_Y})\b', _I)
_UNTIL = re.compile(
    rf'\s+{_INTRO}(?P<way>trước|truoc|cũ hơn|cu hon|đến hết|den het|đến|den|tới|toi)\s+{_IN}(?P<year>{_Y})\b'
    rf'|\s+{_INTRO}{_IN}(?P<year2>{_Y})\s+(?:trở về trước|tro ve truoc|về trước|ve truoc|trở xuống|tro xuong)'
    rf'|\s+(?:published\s+|printed\s+)?(?P<way2>before|older than)\s+(?P<year3>{_Y})\b', _I)
_EXACT = re.compile(
    rf'\s+{_INTRO}(?<!việt )(?<!viet )n[ăa]m\s+(?P<year>{_Y})\b|\s+(?:n[ăa]m\s+)?{_PRINTED}\s+(?P<year2>{_Y})\b|\s+(?:published|printed)\s+in\s+(?P<year3>{_Y})\b', _I)
_THIS_YEAR = re.compile(rf'\s+(?:(?:của|cua)\s+)?{_INTRO}(?:n[ăa]m\s+)(?P<which>nay|ngoái|ngoai|trước|truoc)(?=\s|[?.!,]|$)', _I)
_BARE = re.compile(rf'\s+(?P<year>{_Y})(?=\s*[?.!]*\s*$)')


@dataclass(frozen=True)
class Period:
    since: int
    until: int
    # The question without the years, and the years as typed.
    rest: str
    typed: str
    # Only "2021" at the end. It may belong to the title, as in "Excel 2010".
    bare: bool = False


def period_label(since, until):
    if since and since == until:
        return f'năm {since}'
    return ' '.join(filter(None, (f'từ năm {since}' if since else '', f'đến năm {until}' if until else '')))


def read_period(question):
    """The years asked for, or None. "Từ" includes the year named, "sau" and "trước" do not."""
    text = f' {unicodedata.normalize("NFC", question).strip()}'
    if not re.search(r'\d', text) and not re.search(r'(?i)\bn[ăa]m (?:nay|ngoái|ngoai|trước|truoc|gần|gan|trở|tro|qua|vừa|vua|đổ|do)\b', text):
        return None

    def year(match, *names):
        return next(int(match[name]) for name in names if match[name])

    def period(match, since, until, bare=False):
        rest = re.sub(r'\s+', ' ', f'{text[:match.start()]} {text[match.end():]}').strip()
        return Period(since, until, rest, match[0].strip(), bare)

    if match := _RANGE.search(text):
        first, last = sorted((int(match['first']), int(match['last'])))
        return period(match, first, last)
    if match := _RECENT.search(text):
        typed = next(filter(None, (match['count'], match['within'], match['years'])))
        plain = unicodedata.normalize('NFD', typed.lower()).encode('ascii', 'ignore').decode()
        return period(match, today().year - (int(typed) if typed.isdigit() else _NUMBERS[plain]), 0)
    if match := _SINCE.search(text):
        way = (match['way'] or match['way2'] or '').lower()
        return period(match, year(match, 'year', 'year2', 'year3') + (way in ('sau', 'mới hơn', 'moi hon', 'after', 'newer than')), 0)
    if match := _UNTIL.search(text):
        way = (match['way'] or match['way2'] or '').lower()
        before = way in ('trước', 'truoc', 'cũ hơn', 'cu hon', 'before', 'older than')
        return period(match, 0, year(match, 'year', 'year2', 'year3') - before)
    if match := _EXACT.search(text):
        named = year(match, 'year', 'year2', 'year3')
        return period(match, named, named)
    if match := _THIS_YEAR.search(text):
        named = today().year - (match['which'].lower() != 'nay')
        return period(match, named, named)
    if match := _BARE.search(text):
        return period(match, int(match['year']), int(match['year']), bare=True)
    return None
