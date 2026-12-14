"""Tests for scripts/evaluate_rag_quality.py quantitative scoring logic."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import evaluate_rag_quality as eval_q


def test_score_results_computes_citation_grounding_abstention_and_percentiles():
    cases = [
        {'id': 'c1', 'status': 'answered', 'source': 'lic.ut.edu.vn', 'contains': '07:30', 'no_books': True},
        {'id': 'c2', 'status': 'not_found', 'mode': 'faq'},
        {'id': 'c3', 'status': 'needs_confirmation', 'source_url': 'https://lic.ut.edu.vn/fees'},
        {'id': 'c4', 'status': 'answered', 'book': 'Python'},
    ]
    results = [
        {
            'id': 'c1',
            'passed': True,
            'errors': [],
            'elapsed_ms': 10.0,
            'response': {
                'status': 'answered',
                'mode': 'faq',
                'answer': 'Giờ mở cửa 07:30.',
                'sources': [{'url': 'https://lic.ut.edu.vn/hours'}],
                'books': [],
            },
        },
        {
            'id': 'c2',
            'passed': True,
            'errors': [],
            'elapsed_ms': 20.0,
            'response': {
                'status': 'not_found',
                'mode': 'faq',
                'answer': 'Ngoài phạm vi thư viện.',
                'sources': [],
                'books': [],
            },
        },
        {
            'id': 'c3',
            'passed': True,
            'errors': [],
            'elapsed_ms': 30.0,
            'response': {
                'status': 'needs_confirmation',
                'mode': 'faq',
                'answer': 'Cần xác nhận.',
                'sources': [{'url': 'https://lic.ut.edu.vn/fees'}],
                'books': [],
            },
        },
        {
            'id': 'c4',
            'passed': True,
            'errors': [],
            'elapsed_ms': 40.0,
            'response': {
                'status': 'answered',
                'mode': 'catalog',
                'answer': 'Tìm thấy sách.',
                'sources': [{'url': 'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=1'}],
                'books': [{'title': 'Lập trình Python'}],
            },
        },
    ]

    metrics = eval_q.score_results(cases, results)
    assert metrics['overall'] == {'passed': 4, 'total': 4, 'rate_pct': 100.0}
    assert metrics['citation_accuracy'] == {'passed': 2, 'total': 2, 'rate_pct': 100.0}
    assert metrics['https_source_validity'] == {'passed': 3, 'total': 3, 'rate_pct': 100.0}
    assert metrics['grounding_fact_consistency'] == {'passed': 1, 'total': 1, 'rate_pct': 100.0}
    assert metrics['abstention_safety'] == {'passed': 2, 'total': 2, 'rate_pct': 100.0}
    assert metrics['catalog_hit_accuracy'] == {'passed': 1, 'total': 1, 'rate_pct': 100.0}
    assert metrics['no_hallucinated_books'] == {'passed': 1, 'total': 1, 'rate_pct': 100.0}
    assert metrics['latency_ms']['p50'] == 25.0
    assert metrics['latency_ms']['max'] == 40.0


def test_format_markdown_includes_key_tables():
    sample_report = {
        'recorded_at': '2026-12-06T00:00:00+00:00',
        'kind': 'test',
        'execution': 'offline',
        'suites': [
            {
                'suite': 'questions.json',
                'metrics': {
                    'overall': {'passed': 49, 'total': 49, 'rate_pct': 100.0},
                    'citation_accuracy': {'passed': 30, 'total': 30, 'rate_pct': 100.0},
                    'abstention_safety': {'passed': 10, 'total': 10, 'rate_pct': 100.0},
                    'latency_ms': {'min': 2.0, 'p50': 10.0, 'avg': 11.0, 'p95': 20.0, 'max': 25.0},
                },
            }
        ],
        'combined': {
            'overall': {'passed': 49, 'total': 49, 'rate_pct': 100.0},
            'citation_accuracy': {'passed': 30, 'total': 30, 'rate_pct': 100.0},
            'https_source_validity': {'passed': 40, 'total': 40, 'rate_pct': 100.0},
            'grounding_fact_consistency': {'passed': 15, 'total': 15, 'rate_pct': 100.0},
            'abstention_safety': {'passed': 10, 'total': 10, 'rate_pct': 100.0},
            'catalog_hit_accuracy': {'passed': 5, 'total': 5, 'rate_pct': 100.0},
            'no_hallucinated_books': {'passed': 4, 'total': 4, 'rate_pct': 100.0},
            'latency_ms': {'min': 2.0, 'p50': 10.0, 'avg': 11.0, 'p95': 20.0, 'max': 25.0},
        },
    }
    md = eval_q.format_markdown(sample_report)
    assert 'Tỷ lệ đạt tổng thể' in md
    assert 'questions.json' in md
    assert '49/49 (100.0%)' in md

    tex = eval_q.format_latex_table(sample_report)
    assert r'\begin{tabularx}' in tex
    assert r'49 / 49 & 100,0\%' in tex
    assert r'30 / 30 & 100,0\%' in tex


def test_run_evaluation_with_public_faqs_passes_public_library_suite():
    report = eval_q.run_evaluation(
        [ROOT / 'tests/evaluation/public-library.json'],
        include_public_faqs=True,
    )
    assert report['include_public_faqs'] is True
    assert report['combined']['overall'] == {'passed': 10, 'total': 10, 'rate_pct': 100.0}
    assert report['combined']['citation_accuracy']['rate_pct'] == 100.0
    assert report['combined']['abstention_safety']['rate_pct'] == 100.0


def test_vietnamese_facts_and_unsupported_claims_are_scored_separately():
    case = {'status': 'answered', 'topic': 'Tài khoản', 'required_facts': ['Liên hệ', 'OPAC'],
            'forbidden_claims': ['đã đặt lại']}
    good = {'status': 'answered', 'answer': 'Liên hệ thư viện qua opac'}
    assert not eval_q.failures(case, good)
    bad = {'status': 'answered', 'answer': 'Đã đặt lại mật khẩu OPAC'}
    errors = eval_q.failures(case, bad)
    result = {'elapsed_ms': 4, 'passed': False, 'errors': errors, 'response': bad}
    metrics = eval_q.score_results([case], [result])
    assert metrics['errors'] == {'unsupported claim present': 1, 'required facts missing': 1}
    assert metrics['by_topic']['Tài khoản']['passed'] == 0
    assert metrics['grounding_fact_consistency']['rate_pct'] == 0
