import json
from types import SimpleNamespace

import httpx
import pytest
from app.services import llm_service


def document(row_id=1, **changes):
    return dict(id=row_id, question='Tài nguyên thư viện', aliases=[], keywords=[],
                answer='Mục lục chung.\n'+'Nội dung giới thiệu. '*100+'\nĐăng nhập kho luận văn bằng tài khoản bạn đọc.',
                category='resources', status='reviewed_public', published=True, source_url='https://lic.ut.edu.vn/',
                source_title='LIC', checked_at='2026-10-28', **changes)


def test_reviewed_followup_guide_keeps_primary_match_and_respects_review_status():
    from app.services.retrieval import retrieve_knowledge

    query = 'Em quên mật khẩu OPAC thì liên hệ bên nào để hỗ trợ?'
    primary = dict(document(1), category='support', question='Quên mật khẩu OPAC thì làm sao?', aliases=[query])
    guide = dict(document(2), category='support', question='Liên hệ thư viện ở đâu?')
    rows = [primary, guide]
    assert [row['id'] for row, _ in retrieve_knowledge(query, rows)['ranked']] == [1, 2]
    guide['status'] = 'needs_confirmation'
    assert [row['id'] for row, _ in retrieve_knowledge(query, rows)['ranked']] == [1]


@pytest.mark.parametrize('query', ['Thư viện có cơ sở dữ liệu nào?', 'Thư viện có CSDL nào?'])
def test_request_local_lexical_reuse_respects_query_expansion_and_full_result(monkeypatch, query):
    from app.services import retrieval

    rows = [
        dict(document(1), question='Thư viện có cơ sở dữ liệu nào?',
             answer='Danh mục cơ sở dữ liệu: AlphaIndex và BetaIndex.'),
        dict(document(2), question='Tra cứu AlphaIndex', answer='Tài khoản bạn đọc.'),
    ]
    expanded = retrieval.expand_library_terms(query)
    first = retrieval.keyword_search(query, rows)
    oracle = retrieval.retrieve_knowledge(query, rows)
    raw_pass = list(first)
    actual_rank = retrieval.keyword_search
    calls = []

    def count_rank(question, selected):
        calls.append(question)
        return actual_rank(question, selected)

    monkeypatch.setattr(retrieval, 'keyword_search', count_rank)
    assert retrieval.retrieve_knowledge(query, rows, lexical_ranked=first) == oracle
    assert calls == ([expanded] if expanded != query else [])
    assert first == raw_pass


def test_cached_lexical_features_follow_current_content_and_scope():
    from app.services.retrieval import retrieve_knowledge

    row = document()
    row['answer'] = 'Tài khoản zebra cobalt.'
    query = 'zebra cobalt'
    assert retrieve_knowledge(query, [row])['ranked'][0][0] is row
    row['answer'] = 'Nội dung thay thế.'
    assert not retrieve_knowledge(query, [row])['ranked']
    row['aliases'].append(query)
    assert retrieve_knowledge(query, [row])['evidence'][0]['text'] == row['answer']
    row['aliases'].clear()
    assert not retrieve_knowledge(query, [row])['ranked']
    assert not retrieve_knowledge(query, [])['ranked']


def test_lexical_tail_retrieval_selects_complete_original_excerpts():
    from app.services.retrieval import retrieve_knowledge
    row=document()
    found=retrieve_knowledge('Thư viện đăng nhập kho luận văn bằng tài khoản nào?',[row])
    assert found['ranked'][0][0] is row
    assert found['method']=='keyword' and not found['degraded']
    assert any('kho luận văn' in x['text'] for x in found['evidence'])
    assert all(x['text'] in row['answer'] for x in found['evidence'])


def test_hybrid_fuses_both_channels_and_deduplicates_sources():
    from app.services.retrieval import retrieve_knowledge
    row=document(); other=document(2)
    calls=[]
    def search(question,rows):
        calls.append(question)
        return [{'row':other,'text':'Nội dung giới thiệu.','score':0.7,'chunk_id':'other'},
                {'row':row,'text':'Đăng nhập kho luận văn bằng tài khoản bạn đọc.','score':0.8,'chunk_id':'tail'}]
    found=retrieve_knowledge('Thư viện đăng nhập kho luận văn bằng tài khoản nào?',[row,other],SimpleNamespace(search_chunks=search))
    assert calls and found['method']=='hybrid'
    assert len({r['id'] for r,_ in found['ranked']})==len(found['ranked'])
    assert all(x['source_id'] in (1,2) for x in found['evidence'])


@pytest.mark.parametrize('weight', ['0', '5e-324'])
def test_disabled_semantic_only_channel_cannot_raise_or_supply_evidence(monkeypatch, weight):
    from app.services.retrieval import retrieve_knowledge

    monkeypatch.setenv('RRF_WEIGHT_SEMANTIC', weight)
    row = document()
    hits = [{'row': row, 'text': row['answer'], 'score': .9}]
    result = retrieve_knowledge('zebra cobalt', [row], SimpleNamespace(search_chunks=lambda *args: hits))
    assert not result['ranked'] and not result['evidence']
    assert result['method'] == 'none'


def test_semantic_excerpts_keep_best_hit_first_in_model_evidence():
    from app.services.retrieval import retrieve_knowledge
    row=document()
    best='Đăng nhập kho luận văn bằng tài khoản bạn đọc.'
    hits=[{'row':row,'text':best,'score':.9,'chunk_id':'best'},
          {'row':row,'text':'Nội dung giới thiệu.','score':.6,'chunk_id':'less-relevant'}]
    found=retrieve_knowledge('Thư viện tra cứu hướng dẫn chuyên sâu',[row],SimpleNamespace(search_chunks=lambda *args:hits))
    assert found['evidence'][0]['text']==best


def test_filtered_knowledge_queries_reuse_the_published_index():
    from app.services.retrieval import retrieve_knowledge
    row=document()
    other=document(2)
    calls=[]
    def search(question,rows,*,source_ids):
        calls.append((rows,source_ids))
        return [{'row':row,'text':row['answer'],'score':.9,'chunk_id':'allowed'},
                {'row':other,'text':other['answer'],'score':.95,'chunk_id':'excluded'}]
    found=retrieve_knowledge('Thư viện tra cứu hướng dẫn chuyên sâu',[row],
                             SimpleNamespace(search_chunks=search),index_rows=[row,other])
    assert calls==[([row,other],{row['id']})]
    assert [candidate['id'] for candidate,_ in found['ranked']]==[row['id']]


def test_strong_faq_avoids_model_and_vector_work():
    from app.services.retrieval import retrieve_knowledge
    row=document(); row['question']='Tra cứu OPAC'
    def unnecessary(*args):
        raise AssertionError('Exact reviewed FAQ needs no vector search')
    found=retrieve_knowledge('Tra cứu OPAC',[row],SimpleNamespace(search_chunks=unnecessary))
    assert found['ranked']==[(row,10)] and found['method']=='keyword'


def test_curated_question_match_is_not_made_ambiguous_by_incidental_body_words():
    from app.services.retrieval import retrieve_knowledge
    author=document(); author.update(question='Tìm theo tác giả hoặc nhan đề như thế nào?',answer='Chọn trường tác giả trên OPAC.')
    incidental=document(2); incidental.update(question='Tải ebook',answer='Tìm theo tác giả trên OPAC để tải ebook.')
    found=retrieve_knowledge('Cách tìm theo tác giả trên OPAC?',[author,incidental])
    assert [row['id'] for row,_ in found['ranked']]==[1]


def test_short_faq_evidence_keeps_its_complete_conditions_and_negations():
    from app.services.retrieval import retrieve_knowledge
    row=document()
    row['question']='Sử dụng máy tính thư viện'
    row['answer']='Xuất trình thẻ để sử dụng máy tính thư viện. '+('Thông tin thử nghiệm. '*13)+'Nếu máy hỏng, báo thủ thư; không tự sửa máy. Tắt máy trước khi ra về.'
    result=retrieve_knowledge(row['question'],[row])
    assert result['evidence'][0]['text']==row['answer']


def test_excerpt_work_is_limited_to_long_sources_in_the_final_shortlist(monkeypatch):
    from app.services import retrieval
    rows=[document(i) for i in range(1,9)]
    rows[0].update(question='Tra cứu OPAC',answer='Mở OPAC để tra cứu tài liệu.')
    for row in rows[1:]:
        row['question']='Tra cứu OPAC'
        row['answer']+=f" Mã nguồn {row['id']}."
    actual_chunk_text=retrieval.chunk_text
    chunked=[]

    def track(text):
        chunked.append(text)
        return actual_chunk_text(text)

    monkeypatch.setattr(retrieval,'chunk_text',track)
    found=retrieval.retrieve_knowledge('Tra cứu OPAC',rows)
    assert [row['id'] for row,_ in found['ranked']]==list(range(1,9))
    assert found['evidence'][0]['text']==rows[0]['answer']
    assert chunked==[rows[1]['answer'],rows[2]['answer']]


def test_long_query_uses_full_lexical_text_without_truncated_embedding():
    from app.services.retrieval import retrieve_knowledge
    row=document()
    calls=[]
    vectors=SimpleNamespace(search_chunks=lambda *args:calls.append(True) or [])
    found=retrieve_knowledge('Thư viện '*100+'đăng nhập kho luận văn bằng tài khoản nào?',[row],vectors)
    assert found['ranked'] and found['method']=='keyword' and found['degraded']
    assert not calls


def test_vector_outage_preserves_lexical_and_rejects_unknown_hit():
    from app.services.retrieval import retrieve_knowledge
    row=document()
    def fail(*args):
        raise RuntimeError('private-provider-url-and-secret')
    found=retrieve_knowledge('Thư viện kho luận văn đăng nhập tài khoản',[row],SimpleNamespace(search_chunks=fail))
    assert found['ranked'] and found['degraded'] and 'private' not in str(found)
    found=retrieve_knowledge('Thư viện hoán dụ abcxyz',[row],SimpleNamespace(search_chunks=lambda *args:[{'row':document(99),'text':'Invented','score':.99,'chunk_id':'fake'}]))
    assert found['ranked']==[]


def model_response(monkeypatch,answer):
    monkeypatch.setenv('LLM_PROVIDER','ollama')
    calls=[]
    def handle(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200,json={'message':{'content':json.dumps({'answer':answer,'source_ids':[1]})}})
    monkeypatch.setattr(llm_service,'client',lambda:httpx.Client(transport=httpx.MockTransport(handle)))
    return calls


def test_generation_uses_retrieved_excerpt_instead_of_whole_long_source(monkeypatch):
    answer='Đăng nhập kho luận văn bằng tài khoản bạn đọc.'
    calls=model_response(monkeypatch,'1')
    row=document(); row['answer']='Phần giới thiệu. '*600+answer
    assert llm_service.generate_answer('Thư viện đăng nhập kho luận văn thế nào?',[row],evidence=[{'source_id':1,'text':answer,'chunk_id':'tail'}])
    prompt=calls[0]['messages'][-1]['content']
    assert answer in prompt and 'Phần giới thiệu.' not in prompt
    assert 'trích đoạn' in calls[0]['messages'][0]['content'].lower()


def test_generation_cannot_use_numbers_only_in_unseen_source(monkeypatch):
    calls=model_response(monkeypatch,'Tài liệu có 999 trang.')
    row=document(); row['answer']='Tài liệu có 999 trang. Đăng nhập bằng tài khoản bạn đọc.'
    assert llm_service.generate_answer('Thư viện đăng nhập thế nào?',[row],evidence=[{'source_id':1,'text':'Đăng nhập bằng tài khoản bạn đọc.','chunk_id':'selected'}]) is None
    assert calls


def test_chunk_boundary_cannot_turn_part_of_a_number_into_a_grounded_fact(monkeypatch):
    from app.services.rag_service import chunk_text
    row=document(); row['answer']='x '*190+'12345'
    chunks=chunk_text(row['answer'])
    assert chunks[0].endswith('1234')
    model_response(monkeypatch,'Danh mục có 1234 biểu ghi.')
    evidence=[{'source_id':1,'text':text,'chunk_id':str(i)} for i,text in enumerate(chunks)]
    assert llm_service.generate_answer('Danh mục thư viện có bao nhiêu biểu ghi?',[row],evidence=evidence) is None


def test_excerpt_url_prefix_is_not_a_new_supported_destination(monkeypatch):
    model_response(monkeypatch,'Mở https://lic.ut.edu')
    row=document(); row['answer']='Mở https://lic.ut.edu.vn/ để tra cứu.'
    assert llm_service.generate_answer('Tra cứu thư viện ở đâu?',[row],evidence=[{'source_id':1,'text':'Mở https://lic.ut.edu','chunk_id':'partial'}]) is None


def test_fabricated_or_unrelated_excerpt_cannot_reach_provider(monkeypatch):
    calls=model_response(monkeypatch,'Bịa')
    row=document()
    for source_id,text in ((99,row['answer']),(1,'Bằng chứng không có trong nguồn')):
        assert llm_service.generate_answer('Thư viện',[row],evidence=[{'source_id':source_id,'text':text,'chunk_id':'fake'}]) is None
    assert not calls


@pytest.mark.parametrize('answer',[
    'DOAB giới thiệu cả sách và tạp chí truy cập mở.',
    'DOAB giới thiệu tạp chí truy cập mở. DOAJ giới thiệu sách truy cập mở.',
])
def test_citing_the_right_id_does_not_allow_changed_source_facts(monkeypatch,answer):
    row=document()
    row['answer']='DOAB giới thiệu sách truy cập mở. DOAJ giới thiệu tạp chí truy cập mở.'
    model_response(monkeypatch,answer)
    assert llm_service.generate_answer('DOAB và DOAJ khác nhau thế nào?',[row]) is None


@pytest.mark.parametrize('excerpt',[
    'Không được tự mang sách ra ngoài.', 'được tự mang sách ra ngoài.',
])
def test_generation_cannot_drop_a_negation_even_at_an_excerpt_boundary(monkeypatch,excerpt):
    row=document()
    row['answer']='Không được tự mang sách ra ngoài.'
    model_response(monkeypatch,'được tự mang sách ra ngoài.')
    assert llm_service.generate_answer('Mượn sách thế nào?',[row],
        evidence=[{'source_id':1,'text':excerpt,'chunk_id':'boundary'}]) is None


def test_generation_can_select_and_reorder_complete_source_sentences(monkeypatch):
    row=document()
    row['answer']='Xuất trình thẻ. Làm thủ tục tại quầy. Không tự mang sách ra ngoài.'
    answer='Không tự mang sách ra ngoài.\n\nXuất trình thẻ.'
    model_response(monkeypatch,'3,1')
    assert llm_service.generate_answer('Em cần làm gì?',[row])=={'answer':answer,'source_ids':[1]}


def test_model_catalog_check_reports_installed_model_without_generating(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER','ollama'); monkeypatch.setenv('LLM_MODEL','qwen3:4b')
    calls=[]
    def handle(request):
        calls.append(request)
        return httpx.Response(200,json={'models':[{'name':'qwen3:4b'}]})
    monkeypatch.setattr(llm_service,'client',lambda:httpx.Client(transport=httpx.MockTransport(handle)))
    status=llm_service.check_model()
    assert status['ready'] and status['model_available'] and status['check']=='model_catalog'
    assert calls[0].method=='GET' and calls[0].url.path=='/api/tags'


def test_missing_model_and_external_provider_are_not_claimed_ready(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER','ollama')
    monkeypatch.setattr(llm_service,'client',lambda:httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'models':[]}))))
    assert llm_service.check_model()['error']=='model_missing'
    monkeypatch.setenv('LLM_PROVIDER','openai'); monkeypatch.setenv('LLM_BASE_URL','https://provider.example/v1'); monkeypatch.setenv('LLM_API_KEY','private-secret')
    monkeypatch.setattr(llm_service,'client',lambda:(_ for _ in ()).throw(AssertionError('No external API call allowed')))
    status=llm_service.check_model()
    assert status['configured'] and not status['ready'] and 'private-secret' not in str(status)
