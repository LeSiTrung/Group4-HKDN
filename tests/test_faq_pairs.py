import json

from app.services.rag_service import chunk_text

from training.faq_pairs import faq_pairs, mixed_batches, passages_of, questions


def write(path, rows):
    path.write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8')
    return path


def faq(question, answer, *aliases):
    return {'question':question,'answer':answer,'aliases':list(aliases)}


def test_training_uses_the_same_passages_as_the_index():
    text='Thư viện mở cửa từ thứ Hai đến thứ Bảy. '*40
    assert passages_of(text)==chunk_text(text)
    assert passages_of('Ngắn')==chunk_text('Ngắn')==['Ngắn']


def test_questions_kept_for_scoring_never_enter_training(tmp_path):
    path=write(tmp_path/'a.json',[faq('Mượn được mấy cuốn?','Tối đa 3 cuốn.','Số sách được mượn','Mượn tối đa bao nhiêu')])
    held=list(questions({'cases':[{'question':'so sach duoc muon'},{'turns':[{'message':'MƯỢN ĐƯỢC MẤY CUỐN'}]}]}))
    [pairs]=faq_pairs([path],held)
    assert pairs==[('Mượn tối đa bao nhiêu','Tối đa 3 cuốn.')]


def test_a_question_in_two_files_is_one_faq_with_the_newest_answer(tmp_path):
    old=write(tmp_path/'2026-10.json',[faq('Phí trễ hạn?','Bản cũ','Trả trễ mất bao nhiêu')])
    new=write(tmp_path/'2026-12.json',[faq('Phí trễ hạn?','Bản mới','Quá hạn đóng bao nhiêu')])
    [pairs]=faq_pairs([new,old],[])
    assert {positive for _,positive in pairs}=={'Bản mới','Phí trễ hạn?','Trả trễ mất bao nhiêu','Quá hạn đóng bao nhiêu'}


def test_catalogue_files_without_answers_are_skipped(tmp_path):
    assert faq_pairs([write(tmp_path/'catalog.json',[{'title':'Sách','description':'Mô tả'}])],[])==[]


def test_no_batch_holds_two_wordings_of_one_answer_or_one_work():
    books=[{'query':f'sách {n}','positive':f'tài liệu {n}','group_id':n//2} for n in range(100)]
    faqs=[[(f'hỏi {n}',f'đáp {n}'),(f'câu {n}',f'đáp {n}')] for n in range(20)]
    rows=mixed_batches(books,faqs,steps=5,batch_size=16,share=.25)
    assert len(rows)==80
    for start in range(0,80,16):
        batch=[row['positive'] for row in rows[start:start+16]]
        assert sum(text.startswith('đáp') for text in batch)==4
        assert len(set(batch))==16
        works=[int(text.split()[-1])//2 for text in batch if text.startswith('tài liệu')]
        assert len(set(works))==12


def test_a_tiny_smoke_set_still_fills_the_batch():
    assert len(mixed_batches([{'query':'a','positive':'b','group_id':1}],[],steps=1,batch_size=4,share=.3))==4
