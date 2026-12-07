import copy
import unittest

from question_delivery import approve_ai_payload, question_view


def sample():
    q = {'sourceKey': 'SYNTHETIC-1', 'version': 2, 'status': 'DRAFT', 'unitCode': 'U1',
         'conceptCodes': ['C1'], 'format': 'INTEGER', 'prompt': '원본 이미지', 'choices': [],
         'correctAnswer': '7', 'explanation': '해설 원본 이미지',
         'correctRate': .37, 'correctRateSource': 'synthetic', 'correctRateSourceUrl': 'https://example.test/rate',
         'assets': [{'role': 'PROMPT', 'file': 'images/p.png', 'sha256': 'a' * 64},
                    {'role': 'EXPLANATION', 'file': 'images/e.png', 'sha256': 'b' * 64}],
         'review': {'checkedBy': None, 'checked': {}, 'notes': 'original'}}
    r = {'sourceKey': 'SYNTHETIC-1', 'version': 1, 'finalStatus': 'READY_FOR_REVIEW',
         'unitCode': 'U2', 'primaryConcept': 'C2', 'supportingConcepts': ['C3'],
         'aiDifficultyEstimate': {'value': 'MEDIUM', 'by': 'synthetic'}}
    p = {'concepts': [{'conceptCode': c, 'evidence': {'assetFile': 'images/p.png', 'assetSha256': 'a' * 64}}
                      for c in ('C2', 'C3')]}
    return q, r, p


class ApprovalTests(unittest.TestCase):
    def test_explicit_bulk_approval_preserves_question_and_rate(self):
        q, r, p = sample()
        before = copy.deepcopy(q)
        approved = approve_ai_payload(q, r, p, 'user-bulk-approval')
        self.assertEqual(q, before)
        self.assertEqual(approved['version'], 3)
        self.assertEqual(approved['status'], 'ACTIVE')
        self.assertEqual(approved['conceptCodes'], ['C2', 'C3'])
        for field in ('correctRate', 'correctRateSource', 'correctRateSourceUrl', 'correctAnswer', 'assets', 'prompt', 'explanation'):
            self.assertEqual(approved[field], before[field])
        self.assertIn('독립 풀이 검산', approved['review']['notes'])
        self.assertEqual(approved['review']['checkedBy'], 'user-bulk-approval')

    def test_incomplete_and_out_of_scope_are_not_published(self):
        for status in ('NEEDS_INPUT', 'OUT_OF_SCOPE'):
            q, r, p = sample(); r['finalStatus'] = status
            with self.assertRaises(ValueError): approve_ai_payload(q, r, p, 'user')

    def test_a_new_crop_requires_reclassification(self):
        q, r, p = sample(); q['assets'][0]['sha256'] = 'c' * 64
        with self.assertRaises(ValueError): approve_ai_payload(q, r, p, 'user')

    def test_observed_rate_is_required_and_never_inferred(self):
        for rate in (None, float('nan'), True, 1.2):
            q, r, p = sample(); q['correctRate'] = rate
            with self.assertRaises(ValueError): approve_ai_payload(q, r, p, 'user')

    def test_explicit_approver_is_required(self):
        q, r, p = sample()
        with self.assertRaises(ValueError): approve_ai_payload(q, r, p, ' ')

    def test_different_source_key_is_rejected(self):
        q, r, p = sample(); r['sourceKey'] = 'OTHER'
        with self.assertRaises(ValueError): approve_ai_payload(q, r, p, 'user')

    def test_public_view_never_contains_answers_or_private_asset_paths(self):
        q, _, _ = sample()
        row = {'question_id': 'qid', 'id': 'vid', 'version_no': 2, 'subject_id': 's', 'unit_id': 'u',
               'format': 'INTEGER', 'prompt_text': q['prompt'], 'choices': [], 'source_type': 'TEST_FIXTURE',
               'import_payload': q, 'answer_spec': {'value': '7'}, 'explanation': 'hidden'}
        view = question_view(row)
        self.assertEqual(view['promptImages'], [{'position': 1, 'url': '/api/v1/questions/qid/versions/vid/prompt/1'}])
        self.assertNotIn('correctAnswer', view)
        self.assertNotIn('answer_spec', view)
        self.assertNotIn('explanation', view)
        self.assertNotIn('images/e.png', str(view))
        self.assertNotIn('storage_key', str(view))
        self.assertEqual(view['correctRate'], .37)


if __name__ == '__main__': unittest.main()
