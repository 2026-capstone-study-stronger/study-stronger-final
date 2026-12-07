"""Offline snapshot regression; no database provisioning or provider requests.

Run this from a component directory with its dependencies installed:
  python ../../scripts/test_backend.py   # server/api or server/worker
Linux runs the original suite unchanged. Windows explicitly skips its one
POSIX process-group termination check. Database tests keep their original guards.
"""
import os
import sys
import unittest

sys.path.insert(0, os.getcwd())
suite = unittest.defaultTestLoader.discover('tests')
def cases(node):
    for item in node:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item
for case in cases(suite):
    if os.name != 'posix' and case.id() == 'test_pdf_mapping.MappingTests.test_worker_deadline':
        name = case._testMethodName
        setattr(case, name, unittest.skip('Linux/POSIX process-group test; os.killpg unavailable on Windows')(getattr(case, name)))
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not result.wasSuccessful())
