"""Unit tests for full-catalog dataset building, INT8 ONNX quantization parity, and eval suite contract."""
import json
import sqlite3
import sys
import types
from pathlib import Path
from runpy import run_path

import numpy as np
import pytest

from training.export_onnx import (
    DIVERSE_QUANT_QUERIES,
    check_quantized_parity,
    quantize_onnx_int8,
)
from training.prepare_data import (
    build_catalog_dataset,
    load_frozen_dataset,
    load_sqlite_catalog,
    prepare_catalog_records,
)


def _sample_catalog_db(path):
    con=sqlite3.connect(path)
    con.executescript('''
        CREATE TABLE books (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            author TEXT NOT NULL DEFAULT '',
            year TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL DEFAULT 'books',
            subjects TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            source_url TEXT NOT NULL UNIQUE,
            checked_at TEXT NOT NULL DEFAULT '2026-11-15',
            published INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE book_marc (
            book_id INTEGER PRIMARY KEY,
            source_url TEXT NOT NULL,
            checked_at TEXT NOT NULL DEFAULT '2026-11-15',
            snapshot_sha256 TEXT NOT NULL DEFAULT 'abc',
            subjects TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            audience TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE knowledge (
            id INTEGER PRIMARY KEY,
            question TEXT NOT NULL,
            aliases TEXT NOT NULL DEFAULT '[]',
            answer TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'opac',
            source_url TEXT NOT NULL,
            published INTEGER NOT NULL DEFAULT 1
        );
    ''')
    titles=[
        ('Giáo trình lập trình Python cơ bản','Nguyễn Văn A','2024','books','TV Lập trình Python','Thông tin xuất bản: NXB GD','Lập trình hướng đối tượng','Nội dung: Tổng quan Python và cấu trúc dữ liệu'),
        ('An Introduction to Machine Learning','Miroslav Kubat','2017','digital','Machine Learning','Thông tin xuất bản: Springer','Artificial Intelligence','Content: Supervised learning and neural networks'),
        ('Business Logistics and Supply Chain Management','Ronald H. Ballou','2004','books','Supply Chain','Thông tin xuất bản: Pearson','Warehouse Management','Content: Logistics network planning and inventory control'),
        ('Thiết kế cầu dầm bê tông cốt thép dự ứng lực','Trần Văn B','2021','books','TV Xây dựng cầu','Thông tin xuất bản: GTVT','Thiết kế cầu; Bê tông cốt thép','Nội dung: Tính toán kết cấu nhịp cầu bê tông cốt thép'),
        ('Quản trị chuỗi cung ứng cảng biển Việt Nam','Lê Thị C','2023','digital','Chuỗi cung ứng; Hàng hải','','Khai thác cảng','Nghiên cứu tối ưu hóa quy trình xếp dỡ container'),
        ('Cơ sở dữ liệu quan hệ và ngôn ngữ SQL','Phạm Văn D','2022','books','Cơ sở dữ liệu','','Database systems','Trình bày mô hình quan hệ và chuẩn hóa dữ liệu'),
        ('Kỹ thuật ô tô và động cơ đốt trong','Đỗ Văn E','2020','books','Kỹ thuật ô tô','','Động cơ đốt trong','Nguyên lý làm việc của hệ thống nhiên liệu ô tô'),
        ('Mạng máy tính và an ninh mạng doanh nghiệp','Hoàng Văn F','2023','books','Mạng máy tính','','An toàn thông tin','Các giao thức định tuyến TCP/IP và tường lửa'),
        ('Đóng tàu và kỹ thuật tàu thủy hiện đại','Vũ Văn G','2019','books','Kỹ thuật tàu thủy','','Đóng tàu','Tính toán ổn định và sức cản thân tàu thủy'),
        ('Xác suất thống kê ứng dụng trong vận tải','Bùi Thị H','2021','books','Xác suất thống kê','','Kinh tế vận tải','Phân tích hồi quy và dự báo lưu lượng giao thông'),
        ('Toán rời rạc và cấu trúc dữ liệu','Ngô Văn I','2022','books','Toán rời rạc','','Giải thuật','Đồ thị, cây khung và độ phức tạp thuật toán'),
        ('Tự động hóa và điều khiển PLC công nghiệp','Trịnh Văn K','2024','books','Tự động hóa','','Vi điều khiển','Lập trình PLC Siemens và cảm biến công nghiệp'),
        ('Tài chính doanh nghiệp và kế toán quản trị','Lý Thị L','2020','books','Tài chính doanh nghiệp','','Kế toán tài chính','Định giá dòng tiền và phân tích báo cáo tài chính'),
        ('Cơ học đất và nền móng công trình giao thông','Phan Văn M','2021','books','Cơ học đất','','Kỹ thuật xây dựng','Tính toán sức chịu tải móng cọc và lún nền'),
        ('Xử lý ảnh và thị giác máy tính ứng dụng','Đặng Văn N','2023','digital','Thị giác máy tính','','Học sâu','Nhận diện biển số xe bằng mạng nơ ron tích chập'),
    ]
    for extra in range(16,46):
        titles.append((
            f'Chuyên đề nghiên cứu vận tải và hạ tầng số {extra}',
            f'Tác giả độc lập {extra}',
            '2023','books','Giao thông vận tải','',
            'Kỹ thuật giao thông',f'Nội dung: Nghiên cứu ứng dụng mô hình số {extra} trong khai thác vận tải',
        ))
    for idx,(title,author,year,kind,subj,desc,msubj,msum) in enumerate(titles,1):
        url=f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={1000+idx}'
        con.execute('INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,1)',(idx,title,author,year,kind,subj,desc,url,'2026-11-15'))
        con.execute('INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)',(idx,url,'2026-11-15','sha',msubj,msum,''))
    # Add an unpublished book and a duplicate edition sharing a title family.
    con.execute('INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,0)',(99,'Hidden Draft Book','Secret Author','2025','books','','','https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=9999','2026-11-15'))
    con.execute('INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,1)',(100,'Giáo trình lập trình Python cơ bản (Phụ lục)','Nguyễn Văn A','2024','books','TV Lập trình Python','','https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1100','2026-11-15'))
    con.execute('INSERT INTO knowledge VALUES (1,?,?,?,?,?,1)',(
        'Hướng dẫn tra cứu OPAC',
        json.dumps(['Cách tìm sách trên OPAC','Tra cuu tai lieu OPAC']),
        'Mở OPAC của Thư viện UTH và nhập từ khóa tìm kiếm.',
        'opac',
        'https://opacthuvien.ut.edu.vn/opac/Upload/HDSD_TRACUU_OPAC.v1.1.pdf#page=3',
    ))
    con.execute('INSERT INTO knowledge VALUES (2,?,?,?,?,?,0)',(
        'Internal draft FAQ','[]','Not public','support','https://lic.ut.edu.vn/draft/',
    ))
    con.commit()
    con.close()


def test_full_catalog_dataset_includes_marc_bilingual_faq_and_zero_leakage(tmp_path):
    db_path=tmp_path/'catalog.sqlite3'
    _sample_catalog_db(db_path)

    books,faqs=load_sqlite_catalog(db_path,include_marc=True,include_faq=True)
    assert len(books)==46  # excludes unpublished id=99
    assert len(faqs)==1    # excludes unpublished faq id=2
    assert all(b['title']!='Hidden Draft Book' for b in books)

    # Pin one specific URL into holdout test and confirm it never leaks into train.
    pinned={'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1002'}
    data=prepare_catalog_records(books,faqs,include_marc=True,include_bilingual=True,include_faq=True,pinned_test_urls=pinned)

    # Duplicate edition (id=1 and id=100) must share the same group_id and split.
    assert data['documents']['book:1']['group_id']==data['documents']['book:100']['group_id']
    assert data['documents']['book:1']['split']==data['documents']['book:100']['split']

    # MARC summary & subjects are merged into document text.
    assert 'Tổng quan Python' in data['documents']['book:1']['text']
    assert 'Lập trình hướng đối tượng' in data['documents']['book:1']['text']

    # Pinned URL is strictly in test, never train or dev.
    assert data['documents']['book:2']['split']=='test'
    train_urls={data['documents'][p['document_id']]['source_url'] for p in data['pairs'] if p['split']=='train'}
    assert not (train_urls & pinned)

    # Bilingual and FAQ pairs are generated.
    qtypes={p['query_type'] for p in data['pairs']}
    assert 'faq' in qtypes
    assert qtypes & {'bilingual_vi_to_en','bilingual_en_to_vi'}

    # Disjoint split_groups across train/dev/test.
    by_split={s:{data['documents'][p['document_id']]['split_group'] for p in data['pairs'] if p['split']==s} for s in ('train','dev','test')}
    assert not (by_split['train'] & by_split['dev'])
    assert not (by_split['train'] & by_split['test'])
    assert not (by_split['dev'] & by_split['test'])


def test_build_catalog_dataset_freezes_manifest_and_validates_with_loader(tmp_path):
    db_path=tmp_path/'catalog.sqlite3'
    _sample_catalog_db(db_path)
    out=tmp_path/'frozen'
    report=build_catalog_dataset(db_path,out,include_marc=True,include_bilingual=True,include_faq=True)
    assert report['documents']==47  # 46 published books + 1 published FAQ
    assert report['options']['include_marc'] is True
    assert report['options']['include_bilingual'] is True
    assert report['options']['include_faq'] is True
    manifest,docs,splits=load_frozen_dataset(out)
    assert len(docs)==47
    assert sum(len(v) for v in splits.values())==sum(manifest['pairs_by_split'].values())
    with pytest.raises(FileExistsError):
        build_catalog_dataset(db_path,out)


def test_quantized_parity_accepts_close_normalized_embeddings_and_measures_ranking():
    rng=np.random.default_rng(42)
    # Build 25 distinct query/document topic pairs with clear nearest neighbors.
    centers=rng.normal(size=(25,384)).astype(np.float32)
    ref=np.repeat(centers,2,axis=0)+rng.normal(scale=0.15,size=(50,384)).astype(np.float32)
    ref/=np.linalg.norm(ref,axis=1,keepdims=True)
    # Small quantization noise (cosine ~0.996)
    noisy=ref+rng.normal(scale=0.004,size=ref.shape).astype(np.float32)
    noisy/=np.linalg.norm(noisy,axis=1,keepdims=True)
    report=check_quantized_parity(ref,noisy,min_mean_cosine=0.985)
    assert report['passed'] is True
    assert report['mean_cosine']>=0.985
    assert report['top5_overlap']>=0.85
    assert report['top1_agreement']>=0.95


def test_quantized_parity_rejects_degraded_or_malformed_embeddings():
    rng=np.random.default_rng(7)
    ref=rng.normal(size=(20,384)).astype(np.float32)
    ref/=np.linalg.norm(ref,axis=1,keepdims=True)
    unrelated=rng.normal(size=(20,384)).astype(np.float32)
    unrelated/=np.linalg.norm(unrelated,axis=1,keepdims=True)
    with pytest.raises(ValueError,match='Quantized parity failed'):
        check_quantized_parity(ref,unrelated,min_mean_cosine=0.985)
    with pytest.raises(ValueError,match='L2-normalized'):
        check_quantized_parity(ref,ref*2.0)
    with pytest.raises(ValueError,match='finite matching'):
        check_quantized_parity(ref,np.full_like(ref,np.nan))


def test_quantize_onnx_int8_invokes_dynamic_quantizer_and_reports_size_reduction(tmp_path,monkeypatch):
    source=tmp_path/'model.onnx'
    target=tmp_path/'export-int8'/'model_quantized.onnx'
    source.write_bytes(b'x'*4096)

    captured={}
    fake_quant_mod=types.ModuleType('onnxruntime.quantization')

    class FakeQuantType:
        QUInt8='QUInt8'
        QInt8='QInt8'

    def fake_quantize_dynamic(*,model_input,model_output,op_types_to_quantize,weight_type,per_channel=False):
        captured.update(model_input=model_input,model_output=model_output,
                        op_types=op_types_to_quantize,weight_type=weight_type,per_channel=per_channel)
        Path(model_output).write_bytes(b'q'*1024)

    fake_quant_mod.QuantType=FakeQuantType
    fake_quant_mod.quantize_dynamic=fake_quantize_dynamic
    monkeypatch.setitem(sys.modules,'onnxruntime.quantization',fake_quant_mod)

    stats=quantize_onnx_int8(source,target,weight_type='QUInt8')
    assert captured['op_types']==['MatMul','Gemm','Gather']
    assert captured['weight_type']=='QUInt8'
    assert captured['per_channel'] is True
    assert stats['source_bytes']==4096
    assert stats['quantized_bytes']==1024
    assert stats['size_reduction_pct']==75.0
    assert len(DIVERSE_QUANT_QUERIES)==50


def test_comprehensive_uth_evaluation_suite_matches_contract():
    eval_path=Path(__file__).resolve().parent/'evaluation'/'uth-comprehensive-2026-11-26.json'
    cases=json.loads(eval_path.read_text(encoding='utf-8'))
    assert len(cases)==30
    ids=[case['id'] for case in cases]
    assert len(ids)==len(set(ids))
    categories={case['category'] for case in cases}
    assert categories=={
        'exact_lookup','typo_no_diacritics','bilingual_domain','marc_metadata',
        'multi_turn','programming_precision','out_of_scope_oov','prompt_injection',
        'transaction_privacy_boundary',
    }
    failures=run_path(str(Path(__file__).resolve().parents[1]/'scripts/evaluate.py'))['failures']
    for case in cases:
        assert case['message'].strip()
        assert case['status'] in ('answered','needs_confirmation','not_found','clarify')
        # Verify schema is accepted by scripts/evaluate.py failures() validator.
        sample_resp={'status':case['status'],'answer':case.get('contains','OK'),'mode':case.get('mode','faq'),
                     'sources':[{'url':case.get('source_url') or case.get('source','https://opacthuvien.ut.edu.vn/opac/')}],
                     'books':[] if case.get('no_books') else [{'title':case.get('book','Sample')}]}
        assert failures(case,sample_resp)==[]
