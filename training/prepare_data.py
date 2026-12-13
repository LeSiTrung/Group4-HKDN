"""Freeze weakly supervised query/document pairs from public DSpace or full SQLite catalog metadata."""
import argparse
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse
from uuid import UUID

SEED=31

# Curated Vietnamese <-> English academic glossary for UTH library domains.
BILINGUAL_GLOSSARY=(
    ('trí tuệ nhân tạo','artificial intelligence'),
    ('học máy','machine learning'),
    ('học sâu','deep learning'),
    ('cơ sở dữ liệu','database'),
    ('mạng máy tính','computer network'),
    ('an toàn thông tin','information security'),
    ('an ninh mạng','network security'),
    ('cấu trúc dữ liệu','data structures'),
    ('giải thuật','algorithms'),
    ('thuật toán','algorithms'),
    ('công nghệ phần mềm','software engineering'),
    ('kỹ thuật phần mềm','software engineering'),
    ('lập trình hướng đối tượng','object oriented programming'),
    ('hệ điều hành','operating systems'),
    ('xử lý ảnh','image processing'),
    ('thị giác máy tính','computer vision'),
    ('xử lý ngôn ngữ tự nhiên','natural language processing'),
    ('khai phá dữ liệu','data mining'),
    ('khoa học dữ liệu','data science'),
    ('điện toán đám mây','cloud computing'),
    ('mạng nơ ron','neural networks'),
    ('toán rời rạc','discrete mathematics'),
    ('chuỗi cung ứng','supply chain'),
    ('quản trị chuỗi cung ứng','supply chain management'),
    ('quản lý kho','warehouse management'),
    ('vận tải biển','maritime transport'),
    ('hàng hải','maritime'),
    ('đóng tàu','shipbuilding'),
    ('kỹ thuật tàu thủy','naval architecture'),
    ('khai thác cảng','port operations'),
    ('vận tải đa phương thức','multimodal transport'),
    ('giao thông vận tải','transportation'),
    ('kỹ thuật giao thông','traffic engineering'),
    ('thiết kế cầu','bridge design'),
    ('thiết kế đường','highway design'),
    ('kỹ thuật xây dựng','civil engineering'),
    ('bê tông cốt thép','reinforced concrete'),
    ('cơ học kết cấu','structural mechanics'),
    ('cơ học đất','soil mechanics'),
    ('cơ học chất lỏng','fluid mechanics'),
    ('kỹ thuật ô tô','automotive engineering'),
    ('động cơ đốt trong','internal combustion engine'),
    ('kỹ thuật cơ khí','mechanical engineering'),
    ('tự động hóa','automation'),
    ('điều khiển tự động','automatic control'),
    ('kỹ thuật điện','electrical engineering'),
    ('điện tử công suất','power electronics'),
    ('vi điều khiển','microcontroller'),
    ('kinh tế vận tải','transport economics'),
    ('quản trị kinh doanh','business administration'),
    ('tài chính doanh nghiệp','corporate finance'),
    ('kế toán tài chính','financial accounting'),
    ('quản trị dự án','project management'),
    ('xác suất thống kê','probability and statistics'),
    ('quy hoạch tuyến tính','linear programming'),
    ('tối ưu hóa','optimization'),
)

_INSTITUTIONAL_AUTHORS={
    'nhieu tac gia','tap the tac gia','khong ro','khong co tac gia',
    'bo giao duc va dao tao','bo giao thong van tai','bo tai chinh',
    'bo xay dung','nha xuat ban','thu vien','chua ro',
}
_SUBJECT_PREFIX=re.compile(r'^(?:tv|ta|ebook|kl|lv|da|gt|bg)\s+',re.IGNORECASE)
_BOILERPLATE_LINE=re.compile(
    r'^(?:thông tin xuất bản|dạng tài liệu|chỉ số phân loại thập phân dewey|ddc|metadata được đọc trực tiếp)\s*:',
    re.IGNORECASE,
)
_TRAIN_PREFIXES=('Tìm sách ','Tìm tài liệu về ','Giáo trình ','Sách về ','')


def plain(text):
    return ' '.join(re.sub(r'<[^>]+>',' ',str(text)).split())


def normalize(text):
    text=unicodedata.normalize('NFD',text.lower().replace('đ','d'))
    text=''.join(c for c in text if unicodedata.category(c)!='Mn')
    return ' '.join(re.findall(r'[a-z0-9]+',text))


def work_title(title):
    title=normalize(title)
    title=re.sub(r'\b(thuyet minh|ban ve|phu luc)\b',' ',title)
    return ' '.join(title.split())


def values(metadata,key):
    rows=metadata.get(key,[])
    if not isinstance(rows,list) or any(not isinstance(row,dict) or not isinstance(row.get('value'),str) for row in rows):
        raise ValueError('invalid metadata values')
    return [plain(row['value']) for row in rows if row['value'].strip()]


def _safe_https_url(url):
    if not isinstance(url,str) or not url.strip():
        return False
    parsed=urlparse(url.strip())
    return parsed.scheme=='https' and bool(parsed.hostname) and not parsed.username and not parsed.password


def _clean_subjects(*raw_values):
    cleaned=[]
    seen=set()
    for raw in raw_values:
        if not raw or not isinstance(raw,str):
            continue
        for part in re.split(r'[;|]',raw):
            text=plain(part)
            if not text:
                continue
            stripped=_SUBJECT_PREFIX.sub('',text).strip()
            candidate=stripped or text
            key=normalize(candidate)
            if not key or key in ('tieng viet','tieng anh','sach truyen thong','tai lieu so'):
                continue
            if key not in seen:
                seen.add(key)
                cleaned.append(candidate)
    return cleaned


def _clean_summary(marc_summary='',description=''):
    parts=[]
    if isinstance(marc_summary,str) and marc_summary.strip():
        parts.append(plain(marc_summary))
    if isinstance(description,str) and description.strip():
        content_lines=[]
        for line in description.splitlines():
            stripped=line.strip()
            if stripped and not _BOILERPLATE_LINE.match(stripped):
                content_lines.append(plain(stripped))
        if content_lines:
            joined=' '.join(content_lines)
            if not parts or normalize(joined) not in normalize(parts[0]):
                parts.append(joined)
    return ' '.join(parts)


def _clean_authors(raw_author):
    if not isinstance(raw_author,str) or not raw_author.strip():
        return []
    authors=[]
    for part in re.split(r'[;]',raw_author):
        name=plain(re.sub(r'\([^)]*\)',' ',part))
        norm=normalize(name)
        if not norm or norm in _INSTITUTIONAL_AUTHORS or re.match(r'^(gvhd|huong dan|nguoi huong dan)\b',norm):
            continue
        authors.append(name)
    return authors


def _partial_title(title,hash_byte):
    words=title.split()
    selected=[word for index,word in enumerate(words) if index%4!=3] if len(words)>7 else words
    topic=' '.join(selected)
    if hash_byte%2:
        topic=normalize(topic)
    return topic


def _distinctive_context(title,exclude_phrase,max_words=5):
    exclude=set(normalize(exclude_phrase).split())
    stop={'va','cua','cho','ve','trong','tai','tren','den','tu','voi','cac','nhung','mot','the','and','for','of','in','to','a','an','on','with','by'}
    kept=[]
    for word in title.split():
        norm=normalize(word)
        if not norm or norm in exclude or norm in stop:
            continue
        kept.append(word.strip(' ,;:/-()[]'))
        if len(kept)>=max_words:
            break
    return ' '.join(w for w in kept if w)


def _bilingual_queries(title,subjects,summary,hash_byte):
    """Generate discriminative Vietnamese<->English cross-lingual queries preserving book context."""
    haystack=' '+normalize(' '.join([title,*subjects,summary[:300]]))+' '
    queries=[]
    title_is_ascii=title.isascii()
    for vi_term,en_term in BILINGUAL_GLOSSARY:
        vi_norm=' '+normalize(vi_term)+' '
        en_norm=' '+normalize(en_term)+' '
        if en_norm in haystack and vi_norm not in haystack:
            q_term=vi_term if hash_byte%2==0 else normalize(vi_term)
            ctx=_distinctive_context(title,en_term,max_words=5)
            body=f'{q_term} {ctx}'.strip() if ctx else q_term
            prefix='Tìm sách ' if hash_byte%3==0 else 'Tài liệu về ' if hash_byte%3==1 else ''
            queries.append(('bilingual_vi_to_en',f'{prefix}{body}'.strip()))
            if len(queries)>=1:
                break
        elif vi_norm in haystack and en_norm not in haystack and not title_is_ascii and hash_byte%4==0:
            ctx=_distinctive_context(title,vi_term,max_words=5)
            body=f'{en_term} {ctx}'.strip() if ctx else en_term
            prefix='Tìm tài liệu ' if hash_byte%2==0 else 'Tài liệu '
            queries.append(('bilingual_en_to_vi',f'{prefix}{body}'.strip()))
            if len(queries)>=1:
                break
    return queries


def _marc_topic_query(title,subjects,summary,hash_byte):
    """Build a discriminative MARC summary/subject query anchored to book-specific context."""
    if summary and len(summary.split())>=6:
        words=summary.split()
        start=1 if words[0].rstrip(':').lower() in ('nội','content','contents','tóm') else 0
        if start==1 and len(words)>2 and words[1].rstrip(':').lower() in ('dung','tắt'):
            start=2
        snippet=' '.join(words[start:start+12]).strip(' ,;:-.')
        if len(normalize(snippet).split())>=4:
            if hash_byte%2:
                snippet=normalize(snippet)
            return f'Tìm sách về {snippet}'
    informative=[s for s in subjects if len(normalize(s).split())>=2]
    if informative:
        subj=informative[0]
        ctx=_distinctive_context(title,subj,max_words=4)
        phrase=f'{subj} {ctx}'.strip() if ctx else ' '.join(informative[:2])
        if hash_byte%2:
            phrase=normalize(phrase)
        return f'Tài liệu {phrase}' if hash_byte%3==0 else f'Tìm sách về {phrase}'
    return ''


def prepare_records(snapshots):
    documents={}; rejected=[]
    for snapshot in snapshots:
        identifier=''
        try:
            row=snapshot.get('record',{})
            identifier=row.get('uuid','')
            if str(UUID(identifier))!=identifier or snapshot.get('source_url')!=f'https://thuvienso.ut.edu.vn/items/{identifier}':
                raise ValueError('invalid source identity')
            digest=hashlib.sha256(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()
            if snapshot.get('sha256')!=digest:
                raise ValueError('snapshot integrity')
            if row.get('type')!='item' or row.get('inArchive') is not True or row.get('withdrawn') is not False or row.get('discoverable') is not True:
                raise ValueError('not a public archived record')
            if not isinstance(row.get('name'),str):
                raise TypeError('missing title')
            title=plain(row['name'])
            if not title or len(title)>500:
                raise ValueError('missing or oversized title')
            metadata=row.get('metadata',{})
            if not isinstance(metadata,dict):
                raise TypeError('invalid metadata')
            authors=[name for name in values(metadata,'dc.contributor.author') if not re.match(r'^(gvhd|huong dan|nguoi huong dan)\b',normalize(name))]
            subjects=values(metadata,'creativework.keywords')+values(metadata,'dc.subject')
            abstracts=values(metadata,'dc.description.abstract')
            text=title
            if subjects:
                text+='\nChủ đề: '+'; '.join(dict.fromkeys(subjects))
            if abstracts:
                text+='\nTóm tắt: '+' '.join(abstracts)
            documents[identifier]={'title':title,'text':text,'source_url':snapshot['source_url'],'authors':authors,
                'title_key':work_title(title)}
        except (ValueError,TypeError,AttributeError) as error:
            reason=str(error) if type(error) in (ValueError,TypeError) and str(error) in {
                'invalid source identity','snapshot integrity','not a public archived record',
                'missing title','missing or oversized title','invalid metadata','invalid metadata values'} else 'invalid snapshot'
            rejected.append({'id':identifier if isinstance(identifier,str) else '', 'reason':reason})
    # Conservative title-family grouping prevents duplicated editions/parts crossing splits.
    groups={}
    for identifier,row in sorted(documents.items()):
        group=hashlib.sha256(row['title_key'].encode()).hexdigest()[:16]
        groups.setdefault(group,[]).append(identifier)
        row['group_id']=group
        del row['title_key']
    parents={group:group for group in groups}
    def component(group):
        while parents[group]!=group:
            parents[group]=parents[parents[group]]
            group=parents[group]
        return group
    owners={}
    for identifier,row in sorted(documents.items()):
        for author in row['authors']:
            author=normalize(author)
            if author in owners:
                left,right=component(row['group_id']),component(owners[author])
                parents[max(left,right)]=min(left,right)
            owners[author]=row['group_id']
    for row in documents.values():
        split_group=component(row['group_id'])
        bucket=int(hashlib.sha256(f'{SEED}:{split_group}'.encode()).hexdigest()[:8],16)%10
        row.update(split_group=split_group,split='test' if bucket==0 else 'dev' if bucket==1 else 'train')
    pairs=[]
    for group,identifiers in sorted(groups.items()):
        identifier=identifiers[0]; row=documents[identifier]
        words=row['title'].split()
        # Synthetic partial-title queries exercise abbreviation/no-accent lookup; not human qrels.
        selected=[word for index,word in enumerate(words) if index%4!=3] if len(words)>7 else words
        topic=' '.join(selected)
        if int(group[0],16)%2:
            topic=normalize(topic)
        query=('Tìm tài liệu về ' if row['split']=='train' else 'Tôi cần tài liệu liên quan đến ')+topic
        pairs.append({'query':query,'positive':row['text'],'document_id':identifier,'group_id':group,
            'split':row['split'],'relevant_ids':identifiers})
    return {'documents':dict(sorted(documents.items())),'groups':dict(sorted(groups.items())),
        'pairs':pairs,'rejected':sorted(rejected,key=lambda row:row['id'])}


def prepare_catalog_records(
    books,
    faqs=None,
    *,
    include_marc=True,
    include_bilingual=True,
    include_faq=True,
    pinned_test_urls=None,
    max_author_group_degree=25,
    seed=SEED,
):
    """Build source-group-disjoint full-catalog retrieval records from public SQLite rows."""
    pinned_urls=set(pinned_test_urls or ())
    documents={}
    rejected=[]
    meta_by_doc={}

    for row in books:
        identifier=''
        try:
            if not isinstance(row,dict):
                raise TypeError('invalid catalog row')
            raw_id=row.get('id')
            identifier=f'book:{raw_id}' if raw_id is not None else ''
            if raw_id is None or not str(raw_id).strip():
                raise ValueError('missing id')
            if not row.get('published',True):
                raise ValueError('unpublished record')
            source_url=(row.get('source_url') or '').strip()
            if not _safe_https_url(source_url):
                raise ValueError('invalid source url')
            raw_title=row.get('title')
            if not isinstance(raw_title,str):
                raise TypeError('missing title')
            title=plain(raw_title)
            if not title or len(title)>500:
                raise ValueError('missing or oversized title')
            marc_subjects=row.get('marc_subjects','') if include_marc else ''
            marc_summary=row.get('marc_summary','') if include_marc else ''
            subjects=_clean_subjects(row.get('subjects',''),marc_subjects)
            summary=_clean_summary(marc_summary,row.get('description',''))
            authors=_clean_authors(row.get('author',''))
            text=title
            if subjects:
                text+='\nChủ đề: '+'; '.join(subjects)
            if summary:
                text+='\nTóm tắt: '+summary
            title_key=work_title(title) or normalize(title) or identifier
            documents[identifier]={
                'title':title,
                'text':text,
                'source_url':source_url,
                'authors':authors,
                'kind':row.get('kind','books'),
                'title_key':title_key,
            }
            meta_by_doc[identifier]={
                'subjects':subjects,
                'summary':summary,
                'has_marc':bool(include_marc and (marc_subjects or marc_summary)),
                'is_faq':False,
                'aliases':[],
            }
        except (ValueError,TypeError,AttributeError) as error:
            rejected.append({'id':identifier,'reason':str(error)})

    if include_faq and faqs:
        for row in faqs:
            identifier=''
            try:
                if not isinstance(row,dict):
                    raise TypeError('invalid faq row')
                raw_id=row.get('id')
                identifier=f'faq:{raw_id}' if raw_id is not None else ''
                if raw_id is None or not row.get('published',True):
                    raise ValueError('unpublished faq')
                source_url=(row.get('source_url') or '').strip()
                if not _safe_https_url(source_url):
                    raise ValueError('invalid source url')
                question=plain(row.get('question',''))
                answer=plain(row.get('answer',''))
                if not question or not answer:
                    raise ValueError('empty faq')
                raw_aliases=row.get('aliases',[])
                if isinstance(raw_aliases,str):
                    raw_aliases=json.loads(raw_aliases)
                aliases=[plain(a) for a in (raw_aliases or []) if isinstance(a,str) and a.strip()]
                documents[identifier]={
                    'title':question,
                    'text':f'{question}\n{answer}',
                    'source_url':source_url,
                    'authors':[],
                    'kind':'faq',
                    'title_key':'faq:'+normalize(question),
                }
                meta_by_doc[identifier]={
                    'subjects':[],
                    'summary':answer,
                    'has_marc':False,
                    'is_faq':True,
                    'aliases':aliases,
                }
            except (ValueError,TypeError,AttributeError) as error:
                rejected.append({'id':identifier,'reason':str(error)})

    groups={}
    for identifier,row in sorted(documents.items()):
        group=hashlib.sha256(row['title_key'].encode('utf-8')).hexdigest()[:16]
        groups.setdefault(group,[]).append(identifier)
        row['group_id']=group
        del row['title_key']

    # Count distinct title groups per normalized author to avoid collapsing mega-components.
    author_groups={}
    for identifier,row in sorted(documents.items()):
        for author in row['authors']:
            key=normalize(author)
            if key:
                author_groups.setdefault(key,set()).add(row['group_id'])

    parents={group:group for group in groups}
    def component(group):
        while parents[group]!=group:
            parents[group]=parents[parents[group]]
            group=parents[group]
        return group

    owners={}
    for identifier,row in sorted(documents.items()):
        for author in row['authors']:
            key=normalize(author)
            if not key or len(author_groups.get(key,()))>max_author_group_degree:
                continue
            if key in owners:
                left,right=component(row['group_id']),component(owners[key])
                parents[max(left,right)]=min(left,right)
            owners[key]=row['group_id']

    # Pin any component touching a frozen holdout test/dev URL to 'test' for zero leakage.
    pinned_components=set()
    for row in documents.values():
        if row['source_url'] in pinned_urls:
            pinned_components.add(component(row['group_id']))

    for row in documents.values():
        split_group=component(row['group_id'])
        if split_group in pinned_components:
            split='test'
        else:
            bucket=int(hashlib.sha256(f'{seed}:{split_group}'.encode()).hexdigest()[:8],16)%10
            split='test' if bucket==0 else 'dev' if bucket==1 else 'train'
        row.update(split_group=split_group,split=split)

    pairs=[]
    for group,identifiers in sorted(groups.items()):
        identifier=identifiers[0]
        row=documents[identifier]
        info=meta_by_doc[identifier]
        split=row['split']
        h0=int(group[:2],16)
        h1=int(group[2:4],16)

        if info['is_faq']:
            faq_q=row['title'] if h0%2==0 or split=='train' else normalize(row['title'])
            pairs.append({
                'pair_id':f'{group}:faq:0',
                'query':faq_q,
                'positive':row['text'],
                'document_id':identifier,
                'group_id':group,
                'split':split,
                'relevant_ids':identifiers,
                'query_type':'faq',
            })
            if split=='train':
                for idx,alias in enumerate(info['aliases'][:3],1):
                    q_alias=alias if (h1+idx)%2==0 else normalize(alias)
                    if q_alias and normalize(q_alias)!=normalize(faq_q):
                        pairs.append({
                            'pair_id':f'{group}:faq:{idx}',
                            'query':q_alias,
                            'positive':row['text'],
                            'document_id':identifier,
                            'group_id':group,
                            'split':split,
                            'relevant_ids':identifiers,
                            'query_type':'faq_alias',
                        })
            continue

        bilingual=_bilingual_queries(row['title'],info['subjects'],info['summary'],h1) if include_bilingual else []
        marc_q=_marc_topic_query(row['title'],info['subjects'],info['summary'],h1) if include_marc and info['has_marc'] else ''
        partial=_partial_title(row['title'],h0)
        q_type='title_unaccented' if h0%2 else 'title'
        prefix=_TRAIN_PREFIXES[h1%len(_TRAIN_PREFIXES)] if split=='train' else ('Tôi cần tài liệu liên quan đến ' if h1%2==0 else 'Tìm tài liệu về ')
        primary_query=f'{prefix}{partial}'.strip()

        if split=='train':
            pairs.append({
                'pair_id':f'{group}:0',
                'query':primary_query,
                'positive':row['text'],
                'document_id':identifier,
                'group_id':group,
                'split':split,
                'relevant_ids':identifiers,
                'query_type':q_type,
            })
            if marc_q:
                pairs.append({
                    'pair_id':f'{group}:marc',
                    'query':marc_q,
                    'positive':row['text'],
                    'document_id':identifier,
                    'group_id':group,
                    'split':split,
                    'relevant_ids':identifiers,
                    'query_type':'marc_topic',
                })
            for idx,(btype,bq) in enumerate(bilingual):
                pairs.append({
                    'pair_id':f'{group}:bi:{idx}',
                    'query':bq,
                    'positive':row['text'],
                    'document_id':identifier,
                    'group_id':group,
                    'split':split,
                    'relevant_ids':identifiers,
                    'query_type':btype,
                })
        else:
            # One canonical held-out query per work group across diverse realistic query styles.
            chosen_type,chosen_query=q_type,primary_query
            if bilingual and h0%3==0:
                chosen_type,chosen_query=bilingual[0]
            elif marc_q and h0%4==1:
                chosen_type,chosen_query='marc_topic',marc_q
            pairs.append({
                'pair_id':group,
                'query':chosen_query,
                'positive':row['text'],
                'document_id':identifier,
                'group_id':group,
                'split':split,
                'relevant_ids':identifiers,
                'query_type':chosen_type,
            })

    return {
        'documents':dict(sorted(documents.items())),
        'groups':dict(sorted(groups.items())),
        'pairs':pairs,
        'rejected':sorted(rejected,key=lambda row:row['id']),
    }


def load_sqlite_catalog(sqlite_path,*,include_marc=True,include_faq=True):
    """Read published books (with optional MARC) and FAQs strictly READ-ONLY."""
    path=Path(sqlite_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f'SQLite database not found: {path}')
    con=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    con.row_factory=sqlite3.Row
    try:
        tables={row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        has_marc=include_marc and 'book_marc' in tables
        if has_marc:
            book_rows=con.execute('''
                SELECT b.id, b.title, b.author, b.year, b.kind, b.subjects, b.description,
                       b.source_url, b.published,
                       COALESCE(m.subjects, '') AS marc_subjects,
                       COALESCE(m.summary, '') AS marc_summary
                FROM books b
                LEFT JOIN book_marc m ON m.book_id=b.id AND m.source_url=b.source_url
                WHERE b.published=1
                ORDER BY b.id
            ''').fetchall()
        else:
            book_rows=con.execute('''
                SELECT id, title, author, year, kind, subjects, description, source_url, published
                FROM books
                WHERE published=1
                ORDER BY id
            ''').fetchall()
        books=[dict(r) for r in book_rows]
        faqs=[]
        if include_faq and 'knowledge' in tables:
            faq_rows=con.execute('''
                SELECT id, question, aliases, answer, category, source_url, published
                FROM knowledge
                WHERE published=1
                ORDER BY id
            ''').fetchall()
            faqs=[dict(r) for r in faq_rows]
        return books,faqs
    finally:
        con.close()


def _holdout_urls(dataset_path):
    """Collect dev/test source_urls from a frozen dataset so zero test items enter new training."""
    _,documents,splits=load_frozen_dataset(Path(dataset_path))
    urls=set()
    for split_name in ('dev','test'):
        for pair in splits[split_name]:
            for doc_id in pair.get('relevant_ids',[pair['document_id']]):
                doc=documents.get(doc_id)
                if doc and doc.get('source_url'):
                    urls.add(doc['source_url'])
    return urls


def build_dataset(source,output):
    if (output/'manifest.json').exists():
        raise FileExistsError('Dataset already frozen; use a new output directory instead of replacing test data.')
    files=sorted(source.glob('*.json'))
    if not files:
        raise ValueError('No source snapshots found')
    source_hash=hashlib.sha256()
    snapshots=[]
    for path in files:
        raw=path.read_bytes()
        snapshots.append(json.loads(raw.decode('utf-8')))
        source_hash.update(path.name.encode())
        source_hash.update(hashlib.sha256(raw).digest())
    data=prepare_records(snapshots)
    output.mkdir(parents=True,exist_ok=True)
    hashes={}
    for name in ('documents','pairs','groups','rejected'):
        raw=(json.dumps(data[name],ensure_ascii=False,indent=2)+'\n').encode('utf-8')
        (output/f'{name}.json').write_bytes(raw)
        hashes[f'{name}.json']=hashlib.sha256(raw).hexdigest()
    report={'kind':'weak supervision from public metadata; synthetic development evaluation, not library acceptance',
        'seed':SEED,'source_files':len(files),'source_sha256':source_hash.hexdigest(),'documents':len(data['documents']),
        'work_groups':len(data['groups']),'rejected':len(data['rejected']),
        'pairs_by_split':dict(Counter(row['split'] for row in data['pairs'])),'files_sha256':hashes,
        'group_policy':'Accent/case-normalized title families plus shared-author components stay in one split; one canonical training pair per title family; relevance does not merge unrelated works by the same author',
        'limitations':['Synthetic partial-title queries; false-negative topic overlap remains possible',
            'Title-family grouping is conservative and not a bibliographic authority resolver',
            'All corpus documents may be retrieved at eval, but dev/test queries and positives are excluded from training pairs',
            'Encoder max_seq_length=128 is explicit; full raw metadata remains preserved separately']}
    (output/'manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report


def build_catalog_dataset(
    sqlite_path,
    output,
    *,
    include_marc=True,
    include_bilingual=True,
    include_faq=True,
    holdout_dataset=None,
):
    """Freeze a full-catalog (OPAC+DSpace+MARC+bilingual+FAQ) dataset from read-only SQLite."""
    output=Path(output)
    if (output/'manifest.json').exists():
        raise FileExistsError('Dataset already frozen; use a new output directory instead of replacing test data.')
    books,faqs=load_sqlite_catalog(sqlite_path,include_marc=include_marc,include_faq=include_faq)
    if not books:
        raise ValueError('No published books found in SQLite catalog')
    pinned_urls=_holdout_urls(holdout_dataset) if holdout_dataset else set()
    data=prepare_catalog_records(
        books,
        faqs,
        include_marc=include_marc,
        include_bilingual=include_bilingual,
        include_faq=include_faq,
        pinned_test_urls=pinned_urls,
    )
    # Enforce zero leakage against pinned holdout URLs before writing.
    train_urls={data['documents'][pair['document_id']]['source_url'] for pair in data['pairs'] if pair['split']=='train'}
    if train_urls & pinned_urls:
        raise ValueError('Holdout leakage detected into training split')
    source_digest=hashlib.sha256(
        json.dumps({'books':len(books),'faqs':len(faqs),'doc_urls':sorted(d['source_url'] for d in data['documents'].values())},
                   ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
    ).hexdigest()
    output.mkdir(parents=True,exist_ok=True)
    hashes={}
    for name in ('documents','pairs','groups','rejected'):
        raw=(json.dumps(data[name],ensure_ascii=False,indent=2)+'\n').encode('utf-8')
        (output/f'{name}.json').write_bytes(raw)
        hashes[f'{name}.json']=hashlib.sha256(raw).hexdigest()
    report={
        'kind':'weak supervision from full public UTH catalog (OPAC+DSpace+MARC+bilingual+FAQ); development evaluation, not staff acceptance',
        'seed':SEED,
        'source_books':len(books),
        'source_faqs':len(faqs),
        'source_sha256':source_digest,
        'options':{
            'include_marc':include_marc,
            'include_bilingual':include_bilingual,
            'include_faq':include_faq,
            'holdout_pinned_urls':len(pinned_urls),
        },
        'documents':len(data['documents']),
        'work_groups':len(data['groups']),
        'rejected':len(data['rejected']),
        'pairs_by_split':dict(Counter(row['split'] for row in data['pairs'])),
        'pairs_by_type':dict(Counter(row.get('query_type','title') for row in data['pairs'])),
        'files_sha256':hashes,
        'group_policy':'Source-group-disjoint split across normalized title families + bounded-degree shared-author components; holdout dataset dev/test URLs pinned to test',
        'limitations':[
            'Weakly supervised queries from public titles, MARC subjects/summaries, bilingual glossary and FAQs; not human qrels',
            'Encoder max_seq_length=128 is explicit; full raw metadata remains preserved separately',
        ],
    }
    (output/'manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    # Verify frozen manifest integrity and disjoint splits immediately.
    load_frozen_dataset(output)
    return report


def load_frozen_dataset(path):
    path=Path(path)
    manifest=json.loads((path/'manifest.json').read_text(encoding='utf-8'))
    if set(manifest['files_sha256'])!={'documents.json','pairs.json','groups.json','rejected.json'}:
        raise ValueError('Unexpected frozen dataset files')
    for file,expected in manifest['files_sha256'].items():
        if hashlib.sha256((path/file).read_bytes()).hexdigest()!=expected:
            raise ValueError('Frozen dataset changed: '+file)
    documents=json.loads((path/'documents.json').read_text(encoding='utf-8'))
    pairs=json.loads((path/'pairs.json').read_text(encoding='utf-8'))
    splits={name:[row for row in pairs if row['split']==name] for name in ('train','dev','test')}
    for name,rows in splits.items():
        if len(rows)<2:
            raise ValueError('Need at least two work groups in '+name)
    components={name:{documents[row['document_id']]['split_group'] for row in rows} for name,rows in splits.items()}
    if components['train']&components['dev'] or components['train']&components['test'] or components['dev']&components['test']:
        raise ValueError('Split leakage found')
    return manifest,documents,splits


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--source',type=Path,help='Directory of DSpace JSON snapshots')
    group.add_argument('--sqlite',type=Path,help='Read-only SQLite library catalog database')
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--include-marc',action='store_true',help='Include book_marc subjects and summaries (SQLite mode)')
    parser.add_argument('--include-bilingual',action='store_true',help='Generate Vietnamese<->English academic queries (SQLite mode)')
    parser.add_argument('--include-faq',action='store_true',help='Include published knowledge FAQs (SQLite mode)')
    parser.add_argument('--holdout-dataset',type=Path,help='Optional frozen dataset whose dev/test URLs are pinned out of train')
    args=parser.parse_args()
    if args.sqlite:
        result=build_catalog_dataset(
            args.sqlite,
            args.output,
            include_marc=args.include_marc,
            include_bilingual=args.include_bilingual,
            include_faq=args.include_faq,
            holdout_dataset=args.holdout_dataset,
        )
    else:
        result=build_dataset(args.source,args.output)
    print(json.dumps(result,ensure_ascii=False,indent=2))
