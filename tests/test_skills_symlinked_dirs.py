"""Agent skill directories that are symlinks to a real skills directory.

Orca bot homes keep a real ``skills/`` directory and point ``.agents/skills``
and ``.claude/skills`` at it; links must be written into the real directory
with targets relative to it, and init must leave the external symlink alone.
"""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cli'))
import longred_skills


def write_skill(path: Path, description: str = 'demo skill'):
    path.mkdir(parents=True, exist_ok=True)
    (path / 'SKILL.md').write_text(f'---\ndescription: {description}\n---\n\n# Skill\n', encoding='utf-8')


def link_symlinked_agent_dirs(root: Path):
    """Point .agents/skills and .claude/skills at a real skills/ directory.

    Orca creates these with absolute targets; the relative symlink form is
    covered by the other tests in this module.
    """
    (root / 'skills').mkdir()
    for agent in ('agents', 'claude'):
        directory = root / f'.{agent}'
        directory.mkdir()
        (directory / 'skills').symlink_to(root / 'skills', target_is_directory=True)


class SymlinkedAgentDirTests(unittest.TestCase):
    def test_orca_bot_home_sync_writes_valid_relative_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'bot.json').write_text('{}\n', encoding='utf-8')
            (root / 'pixi.toml').write_text(
                '[workspace]\nname = "bot"\n'
                '[tool.longred-skills]\nagents = ["agents", "claude"]\nenvironment = "agent"\n',
                encoding='utf-8',
            )
            link_symlinked_agent_dirs(root)
            skill = root / '.pixi/envs/agent/share/agent-skills/example'
            write_skill(skill)

            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'agent', 'agents,claude')

            link = root / 'skills' / 'example'
            self.assertTrue(link.is_symlink())
            self.assertTrue(link.exists(), 'link must not dangle from the real directory')
            self.assertTrue(link.samefile(skill))
            self.assertFalse(os.path.isabs(os.readlink(link)))
            self.assertEqual(os.readlink(link), os.path.relpath(skill, root / 'skills'))
            # Visible through the logical agent directories as well.
            for agent in ('agents', 'claude'):
                self.assertTrue((root / f'.{agent}/skills/example').samefile(skill))
            self.assertFalse((root / '.gitignore').exists())

            # Idempotent: a rerun neither fails nor rewrites the links.
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'agent', 'agents,claude')
            self.assertTrue(link.is_symlink())
            self.assertTrue(link.samefile(skill))
            self.assertEqual(os.readlink(link), os.path.relpath(skill, root / 'skills'))

            with patch.object(Path, 'cwd', return_value=root), \
                    patch('sys.argv', ['longred-skills', 'list', '-v']), \
                    redirect_stdout(io.StringIO()) as out:
                longred_skills.main()
            self.assertIn('example (linked: agents, claude)', out.getvalue())

            with patch.object(Path, 'cwd', return_value=root), \
                    patch('sys.argv', ['longred-skills', 'info', 'example']), \
                    redirect_stdout(io.StringIO()) as out:
                longred_skills.main()
            self.assertIn('Agents:       agents, claude', out.getvalue())

    def test_arbitrary_symlinked_agent_dir_gets_valid_relative_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text('[workspace]\nname = "test"\n', encoding='utf-8')
            real = root / 'shared'
            real.mkdir()
            (root / '.agents').mkdir()
            (root / '.agents' / 'skills').symlink_to('../shared', target_is_directory=True)
            skill = root / '.pixi/envs/default/share/agent-skills/example'
            write_skill(skill)

            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')

            link = real / 'example'
            self.assertTrue(link.is_symlink())
            self.assertTrue(link.exists())
            self.assertTrue(link.samefile(skill))
            self.assertEqual(os.readlink(link), os.path.relpath(skill, real))
            self.assertTrue((root / '.agents/skills/example').samefile(skill))

    def test_prune_and_clean_under_symlinked_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text('[workspace]\nname = "test"\n', encoding='utf-8')
            source = root / '.pixi/envs/default/share/agent-skills'
            skill = source / 'example'
            write_skill(skill)
            real = root / 'skills'
            real.mkdir()
            (root / '.agents').mkdir()
            (root / '.agents' / 'skills').symlink_to('../skills', target_is_directory=True)

            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')
            link = real / 'example'
            self.assertTrue(link.samefile(skill))

            # A hand-written real skill directory and an unrelated link survive.
            handwritten = real / 'handwritten'
            write_skill(handwritten)
            outside = root / 'outside'
            outside.mkdir()
            (real / 'other').symlink_to(os.path.relpath(outside, real), target_is_directory=True)
            # A stale managed link: names a skill this environment never installed.
            stale = real / 'stale'
            stale.symlink_to(os.path.relpath(source / 'stale', real), target_is_directory=True)

            with redirect_stdout(io.StringIO()) as out:
                longred_skills.prune_dangling(root, root, 'default', ['agents'])
            self.assertIn('pruned', out.getvalue())
            self.assertFalse(stale.is_symlink())
            self.assertTrue(link.samefile(skill))
            self.assertTrue((handwritten / 'SKILL.md').is_file())
            self.assertTrue((real / 'other').is_symlink())

            # The skill disappears: the managed link is pruned, the rest survive.
            (skill / 'SKILL.md').unlink()
            skill.rmdir()
            with redirect_stdout(io.StringIO()):
                longred_skills.prune_dangling(root, root, 'default', ['agents'])
            self.assertFalse(link.exists())
            self.assertFalse(link.is_symlink())
            self.assertTrue((handwritten / 'SKILL.md').is_file())
            self.assertTrue((real / 'other').is_symlink())

            # Deselected via the selection file: sync's prune removes the link.
            write_skill(skill)
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')
            self.assertTrue(link.samefile(skill))
            longred_skills.write_selection(root, 'default', 'agents', set())
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')
            self.assertFalse(link.is_symlink())

            # clean removes managed links and preserves the rest.
            longred_skills.write_selection(root, 'default', 'agents', {'example'})
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')
            self.assertTrue(link.samefile(skill))
            with redirect_stdout(io.StringIO()):
                longred_skills.clean(root, 'default', 'agents')
            self.assertFalse(link.is_symlink())
            self.assertTrue((handwritten / 'SKILL.md').is_file())
            self.assertTrue((real / 'other').is_symlink())
            self.assertTrue(outside.is_dir())

    def test_stale_logical_parent_links_are_replaced_and_cleaned(self):
        # Versions up to 0.5.4 wrote links into the real directory but computed
        # their relative targets from the logical parent (.agents/skills), so
        # they dangle from the real location while still naming the skill.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text('[workspace]\nname = "test"\n', encoding='utf-8')
            source = root / '.pixi/envs/default/share/agent-skills'
            skill = source / 'example'
            write_skill(skill)
            real = root / 'skills'
            real.mkdir()
            (root / '.agents').mkdir()
            (root / '.agents' / 'skills').symlink_to('../skills', target_is_directory=True)

            stale = real / 'example'
            stale.symlink_to(os.path.relpath(skill, root / '.agents' / 'skills'), target_is_directory=True)
            self.assertFalse(stale.exists(), 'the 0.5.4-style link dangles from the real directory')

            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'default', 'agents')
            self.assertTrue(stale.is_symlink())
            self.assertTrue(stale.samefile(skill))
            self.assertEqual(os.readlink(stale), os.path.relpath(skill, real))

            # clean recognizes such a link as managed and removes it, together
            # with the valid link the sync just wrote.
            legacy = real / 'legacy'
            legacy.symlink_to(os.path.relpath(skill, root / '.agents' / 'skills'), target_is_directory=True)
            with redirect_stdout(io.StringIO()):
                longred_skills.clean(root, 'default', 'agents')
            self.assertFalse(legacy.is_symlink())
            self.assertFalse(stale.is_symlink())

    def test_init_bot_home_keeps_symlink_and_skips_gitignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'bot.json').write_text('{}\n', encoding='utf-8')
            (root / 'pixi.toml').write_text(
                '[workspace]\nname = "bot"\n'
                '[tool.longred-skills]\nagents = ["agents", "claude"]\nenvironment = "agent"\n',
                encoding='utf-8',
            )
            link_symlinked_agent_dirs(root)

            with patch.object(Path, 'cwd', return_value=root), \
                    patch('sys.argv', ['longred-skills', 'init', '--format', 'pixi']), \
                    redirect_stdout(io.StringIO()), \
                    redirect_stderr(io.StringIO()) as err:
                longred_skills.main()

            self.assertNotIn('outside Pixi environments', err.getvalue())
            agents_link = root / '.agents' / 'skills'
            self.assertTrue(agents_link.is_symlink())
            self.assertEqual(os.readlink(agents_link), str(root / 'skills'))
            self.assertEqual(agents_link.resolve(), (root / 'skills').resolve())
            self.assertEqual(os.readlink(root / '.claude' / 'skills'), str(root / 'skills'))
            self.assertTrue((root / 'skills').is_dir())
            self.assertFalse((root / '.gitignore').exists())

            # The bot home still syncs after init.
            skill = root / '.pixi/envs/agent/share/agent-skills/example'
            write_skill(skill)
            with redirect_stdout(io.StringIO()):
                longred_skills.sync(root, 'agent', 'agents,claude')
            self.assertTrue((root / 'skills' / 'example').samefile(skill))
            self.assertFalse((root / '.gitignore').exists())


if __name__ == '__main__':
    unittest.main()