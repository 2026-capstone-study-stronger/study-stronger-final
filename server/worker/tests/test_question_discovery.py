import unittest
from question_discovery import representative_set,public_question

class RepresentativeTests(unittest.TestCase):
    def row(self,key,primary,level,rate):return dict(source_key=key,primary=primary,level={'difficulty':level},source_correct_rate=rate)
    def test_representatives_cover_concepts_and_levels_and_are_deterministic(self):
        rows=[self.row('a','A','EASY',.9),self.row('b','A','EASY',.8),self.row('c','B','HARD',.1),self.row('d','C','MEDIUM',.6)]
        chosen=representative_set(rows,3)
        self.assertEqual({r['primary'] for r in chosen},{'A','B','C'})
        self.assertEqual([r['source_key'] for r in chosen],[r['source_key'] for r in representative_set(list(reversed(rows)),3)])
        self.assertEqual(len(rows),4)
    def test_empty_bank_has_no_invented_items(self):self.assertEqual(representative_set([]),[])
