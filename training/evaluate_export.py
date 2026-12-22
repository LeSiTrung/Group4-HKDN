"""Score exported models on a frozen test split, on CPU, with the same loader the site uses.

Every query is ranked against every document of the split. Queries are synthetic, so the result says how well a
model finds a work from part of its title or subject, not how satisfied readers are.
"""
import argparse
import json
import math
import sys
from pathlib import Path
from statistics import mean, median
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'backend'),str(ROOT)]


def ranking_scores(ranked,relevant):
    """`ranked` holds the best five document ids, best first."""
    gains=[1/math.log2(rank+1) for rank,key in enumerate(ranked[:5],1) if key in relevant]
    ideal=sum(1/math.log2(rank+1) for rank in range(1,min(5,len(relevant))+1))
    return {'hit_at1':int(bool(ranked) and ranked[0] in relevant),'hit_at5':int(bool(gains)),
        'mrr_at5':next((1/rank for rank,key in enumerate(ranked[:5],1) if key in relevant),0),
        'ndcg_at5':sum(gains)/ideal}


def unit(vectors):
    """Qdrant compares by cosine, and the FastEmbed base model returns vectors of any length."""
    import numpy as np
    vectors=np.asarray(vectors,dtype=np.float32)
    return vectors/np.maximum(np.linalg.norm(vectors,axis=-1,keepdims=True),1e-12)


def score(encoder,documents,rows):
    import numpy as np
    keys=sorted(documents,key=lambda key:len(documents[key]['text']))
    matrix=unit(list(encoder.embed([documents[key]['text'] for key in keys],batch_size=32)))
    results,times=[],[]
    for row in rows:
        start=perf_counter()
        vector=next(iter(encoder.query_embed(row['query'])))
        times.append((perf_counter()-start)*1000)
        scores=matrix@unit(vector)
        best=np.argpartition(-scores,5)[:5]
        ranked=[keys[index] for index in best[np.argsort(-scores[best])]]
        results.append(ranking_scores(ranked,set(row['relevant_ids'])))
    return {'documents':len(keys),'queries':len(rows),
        **{name:round(mean(result[name] for result in results),4) for name in results[0]},
        'query_ms_mean':round(mean(times),2),'query_ms_median':round(median(times),2)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',type=Path,nargs='+',required=True)
    parser.add_argument('--export',type=Path,required=True,help='onnx-parity.json, onnx-int8-parity.json, or "base" for the FastEmbed default')
    parser.add_argument('--model-cache',type=Path,default=ROOT/'backend/runtime/models',help='FastEmbed cache of the default model')
    parser.add_argument('--threads',type=int,default=4)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from app.services.embedding_model import load_local_model, verified_export

    from training.prepare_data import load_frozen_dataset
    if str(args.export)=='base':
        from fastembed import TextEmbedding
        name='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
        encoder=TextEmbedding(name,cache_dir=str(args.model_cache),local_files_only=True,threads=args.threads,
            providers=['CPUExecutionProvider'],cuda=False)
    else:
        export=verified_export(args.export)
        name,encoder=export['name'],load_local_model(export,threads=args.threads)
    report={'model':name,'device':'cpu','threads':args.threads,'results':{}}
    for path in args.dataset:
        manifest,documents,splits=load_frozen_dataset(path)
        report['results'][str(path.name if path.name!='dataset' else path.parent.name)]={
            'files_sha256':manifest['files_sha256'],**score(encoder,documents,splits['test'])}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report['results'],indent=1))


if __name__=='__main__':
    main()
