"""Offline comparison on the public catalog in UTH_POSTGRES_URL. No web calls."""
import json
import os
import sys
from contextlib import closing
from pathlib import Path
from statistics import mean
from time import perf_counter

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from app.database.postgres import open_store
from app.services.advanced_search import rerank
from app.services.catalog import search_local
from app.services.embedding_model import load_local_model, verified_export


def compare(store, model, cases):
    metrics=[]
    for case in cases:
        hits=search_local(store.connect,case['q'])[:12]
        relevant=set(case['relevant_urls'])
        if not hits or not relevant:
            continue
        def score(rows, relevant=relevant):
            return next((1/i for i,r in enumerate(rows[:5],1) if r['source_url'] in relevant),0)
        start=perf_counter()
        lexical=rerank(case['q'],hits)
        elapsed=perf_counter()-start
        start=perf_counter()
        query=next(model.query_embed(case['q']))
        vectors=model.embed([r['title']+' '+(r.get('subjects') or '')[:180] for r in lexical])
        order=sorted(enumerate(vectors),key=lambda p:float(query @ p[1])+0.12/(1+p[0]),reverse=True)
        neural=[lexical[i] for i,_ in order]
        assert len(neural)==len(lexical)
        metrics.append([score(lexical),score(neural),elapsed*1000,(perf_counter()-start)*1000])
    if not metrics:
        raise ValueError('No comparable queries')
    return dict(zip(['tfidf_mrr5','embedding_mrr5','tfidf_ms','embedding_ms'],
                    [round(mean(col),4) for col in zip(*metrics)]), cases=len(metrics))


if __name__=='__main__':
    pack=json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))
    model=load_local_model(verified_export(os.environ['EMBEDDING_EXPORT']),threads=2)
    with closing(open_store()) as store:
        print(json.dumps(compare(store,model,[c for c in pack['cases'] if c['field']=='title'])))
