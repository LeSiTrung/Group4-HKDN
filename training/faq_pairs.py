"""Mix the reviewed FAQ wordings into the metadata pairs, so a model tuned on books still finds service answers."""
import json
import random
import unicodedata
from bisect import bisect_left, bisect_right
from pathlib import Path


def passages_of(text):
    """The same excerpts as `chunk_text` in the backend, which the training environment cannot import."""
    offsets=[0]
    for char in text:
        offsets.append(offsets[-1]+len(char.encode('utf-8')))
    passages,start=[],0
    while start<len(text):
        end=bisect_right(offsets,offsets[start]+384)-1
        passages.append(text[start:end])
        if end==len(text):
            break
        start=max(start+1,bisect_left(offsets,offsets[end]-48))
    return passages


def questions(node):
    """Every question text in an evaluation file, whatever its layout."""
    if isinstance(node,dict):
        for key,value in node.items():
            if key in ('question','query','message') and isinstance(value,str):
                yield value
            else:
                yield from questions(value)
    elif isinstance(node,list):
        for value in node:
            yield from questions(value)


def _plain(text):
    folded=unicodedata.normalize('NFD',text.replace('đ','d').replace('Đ','D'))
    return ''.join(char for char in folded if not unicodedata.combining(char)).lower()


def _key(text):
    return ' '.join(_plain(text).replace('?',' ').split())


def faq_pairs(paths,held_out):
    """Wordings of one reviewed answer point at each other and at the passages the site indexes for it.

    Questions kept for scoring never enter training, whatever their accents or case.
    """
    held={_key(text) for text in held_out}
    # A question can appear in several dated files; the newest answer wins and the wordings add up.
    faqs={}
    for path in sorted(paths):
        for item in json.loads(Path(path).read_text(encoding='utf-8')):
            if 'answer' in item:
                texts,_=faqs.get(_key(item['question']),({},None))
                texts.update({_key(text):text for text in [item['question'],*(item.get('aliases') or [])]})
                faqs[_key(item['question'])]=(texts,item['answer'])
    rows=[]
    for wordings,answer in faqs.values():
        texts=[text for key,text in wordings.items() if key not in held]
        pairs=[(a,b) for a in texts for b in texts if a!=b]+[(a,b) for a in texts for b in passages_of(answer)]
        if pairs:
            rows.append(pairs)
    return rows


def _as_typed(text,rng):
    """Readers drop accents, question marks and add a greeting."""
    if rng.random()<.25:
        text=rng.choice(('cho mình hỏi ','cho em hỏi ','ad ơi ','bạn ơi ','em muốn hỏi '))+text[0].lower()+text[1:]
    if rng.random()<.35:
        text=text.rstrip('?. ')
    return _plain(text) if rng.random()<.35 else text


def mixed_batches(books,faqs,*,steps,batch_size,share,seed=31):
    """Rows in training order. One FAQ appears at most once per batch, so it is never its own negative."""
    rng=random.Random(seed)
    per_batch=min(len(faqs),round(batch_size*share))
    distinct=len({row['group_id'] for row in books})
    rows,queue=[],[]
    for _ in range(steps):
        batch=[]
        for pairs in rng.sample(faqs,per_batch):
            anchor,positive=rng.choice(pairs)
            batch.append({'anchor':_as_typed(anchor,rng),'positive':positive})
        groups=set()
        while len(batch)<batch_size:
            if not queue:
                queue=rng.sample(books,len(books))
            row=queue.pop()
            # Repeats are allowed only once every group is in, which happens in a tiny smoke set.
            if row['group_id'] not in groups or len(groups)==distinct:
                groups.add(row['group_id'])
                batch.append({'anchor':row['query'],'positive':row['positive']})
        rows+=batch
    return rows
