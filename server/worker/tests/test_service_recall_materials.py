import unittest
from learning_context import service_recall_reference, concept_material
class EmptyReferences:
    def execute(self,*args): return self
    def fetchall(self): return []
class ServiceRecallMaterialTests(unittest.TestCase):
    def item(self,**changes):
        return dict(conceptCode='MATH-2022-CAL1-DIFF-003',conceptName='다항함수의 도함수',conceptNamespace='SERVICE',description=None,objectives=[],evidence=[],**changes)
    def test_exact_service_identity_has_auditable_frozen_reference(self):
        value=concept_material(EmptyReferences(),self.item())
        self.assertTrue(value['definitions'])
        self.assertEqual(value['serviceMaterial']['version'],'service-recall-materials-20261116-v1')
        self.assertFalse(value['serviceMaterial']['expertReviewed'])
        self.assertEqual(value['references'],[])
    def test_staging_unknown_and_mismatched_names_do_not_gain_service_reference(self):
        for changes in [{'conceptNamespace':'REFERENCE_STAGING'},{'conceptCode':'unknown'},{'conceptName':'다른 개념'}]:
            item=self.item();item.update(changes)
            self.assertIsNone(service_recall_reference(item))
    def test_existing_grounded_description_takes_precedence(self):
        item=self.item();item['description']='기존 검증된 설명'
        value=concept_material(EmptyReferences(),item)
        self.assertEqual(value['definitions'],['기존 검증된 설명'])
        self.assertIsNone(value['serviceMaterial'])
if __name__=='__main__':unittest.main()
