"""Agent skill links are generated artifacts and must not pollute project Git history."""
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cli'))
import longred_skills  # noqa: E402


def write_skill(root: Path, name: str = 'example', environment: str = 'default') -> Path:
    skill = root / '.pixi' / 'envs' / environment / 'share' / 'agent-skills' / name
    skill.mkdir(parents=True, exist_ok=True)
    (skill / 'SKILL.md').write_text('---\ndescription: demo skill\n---\n# Skill\n', encoding='utf-8')
    return skill


def active_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith('#')]


class GitignoreIntegrationTests(unittest.TestCase):
    def test_add_ensures_gitignore_without_init(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text('[workspace]\nname = "example"\nchannels = ["conda-forge"]\n')

            def fake_run(cmd, **kwargs):
                if cmd[1] == 'add':
                    write_skill(root)

            with patch.object(Path, 'cwd', return_value=root), \
                    patch('sys.argv', ['longred-skills', 'add', 'agent-skill-example']), \
                    patch.object(longred_skills.subprocess, 'run', side_effect=fake_run), \
                    redirect_stdout(io.StringIO()):
                longred_skills.main()

            self.assertTrue((root / '.agents/skills/example').is_symlink())
            text = (root / '.gitignore').read_text(encoding='utf-8')
            for entry in longred_skills.GITIGNORE_ENTRIES:
                self.assertIn(entry, active_lines(text))
            self.assertEqual(text.count('# Agent skills'), 1)

    def test_sync_appends_once_and_preserves_existing_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = write_skill(root)
            (root / '.gitignore').write_text(
                'build/\n/.agents/skills/\n!.claude/skills/\n# mentions .cursor/skills/ in prose\n',
                encoding='utf-8',
            )
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')

            self.assertTrue((root / '.agents/skills/example').samefile(skill))
            text = (root / '.gitignore').read_text(encoding='utf-8')
            lines = active_lines(text)
            self.assertEqual(lines.count('/.agents/skills/'), 1)  # equivalent pattern kept
            self.assertNotIn('.agents/skills/', lines)  # no duplicate canonical entry
            self.assertIn('.claude/skills/', lines)  # negated pattern does not count
            self.assertIn('.cursor/skills/', lines)  # comment is not a real pattern
            self.assertEqual(text.count('# Agent skills'), 1)

    def test_sync_preserves_missing_trailing_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_skill(root)
            (root / '.gitignore').write_text('build/', encoding='utf-8')
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')
            text = (root / '.gitignore').read_text(encoding='utf-8')
            self.assertTrue(text.startswith('build/\n# Agent skills\n'))
            self.assertEqual(len(active_lines(text)), 1 + len(longred_skills.GITIGNORE_ENTRIES))

    def test_sync_restores_exact_rules_overridden_by_negation(self):
        for positive, negative in [
            ('.agents/skills/', '!.agents/skills/'),
            ('/.agents/skills', '!.agents/skills/'),
            ('.agents/skills/', '!/.agents/skills'),
        ]:
            with self.subTest(positive=positive, negative=negative), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                subprocess.run(['git', 'init', '-q', tmp], check=True)
                write_skill(root)
                existing = f'# keep comment\nbuild/\n{positive}\n{negative}\n'
                gitignore = root / '.gitignore'
                gitignore.write_text(existing, encoding='utf-8')

                with redirect_stdout(io.StringIO()):
                    longred_skills.sync(root, 'default', 'agents')
                    first_sync = gitignore.read_text(encoding='utf-8')
                    longred_skills.sync(root, 'default', 'agents')

                link = root / '.agents/skills/example'
                self.assertTrue(link.is_symlink())
                subprocess.run(['git', 'check-ignore', '-q', str(link)], cwd=root, check=True)
                self.assertTrue(first_sync.startswith(existing))
                self.assertEqual(first_sync, gitignore.read_text(encoding='utf-8'))

    def test_leading_space_in_rule_is_literal(self):
        for existing, should_change in [
            (' .agents/skills/\n', True),
            ('.agents/skills/\n! .agents/skills/\n', False),
        ]:
            with self.subTest(existing=existing), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ignore = root / '.gitignore'
                extra_rules = ''.join(f'{entry}\n' for entry in longred_skills.GITIGNORE_ENTRIES[1:])
                before = existing + extra_rules
                ignore.write_text(before, encoding='utf-8')
                subprocess.run(['git', 'init', '-q', tmp], check=True)

                with redirect_stdout(io.StringIO()):
                    self.assertEqual(longred_skills.ensure_gitignore(root), should_change)

                expected = before + ('# Agent skills\n.agents/skills/\n' if should_change else '')
                self.assertEqual(ignore.read_text(encoding='utf-8'), expected)
                subprocess.run(['git', 'check-ignore', '-q', '.agents/skills/example'], cwd=root, check=True)

    def test_opt_out_config_disables_gitignore_updates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text(
                '[workspace]\nname = "example"\n'
                '[tool.longred-skills]\ngitignore = false\n', encoding='utf-8',
            )
            skill = write_skill(root)
            with patch.object(Path, 'cwd', return_value=root), \
                    patch('sys.argv', ['longred-skills', 'sync']), \
                    redirect_stdout(io.StringIO()):
                longred_skills.main()
            self.assertTrue((root / '.agents/skills/example').samefile(skill))
            self.assertFalse((root / '.gitignore').exists())

    def test_init_respects_opt_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text(
                '[workspace]\nname = "example"\n'
                '[tool.longred-skills]\ngitignore = false\n', encoding='utf-8',
            )
            with patch.object(Path, 'cwd', return_value=root), \
                    patch('sys.argv', ['longred-skills', 'init']), \
                    redirect_stdout(io.StringIO()):
                longred_skills.main()
            self.assertFalse((root / '.gitignore').exists())

    def test_global_scope_does_not_write_gitignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'project'
            home = Path(tmp) / 'home'
            root.mkdir()
            home.mkdir()
            skill = write_skill(root)
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents', target_root=home)
            self.assertTrue((home / '.agents/skills/example').samefile(skill))
            self.assertFalse((home / '.gitignore').exists())
            self.assertFalse((root / '.gitignore').exists())

    def test_manage_ensures_gitignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = write_skill(root)
            with patch.object(Path, 'cwd', return_value=root), \
                    patch.dict(sys.modules, {'questionary': None}), \
                    patch.object(sys.stdin, 'isatty', return_value=True), \
                    patch('builtins.input', side_effect=['all', 'c']), \
                    redirect_stdout(io.StringIO()):
                longred_skills.manage_interactive(root, 'default', 'agents')
            self.assertTrue((root / '.agents/skills/example').samefile(skill))
            text = (root / '.gitignore').read_text(encoding='utf-8')
            for entry in longred_skills.GITIGNORE_ENTRIES:
                self.assertIn(entry, active_lines(text))


if __name__ == '__main__':
    unittest.main()
