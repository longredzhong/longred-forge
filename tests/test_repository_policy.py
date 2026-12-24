"""Enforce packaging and workflow requirements in the regular CI test suite."""

from pathlib import Path
import re
import tomllib
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[1]
SHA256 = re.compile(r'[a-fA-F0-9]{64}')
ACTION_VERSION = re.compile(r'(?:v?\d+(?:\.\d+){0,2}(?:-[\w.-]+)?|[0-9a-f]{40})')


def source_entries(source):
    if isinstance(source, list):
        for entry in source:
            yield from source_entries(entry)
    elif source is not None and 'if' in source:
        yield from source_entries(source['then'])
        yield from source_entries(source.get('else'))
    elif source is not None:
        yield source


class RecipePolicyTests(unittest.TestCase):
    def test_manager_versions_match(self):
        project = tomllib.loads((ROOT / 'cli/pyproject.toml').read_text(encoding='utf-8'))
        recipe = yaml.safe_load((ROOT / 'recipes/longred-skills/recipe.yaml').read_text(encoding='utf-8'))
        self.assertEqual(project['project']['version'], str(recipe['package']['version']))

    def test_binary_recipes_have_checksums_metadata_and_smoke_tests(self):
        for path in sorted((ROOT / 'recipes').glob('*/recipe.yaml')):
            with self.subTest(recipe=path.parent.name):
                recipe = yaml.safe_load(path.read_text(encoding='utf-8'))
                about = recipe['about']
                self.assertTrue(about['license'])
                self.assertTrue(about['summary'])
                self.assertTrue(recipe['tests'])
                for source in source_entries(recipe['source']):
                    if 'url' in source:
                        self.assertTrue(about.get('homepage'))
                        self.assertIsNotNone(SHA256.fullmatch(str(source.get('sha256', ''))))
                if (path.parent / 'install.py').is_file():
                    requirements = recipe.get('requirements', {}).get('build', [])
                    self.assertTrue(any(re.match(r'python(?:\s|$)', spec) for spec in requirements))

    def test_tracked_agent_skills_have_valid_frontmatter(self):
        root = ROOT / '.agents' / 'skills'
        self.assertTrue(root.is_dir(), 'tracked agent skills directory is missing')
        for skill_md in sorted(root.glob('*/SKILL.md')):
            with self.subTest(skill=skill_md.parent.name):
                text = skill_md.read_text(encoding='utf-8')
                self.assertTrue(text.startswith('---\n'))
                frontmatter = yaml.safe_load(text.split('---', 2)[1])
                self.assertEqual(frontmatter['name'], skill_md.parent.name)
                description = frontmatter['description'].strip()
                self.assertTrue(1 <= len(description) <= 1024)
                for agent in ('claude', 'cursor'):
                    link = ROOT / f'.{agent}' / 'skills' / skill_md.parent.name
                    self.assertTrue(link.is_symlink(), f'missing .{agent}/skills mirror')
                    self.assertEqual(link.resolve(), skill_md.parent.resolve())


class WorkflowPolicyTests(unittest.TestCase):
    def test_actions_use_versioned_refs(self):
        workflows = ROOT / '.github/workflows'
        for path in sorted([*workflows.glob('*.yaml'), *workflows.glob('*.yml')]):
            workflow = yaml.safe_load(path.read_text(encoding='utf-8'))
            for name, job in workflow['jobs'].items():
                refs = [job.get('uses'), *(step.get('uses') for step in job.get('steps', []))]
                for ref in refs:
                    if ref is None or ref.startswith('./'):
                        continue
                    with self.subTest(workflow=path.name, job=name, uses=ref):
                        self.assertIsNotNone(ACTION_VERSION.fullmatch(ref.rpartition('@')[2]))
