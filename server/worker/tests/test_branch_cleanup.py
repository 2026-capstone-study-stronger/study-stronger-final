"""Exercise the destructive workflow guards without any network or ref changes."""
import io
import json
import os
from pathlib import Path
import tempfile
import textwrap
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit


WORKFLOW = Path(__file__).resolve().parents[1] / '.github/workflows/prune-merged-branches.yml'


class BranchCleanupTests(unittest.TestCase):
    def simulate(self, *, changed=False, unmerged=False, moved=False, absent=False):
        code = textwrap.dedent(WORKFLOW.read_text().split('        run: |\n', 1)[1])
        namespace = {}
        deleted, reads = [], {}
        first = 'codex/curriculum-question-import'
        main = 'a' * 40

        def transport(request, timeout):
            self.assertEqual(urlsplit(request.full_url).netloc, 'api.github.com')
            path = request.full_url.split('/study-stronger-server', 1)[1]
            if path == '/git/ref/heads/main':
                value = {'object': {'sha': main}}
            elif path.startswith('/git/ref/heads/'):
                branch = path.removeprefix('/git/ref/heads/')
                self.assertIn(branch, namespace['reviewed'])
                reads[branch] = reads.get(branch, 0) + 1
                if absent and branch == first:
                    raise HTTPError(request.full_url, 404, 'absent', {}, None)
                sha = namespace['reviewed'][branch]
                if branch == first and (changed or (moved and reads[branch] > 1)):
                    sha = 'b' * 40
                value = {'object': {'sha': sha}}
            elif path.startswith('/compare/'):
                head = path.removeprefix('/compare/').split('...')[0]
                value = {'merge_base_commit': {'sha': 'c' * 40 if unmerged else head},
                         'behind_by': int(unmerged)}
            elif path.startswith('/git/refs/heads/'):
                self.assertEqual(request.method, 'DELETE')
                branch = path.removeprefix('/git/refs/heads/')
                self.assertIn(branch, namespace['reviewed'])
                self.assertNotIn(branch, ['main', 'codex/auth-account-isolation', 'codex/learning-context-recall-review'])
                deleted.append(branch)
                return io.BytesIO(b'')
            else:
                self.fail('Unexpected API request: ' + path)
            return io.BytesIO(json.dumps(value).encode())

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
                'GH_TOKEN': 'test-only', 'GITHUB_STEP_SUMMARY': str(Path(directory) / 'summary')}), \
                patch('urllib.request.urlopen', side_effect=transport), patch('builtins.print'):
            if changed or unmerged or moved:
                with self.assertRaises(RuntimeError):
                    exec(compile(code, str(WORKFLOW), 'exec'), namespace)
                self.assertEqual(deleted, [])
            else:
                exec(compile(code, str(WORKFLOW), 'exec'), namespace)
                self.assertEqual(len(deleted), 3 if absent else 4)
        return deleted

    def test_only_the_four_reviewed_merged_heads_are_deleted(self):
        self.simulate()

    def test_new_work_on_a_branch_is_preserved(self):
        self.simulate(changed=True)

    def test_unmerged_work_is_preserved(self):
        self.simulate(unmerged=True)

    def test_branch_moving_during_the_check_is_preserved(self):
        self.simulate(moved=True)

    def test_already_absent_branch_is_ignored(self):
        self.simulate(absent=True)
