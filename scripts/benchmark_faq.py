"""Measure warm FAQ retrieval and local answer latency without remote services."""

import argparse
import hashlib
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'backend'))


def measure(queries, run, rounds=7):
    # Keep the warm-up outputs for ranking and answer comparisons, not the timings.
    outputs = [run(query) for query in queries]
    samples = []
    for _ in range(rounds):
        for query in queries:
            start = perf_counter_ns()
            run(query)
            samples.append((perf_counter_ns() - start) / 1_000_000)
    samples.sort()
    return {
        'samples': len(samples),
        'median_ms': round(median(samples), 3),
        'p95_ms': round(samples[math.ceil(len(samples) * 0.95) - 1], 3),
        'output_sha256': hashlib.sha256(json.dumps(outputs).encode()).hexdigest(),
    }


def measure_vectors(rows, directory):
    from app.services.rag_service import VectorIndex

    index = VectorIndex(SimpleNamespace(data_dir=directory, testing=True))
    first, repeat = [], []
    try:
        index.rebuild(rows)
        for row in rows[:15]:
            times = []
            outputs = []
            for _ in range(2):
                start = perf_counter_ns()
                matches = index.search_chunks(row['question'], rows)
                times.append((perf_counter_ns() - start) / 1_000_000)
                outputs.append([(hit['row']['id'], hit['chunk_id']) for hit in matches])
            if not outputs[0] or outputs[0] != outputs[1]:
                raise RuntimeError('Vector query returned empty or inconsistent results')
            first.append(times[0])
            repeat.append(times[1])
        return {'pairs': len(first), 'first_median_ms': round(median(first), 3),
                'repeat_median_ms': round(median(repeat), 3)}
    finally:
        index.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--embedding-export', type=Path, help='Also benchmark a verified local ONNX export')
    args = parser.parse_args()
    os.environ.update(
        PYTHON_DOTENV_DISABLED='1', UTH_NODE='',
        LLM_PROVIDER='none', ENABLE_VECTORS='false', CRAWL_INTERVAL_HOURS='0',
        ENABLE_CIRCULATION_OPAC_SYNC='false', QDRANT_URL='', EMBEDDING_EXPORT='',
    )
    from app.main import create_app
    from app.services.assistant import answer_question
    from app.services.retrieval import retrieve_knowledge
    from fastapi.testclient import TestClient

    from scripts._postgres_test import postgres_fixture
    from scripts.compare_faq import corpus, labels, load_dataset
    from scripts.evaluate_rag_quality import _seed_public_faq_packs

    rows = corpus()
    groups, _ = labels(load_dataset()[0], rows)
    queries = [q for cases in groups.values() for _, q, _ in cases]

    def rank(query):
        return [(row['id'], round(score, 7))
                for row, score in retrieve_knowledge(query, rows)['ranked']]

    with tempfile.TemporaryDirectory() as directory, postgres_fixture() as dsn:
        app = create_app(Path(directory), testing=True, postgres_url=dsn)
        with TestClient(app):
            _seed_public_faq_packs(app)

            def answer(query):
                reply = answer_question(app.state, query)
                return [reply['answer'], reply['mode'], reply['status'],
                        [source.get('url') for source in reply['sources']]]

            report = {
                'queries': len(queries),
                'faq_count': len(rows),
                'retrieval': measure(queries, rank),
                'answer_question': measure(queries, answer),
            }
        if args.embedding_export:
            os.environ['EMBEDDING_EXPORT'] = str(args.embedding_export.resolve(strict=True))
            report['vectors'] = measure_vectors(rows, Path(directory) / 'vector-benchmark')
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
