import copy
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from database import DatabaseConfigurationError
from feedback_contracts import validate_feedback
from prototype_contracts import ContractError
from worker_config import worker_settings

ROOT = Path(__file__).resolve().parents[1]


class FeedbackContractTests(unittest.TestCase):
    def setUp(self):
        self.payload = json.loads((ROOT/'contracts/feedback_20261101/examples/07_feedback_result.example.json').read_text(encoding='utf-8'))
        self.evaluation = {'itemIndex': 0, 'grade': self.payload['grade']}
        self.item = {'studentBlocks': [{'blockId': 'p1-b3'}, {'blockId': 'p1-b4'}]}

    def test_checked_example_keeps_grade_and_evidence(self):
        self.assertIs(validate_feedback(self.payload, self.evaluation, self.item), self.payload)

    def test_feedback_cannot_change_grade_or_item(self):
        for key, value in [('grade', 'A'), ('itemIndex', 1), ('itemIndex', True)]:
            payload = copy.deepcopy(self.payload); payload[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ContractError):
                validate_feedback(payload, self.evaluation, self.item)

    def test_feedback_cannot_quote_another_item(self):
        payload = copy.deepcopy(self.payload); payload['marks'][0]['blockId'] = 'p2-b9'
        with self.assertRaises(ContractError):validate_feedback(payload, self.evaluation, self.item)

    def test_failed_checks_require_review(self):
        for change in ('check', 'fallback'):
            payload = copy.deepcopy(self.payload); payload['needsReview'] = False
            if change == 'check':payload['checks'][0]['passed'] = False
            else:payload['flags'].append('AI_FAILED_FALLBACK')
            with self.subTest(change=change), self.assertRaises(ContractError):
                validate_feedback(payload, self.evaluation, self.item)

    def test_incorrect_fixed_line_is_not_published(self):
        payload = copy.deepcopy(self.payload)
        payload['modelFeedback']['fixedLines'] = [{'blockId': 'p1-b3', 'original': 'x', 'fixed': 'y', 'verified': False}]
        with self.assertRaises(ContractError):validate_feedback(payload, self.evaluation, self.item)

    def test_feedback_configuration_paths_and_mapping_requirement(self):
        env = {'AI_FEEDBACK_ENABLED': 'true', 'AI_FEEDBACK_BANK_PATH': 'data/bank.json', 'AI_FEEDBACK_MAPPING_DB': 'data/maps.sqlite'}
        with patch.dict(os.environ, env, clear=True), patch('worker_config.dotenv_values', return_value={}):
            settings = worker_settings()
            self.assertTrue(settings.feedback_enabled)
            self.assertEqual(settings.feedback_bank, ROOT/'data/bank.json')
            self.assertEqual(settings.feedback_mapping_db, ROOT/'data/maps.sqlite')
        for env in ({'AI_FEEDBACK_ENABLED': 'yes'}, {'AI_FEEDBACK_MAPPING_DB': 'maps.sqlite'}):
            with patch.dict(os.environ, env, clear=True), patch('worker_config.dotenv_values', return_value={}):
                with self.assertRaises(DatabaseConfigurationError):worker_settings()
