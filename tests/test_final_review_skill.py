import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / 'skills/final-review-bot/SKILL.md'
TEXT = SKILL.read_text()
BOOTSTRAP = re.search(r'## 2\. Pinned CLI.*?```bash\n(.*?)\n```', TEXT, re.S).group(1)
PIN = re.search(r'BOT_COMMIT=([0-9a-f]{40})', BOOTSTRAP).group(1)


class Skill(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='frb-skill-', dir=Path.home())
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / 'home with spaces'
        self.home.mkdir()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.trace = self.root / 'trace.jsonl'
        self.cache = self.home / '.cache/final-review-bot' / PIN
        self.env = dict(os.environ, HOME=str(self.home), PATH=f'{self.bin}:{os.environ["PATH"]}',
                        OPENROUTER_API_KEY='synthetic-model-key', GH_TOKEN='synthetic-github-key',
                        GITHUB_TOKEN='synthetic-github-key', FAKE_MODE='success')
        self.env.pop('RUSTC', None)
        stub = '''#!__PYTHON__
import json,os,pathlib,sys
name=pathlib.Path(sys.argv[0]).name
a=sys.argv[1:]
trace=pathlib.Path(__TRACE__)
with trace.open('a') as f:f.write(json.dumps({'tool':name,'args':a})+'\\n')
mode=os.environ.get('FAKE_MODE','success')
if name=='gh':
 assert a[:3]==['repo','clone','mazzdevs/final-review-bot']
 (pathlib.Path(a[3])/'.git').mkdir(parents=True)
elif name=='git':
 assert a[0]=='-C'
 a=a[2:]
 if a[0]=='remote':print('https://github.com/foreign/repo.git' if mode=='remote' else 'https://github.com/mazzdevs/final-review-bot.git')
 elif a[0]=='rev-parse':print('0'*40 if mode=='head' else __PIN__)
 elif a[0]=='status':
  if mode=='status_error':sys.exit(55)
  if mode=='dirty':print(' M Cargo.toml')
  if mode=='untracked':print('?? src/foreign.rs')
 elif a[0] not in ['fetch','checkout']:sys.exit(97)
elif name=='cargo':
 assert a[:3]==['build','--release','--locked']
 assert not any(k in os.environ for k in ['OPENROUTER_API_KEY','GH_TOKEN','GITHUB_TOKEN'])
 target=pathlib.Path(os.environ['CARGO_TARGET_DIR'])/'release/final-review-bot'
 target.parent.mkdir(parents=True)
 target.write_text(__BINARY__)
 target.chmod(0o700)
elif name!='rustc':sys.exit(98)
'''
        binary = f'#!{sys.executable}\nimport pathlib,sys\nassert sys.argv[1:]==["--help"]\nwith pathlib.Path({str(self.trace)!r}).open("a") as f:f.write(\'{{"tool":"binary"}}\\n\')\nprint("synthetic help")\n'
        stub = stub.replace('__PYTHON__', sys.executable).replace('__TRACE__', repr(str(self.trace)))
        stub = stub.replace('__PIN__', repr(PIN)).replace('__BINARY__', repr(binary))
        for name in ['gh', 'git', 'cargo', 'rustc']:
            path = self.bin / name
            path.write_text(stub)
            path.chmod(0o700)

    def run_setup(self):
        return subprocess.run(['bash'], input=BOOTSTRAP, text=True, capture_output=True,
                              env=self.env, cwd=self.root, timeout=15)

    def calls(self, tool):
        if not self.trace.exists():
            return []
        return [json.loads(line) for line in self.trace.read_text().splitlines()
                if json.loads(line)['tool'] == tool]

    def test_frontmatter_trigger_and_runtime_contract(self):
        self.assertTrue(TEXT.startswith('---\nname: final-review-bot\ndescription:'))
        for required in ['flux, run the final-review-bot', 'list_workspace_repos',
                         '--expect-head', 'OWNER/REPO::relative/path', 'active.lock',
                         'No automatic paid retry', 'not a provider-enforced billing cap',
                         '`insufficient` / exit 3', 'events.jsonl', 'evidence.md',
                         'Do not assume the bot is already installed in this Flux instance.',
                         'clone `mazzdevs/final-review-bot`',
                         '`cargo build --release --locked`',
                         'do not require the user to clone or compile manually']:
            self.assertIn(required, TEXT)
        self.assertNotIn('insufficient_evidence', TEXT)
        self.assertEqual(len(PIN), 40)

    def test_shell_syntax(self):
        result = subprocess.run(['bash', '-n'], input=BOOTSTRAP, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_fresh_build_is_private_and_reuse_is_verified_without_rebuild(self):
        for _ in range(2):
            result = self.run_setup()
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.calls('gh')), 1)
        self.assertEqual(self.calls('gh')[0]['args'][:3], ['repo', 'clone', 'mazzdevs/final-review-bot'])
        self.assertEqual(len(self.calls('cargo')), 1)
        self.assertEqual(self.calls('cargo')[0]['args'], ['build', '--release', '--locked', '--manifest-path', str(self.cache / 'source/Cargo.toml')])
        self.assertEqual(len(self.calls('binary')), 2)
        self.assertEqual(self.cache.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.cache / 'binary.sha256').stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.cache / 'setup.lock').exists())
        self.assertEqual(sum(c['args'][2:3] == ['status'] for c in self.calls('git')), 2)

    def test_wrong_or_uncertain_source_never_builds_or_executes(self):
        for mode in ['remote', 'head', 'status_error', 'dirty', 'untracked']:
            with self.subTest(mode=mode):
                self.env['FAKE_MODE'] = mode
                result = self.run_setup()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.calls('cargo'), [])
                self.assertEqual(self.calls('binary'), [])
                self.assertFalse((self.cache / 'setup.lock').exists())

    def test_tampered_binary_is_not_run_or_reattested(self):
        self.assertEqual(self.run_setup().returncode, 0)
        binary = self.cache / 'build/release/final-review-bot'
        original_stamp = (self.cache / 'binary.sha256').read_text()
        binary.write_text(binary.read_text() + '\n# changed\n')
        result = self.run_setup()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls('cargo')), 1)
        self.assertEqual(len(self.calls('binary')), 1)
        self.assertEqual((self.cache / 'binary.sha256').read_text(), original_stamp)

    def test_malformed_stamp_stops(self):
        self.assertEqual(self.run_setup().returncode, 0)
        (self.cache / 'binary.sha256').write_text('not-a-sha\n')
        self.assertNotEqual(self.run_setup().returncode, 0)
        self.assertEqual(len(self.calls('binary')), 1)

    def test_partial_build_is_not_attested(self):
        (self.cache / 'build').mkdir(parents=True)
        self.assertNotEqual(self.run_setup().returncode, 0)
        self.assertEqual(self.calls('cargo'), [])
        self.assertEqual(self.calls('binary'), [])
        self.assertFalse((self.cache / 'binary.sha256').exists())

    def test_busy_setup_lock_is_not_removed(self):
        (self.cache / 'setup.lock').mkdir(parents=True)
        self.assertNotEqual(self.run_setup().returncode, 0)
        self.assertEqual(self.calls('gh'), [])
        self.assertTrue((self.cache / 'setup.lock').is_dir())

    def test_symlinked_cache_is_not_followed(self):
        other = self.root / 'other'
        other.mkdir()
        self.cache.parent.mkdir(parents=True)
        self.cache.symlink_to(other, target_is_directory=True)
        self.assertNotEqual(self.run_setup().returncode, 0)
        self.assertEqual(self.calls('gh'), [])
        self.assertEqual(list(other.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
