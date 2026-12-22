import math

import numpy as np

from training.evaluate_export import ranking_scores, score


def test_scores_follow_the_position_of_the_first_right_work():
    assert ranking_scores(['a','b'],{'a'})=={'hit_at1':1,'hit_at5':1,'mrr_at5':1,'ndcg_at5':1}
    late=ranking_scores(['x','y','a'],{'a'})
    assert (late['hit_at1'],late['hit_at5'],late['mrr_at5'],late['ndcg_at5'])==(0,1,1/3,1/math.log2(4))
    assert set(ranking_scores(['x']*5+['a'],{'a'}).values())=={0}
    assert set(ranking_scores([],{'a'}).values())=={0}


def test_two_right_works_must_both_rank_high_for_a_full_score():
    assert ranking_scores(['a','b'],{'a','b'})['ndcg_at5']==1
    assert ranking_scores(['a','x','x','x','x'],{'a','b'})['ndcg_at5']<1


class Encoder:
    """One axis per number in the text."""
    def embed(self,texts,batch_size):
        return [np.eye(8)[int(text.split()[-1])] for text in texts]

    def query_embed(self,text):
        return iter(self.embed([text],1))


def test_every_query_is_ranked_against_every_document():
    documents={f'd{n}':{'text':'sách '+'x'*(9-n)+f' {n}'} for n in range(8)}
    rows=[{'query':f'tìm {n}','relevant_ids':[f'd{n}']} for n in range(8)]
    result=score(Encoder(),documents,rows)
    assert (result['documents'],result['queries'],result['hit_at1'],result['ndcg_at5'])==(8,8,1,1)


def test_long_vectors_do_not_win_over_closer_ones():
    """The base model FastEmbed ships returns raw means; the site compares by cosine."""
    vectors={'gần':[1,.1],'xa':[5,9],'hỏi':[3,0]}

    class Raw:
        def embed(self,texts,batch_size):
            return [np.asarray(vectors.get(text,[0,-1])) for text in texts]

        def query_embed(self,text):
            return iter(self.embed([text],1))

    documents={'a':{'text':'gần'},'b':{'text':'xa'},**{f'c{n}':{'text':f'khác {n}'} for n in range(5)}}
    assert score(Raw(),documents,[{'query':'hỏi','relevant_ids':['a']}])['hit_at1']==1
