import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from app import cli
from app.config import Settings
from app.services import embedding_model, llm_service
from app.services.catalog import BookInput, save_book
from app.services.knowledge import seed, today
from app.services.rag_service import VectorIndex
from conftest import database
from database import Store
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams


class _FakeEmbedding:
    def __init__(self):
        self.documents = []

    def embed(self, documents):
        self.documents.extend(documents)
        return iter(np.array([1.0, 0.0]) if 'Python' in text else np.array([0.0, 1.0]) for text in documents)

    def query_embed(self, text):
        return iter([np.array([1.0, 0.0]) if 'Python' in text else np.array([0.0, 1.0])])


@pytest.fixture
def export(tmp_path):
    directory=tmp_path/'onnx'/'model'; directory.mkdir(parents=True)
    files={'model.onnx':b'measured weights','config.json':json.dumps({'hidden_size':384}).encode(),
        'tokenizer_config.json':json.dumps({'model_max_length':128,'max_length':128}).encode(),
        'tokenizer.json':json.dumps({'truncation':{'max_length':128}}).encode()}
    for name,value in files.items():
        (directory/name).write_bytes(value)
    parity={'passed':True,'sample_texts':50,'embedding_shape':[50,384],'max_abs_error':0.000001,
        'min_cosine':0.999999,'dtype':'float32'}
    report={'passed':True,'max_seq_length':128,'pooling':'attention-mask mean','normalized':True,
        'fastembed':parity,'onnx_batches':[{**parity,'batch_size':n} for n in (1,3,8)],
        'artifact_sha256':{name:hashlib.sha256(value).hexdigest() for name,value in files.items()}}
    path=tmp_path/'onnx-parity.json'
    path.write_text(json.dumps(report),encoding='utf-8')
    return path,directory,report


@pytest.fixture
def int8_export(tmp_path):
    directory=tmp_path/'int8_bundle'/'export-int8'/'model'; directory.mkdir(parents=True)
    files={'model_quantized.onnx':b'quantized weights','config.json':json.dumps({'hidden_size':384}).encode(),
        'tokenizer_config.json':json.dumps({'model_max_length':128,'max_length':128}).encode(),
        'tokenizer.json':json.dumps({'truncation':{'max_length':128}}).encode()}
    for name,value in files.items():
        (directory/name).write_bytes(value)
    parity={'passed':True,'sample_texts':50,'embedding_shape':[50,384],'dtype':'float32',
        'mean_cosine':0.991553,'min_cosine':0.967905,'top5_overlap':0.936}
    report={'passed':True,'max_seq_length':128,'pooling':'attention-mask mean','normalized':True,
        'ort_parity':dict(parity),
        'fastembed':{'passed':True,'parity_vs_fp32_fastembed':dict(parity)},
        'artifact_sha256':{name:hashlib.sha256(value).hexdigest() for name,value in files.items()}}
    path=tmp_path/'int8_bundle'/'onnx-int8-parity.json'
    path.write_text(json.dumps(report),encoding='utf-8')
    return path,directory,report


def test_default_model_identity_and_collection_are_preserved(tmp_path,monkeypatch):
    monkeypatch.delenv('EMBEDDING_EXPORT',raising=False)
    monkeypatch.delenv('EMBEDDING_MODEL',raising=False)
    monkeypatch.delenv('COMPACT_BOOK_CHUNKS',raising=False)
    index=VectorIndex(SimpleNamespace(data_dir=tmp_path))
    try:
        assert index.model_name=='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
        assert index._collection('knowledge')=='knowledge_chunks_v1_39897b1e723b'
        status=index.status()
        assert status['local_export'] is False
        assert status['quantization']=='base'
        assert status['model_file'] is None
        assert status['compact_book_chunks'] is False
    finally:
        index.close()


@pytest.mark.parametrize('asset',['model.onnx','tokenizer.json'])
def test_local_export_identity_is_content_bound_and_does_not_expose_paths(export,tmp_path,monkeypatch,asset):
    path,directory,report=export
    monkeypatch.setenv('EMBEDDING_EXPORT',str(path))
    first=VectorIndex(SimpleNamespace(data_dir=tmp_path/'runtime'))
    try:
        assert first.model_name.startswith('local/uth-minilm-')
        status=first.status()
        assert status['local_export'] is True
        assert status['quantization']=='fp32'
        assert status['model_file']=='model.onnx'
        assert str(tmp_path) not in json.dumps(status)
        (directory/asset).write_bytes((directory/asset).read_bytes()+b'\n')
        report['artifact_sha256'][asset]=hashlib.sha256((directory/asset).read_bytes()).hexdigest()
        path.write_text(json.dumps(report),encoding='utf-8')
        second=VectorIndex(SimpleNamespace(data_dir=tmp_path/'runtime'))
        try:
            assert first._collection('knowledge')!=second._collection('knowledge')
        finally:
            second.close()
    finally:
        first.close()


def test_model_name_follows_the_recorded_base_model(export):
    path,_,report=export
    before=embedding_model.verified_export(path)['name']
    assert before.startswith('local/uth-minilm-')
    path.write_text(json.dumps({**report,'base_model':'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'}),encoding='utf-8')
    assert embedding_model.verified_export(path)['name']==before
    path.write_text(json.dumps({**report,'base_model':'intfloat/multilingual-e5-small'}),encoding='utf-8')
    assert embedding_model.verified_export(path)['name']==before.replace('uth-minilm','uth-e5small')


@pytest.mark.parametrize('change',['weights','tokenizer','unverified','bad_parity','bad_settings','missing','extra_tokens'])
def test_invalid_export_is_rejected_before_index_is_opened(export,tmp_path,monkeypatch,change):
    path,directory,report=export
    if change=='weights': (directory/'model.onnx').write_bytes(b'tampered')
    elif change=='tokenizer': (directory/'tokenizer.json').write_bytes(b'tampered')
    elif change=='missing': (directory/'model.onnx').unlink()
    elif change=='extra_tokens': (directory/'special_tokens_map.json').write_text('{"additional_special_tokens":["python"]}',encoding='utf-8')
    elif change=='unverified': report['fastembed']['passed']=False
    elif change=='bad_parity': report['fastembed']['max_abs_error']=float('nan')
    elif change=='bad_settings': report['max_seq_length']=512
    path.write_text(json.dumps(report),encoding='utf-8')
    monkeypatch.setenv('EMBEDDING_EXPORT',str(path))
    with pytest.raises(ValueError,match='embedding export'):
        VectorIndex(SimpleNamespace(data_dir=tmp_path/'runtime'))
    assert not (tmp_path/'runtime'/'vectors').exists()


@pytest.mark.parametrize('tamper',['tokenizer','extra_tokens'])
def test_export_is_revalidated_and_loaded_offline_with_no_registry_fallback(export,tmp_path,monkeypatch,tamper):
    import fastembed
    path,directory,_=export
    calls=[]
    class FakeEmbedding:
        @classmethod
        def list_supported_models(cls): return []
        @classmethod
        def add_custom_model(cls,**kwargs): calls.append(('register',kwargs))
        def __init__(self,**kwargs): calls.append(('load',kwargs))
    monkeypatch.setattr(fastembed,'TextEmbedding',FakeEmbedding)
    monkeypatch.setenv('EMBEDDING_EXPORT',str(path))
    index=VectorIndex(SimpleNamespace(data_dir=tmp_path/'runtime'))
    index.client=SimpleNamespace(close=lambda:None)
    try:
        index._init()
        assert calls[0][0]=='register' and calls[0][1]['model_file']=='model.onnx'
        options=calls[-1][1]
        assert options['specific_model_path']==str(directory.resolve())
        assert options['local_files_only'] is True and options['cuda'] is False
        assert options['providers']==['CPUExecutionProvider']
        index.model=None
        if tamper=='tokenizer':
            (directory/'tokenizer.json').write_bytes(b'changed after constructor')
        else:
            (directory/'special_tokens_map.json').write_text('{"additional_special_tokens":["python"]}',encoding='utf-8')
        with pytest.raises(ValueError,match='embedding export'):
            index._init()
        assert len(calls)==2
    finally:
        index.close()


def test_verified_int8_export_registers_quantized_model_file_and_status(int8_export,tmp_path,monkeypatch):
    import fastembed
    path,directory,_=int8_export
    calls=[]
    class FakeEmbedding:
        @classmethod
        def list_supported_models(cls): return []
        @classmethod
        def add_custom_model(cls,**kwargs): calls.append(('register',kwargs))
        def __init__(self,**kwargs): calls.append(('load',kwargs))
    monkeypatch.setattr(fastembed,'TextEmbedding',FakeEmbedding)
    monkeypatch.setenv('EMBEDDING_EXPORT',str(path))
    monkeypatch.setenv('COMPACT_BOOK_CHUNKS','true')
    verified=embedding_model.verified_export(path)
    assert verified['model_file']=='model_quantized.onnx'
    assert verified['quantization']=='int8'
    assert verified['directory']==directory.resolve()

    index=VectorIndex(SimpleNamespace(data_dir=tmp_path/'runtime'))
    index.client=SimpleNamespace(close=lambda:None)
    try:
        status=index.status()
        assert status['local_export'] is True
        assert status['quantization']=='int8'
        assert status['model_file']=='model_quantized.onnx'
        assert status['compact_book_chunks'] is True
        assert index._collection('books').startswith('books_chunks_v2_')
        assert str(tmp_path) not in json.dumps(status)
        index._init()
        assert calls[0][0]=='register'
        assert calls[0][1]['model_file']=='model_quantized.onnx'
        assert calls[1][0]=='load'
        assert calls[1][1]['specific_model_path']==str(directory.resolve())
        assert calls[1][1]['local_files_only'] is True
    finally:
        index.close()


@pytest.mark.parametrize('mutation',[
    'tamper_weights',
    'tamper_tokenizer',
    'missing_file',
    'extra_file',
    'low_ort_mean_cosine',
    'low_fastembed_mean_cosine',
    'low_min_cosine',
    'low_top5_overlap',
    'too_few_samples',
    'nan_cosine',
    'ort_not_passed',
    'fastembed_not_passed',
    'fastembed_inner_not_passed',
    'bad_hidden_size',
    'bad_tokenizer_max_len',
])
def test_invalid_int8_export_is_rejected(int8_export,mutation):
    path,directory,report=int8_export
    if mutation=='tamper_weights':
        (directory/'model_quantized.onnx').write_bytes(b'corrupted')
    elif mutation=='tamper_tokenizer':
        (directory/'tokenizer.json').write_bytes(b'corrupted')
    elif mutation=='missing_file':
        (directory/'model_quantized.onnx').unlink()
    elif mutation=='extra_file':
        (directory/'extra.json').write_text('{}',encoding='utf-8')
    elif mutation=='low_ort_mean_cosine':
        report['ort_parity']['mean_cosine']=0.984
    elif mutation=='low_fastembed_mean_cosine':
        report['fastembed']['parity_vs_fp32_fastembed']['mean_cosine']=0.980
    elif mutation=='low_min_cosine':
        report['ort_parity']['min_cosine']=0.949
    elif mutation=='low_top5_overlap':
        report['fastembed']['parity_vs_fp32_fastembed']['top5_overlap']=0.84
    elif mutation=='too_few_samples':
        report['ort_parity']['embedding_shape']=[9,384]
    elif mutation=='nan_cosine':
        report['ort_parity']['mean_cosine']=float('nan')
    elif mutation=='ort_not_passed':
        report['ort_parity']['passed']=False
    elif mutation=='fastembed_not_passed':
        report['fastembed']['passed']=False
    elif mutation=='fastembed_inner_not_passed':
        report['fastembed']['parity_vs_fp32_fastembed']['passed']=False
    elif mutation=='bad_hidden_size':
        data=json.dumps({'hidden_size':768}).encode()
        (directory/'config.json').write_bytes(data)
        report['artifact_sha256']['config.json']=hashlib.sha256(data).hexdigest()
    elif mutation=='bad_tokenizer_max_len':
        data=json.dumps({'truncation':{'max_length':256}}).encode()
        (directory/'tokenizer.json').write_bytes(data)
        report['artifact_sha256']['tokenizer.json']=hashlib.sha256(data).hexdigest()
    path.write_text(json.dumps(report),encoding='utf-8')
    with pytest.raises(ValueError,match='embedding export'):
        embedding_model.verified_export(path)


def test_relative_export_path_resolves_from_cwd_and_repo_root(int8_export,tmp_path,monkeypatch):
    path,directory,_=int8_export
    rel=path.relative_to(tmp_path)
    # 1. Resolves relative to CWD.
    monkeypatch.chdir(tmp_path)
    resolved_cwd=embedding_model.verified_export(str(rel))
    assert resolved_cwd['directory']==directory.resolve()

    # 2. Resolves relative to _REPO_ROOT even when CWD is another directory (e.g. backend/).
    other_cwd=tmp_path/'elsewhere'
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)
    monkeypatch.setattr(embedding_model,'_REPO_ROOT',tmp_path)
    resolved_repo=embedding_model.verified_export(str(rel))
    assert resolved_repo['directory']==directory.resolve()
    assert resolved_repo['quantization']=='int8'

    # 3. Missing relative path still raises ValueError.
    with pytest.raises(ValueError,match='embedding export'):
        embedding_model.verified_export('does/not/exist/onnx-int8-parity.json')


def test_compact_book_chunks_v2_prepare_restart_fast_path_and_search(tmp_path,monkeypatch):
    monkeypatch.delenv('EMBEDDING_EXPORT',raising=False)
    monkeypatch.setenv('COMPACT_BOOK_CHUNKS','true')
    store=Store(tmp_path)
    settings=Settings.load(tmp_path,testing=True)
    books=[
        {'id':1,'question':'Giáo trình lập trình Python','aliases':['Tác giả Ẩn','Python; Lập trình'],
         'answer':'Sách hướng dẫn lập trình Python cho sinh viên UTH.'},
        {'id':2,'question':'Kỹ thuật cầu đường','aliases':['Tác giả Khác','Cầu đường'],
         'answer':'Thiết kế kết cấu nhịp cầu bê tông cốt thép.'},
    ]
    first=VectorIndex(settings)
    first.store=store
    first.client=QdrantClient(path=str(tmp_path/'vectors'))
    first.model=_FakeEmbedding()
    try:
        assert first._collection('books').startswith('books_chunks_v2_')
        assert first.prepare_books(lambda: books)=='preparing'
        first.book_job.result(timeout=5)
        assert first.status()['namespaces']['books']['ready'] is True
        assert first.status()['compact_book_chunks'] is True
        hits=first.search_chunks('Python',books,namespace='books',ready_only=True)
        assert hits and hits[0]['row']['id']==1
        assert 'Tác giả Ẩn' not in hits[0]['text']
    finally:
        first.close()

    # Restarted index skips Qdrant scrolling using persisted meta fingerprint for v2 collection.
    restarted=VectorIndex(settings)
    restarted.store=store
    restarted.client=QdrantClient(path=str(tmp_path/'vectors'))
    restarted.model=_FakeEmbedding()
    try:
        monkeypatch.setattr(restarted.client,'scroll',lambda *a,**k: pytest.fail('compact v2 restart must skip scroll'))
        assert restarted.prepare_books(lambda: books)=='preparing'
        restarted.book_job.result(timeout=5)
        assert restarted.status()['namespaces']['books']['ready'] is True
        hits=restarted.search_chunks('Python',books,namespace='books',ready_only=True)
        assert hits and hits[0]['row']['id']==1
    finally:
        restarted.close()


def test_prune_legacy_collections_removes_obsolete_v1_and_pre_v1_but_keeps_active_and_foreign(tmp_path,monkeypatch):
    monkeypatch.delenv('EMBEDDING_EXPORT',raising=False)
    monkeypatch.setenv('COMPACT_BOOK_CHUNKS','true')
    Store(tmp_path)
    settings=Settings.load(tmp_path,testing=True)
    idx=VectorIndex(settings)
    idx.client=QdrantClient(path=str(tmp_path/'vectors'))
    idx.model=_FakeEmbedding()
    try:
        for obsolete in ('books_legacy','knowledge_legacy','books_chunks_v1_39897b1e723b','knowledge_chunks_v1_oldmodel0000'):
            idx.client.create_collection(obsolete,vectors_config=VectorParams(size=2,distance=Distance.COSINE))
        idx.client.create_collection('foreign_app_collection',vectors_config=VectorParams(size=2,distance=Distance.COSINE))
        idx.rebuild([{'id':1,'question':'Q','aliases':[],'answer':'Python FAQ'}],namespace='knowledge')
        idx.rebuild([{'id':1,'question':'Python','aliases':['A','S'],'answer':'Desc'}],namespace='books')
        removed=idx.prune_legacy_collections()
        assert removed==['books_chunks_v1_39897b1e723b','books_legacy','knowledge_chunks_v1_oldmodel0000','knowledge_legacy']
        assert idx.client.collection_exists(idx._collection('knowledge'))
        assert idx.client.collection_exists(idx._collection('books'))
        assert idx.client.collection_exists('foreign_app_collection')
    finally:
        idx.close()


def test_cli_index_all_with_prune_legacy_persists_sync_and_model_status_is_lock_free(int8_export,tmp_path,monkeypatch,capsys):
    export_path,_,_=int8_export
    monkeypatch.setenv('DATA_DIR',str(tmp_path))
    monkeypatch.setenv('EMBEDDING_EXPORT',str(export_path))
    monkeypatch.setenv('COMPACT_BOOK_CHUNKS','true')
    monkeypatch.delenv('QDRANT_URL',raising=False)

    monkeypatch.setenv('UTH_POSTGRES_URL',database(tmp_path,with_samples=False))
    store=Store(tmp_path)
    seed(store.connect,Path(__file__).resolve().parents[1]/'data/faq/library.json')
    with store.connect() as db:
        book=save_book(db,BookInput(
            title='Giáo trình lập trình Python',author='Nguyễn Văn Mẫu',year='2025',
            subjects='Python; Lập trình',description='Tài liệu thực hành Python.',
            source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9001',
            checked_at=today(),kind='books',published=True,
        ))
        db.execute(
            'INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)',
            (book['id'],book['source_url'],str(today()),'a'*64,'Python','Tóm tắt Python.','Sinh viên'),
        )

    # Seed obsolete collections before running CLI index --namespace all --prune-legacy.
    pre=QdrantClient(path=str(tmp_path/'vectors'))
    try:
        pre.create_collection('books_39897b1e723b',vectors_config=VectorParams(size=2,distance=Distance.COSINE))
        pre.create_collection('books_chunks_v1_39897b1e723b',vectors_config=VectorParams(size=2,distance=Distance.COSINE))
    finally:
        pre.close()

    # Patch VectorIndex._init to use _FakeEmbedding while keeping real local Qdrant & verified INT8 export!
    real_init=VectorIndex._init
    def fake_model_init(self,model=True):
        real_init(self,model=False)
        if model and self.model is None:
            self.model=_FakeEmbedding()
    monkeypatch.setattr(VectorIndex,'_init',fake_model_init)

    monkeypatch.setattr(sys,'argv',['app.cli','index','--namespace','all','--prune-legacy'])
    cli.main()
    index_out=json.loads(capsys.readouterr().out)
    assert index_out['ready'] is True
    assert index_out['quantization']=='int8'
    assert index_out['model_file']=='model_quantized.onnx'
    assert index_out['compact_book_chunks'] is True
    assert index_out['local_export'] is True
    assert index_out['indexed_by_namespace']['books']==1
    assert index_out['indexed_by_namespace']['knowledge']>=1
    assert index_out['indexed']==index_out['indexed_by_namespace']['books']+index_out['indexed_by_namespace']['knowledge']
    assert index_out['pruned']==['books_39897b1e723b','books_chunks_v1_39897b1e723b']

    # Verify persisted meta fingerprint allows a fresh VectorIndex to skip scrolling on both namespaces.
    restarted=VectorIndex(Settings.load(tmp_path,testing=True))
    restarted.store=store
    try:
        restarted._init(model=False)
        monkeypatch.setattr(restarted.client,'scroll',lambda *a,**k: pytest.fail('restart after cli index must skip scroll'))
        from app.services.knowledge import published_rows
        assert restarted.rebuild(published_rows(store.connect),namespace='knowledge')==index_out['indexed_by_namespace']['knowledge']
        assert restarted.rebuild(cli._published_book_documents(store),namespace='books')==1
    finally:
        restarted.close()

    # Verify cli model-status works cleanly EVEN WHILE a QdrantClient holds the local storage lock!
    fake_llm={'provider':'ollama','model':'qwen3:1.7b','configured':True,'ready':True,
              'reachable':True,'model_available':True,'error':None,'check':'model_catalog'}
    monkeypatch.setattr(llm_service,'check_model',lambda: fake_llm)
    lock_holder=QdrantClient(path=str(tmp_path/'vectors'))
    try:
        monkeypatch.setattr(sys,'argv',['app.cli','model-status'])
        cli.main()
        status_out=json.loads(capsys.readouterr().out)
    finally:
        lock_holder.close()

    assert status_out['embedding']['local_export'] is True
    assert status_out['embedding']['quantization']=='int8'
    assert status_out['embedding']['model_file']=='model_quantized.onnx'
    assert status_out['embedding']['compact_book_chunks'] is True
    assert status_out['vectors']['mode']=='local'
    assert status_out['vectors']['error'] is None
    active_k=status_out['embedding']['active_collections']['knowledge']
    active_b=status_out['embedding']['active_collections']['books']
    assert set(status_out['vectors']['collections'])=={active_k,active_b}
    assert status_out['vectors']['collections'][active_k]['active'] is True
    assert status_out['vectors']['collections'][active_b]['active'] is True
    assert status_out['database']['engine']=='postgresql' and status_out['database']['counts']['books']==1
    assert status_out['database']['vector_sync'][active_b]['item_count']==1
    assert status_out['database']['counts']['books']==1
    assert status_out['database']['counts']['book_marc']==1
    assert status_out['database']['counts']['knowledge']>=1
    assert status_out['llm']==fake_llm
    assert str(tmp_path) not in json.dumps(status_out)


def test_cli_model_status_does_not_create_missing_vectors(tmp_path,monkeypatch,capsys):
    unused=tmp_path/'fresh-empty-dir'
    monkeypatch.setenv('DATA_DIR',str(unused))
    monkeypatch.setenv('UTH_POSTGRES_URL',database(tmp_path,with_samples=False))
    monkeypatch.delenv('EMBEDDING_EXPORT',raising=False)
    monkeypatch.delenv('QDRANT_URL',raising=False)
    monkeypatch.setattr(llm_service,'check_model',lambda: {'provider':'none','model':'','configured':False,'ready':False,
        'reachable':False,'model_available':False,'error':'provider_not_configured','check':'model_catalog'})
    monkeypatch.setattr(sys,'argv',['app.cli','model-status'])
    cli.main()
    out=json.loads(capsys.readouterr().out)
    assert out['embedding']['quantization']=='base'
    assert out['database']['counts']=={'books':0,'book_marc':0,'knowledge':0} and out['database']['vector_sync']=={}
    assert out['vectors']['collections']=={}
    assert not unused.exists()
