"""What a reader needs, said without "sách về X".

"Sách dạy cách X", "mình muốn đọc gì đó về X", "có gì về X không" and "đề thi X" all ask for books about X. "Không lấy luận văn" and
"của NXB Y" say which of those books to keep. `plain_need` rewrites the first group as text the ordinary search answers. `read_limits`
returns the topic with its limits.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from .asked_subject import (
    _ABOUT,
    _ABOUT_LIBRARY,
    _COPY,
    _LEAD,
    _NOUN,
    _any,
    _fold,
    _run_of,
    asked_subject,
    bare_subject,
    plain_request,
)
from .book_wording import LANGUAGES, parse_language_request
from .catalog import _get_catalog_revision, normalize_catalog
from .catalog_tables import Table
from .topic_request import is_thesis


@dataclass(frozen=True)
class Refinement:
    topic: str = ''
    kind: str = 'all'
    since: int = 0
    until: int = 0
    language: str = ''
    newest: bool = False
    level: str = ''
    more: bool = False
    shown: tuple = field(default_factory=tuple)
    label: str = ''
    words: tuple = ()
    without: tuple = ()  # kinds left out, such as theses
    other: str = ''  # a topic left out
    publisher: str = ''
    within: frozenset = frozenset()  # the records of that publisher
    available: bool = False
    count: int = 0  # how many titles were asked for

    @property
    def filtered(self):
        return bool(self.available or self.kind != 'all' or self.since or self.until or self.language or self.newest or self.level or self.more or self.without or self.other or self.within)


_YOU = _any('em e mình tôi tớ bạn')
# "Cách X" says how. "Cách mạng" and "cách nhiệt" are words of their own.
_HOW = (
    rf'{_any("cách cách_làm_sao cách_làm_sao_để cách_để cách_thức làm_sao làm_sao_để làm_thế_nào làm_thế_nào_để làm_cách_nào làm_cách_nào_để tại_sao vì_sao lý_do lý_do_vì_sao lý_do_tại_sao")}'
    r'(?!\s+(?:mạng|mang|nhiệt|nhiet|âm|am|điện|dien|ly|tử|tu|trở|tro|thủy|thuy|xa|tân|tan)(?!\w))')
_TEACHES = (
    rf'(?:(?:{_any("dạy hướng_dẫn chỉ_dẫn chỉ giải_thích trình_bày nói bày giúp")}\s+(?:{_any("cho")}\s+)?(?:{_YOU}\s+)?(?:{_any("về")}\s+)?)?{_HOW}'
    rf'|{_any("dạy")}(?!\s+(?:học|hoc|nghề|nghe|và|va|con|trẻ|tre|kèm|kem)(?!\w))(?:\s+{_any("về")})?'
    rf'|{_any("hướng_dẫn trình_bày giải_thích")}\s+{_any("về")}'
    rf'|{_any("giúp")}(?!\s+(?:{_YOU}|với|voi|về|ve|nhé|nhe|nha|ạ|a|đi|di|hiểu|hieu|học|hoc|nắm|nam|làm|lam|cải|cai|nâng|nang|rèn|ren)(?!\w)))')
_WHICH = r'(?:\s+(?:gì|gi|nào|nao))?'
_TAUGHT = re.compile(rf'^(?P<head>(?:{_LEAD}\s+)*?(?:{_NOUN}|{_COPY}){_WHICH})\s+(?:{_ABOUT}\s+)?{_TEACHES}\s+(?P<topic>\S.*)$', re.IGNORECASE)
_LEARN_HOW = re.compile(rf'^(?P<head>(?:{_LEAD}\s+)*?(?:{_any("học tự_học tìm_hiểu biết")}))\s+(?:{_ABOUT}\s+)?{_HOW}\s+(?P<topic>\S.*)$', re.IGNORECASE)
# Something done with a document here, not a subject.
_USE = re.compile(r'^(?:tải|tai|mở|mo|đọc|doc|xem|in|tìm|tim|mua|lấy|lay|nộp|nop|đăng|dang|photo|tra|đặt|dat|trích dẫn|trich dan|dùng|dung|sử dụng (?:web|opac|chatbot|thư viện))(?!\w)', re.IGNORECASE)

_SOMETHING = _any('thêm gì_đó cái_gì_đó gì cái_gì một_chút chút một_ít ít mấy_thứ vài_thứ điều_gì_đó')
_WANTS = re.compile(rf'^(?:{_LEAD}\s+)*?(?:{_any("đọc xem tham_khảo tìm_đọc tìm_hiểu tìm kiếm")})\s+(?:{_SOMETHING}\s+)+{_ABOUT}\s+(?P<topic>\S.*)$', re.IGNORECASE)
_ANYTHING = re.compile(
    rf'^(?:{_LEAD}\s+)*?{_any("có còn")}\s+{_any("gì cái_gì thứ_gì gì_đó")}(?:\s+{_any("hay mới thú_vị để_đọc đọc hay_ho")})*\s+{_ABOUT}\s+(?P<topic>\S.*)$', re.IGNORECASE)
_STUDIES = re.compile(rf'^(?:{_any("các những tìm có xem mấy")}\s+)*{_any("nghiên_cứu công_trình_nghiên_cứu bài_nghiên_cứu")}{_WHICH}\s+{_any("về")}\s+(?P<topic>\S.*)$', re.IGNORECASE)

_IMPROVES = re.compile(
    rf'^(?:(?:{_YOU}|{_any("đang muốn cần định")})\s+)*(?:{_any("cải_thiện nâng_cao rèn_luyện trau_dồi phát_triển")})\s+(?:(?:thêm|them)\s+)?'
    rf'(?P<skill>{_any("kỹ_năng kĩ_năng")}\s+)?(?:{_any("khả_năng trình_độ kiến_thức vốn")}\s+)?(?:{_any("về")}\s+)?(?P<topic>\S.*)$', re.IGNORECASE)

_WHEN = _any('thi cuối_kỳ giữa_kỳ cuối_kì giữa_kì hết_môn kết_thúc_môn kết_thúc_học_phần học_kỳ mẫu có_đáp_án và_đáp_án có_lời_giải tham_khảo')
_EXAM = re.compile(
    rf'^(?:{_LEAD}\s+)*?(?:(?:{_NOUN}|{_COPY}){_WHICH}\s+(?:{_any("để dùng_để phục_vụ cho_việc")}\s+)?{_any("ôn_thi ôn_tập luyện_thi")}|{_any("đề_thi đề_kiểm_tra đề_cương_ôn_tập đề_cương đề_ôn đề_ôn_tập")})'
    rf'(?:\s+{_WHEN})*(?:\s+{_any("môn học_phần của_môn cho_môn")})?\s+(?P<topic>\S.*)$', re.IGNORECASE)
# "Mai em thi X rồi, cứu", "học mãi không vô môn X": books for that course.
_EXAM_SOON = re.compile(
    rf'^(?:(?:{_YOU}|{_any("ad ơi dạ alo help cứu trời")})\s+)*+(?:{_any("sắp sắp_tới sắp_phải chuẩn_bị gần mai ngày_mai mốt tuần_sau tuần_tới tháng_sau tháng_tới cuối_tuần cuối_tháng hôm_nay chiều_nay sáng_mai chiều_mai")}\s+|(?:còn\s+|con\s+)?\d+\s+(?:ngày|ngay|hôm|hom|tuần|tuan)\s+(?:nữa|nua)\s+)'
    rf'(?:(?:{_YOU}|{_any("phải là có sẽ")})\s+)*(?:{_any("thi kiểm_tra")})\s+(?:{_any("cuối_kỳ giữa_kỳ cuối_kì giữa_kì hết_môn kết_thúc_môn lại")}\s+)*(?:(?:môn|mon)\s+)?(?P<topic>[^,.;?!]{{2,60}}?)'
    rf'(?:[,.!]?\s+(?:{_any("rồi mà chưa_học_gì chưa_học chưa_ôn_gì chưa_biết_gì chưa_ôn không_biết_gì cứu cứu_em cứu_mình giúp giúp_em giúp_mình với ạ ad huhu hic help làm_sao phải_làm_sao đây giờ lo_quá sợ_quá quá")}))*\s*[.!?]*$', re.IGNORECASE)
_HARD_COURSE = re.compile(
    rf'^(?:(?:{_YOU}|{_any("ad ơi dạ sao")})\s+)*+(?:(?:học|hoc|đọc|doc)\s+)?(?:{_any("mãi hoài vẫn cứ")}\s+)*(?:không|khong|ko|chưa|chua|chẳng|chang)\s+(?:{_any("vô vào hiểu nổi theo_kịp tiếp_thu nắm được hiểu_gì")}\s+)+(?:{_any("gì về")}\s+)*(?:môn|mon|học phần|hoc phan)\s+(?P<topic>[^,.;?!]{{2,60}}?)'
    rf'(?:[,.!]?\s+(?:{_any("thì giờ phải làm_sao làm_gì làm_sao_đây nên đọc_gì học_sao cứu cứu_em giúp giúp_em với ạ ad hết gì_hết cả huhu quá rồi")}))*\s*[.!?]*$', re.IGNORECASE)
_DRIVING_TEST = re.compile(rf'^(?:(?:{_YOU}|{_any("sắp mai tuần_sau đang muốn cần định có sách tài_liệu tìm để đề")})\s+)*(?:{_any("thi học ôn ôn_thi học_thi")})\s+(?:{_any("lý_thuyết lấy")}\s+)*{_any("bằng_lái bằng_lái_xe lái_xe bằng_xe_máy bằng_b1 bằng_b2 bằng_a1")}(?:\s+(?:{_any("không ko ạ rồi máy oto ô_tô")}))*\s*[?.!]*$', re.IGNORECASE)
# "Sắp thi rồi, thư viện mở khuya không" is after a place, "sắp thi bằng lái" after no course.
_NOT_EXAM = re.compile(rf'(?<!\w)(?:{_any("thư_viện mở_cửa chỗ ở_đâu bằng_lái lái_xe đấu rồi mượn trả gia_hạn không ko sách tài_liệu giáo_trình đề")})(?!\w)', re.IGNORECASE)
# "Gợi ý sách cho sinh viên logistics năm 1": the field is the subject.
_FOR_MAJOR = re.compile(
    rf'^(?:(?:{_LEAD}|{_any("gợi_ý giới_thiệu tư_vấn đề_xuất nên_đọc")})\s+)*?(?:{_NOUN}|{_COPY}){_WHICH}(?:\s+(?:{_any("hay tốt phù_hợp nên_đọc")}))*\s+(?:(?:dành|danh)\s+)?cho\s+(?:{_any("các bạn tân")}\s+)*(?:sinh viên|sinh vien|sv)\s+(?:(?:năm|nam)\s+(?:\d|nhất|nhat|hai|ba|tư|tu|cuối|cuoi)\s+)?'
    rf'(?:(?:học|hoc|ngành|nganh|khoa|chuyên ngành|chuyen nganh)\s+)*(?!(?:năm|nam|mới|moi|nghèo|ngheo|quốc tế|quoc te|nước ngoài|nuoc ngoai|trường|truong|uth|đọc|doc|không|khong|ko|k)(?!\w))(?P<topic>[^,.;?!]{{2,50}}?)(?:\s+(?:năm|nam)\s+(?:\d|nhất|nhat|hai|ba|tư|tu|cuối|cuoi))?(?:\s+(?:{_any("đọc với ạ nhé nha đi")}))*\s*[.!?]*$', re.IGNORECASE)
_NOT_COURSE = re.compile(r'^(?:các|cac|những|nhung|năm|nam|của|cua|trường|truong|cũ|cu|mới|moi|ở|o|tại|tai|thì|thi|đại học|dai hoc|cao học|cao hoc|thpt|bằng|bang)(?!\w)', re.IGNORECASE)

_FOR_FIELD = re.compile(rf'^(?:{_LEAD}\s+)*?{_NOUN}{_WHICH}\s+(?:{_any("dành")}\s+)?{_any("cho")}\s+(?:{_any("dân người_học người_làm nghề")}\s+)+(?P<topic>\S.*)$', re.IGNORECASE)
_WRITING = re.compile(
    rf'^(?:{_LEAD}\s+)*?(?:{_any("hướng_dẫn cách làm_sao_để làm_sao quy_trình các_bước chỉ dạy")}\s+(?:{_YOU}\s+)?)+(?:{_any("viết làm")})\s+'
    rf'(?P<paper>{_any("luận_văn khóa_luận khoá_luận luận_án đồ_án tiểu_luận báo_cáo_thực_tập")})(?:\s+{_any("tốt_nghiệp thạc_sĩ cho_đúng tốt")})*(?:\s+{_any("thế_nào như_thế_nào sao vậy ạ")})*\s*[?.!]*$', re.IGNORECASE)
# "Mình học ngành logistics" and nothing else: books of that field are the best first answer.
_FIELD_ONLY = re.compile(
    rf'^(?:(?:{_YOU}|{_any("dạ là đang hiện sinh_viên sv học theo_học tân_sinh_viên")})\s+)++(?:(?:năm|nam|khóa|khoá|khoa|k)\s*(?:\d+|nhất|nhat|hai|ba|tư|tu|cuối|cuoi)\s+)?'
    rf'(?:(?:của|cua|học|hoc)\s+)*(?:khoa|ngành|nganh|chuyên ngành|chuyen nganh)\s+(?P<topic>[^,.;?!]{{2,60}}?)(?:\s+(?:ạ|a|nhé|nhe))*\s*[.!]*$', re.IGNORECASE)
_WHO_FIRST = re.compile(rf'^(?:{_YOU}|toi|minh)\s+(?:là|la|học|hoc)\s+[^,.;?!]{{2,50}},\s*(?P<rest>\S.*)$', re.IGNORECASE)

# "Mất gốc" means starting over, not a subject.
_LOST_BASICS = re.compile(
    rf'^(?:(?:{_LEAD}\s+)*?{_NOUN}{_WHICH}\s+(?:(?P<before>\S.*?)\s+)?(?:(?:dành|danh)\s+)?(?:cho|cua|của)\s+(?:(?:người|nguoi|{_YOU}|sinh viên|sinh vien)\s+)*(?:(?:bị|bi|đã|da)\s+)?(?:mất|mat)\s+(?:gốc|goc)(?:\s+(?:môn\s+|mon\s+)?(?P<after>\S.*?))?'
    rf'|(?:{_YOU}\s+)?(?:(?:bị|bi|đang|dang)\s+)*(?:mất|mat)\s+(?:gốc|goc)\s+(?:môn\s+|mon\s+)?(?P<only>\S.*?)(?:\s*,\s*|\s+)(?:(?:thì|thi|nên|nen|cần|can|có|co|muốn|muon|xin|cho|{_YOU})\s+)*(?:(?:đọc|doc|học|hoc|tìm|tim|mua|mượn|muon)\s+)?{_NOUN}(?:\s+(?:gì|gi|nào|nao|không|khong|ạ|a))*)\s*[?.!]*$', re.IGNORECASE)
_AUDIENCE = re.compile(
    r'\s+(?:(?:dành|danh)\s+)?cho\s+(?:(?:các|cac)\s+)?(?:(?:bạn|ban)\s+)?(?:sinh viên|sinh vien|người đi làm|nguoi di lam|dân văn phòng|dan van phong|người lớn|nguoi lon|học sinh|hoc sinh)'
    r'(?:\s+(?:năm|nam)\s+\w+)?(?=\s*(?:(?:không|khong|ko|ạ|a|nhé|nhe|với|voi)\s*)*[?.!]*$)', re.IGNORECASE)
_IT = re.compile(r'^(?:it|cntt)$', re.IGNORECASE)
# "Sách cùng chủ đề với python" names the subject. "Cùng chủ đề với cuốn này" names a book.
_SAME_SUBJECT = re.compile(
    rf'^(?:{_LEAD}\s+)*?(?:(?:{_NOUN}|{_COPY}){_WHICH}\s+)?(?:khác\s+|khac\s+)?(?:cùng|cung|chung)\s+(?:{_any("chủ_đề đề_tài lĩnh_vực thể_loại môn ngành loại")})\s+(?:{_any("với như về là")}\s+)?'
    r'(?!(?:cuốn|cuon|quyển|quyen|sách|sach|này|nay|đó|do|trên|tren|kia|ấy|ay|vừa|vua)(?!\w))(?P<topic>\S.*)$', re.IGNORECASE)
# "Em là sinh viên năm nhất ngành công nghệ thông tin, gợi ý vài cuốn": the field is the subject.
_STORIES = (
    'truyện', 'truyện tranh', 'truyện ngắn', 'truyện dài', 'truyện cổ tích', 'truyện cười', 'truyện dân gian', 'truyện trinh thám', 'truyện ma',
    'tiểu thuyết', 'thơ', 'thơ ca', 'văn học', 'trinh thám', 'ngôn tình', 'kiếm hiệp', 'tản văn', 'hồi ký', 'du ký')
_STORY = _any(' '.join(name.replace(' ', '_') for name in _STORIES))
_STORY_NAMES = {_fold(name): name for name in _STORIES}
# "Em đang làm slide về cảng biển", "cô giao bài tập lớn về cầu dầm": the subject of the work is the subject of the books.
_WORK = _any('slide bài_thuyết_trình thuyết_trình báo_cáo bài_báo_cáo tiểu_luận bài_tiểu_luận đồ_án đồ_án_môn_học bài_tập_lớn khóa_luận luận_văn đề_tài đề_tài_nghiên_cứu seminar project dự_án nghiên_cứu nghiên_cứu_khoa_học bài_tập bài')
_WORKS_ON = re.compile(
    rf'^(?:(?:{_YOU}|{_any("nhóm lớp tụi bọn chúng dạ thầy cô giáo giảng_viên bảo giao yêu_cầu cho phải đang sắp cần muốn định được bị có một cái bài")})\s+)+(?:(?:{_any("làm viết soạn chuẩn_bị nghiên_cứu thực_hiện nộp thuyết_trình trình_bày")})\s+)*'
    rf'(?:(?:một|mot|cái|cai|bài|bai)\s+)?{_WORK}(?:\s+{_WORK})?(?:\s+(?:cuối kỳ|cuoi ky|giữa kỳ|giua ky|tốt nghiệp|tot nghiep|nhóm|nhom))?\s+(?:{_any("về với_đề_tài với_chủ_đề đề_tài chủ_đề môn")})\s+(?P<topic>\S.*)$', re.IGNORECASE)
# "Ba em thích đọc sách lịch sử": somebody else reads, the subject is the same.
_SOMEBODY = re.compile(
    rf'^(?:{_any("ba bố má mẹ cha anh chị em_gái em_trai em_họ bạn bạn_gái bạn_trai con cháu ông bà vợ chồng thầy cô")}\s+)+(?:{_YOU}\s+)?(?:(?:đang|dang|rất|rat|hay|cũng|cung|mới|moi)\s+)*(?={_any("muốn thích cần tìm mê")}\s+(?:{_any("đọc tìm học xem mượn mua kiếm")}\s+)?(?:{_NOUN}|{_STORY})(?!\w))', re.IGNORECASE)
_FIELD_FIRST = re.compile(
    rf'^(?:(?:{_YOU}|{_any("dạ là đang hiện sinh_viên sv học theo_học tân_sinh_viên")})\s+)+(?:(?:năm|nam|khóa|khoá|khoa|k)\s*(?:\d+|nhất|nhat|hai|ba|tư|tu|cuối|cuoi)\s+)?(?:(?:của|cua|khoa|ngành|nganh|chuyên ngành|chuyen nganh)\s+)+'
    rf'(?P<topic>[^,.;?!]+?)\s*(?:[,.;]\s*|\s+)(?:(?:{_YOU}|{_any("xin cho nhờ muốn cần thì nên có ad thư_viện hãy")})\s+)*{_any("gợi_ý giới_thiệu tư_vấn đề_xuất nên_đọc đọc tìm chỉ")}'
    rf'(?:\s+(?:{_YOU}|{_any("giúp cho vài mấy một_số một_vài một_ít những các cuốn quyển sách tài_liệu giáo_trình hay phù_hợp với nhé nha ạ đi nào gì để_đọc tham_khảo để_tham_khảo nên_đọc cần_đọc thêm được không ko")}|\d+))*\s*[?.!]*$', re.IGNORECASE)
_OFFICE = r'(?:ms\s+|microsoft\s+)?(?:word|excel|power\s?point)'
_OFFICE_APPS = re.compile(rf'^(?:(?:{_LEAD}|{_NOUN}|{_ABOUT}|{_any("học tự_học dạy hướng_dẫn sử_dụng dùng cách")})\s+)*+{_OFFICE}(?:\s*(?:[,&+]\s*|(?<!\w)(?:và|va|với|voi|hay|hoặc|hoac)\s+)?(?<!\w){_OFFICE})+(?:\s+(?:cơ bản|co ban|không|khong|ko|ạ|a))*(?:\s+cho người mới.*)?\s*[?.!]*$', re.IGNORECASE)
# "Tiếng Anh hàng hải" on its own.
_TONGUE_OF = re.compile(rf'^(?:tiếng|tieng)\s+(?:{"|".join(name.split()[1] for name in LANGUAGES.values())}|{"|".join(LANGUAGES)})(?:\s+[^\W\d_]+){{1,5}}$', re.IGNORECASE)
_NOT_FIELD = re.compile(r'(?<!\w)(?:không|khong|ko|gì|gi|nào|nao|sao|đâu|dau|là|la|có|co|của|cua|và|va|hay|được|duoc|cho|online|cơ bản|co ban|giao tiếp|giao tiep|nâng cao|nang cao|căn bản|can ban)(?!\w)', re.IGNORECASE)
_SAME_AS_THIS = re.compile(
    rf'^(?:{_LEAD}\s+)*?(?:(?:{_NOUN}|{_COPY}){_WHICH}\s+)?(?:khác\s+|khac\s+)?(?:cùng|cung|chung)\s+(?:{_any("chủ_đề đề_tài lĩnh_vực thể_loại môn ngành loại")})\s+(?:{_any("với như")}\s+)?(?P<this>(?:cuốn|cuon|quyển|quyen|sách|sach)\s+(?:này|nay|đó|do|trên|tren|kia|ấy|ay))\s*[?.!]*$', re.IGNORECASE)
# "Em muốn đọc truyện", "mình thích thơ". The opening words overlap, so the possessive "++" keeps a long message from being tried in every split.
_LIKES_STORY = re.compile(
    rf'^(?:(?:{_YOU}|{_LEAD}|{_ABOUT}|{_any("muốn thích mê đọc tìm kiếm mượn cần đang rất hay xem cho xin có vài mấy cuốn quyển một ít sách thể_loại loại")})\s+)++(?P<kind>{_STORY})(?:\s+(?:{_any("hay không để_đọc giải_trí thì_có_không nhẹ_nhàng với ạ nào giúp cho em mình")}))*\s*[?.!]*$', re.IGNORECASE)
# "Em sắp bảo vệ đồ án cần sách về X": the reason comes first, the subject last.
_REASON_FIRST = re.compile(
    rf'^(?:{_YOU}|{_any("dạ nhóm lớp")})\s+(?:{_any("em mình sắp đang mới vừa chuẩn_bị phải được")}\s+)+[^,.;?!]{{2,60}}?,?\s+(?:{_any("nên và mà thì")}\s+)?(?:{_any("cần muốn xin cho nhờ có tìm kiếm mượn đọc em mình thêm một_số vài mấy các")}\s+)+'
    rf'(?P<noun>{_NOUN})(?:\s+(?:{_any("nào gì hay tham_khảo")}))*\s+(?:{_any("nói_về viết_về về")})\s+(?P<topic>[^,.;?!]+?)(?:\s+(?:{_any("không ko ạ với nhé nha giúp ad")}))*\s*[?.!]*$', re.IGNORECASE)
_PAPERS_ON = re.compile(rf'^(?:{_LEAD}\s+)*+(?:bài báo|bai bao)(?:\s+(?:khoa học|khoa hoc))?(?:\s+(?:{_any("nào gì")}))?\s+(?:{_any("nói_về viết_về về")})\s+(?P<topic>[^,.;?!]+?)(?:\s+(?:{_any("không ko ạ với nhé nha")}))+\s*[?.!]*$', re.IGNORECASE)
# "Em đang stress muốn tìm sách gì đó nhẹ nhàng"
_LIGHT_READING = re.compile(
    rf'^(?:(?:{_YOU}|{_any("dạo_này đang bị hơi quá thấy cảm_thấy hay rất")})\s+)*(?:{_any("stress áp_lực căng_thẳng buồn mệt mệt_mỏi chán nản mất_ngủ lo_âu")})(?:\s+(?:{_any("quá lắm học_tập vì học ghê và")}))*[,.]?\s+'
    rf'(?:(?:{_YOU}|{_any("nên muốn cần cho xin có tìm kiếm đọc gợi_ý giới_thiệu với")})\s+)+(?:(?:{_COPY})\s+)?(?:{_any("cuốn quyển")}\s+)?{_NOUN}(?:\s+(?:{_run_of("gì nào gì_đó nào_đó nhẹ_nhàng thư_giãn dễ_đọc giải_trí cho hay để đọc không với ạ đỡ đỡ_buồn chữa_lành")}))*\s*[?.!]*$', re.IGNORECASE)
_SELF_HELP = re.compile(rf'^(?:(?:{_LEAD}|{_NOUN}|{_ABOUT}|{_any("loại thể_loại dạng")})\s+)*+self[\s-]?help(?:\s+(?:hay|không|khong|ko|ạ|a|nào|nao))*\s*[?.!]*$', re.IGNORECASE)

# Names readers use that the catalogue writes another way.
_TONGUES = {name.split()[1].lower() for name in LANGUAGES.values()} | set(LANGUAGES)
_COMICS = re.compile(rf'^(?:(?:{_YOU}|{_LEAD}|{_ABOUT}|{_NOUN}|{_any("muốn thích mê đọc tìm kiếm mượn cần xem thể_loại loại")}|(?:truyện|truyen)(?!\s+tranh))\s+)*+(?:manga|comics?|manhwa|manhua|anime|{_any("truyện_tranh")})(?:\s+(?:{_any("hay không ko nhật_bản nhật hàn hàn_quốc trung_quốc việt_nam mỹ ạ nào gì")}))*\s*[?.!]*$', re.IGNORECASE)
_WRITERS = re.compile(
    rf'^(?:{_LEAD}\s+)*?(?:{_NOUN}|{_COPY}|{_any("truyện tiểu_thuyết tác_phẩm")})\s+(?:{_any("của do")}\s+)?(?:{_any("các những")}\s+)?{_any("tác_giả nhà_văn")}\s+(?P<from>việt nam|viet nam|nước ngoài|nuoc ngoai|trong nước|trong nuoc)(?:\s+{_any("viết không ạ")})*\s*[?.!]*$', re.IGNORECASE)
_AUTHOR_HAS = re.compile(
    rf'^(?:{_LEAD}\s+)*?(?:(?:{_any("tác_giả nhà_văn")})\s+(?P<named>[^\W\d_]+(?:\s+[^\W\d_]+){{1,4}}?)|(?P<alone>[^\W\d_]+(?:\s+[^\W\d_]+){{1,4}}?)(?=\s+(?:{_any("viết")}|(?:có|co)\s+(?:{_any("những các bao_nhiêu mấy")}\s+)?{_any("tác_phẩm")})))'
    rf'\s+(?:(?:{_any("có viết được gồm")})\s+)+(?:{_any("những các bao_nhiêu mấy")}\s+)?(?:{_NOUN}|{_COPY}|{_any("gì tác_phẩm truyện")})(?:\s+{_any("gì nào hay không trong_thư_viện ở_thư_viện ạ vậy")})*\s*[?.!]*$', re.IGNORECASE)
# "Tiếng Anh chuyên ngành hàng hải" is maritime English.
_TRADE_TONGUE = re.compile(rf'^(?:(?:{_LEAD}|{_ABOUT}|{_NOUN}|{_any("học tự_học")})\s+){{0,8}}?(?P<tongue>(?:tiếng|tieng)\s+\w+|anh văn|anh van)\s+(?:chuyên ngành|chuyen nganh|cho ngành|cho nganh|dùng trong|dung trong)\s+(?:(?:về|ve)\s+)?(?P<topic>\S.*?)\s*[?.!]*$', re.IGNORECASE)
_SCORE = re.compile(rf'^(?:(?:{_LEAD}|{_ABOUT}|{_NOUN}|{_any("học tự_học luyện ôn thi luyện_thi")})\s+)*+(?P<test>toeic|ielts|toefl|hsk|jlpt|topik)\s+\d[\d.,]*\s*(?:\+|{_any("trở_lên đổ_lên trở_xuống điểm chấm band")}|(?:đến|den|tới|toi|-)\s*\d[\d.,]*)+(?:\s+{_any("trở_lên điểm không ạ")})*\s*[?.!]*$', re.IGNORECASE)
_FROM_ZERO = re.compile(
    rf'^(?:(?:{_LEAD}|{_ABOUT}|{_NOUN}|{_YOU}|{_any("muốn cần học tự_học luyện dạy")})\s+)*+(?P<topic>\S.{{1,50}}?)\s+(?:từ|tu)\s+(?:đầu|dau|(?:con\s+)?(?:số\s+|so\s+)(?:0|không|khong)|a\s*(?:-|đến|den|tới|toi)\s*z)\s*[?.!]*$', re.IGNORECASE)
# "Luyện thi TOEIC 600", "ôn IELTS": the score is a goal, not a word of the title.
_TEST_GOAL = re.compile(rf'^(?:(?:{_YOU}|{_LEAD}|{_any("muốn cần đang định phải")})\s+)*+(?:{_any("học tự_học luyện ôn thi")}\s+)+(?:(?:chứng chỉ|chung chi|bằng|bang)\s+)?(?P<test>toeic|ielts|toefl|hsk|jlpt|topik|vstep)(?:\s+(?:{_any("mục_tiêu tầm khoảng được lên cấp band điểm trở_lên với ạ nhé thì_sao n5 n4 n3 n2 n1 b1 b2")}|\d[\d.,]*\+?))*\s*[?.!]*$', re.IGNORECASE)
# "Cho người không biết code": a beginner, whatever the skill is called.
_OUTSIDER = re.compile(
    rf'^(?P<rest>.*\S)\s+(?:(?:dành|danh)\s+)?cho\s+(?:{_any("người dân sinh_viên bạn")}\s+)*(?:(?:không|khong|chưa|chua|ko)\s+(?:{_any("biết rành chuyên học có_nền_tảng")})|(?:ngoại đạo|ngoai dao|tay ngang|trái ngành|trai nganh))(?:\s+[^\W\d_]+){{0,3}}\s*[?.!]*$', re.IGNORECASE)
_NEW_AT_WORK = re.compile(rf'^(?:{_LEAD}\s+)*?{_NOUN}{_WHICH}(?:\s+{_any("hay tốt nào nên_đọc cần")})*\s+(?:(?:dành|danh)\s+)?cho\s+(?:người\s+|nguoi\s+|sinh viên\s+|sinh vien\s+)?(?:mới|moi)\s+(?:đi làm|di lam|ra trường|ra truong|tốt nghiệp|tot nghiep)(?:\s+(?:ạ|a|không|khong))*\s*[?.!]*$', re.IGNORECASE)
_REPAIRS = re.compile(r'^(?:(?:cách|cach|học|hoc|tự|tu|dạy|day|nghề|nghe|muốn|muon|em|mình|minh)\s+)*(?:sửa(?: chữa)?|sua(?: chua)?)\s+(?P<thing>xe máy|xe may|ô tô|o to|xe hơi|xe hoi|máy lạnh|may lanh|điện lạnh|dien lanh|động cơ|dong co|máy tàu|may tau)\s*[?.!]*$', re.IGNORECASE)
_SLIDES = re.compile(rf'^(?:{_LEAD}\s+)*?(?:slides?|powerpoint)\s+(?:(?:bài giảng|bai giang)\s+)?(?:(?:của|cua)\s+)?(?:(?:môn|mon|về|ve|học phần|hoc phan)\s+)+(?P<topic>\S.*?)\s*[?.!]*$', re.IGNORECASE)
# "Logistics có cuốn nào không": the subject comes first.
_SUBJECT_FIRST = re.compile(rf'^(?P<topic>[^,.;?!]{{2,50}}?)\s+(?:(?:thì|thi)\s+)?(?:(?:có|co|còn|con)\s+|(?=\S+\s+(?:nào|nao)\s+{_any("hay tốt")}\s*[?.!]*$))(?:{_COPY}|{_NOUN})(?:\s+(?:sách|sach))?\s+(?:nào|nao|gì|gi)(?:\s+(?:{_any("hay không ko ạ khác tốt vậy")}))*\s*[?.!]*$', re.IGNORECASE)
# Without its accents "máy" is also "mấy".
_MACHINES = re.compile(r'may (?:tau|xay|tinh|dien|nang|truc|bom|nen|cong cu|cat|dao|moc|thi cong)\b', re.IGNORECASE)
_NO_SUBJECT = re.compile(rf'(?<!\w)(?:{_LEAD}|{_NOUN}|{_COPY}|này|nay|đó|do|kia|ấy|web|website|không|khong|sao)(?!\w)', re.IGNORECASE)
# "Cuốn sách dễ hiểu về kinh tế", "sách nào giải thích dễ hiểu về mạch điện"
_EASY = re.compile(rf'^(?:{_LEAD}\s+)*?(?:(?:{_COPY})\s+)?{_NOUN}{_WHICH}(?:\s+(?:{_any("viết giải_thích trình_bày nói nào mà")}))*\s+(?:dễ|de)\s+(?:hiểu|hieu|đọc|doc|học|hoc)(?:\s+(?:nhất|nhat))?\s+(?:về|ve|môn|mon)\s+(?P<topic>\S.*?)\s*[?.!]*$', re.IGNORECASE)
_LEVELLED = re.compile(r'^(?P<topic>[^,.;?!]{2,40}?)\s+(?P<level>nâng cao|nang cao|cơ bản|co ban|căn bản|can ban)\s*[?.!]*$', re.IGNORECASE)
_OLD_BOOKS = re.compile(rf'^(?:{_LEAD}\s+)*?{_NOUN}\s+(?:cũ|cu|xưa|xua|cổ|co)\s+(?P<until>(?:trước|truoc|từ|tu)\s+(?:năm\s+|nam\s+)?(?:1[89]\d\d|20\d\d))\s*[?.!]*$', re.IGNORECASE)
# "Em tìm mãi không ra sách vận trù học": the search failed, the subject is still wanted.
_NOT_FOUND = re.compile(
    rf'^(?:(?:{_YOU}|{_any("tìm kiếm tra mãi hoài khắp_nơi trên_web trên_mạng nãy_giờ sao vẫn mà hôm_qua cả_ngày")})\s+)++{_any("không chẳng chả ko chưa")}\s+(?:{_any("tìm")}\s+)?(?:{_any("ra thấy được có")}\s+)+(?P<rest>(?:{_COPY}\s+)?{_NOUN}\s+\S.*)$', re.IGNORECASE)
# "Vài quyển để làm bài tiểu luận môn quản trị học"
_FOR_WORK = re.compile(
    rf'^(?:{_LEAD}\s+)*?(?:{_NOUN}|{_COPY}){_WHICH}\s+(?:{_any("để cho phục_vụ dùng_để dùng_cho")}\s+)(?:{_any("làm viết soạn chuẩn_bị")}\s+)?(?:(?:{_any("một cái bài")})\s+)*{_WORK}(?:\s+{_any("cuối_kỳ giữa_kỳ nhóm tốt_nghiệp")})?\s+{_any("về môn đề_tài với_đề_tài chủ_đề")}\s+(?P<topic>\S.*)$', re.IGNORECASE)
_FOR_STUDENTS = re.compile(
    rf'^(?!(?:ưu đãi|uu dai|học bổng|hoc bong|giảm giá|giam gia|lịch|lich|chính sách|chinh sach|dịch vụ|dich vu|hoạt động|hoat dong|sự kiện|su kien)(?!\w))(?P<topic>[^,.;?!\s]+(?:\s+[^,.;?!\s]+){{1,6}}?)\s+(?:(?:dành|danh)\s+)?cho\s+{_any("sinh_viên người_mới người_mới_bắt_đầu người_đi_làm người_lớn_tuổi trẻ_em dân_văn_phòng")}\s*[?.!]*$', re.IGNORECASE)
_AI = re.compile(r'^a\.?i\.?$', re.IGNORECASE)
_SHORT_NAMES = {'triet': 'triết học', 'mac': 'triết học Mác - Lênin', 'tu tuong': 'tư tưởng Hồ Chí Minh'}


def _full_name(topic):
    """"AI" and "môn triết" by the names the catalogue uses."""
    return 'trí tuệ nhân tạo' if _AI.match(topic) else _SHORT_NAMES.get(normalize_catalog(topic), topic)


def _subject(text):
    """The subject at the end of the message, or an empty string when it asks about the library itself."""
    topic = bare_subject(_AUDIENCE.sub('', text))
    return '' if not topic or _USE.match(topic) or _ABOUT_LIBRARY.search(topic) else topic


def plain_need(question):
    """The same need as a plain request for books, or None."""
    text = unicodedata.normalize('NFC', question).strip()
    if len(text) > 200 or re.search(r'["“”«»\n]|://|[.?!;]\s+\S', text):
        return None

    def say(accented):
        return _fold(accented) if text.isascii() else accented

    if _COMICS.match(text):
        return 'Tìm sách truyện tranh'
    if re.fullmatch(r'(?i)(?:(?:em|mình|tôi|muốn|cần|tự)\s+)*(?:học|tìm hiểu)\s+(?:về\s+)?a\.?i\.?\W*', text):
        return 'Tìm sách về trí tuệ nhân tạo'
    writers = _WRITERS.match(text)
    if writers:
        return 'Tìm sách văn học ' + ('nước ngoài' if 'ngo' in _fold(writers['from']) else 'Việt Nam')
    author = _AUTHOR_HAS.match(text)
    if author and not _ABOUT_LIBRARY.search(author['named'] or author['alone']) and not re.match(r'(?i)(?:này|nay|đó|do|nào|nao|kia|cuốn|sách|sach|ai)(?!\w)', author['named'] or author['alone']):
        return say('Tìm sách của ') + (author['named'] or author['alone'])
    first = _SUBJECT_FIRST.match(text)
    if first and (_MACHINES.match(first['topic']) or not _NO_SUBJECT.match(first['topic'])) and (topic := _subject(first['topic'])):
        return say('Tìm sách về ') + topic
    lost_search = _NOT_FOUND.match(text)
    if lost_search:
        return plain_need(lost_search['rest']) or plain_request(lost_search['rest'])
    for_students = _FOR_STUDENTS.match(text)
    if for_students and not _NO_SUBJECT.search(for_students['topic']) and (topic := _subject(for_students['topic'])):
        if re.search(r'\bnguoi moi\b', _fold(text.lower())):
            return f'{say("Tìm sách về")} {_full_name(topic)} {say("cho người mới bắt đầu")}'
        return say('Tìm sách về ') + topic
    trade = _TRADE_TONGUE.match(text)
    if trade and (_fold(trade['tongue'].lower()) == 'anh van' or trade['tongue'].split()[1].lower() in _TONGUES) and (topic := _subject(trade['topic'])):
        return f'{say("Tìm sách")} {say("tiếng Anh") if _fold(trade["tongue"].lower()) == "anh van" else trade["tongue"]} {topic}'
    score = _SCORE.match(text)
    if score:
        return say('Tìm sách ') + score['test']
    papers = _PAPERS_ON.match(text)
    if papers and (topic := _subject(papers['topic'])):
        return say('Tìm bài báo về ') + topic
    reason = _REASON_FIRST.match(text)
    if reason and (topic := _subject(reason['topic'])):
        return f'{say("Tìm")} {reason["noun"].lower()} {say("về")} {topic}'
    goal = _TEST_GOAL.match(text)
    if goal:
        return say('Tìm sách ') + goal['test']
    if _LIGHT_READING.match(text):
        return say('Tìm sách về kỹ năng sống')
    if _NEW_AT_WORK.match(text):
        return say('Tìm sách kỹ năng làm việc')
    repairs = _REPAIRS.match(text)
    if repairs:
        return say('Tìm sách sửa chữa ') + repairs['thing']
    slides = _SLIDES.match(text)
    if slides and (topic := _subject(slides['topic'])):
        return say('Tìm sách bài giảng ') + _full_name(topic)
    zero = _FROM_ZERO.match(text)
    if zero and (topic := _subject(zero['topic'])):
        return f'{say("Tìm sách")} {_full_name(topic)} {say("cho người mới bắt đầu")}'
    easy = _EASY.match(text)
    if easy and (topic := _subject(easy['topic'])):
        return f'{say("Tìm sách")} {_full_name(topic)} {say("cho người mới bắt đầu")}'
    levelled = _LEVELLED.match(text)
    if levelled and not _NO_SUBJECT.match(levelled['topic']) and (topic := _subject(levelled['topic'])):
        return f'{say("Tìm sách")} {topic} {levelled["level"]}'
    old = _OLD_BOOKS.match(text)
    if old:
        return f'{say("Sách")} {old["until"]}'
    outsider = _OUTSIDER.match(text)
    if outsider and (asked := asked_subject(outsider['rest']) or asked_subject(plain_need(outsider['rest']) or '')):
        return f'{say("Tìm sách")} {_full_name(asked[0])} {say("cho người mới bắt đầu")}'
    somebody = _SOMEBODY.match(text)
    if somebody:
        rest = f'{say("mình")} {text[somebody.end():]}'
        return plain_need(rest) or plain_request(rest) or re.sub(rf'(?i)^.*?(?={_NOUN}(?!\w))', say('Tìm '), rest, count=1)
    if _WRITING.match(text):
        return say('Tìm sách về phương pháp nghiên cứu khoa học')
    this = _SAME_AS_THIS.match(text)
    if this:
        return say('Tìm sách tương tự ') + this['this']
    if _TONGUE_OF.match(text) and not _NOT_FIELD.search(text):
        return say('Tìm sách ') + text
    if _OFFICE_APPS.match(text) and re.search(r'(?i)\bword\b', text):
        # "Word" alone finds every English title with that word.
        return say('Tìm sách về tin học văn phòng')
    story = _LIKES_STORY.match(text)
    if story:
        # "Truyen" without accents is also "truyền", so the kind is spelled out.
        return 'Tìm sách ' + _STORY_NAMES.get(_fold(story['kind'].lower()), story['kind'])
    if _SELF_HELP.match(text):
        return say('Tìm sách về kỹ năng sống')
    major = _FIELD_FIRST.match(text)
    if major and (topic := _subject(major['topic'])):
        # As a field "xây dựng" is civil engineering. On its own it is also the verb in "xây dựng website".
        return say('Gợi ý sách về ') + (say('công nghệ thông tin') if _IT.match(topic) else say('kỹ thuật ') + topic if normalize_catalog(topic) in ('xay dung', 'dien', 'co khi') else topic)
    field_only = _FIELD_ONLY.match(text)
    if field_only and not _NOT_FIELD.search(field_only['topic']) and (topic := _subject(field_only['topic'])):
        return say('Tìm sách về ') + (say('công nghệ thông tin') if _IT.match(topic) else topic)
    introduced = _WHO_FIRST.match(text)
    if introduced and re.search(rf'(?i)(?<!\w){_any("về")}(?!\w)', introduced['rest']):
        rest = introduced['rest']
        return plain_need(rest) or plain_request(rest)
    major = _FOR_MAJOR.match(text)
    if major and not _NOT_FIELD.search(major['topic']) and (topic := _subject(major['topic'])):
        return say('Tìm sách về ') + (say('công nghệ thông tin') if _IT.match(topic) else topic)
    if _DRIVING_TEST.match(text):
        return say('Tìm sách về luật giao thông đường bộ')
    soon = _EXAM_SOON.match(text)
    if soon and not _NOT_COURSE.match(soon['topic']) and not _NOT_EXAM.search(soon['topic']) and (topic := _subject(soon['topic'])):
        return say('Sách ôn thi môn ') + topic
    hard = _HARD_COURSE.match(text)
    if hard and not _NOT_COURSE.match(hard['topic']) and (topic := bare_subject(hard['topic'])):
        return f'{say("Tìm sách")} {topic} {say("cho người mới bắt đầu")}'
    lost = _LOST_BASICS.match(text)
    if lost and (topic := bare_subject(lost['before'] or lost['after'] or lost['only'] or '')):
        return f'{say("Tìm sách")} {topic} {say("cho người mới bắt đầu")}'
    exam = _EXAM.match(re.sub(r'(?i)\s+(?:(?:có|co|lấy|lay|tìm|tim|xem)\s+)?(?:ở|o)\s+(?:đâu|dau)(?=\W*$)', '', text))
    if exam and not _NOT_COURSE.match(exam['topic']) and (topic := _subject(exam['topic'])):
        return say('Sách ôn thi môn ') + topic
    improves = _IMPROVES.match(text)
    if improves and (topic := _subject(re.sub(r'(?i)\s*,?\s*(?:thì|thi|nên|nen|có|co|cần|can)\s+(?:(?:nên|nen|cần|can)\s+)?(?:đọc|doc|xem|sách|sach|tài liệu|tai lieu)\b.*$', '', improves['topic']))):
        return say('Gợi ý sách về kỹ năng ' if improves['skill'] else 'Gợi ý sách về ') + topic
    for pattern in (_WORKS_ON, _FOR_WORK, _TAUGHT, _LEARN_HOW, _WANTS, _ANYTHING, _STUDIES, _FOR_FIELD, _SAME_SUBJECT):
        match = pattern.match(text)
        topic = _subject(match['topic']) if match else ''
        if topic:
            return say('Tìm sách về ') + (say('công nghệ thông tin') if _IT.match(topic) else topic)
    return None


# --- Books to leave out: "không lấy luận văn", "ngoài sách logistics còn sách nào về kho bãi". ---
_LEFT_OUT = {'luan van': 'thesis', 'luan an': 'thesis', 'khoa luan': 'thesis', 'do an': 'thesis', 'de tai tot nghiep': 'thesis',
             'tap chi': 'journal', 'bao': 'journal', 'bai bao': 'journal',
             'tieng anh': 'anh', 'tieng viet': 'viet', 'online': 'digital', 'ebook': 'digital', 'tai lieu so': 'digital', 'ban so': 'digital', 'sach dien tu': 'digital',
             'sach giay': 'print', 'ban giay': 'print', 'ban in': 'print'}
LEFT_OUT_NAMES = {'thesis': 'không gồm luận văn, khóa luận, đồ án', 'journal': 'không gồm tạp chí', 'anh': 'không gồm sách tiếng Anh', 'viet': 'không gồm sách tiếng Việt',
                  'digital': 'không gồm tài liệu số', 'print': 'không gồm sách giấy'}
_NEVER = (
    r'(?:(?:không|khong|ko|đừng|dung|chẳng|chang)\s+(?:phải|phai|cần|can|lấy|lay|tính|tinh|muốn|muon|kể|ke|bao gồm|bao gom|gồm|gom|đưa|dua|hiện|hien|gợi ý|goi y|cho|là|la)|'
    r'(?:ngoại|ngoai|loại|loai)\s+(?:trừ|tru)|trừ|tru|bỏ|bo|ngoài|ngoai)(?:\s+(?:ra|các|cac|những|nhung|mấy|may|là|la|cho|em|mình|minh|tôi|toi|qua|loại|loai|cuốn|cuon))*')
_KIND_WORDS = '|'.join(sorted({re.escape(form) for name in (
    'luận văn', 'luận án', 'khóa luận', 'khoá luận', 'đồ án', 'đề tài tốt nghiệp', 'tạp chí', 'báo', 'bài báo', 'tiếng anh', 'tiếng việt', 'online', 'ebook', 'tài liệu số', 'bản số', 'sách điện tử',
    'sách giấy', 'bản giấy', 'bản in') for form in (name, _fold(name))}, key=lambda form: (-len(form), form)))
_THING = rf'(?:(?:{_NOUN})\s+(?:bằng\s+|bang\s+)?)?(?P<kinds>(?:{_KIND_WORDS})(?:\s*(?:,|và|va|hay|hoặc|hoac|với|voi)\s*(?:{_KIND_WORDS}))*)(?!\w)(?:\s+(?:tốt nghiệp|tot nghiep|thạc sĩ|thac si))?'
_OUT_LAST = re.compile(rf'^(?P<rest>\S.*?)\s*,?\s*(?:(?:nhưng|nhung|mà|ma|và|va|thôi|thoi)\s*,?\s+)?{_NEVER}\s+{_THING}(?:\s+(?:ra|nhé|nhe|nha|ạ|a|thôi|thoi|không|khong|đâu|dau))*\s*[?.!]*$', re.IGNORECASE)
_OUT_FIRST = re.compile(rf'^(?:(?:{_YOU}|cho|xin|tìm|tim|dạ|da)\s+)*?{_NEVER}\s+{_THING}(?:\s+(?:ra|đâu|dau|nhé|nhe))*\s*,?\s*(?:(?:mà|ma|nhưng|nhung|thì|thi)\s+)?(?P<rest>\S.*)$', re.IGNORECASE)
_OUT_MIDDLE = re.compile(rf'^(?P<noun>(?:(?:{_LEAD})\s+)*?{_NOUN})\s+{_NEVER}\s+{_THING}\s+(?P<rest>{_ABOUT}\s+\S.*)$', re.IGNORECASE)
# Only explicit contrasts. A bare "ngoài" or "bỏ" can be part of a title.
_OTHER_LAST = re.compile(
    rf'^(?P<rest>[^,;?!]+?)\s*,?\s+(?:(?:nhưng|nhung|mà|ma)\s+)?'
    rf'(?:không phải|khong phai|không lấy|khong lay|loại trừ|loai tru|ngoại trừ|ngoai tru|trừ)\s+'
    rf'(?:(?:{_NOUN}|{_COPY})\s+)?(?:{_ABOUT}\s+)?(?P<other>[\w+# -]{{2,60}}?)(?:\s+(?:nhé|nhe|ạ|a))?[?.!]*$', re.IGNORECASE)
_OTHER_FIRST = re.compile(
    rf'^(?:(?:{_YOU}|cho|xin|dạ|da)\s+)*?{_NEVER}\s+(?:(?:{_NOUN}|{_COPY})\s+)?(?:{_ABOUT}\s+)?(?P<other>[^,;?!]{{2,60}}?)(?:\s+(?:ra|đâu|dau))?(?:\s*,\s*(?:(?:mà|ma|nhưng|nhung)\s+)?|\s+(?=(?:còn|con|có|co)\s+(?:\w+\s+)?(?:{_NOUN}|{_COPY}|{_any("gì")})))(?P<rest>\S.*)$', re.IGNORECASE)
_ONLY = re.compile(rf'^(?:(?:{_YOU}|{_any("chỉ cần muốn lấy tìm còn có thôi cho xem đang thì đọc")})\s+)+', re.IGNORECASE)


def _kinds(text):
    found = []
    for part in re.split(r'\s*(?:,|(?<!\w)(?:và|va|hay|hoặc|hoac|với|voi)(?!\w))\s*', text):
        kind = _LEFT_OUT.get(normalize_catalog(part))
        if kind and kind not in found:
            found.append(kind)
    return tuple(found)


def _wanted_topic(text):
    """(topic, language, noun) asked for in one clause, or None."""
    text = _ONLY.sub('', text.strip(' ,'), count=1) or text
    language = parse_language_request(text)
    if language:
        return language[0], language[1], ''
    asked = asked_subject(text) or asked_subject(plain_need(text) or '')
    if asked:
        return asked[0], '', asked[1]
    return None


def is_left_out(book, kinds):
    """Whether the record is one of the kinds the reader does not want."""
    text = unicodedata.normalize('NFC', ' '.join((book['title'], book.get('subjects') or '', book.get('description') or ''))).lower()
    return bool(
        ('thesis' in kinds and is_thesis(book))
        or ('journal' in kinds and re.search(r'\b(?:tạp chí|bài trích|journal|magazine)\b', text))
        or ('digital' in kinds and book['kind'] == 'digital') or ('print' in kinds and book['kind'] != 'digital'))


_OUT_ALONE = re.compile(rf'^(?:(?:{_YOU}|cho|thì|thi|dạ|da|vậy|vay|thôi|thoi)\s+)*?{_NEVER}\s+{_THING}(?:\s+(?:ra|đâu|dau|nhé|nhe|nha|ạ|a|thôi|thoi|đi|di))*\s*[?.!]*$', re.IGNORECASE)


def only_left_out(text):
    """The kinds in "không lấy luận văn", which narrows the last search, or an empty tuple."""
    match = _OUT_ALONE.match(unicodedata.normalize('NFC', text).strip()) if len(text) <= 90 else None
    return _kinds(match['kinds']) if match else ()


def left_out(question):
    """(topic, language, noun, kinds left out, another topic left out) or None."""
    text = unicodedata.normalize('NFC', question).strip()
    if len(text) > 160 or re.search(r'["“”«»\n]|://|[.?!;]\s+\S', text):
        return None
    for pattern in (_OUT_FIRST, _OUT_LAST):
        match = pattern.match(text)
        wanted = _wanted_topic(match['rest']) if match else None
        if wanted:
            return (*wanted, _kinds(match['kinds']), '')
    match = _OUT_MIDDLE.match(text)
    wanted = _wanted_topic(f"{match['noun']} {match['rest']}") if match else None
    if wanted:
        return (*wanted, _kinds(match['kinds']), '')
    match = _OTHER_FIRST.match(text)
    # A topic filter cannot rule out an author, edition, language or service.
    if (not match and (match := _OTHER_LAST.match(text))
            and re.search(r'\b(?:tac gia|cua|nxb|nha xuat ban|nam|ban|tieng|va|hoac|phi|phat|gia han|\d+)\b', normalize_catalog(match['other']))):
        return None
    wanted = _wanted_topic(match['rest']) if match else None
    # What is left out after the subject has to be a part of it ("kế toán" and "kế toán ngân hàng"), or a name in capitals such as
    # TOEIC. Anything else may be an author or a level, which a title does not show.
    if wanted and match.re is _OTHER_LAST and not match['other'].isupper() and not (
            set(normalize_catalog(match['other']).split()) & set(normalize_catalog(wanted[0]).split())):
        return None
    if wanted and not _ABOUT_LIBRARY.search(match['other']):
        return (*wanted, (), match['other'].strip())
    return None


# --- "Sách toán của NXB Giáo dục". The publisher is part of each record's description. ---
_HOUSE = r'(?:nhà\s+xuất\s+bản|nha\s+xuat\s+ban|nhà\s+xb|nha\s+xb|nxb)\.?'
_BY_HOUSE = re.compile(rf'^(?P<before>.*?)(?:\s*(?<!\w)(?:của|cua|do|từ|tu|bởi|boi|thuộc|thuoc))?\s*(?<!\w){_HOUSE}\s+(?P<after>\S.*)$', re.IGNORECASE)
_PRINTED = re.compile(r'^(?:(?:in|xuất bản|xuat ban|phát hành|phat hanh|ấn hành|an hanh|biên soạn|bien soan|ra|viết|viet)\s+)+', re.IGNORECASE)
_JUST_BOOKS = re.compile(rf'^(?:(?:{_LEAD}|{_NOUN}|{_COPY}|gì|gi|nào|nao|nhé|nhe|a|sao|những|ở|đây|không|khong|ko|k|vậy|vay)(?:\s+|(?=\W*$)))*+[?.!]*$', re.IGNORECASE)


def _house_key(name):
    return ' '.join(word for word in re.sub(r'\b(?:nxb|nha xuat ban)\b', ' ', normalize_catalog(name)).split() if word != 'va')


def _read_houses(db_factory, steps):
    """Every publisher: folded name -> (name as printed, record ids)."""
    houses = {}
    with db_factory() as db:
        rows = db.execute('SELECT id, description FROM books_discovery WHERE published=TRUE ORDER BY id').fetchall()
    for row in steps(rows):
        match = re.search(r'Thông tin xuất bản:([^\n]*)', row['description'] or '')
        _place, colon, rest = (match[1] if match else '').partition(':')
        name = re.sub(r'\s*,\s*(?:\[?c?\d{4}.*)?$', '', rest).strip(' .,') if colon else ''
        key = _house_key(name)
        if key:
            houses.setdefault(key, (name, []))[1].append(row['id'])
    return houses


_HOUSES = Table('publishers', _read_houses, large=lambda houses: len(houses) > 300, pause=5)


def publishers(state):
    return _HOUSES.get(state.db, _get_catalog_revision(state.db))


def read_publisher(state, question):
    """(topic, publisher as printed, its record ids) for a request that names a publisher, or None."""
    text = unicodedata.normalize('NFC', question).strip(' ?.!')
    match = _BY_HOUSE.match(text) if len(text) <= 160 and not re.search(r'["“”«»\n;]|://', text) else None
    if not match:
        return None
    houses = publishers(state)
    words = match['after'].split()
    for size in range(min(len(words), 9), 0, -1):
        key = _house_key(' '.join(words[:size]))
        held = [house for name, house in houses.items() if key and (name == key or name.startswith(f'{key} '))]
        if held:
            rest = _PRINTED.sub('', ' '.join(words[size:]))
            clause = ' '.join(filter(None, (match['before'].strip(), rest)))
            wanted = _wanted_topic(clause)
            if not wanted and not _JUST_BOOKS.match(clause):
                return None
            printed = max(held, key=lambda house: len(house[1]))[0]
            return wanted[0] if wanted else '', re.sub(r'(?i)^(?:nxb|nhà xuất bản)\.?\s*', '', printed), {number for _, ids in held for number in ids}
    return None


def read_limits(state, question):
    """The search with what the reader wants kept or left out, or None when the message names no such limit."""
    # "Sách toán NXB Giáo dục, không lấy tiếng Anh" names both.
    also = _OUT_LAST.match(unicodedata.normalize('NFC', question).strip())
    without = _kinds(also['kinds']) if also else ()
    printed = read_publisher(state, also['rest'] if without else question)
    if printed:
        topic, name, held = printed
        return Refinement(topic, publisher=name, within=frozenset(held), without=without, language='viet' if 'anh' in without else 'anh' if 'viet' in without else '')
    asked = left_out(question)
    if not asked:
        return None
    topic, language, noun, kinds, other = asked
    # Without books in English, the Vietnamese ones are left.
    language = language or ('viet' if 'anh' in kinds else 'anh' if 'viet' in kinds else '')
    course = normalize_catalog(noun) == 'giao trinh'
    return Refinement(topic, language=language, label='giáo trình' if course else '', words=('giáo trình',) if course else (), without=kinds, other=other)
