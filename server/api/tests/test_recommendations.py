import unittest

import recommendations as rec


def cand(qid, codes, level=None, solved=False):
    return {'questionId': qid, 'codes': set(codes), 'level': level, 'solved': solved}


def item(index, primary, supp=(), level=None):
    return {'itemIndex': index, 'primary': primary, 'supplementary': list(supp), 'sourceLevel': level}


def band(mastery, n=5):
    return rec.bkt_band(mastery, n)


def order(result):
    return [p['cand']['questionId'] for p in result['picks']]


class BktBandTests(unittest.TestCase):
    def test_bands_and_missing_evidence(self):
        self.assertEqual(band(.2)['targetLevel'], 'EASY')
        self.assertEqual(band(.5)['targetLevel'], 'MEDIUM')
        self.assertEqual(band(.9)['targetLevel'], 'HARD')
        self.assertIsNone(band(.1, 0))   # default prior is not evidence of low mastery
        self.assertIsNone(band(None))


class ItemRankingTests(unittest.TestCase):
    pool = [cand('easy', 'A', 'EASY'), cand('mid', 'A', 'MEDIUM'), cand('hard', 'A', 'HARD')]

    def rank(self, mastery=None, level=None, **kw):
        return order(rec.recommend_for_items([item(0, 'A', level=level)], self.pool, mastery or {}, **kw)[0])

    def test_low_bkt_prefers_basics_and_high_bkt_prefers_challenge(self):
        self.assertEqual(self.rank({'A': band(.1)})[0], 'easy')
        self.assertEqual(self.rank({'A': band(.95)})[0], 'hard')

    def test_source_difficulty_changes_rank_and_bkt_without_data_is_ignored(self):
        self.assertEqual(self.rank(level='HARD')[0], 'hard')
        self.assertEqual(self.rank(level='EASY')[0], 'easy')
        picks = rec.recommend_for_items([item(0, 'A')], self.pool, {'A': None})[0]['picks']
        self.assertNotIn('BKT_LEVEL_FIT', [s['code'] for p in picks for s in p['signals']])

    def test_unknown_question_level_is_neutral_not_penalised_or_rewarded(self):
        pool = [cand('unknown', 'A', None), cand('far', 'A', 'HARD')]
        first = order(rec.recommend_for_items([item(0, 'A')], pool, {'A': band(.1)})[0])
        self.assertEqual(first, ['unknown', 'far'])

    def test_primary_concept_outranks_supplementary_and_unrelated_is_dropped(self):
        pool = [cand('supp', 'B'), cand('main', 'A'), cand('other', 'Z')]
        self.assertEqual(order(rec.recommend_for_items([item(0, 'A', ['B'])], pool, {})[0]), ['main', 'supp'])

    def test_deterministic(self):
        pool = [cand(str(i), 'A', 'MEDIUM') for i in range(6)]
        first = order(rec.recommend_for_items([item(0, 'A')], pool, {}, submission_id='s')[0])
        self.assertEqual(first, order(rec.recommend_for_items([item(0, 'A')], list(reversed(pool)), {}, submission_id='s')[0]))


class DiversityTests(unittest.TestCase):
    def test_items_sharing_a_concept_get_different_near_equal_questions(self):
        pool = [cand(str(i), 'A', 'MEDIUM') for i in range(6)]
        result = rec.recommend_for_items([item(0, 'A'), item(1, 'A')], pool, {}, per_item=3, submission_id='s')
        self.assertFalse(set(order(result[0])) & set(order(result[1])))
        self.assertFalse(result[1]['shortageReasons'])

    def test_unsolved_preferred_among_near_equal_candidates(self):
        pool = [cand('done', 'A', 'MEDIUM', solved=True), cand('new', 'A', 'MEDIUM')]
        self.assertEqual(order(rec.recommend_for_items([item(0, 'A')], pool, {}, per_item=1)[0]), ['new'])

    def test_large_fit_gap_is_not_traded_for_novelty(self):
        pool = [cand('fit', 'A', 'HARD'), cand('poor', 'A', 'EASY')]
        result = rec.recommend_for_items([item(0, 'A'), item(1, 'A')], pool, {'A': band(.95)}, per_item=1)
        self.assertEqual(order(result[1]), ['fit'])
        self.assertEqual(result[1]['picks'][0]['duplicateOf'], [0])

    def test_insufficient_candidates_allow_duplicates_and_explain(self):
        pool = [cand('only', 'A', 'MEDIUM')]
        result = rec.recommend_for_items([item(0, 'A'), item(1, 'A')], pool, {}, per_item=2)
        self.assertEqual(order(result[1]), ['only'])
        codes = {s['code'] for s in result[1]['shortageReasons']}
        self.assertEqual(codes, {'INSUFFICIENT_CANDIDATES', 'DUPLICATES_ALLOWED'})
        self.assertEqual(rec.recommend_for_items([item(0, 'Z')], pool, {})[0]['shortageReasons'][0]['code'], 'NO_CONCEPT_MATCH')


class EvaluationParsingTests(unittest.TestCase):
    def test_valid_only_primary_supplementary_and_source_difficulty(self):
        ev = {'status': 'COMPLETED', 'evaluation': {'resultStatus': 'VALID', 'mainConceptId': 'A',
              'weakConcepts': [{'conceptId': 'B'}, {'conceptId': 'A'}], 'difficulty': {'basis': 'AI_ESTIMATE', 'value': 'HARD'}}}
        self.assertEqual(rec.parse_evaluation(ev), {'primary': 'A', 'supplementary': ['B'], 'sourceLevel': 'HARD', 'sourceBasis': 'AI_ESTIMATE'})
        self.assertIsNone(rec.parse_evaluation({'evaluation': {'mainConceptId': 'A', 'needsReview': True}}))
        self.assertIsNone(rec.parse_evaluation({'evaluation': {'mainConceptId': 'A', 'resultStatus': 'INVALID'}}))


if __name__ == '__main__':
    unittest.main()
