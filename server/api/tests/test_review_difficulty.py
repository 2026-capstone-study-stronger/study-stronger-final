import copy
import unittest

from pydantic import ValidationError

from import_questions import QuestionImport
from review_difficulty import difficulty_snapshot, validate_parameters

POLICY={'id':'fixture-difficulty-v1','parameters':{'lambda':.5,'easyMinimum':.7,'mediumMinimum':.3,'manualPriority':True}}


def question(p=.7,k=5,format='CHOICE'):
    return {'source_correct_rate':p,'format':format,'choices':[{'id':str(i),'text':f'fixture {i}'} for i in range(k)],
            'correct_rate_source':'synthetic fixture','correct_rate_source_url':'https://example.invalid/fixture',
            'source_metadata':{'exam':'synthetic, not real observations'}}


class ReviewDifficultyTests(unittest.TestCase):
    def test_specified_five_choice_example(self):
        d=difficulty_snapshot(question(),POLICY)
        self.assertAlmostEqual(d['effectiveCorrectRate'],.6625)
        self.assertEqual(d['difficulty'],'MEDIUM')
        self.assertEqual(d['originalCorrectRate'],.7)
        self.assertIn('SOURCE_POPULATION_NOT_CALIBRATED',d['warnings'])

    def test_formats_choice_counts_endpoints_and_weights(self):
        for k in (2,3,4,5,7):
            for p in (0,1/k,.2,.3,.7,1):
                for weight in (0,.5,1):
                    with self.subTest(k=k,p=p,weight=weight):
                        policy=copy.deepcopy(POLICY);policy['parameters']['lambda']=weight
                        d=difficulty_snapshot(question(p,k),policy)
                        corrected=max(0,min(1,(p-1/k)/(1-1/k)))
                        self.assertAlmostEqual(d['effectiveCorrectRate'],(1-weight)*p+weight*corrected)
                        if p<=1/k:self.assertIn('AT_OR_BELOW_CHANCE',d['warnings'])
                        self.assertEqual(d['originalCorrectRate'],p)
        for p in (0,.3,.7,1):
            d=difficulty_snapshot(question(p,0,'INTEGER'),POLICY)
            self.assertEqual(d['effectiveCorrectRate'],p)
            self.assertIsNone(d['chanceCorrectedRate'])

    def test_boundaries_and_monotonic_direction(self):
        for p,expected in ((.29999,'HARD'),(.3,'MEDIUM'),(.69999,'MEDIUM'),(.7,'EASY'),(1,'EASY')):
            self.assertEqual(difficulty_snapshot(question(p,0,'INTEGER'),POLICY)['difficulty'],expected)
        values=[difficulty_snapshot(question(p/100),POLICY)['effectiveCorrectRate'] for p in range(101)]
        self.assertEqual(values,sorted(values))

    def test_missing_invalid_and_unknown_are_not_imputed(self):
        for p in (None,-.1,1.1,70,float('nan'),float('inf'),True,'bad'):
            d=difficulty_snapshot(question(p),POLICY)
            self.assertEqual(d['difficulty'],'UNKNOWN');self.assertIsNone(d['effectiveCorrectRate'])
        for k in (0,1):
            self.assertEqual(difficulty_snapshot(question(.7,k),POLICY)['difficulty'],'UNKNOWN')
        value=question();value['choices'][0]['id']=value['choices'][1]['id']
        self.assertEqual(difficulty_snapshot(value,POLICY)['difficulty'],'UNKNOWN')
        value=question();value['correct_rate_source_url']=None
        self.assertEqual(difficulty_snapshot(value,POLICY)['difficulty'],'UNKNOWN')

    def test_manual_review_priority_and_ai_estimates_are_separate(self):
        value=question(None);value.update(ai_difficulty_estimate={'difficulty':'HARD'})
        self.assertEqual(difficulty_snapshot(value,POLICY)['difficulty'],'UNKNOWN')
        value.update(manual_difficulty='EASY',difficulty_reviewed_by='fixture admin',difficulty_reason='fixture review')
        d=difficulty_snapshot(value,POLICY)
        self.assertEqual(d['difficulty'],'EASY');self.assertEqual(d['method'],'ADMIN_REVIEWED')
        self.assertIsNone(d['effectiveCorrectRate']);self.assertFalse(d['aiEstimateUsed'])

    def test_bad_policy_and_percentage_import_rejected(self):
        for parameters in ({'lambda':2,'easyMinimum':.7,'mediumMinimum':.3},
                           {'lambda':.5,'easyMinimum':.3,'mediumMinimum':.7}):
            with self.assertRaises(ValueError):validate_parameters(parameters)
        for invalid_rate in (70,True,'0.7'):
            with self.subTest(invalid_rate=invalid_rate),self.assertRaises(ValidationError):
                QuestionImport(sourceKey='fixture',sourceType='TEST_FIXTURE',format='INTEGER',prompt='fixture',correctAnswer='1',
                               correctRate=invalid_rate,correctRateSource='fixture',correctRateSourceUrl='https://example.invalid')
