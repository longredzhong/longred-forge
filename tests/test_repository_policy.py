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

    def test_skills_use_the_primary_forge_channel(self):
        channel = (ROOT / 'cli/longred_skills/channel.py').read_text(encoding='utf-8')
        publisher = (ROOT / 'scripts/skills_publish.py').read_text(encoding='utf-8')
        self.assertIn("https://prefix.dev/longred-forge", channel)
        self.assertIn("CHANNEL = 'longred-forge'", publisher)
        workflow = (ROOT / '.github/workflows/skills-forge.yml').read_text(encoding='utf-8')
        self.assertIn('--channel longred-forge', workflow)

    def test_ui_design_skills_are_pinned_and_packaged(self):
        sources = yaml.safe_load((ROOT / 'skill-sources.yaml').read_text(encoding='utf-8'))
        repos = {entry['repository']: entry for entry in sources['repositories']}
        expected = {
            'vercel-labs/agent-skills': {
                'agent-skill-vercel-labs-web-design-guidelines',
                'agent-skill-vercel-labs-vercel-composition-patterns',
            },
            'arvindrk/extract-design-system': {'agent-skill-arvindrk-extract-design-system'},
            'nextlevelbuilder/ui-ux-pro-max-skill': {'agent-skill-nextlevelbuilder-ui-ux-pro-max'},
        }
        for repo, packages in expected.items():
            entry = repos[repo]
            self.assertRegex(str(entry['commit']), r'^[0-9a-f]{40}$')
            self.assertTrue(entry['archive'])
            self.assertEqual({item['package'] for item in entry['skills']}, packages)
            for package in packages:
                self.assertTrue((ROOT / 'skill-recipes' / package / 'recipe.yaml').is_file())
        lock = yaml.safe_load((ROOT / 'skill-lock.yaml').read_text(encoding='utf-8'))
        for packages in expected.values():
            for package in packages:
                self.assertIn(package, lock['skills'])

    def test_litestar_example_declares_pixi_managed_skill(self):
        manifest = tomllib.loads((ROOT / 'examples/litestar-backend/pixi.toml').read_text(encoding='utf-8'))
        self.assertEqual(manifest['workspace']['channels'][0], 'https://prefix.dev/longred-forge')
        skill_deps = manifest['feature']['agent']['dependencies']
        self.assertIn('agent-skill-litestar-org-litestar-skills', skill_deps)
        self.assertTrue((ROOT / 'examples/litestar-backend/src/litestar_demo/app.py').is_file())
        self.assertTrue((ROOT / 'examples/litestar-backend/tests/test_app.py').is_file())

    def test_project_development_skills_publish_individually_and_as_bundle(self):
        sources = yaml.safe_load((ROOT / 'skill-sources.yaml').read_text(encoding='utf-8'))
        repository = next(entry for entry in sources['repositories'] if entry['repository'] == 'longredzhong/longred-agent-skills')
        packages = {item['package'] for item in repository['skills']}
        self.assertTrue({
            'agent-skill-longredzhong-design-principles',
            'agent-skill-longredzhong-project-goals',
            'agent-skill-longredzhong-empirical-research',
            'agent-skill-longredzhong-elemental-tools',
            'agent-skill-longredzhong-project-development',
        } <= packages)
        bundle = next(item for item in repository['skills'] if item['package'] == 'agent-skill-longredzhong-project-development')
        self.assertTrue(bundle['bundle'])
        for package in packages:
            self.assertTrue((ROOT / 'skill-recipes' / package / 'recipe.yaml').is_file())

    def test_low_level_third_party_skills_are_pinned_and_rendered(self):
        sources = yaml.safe_load((ROOT / 'skill-sources.yaml').read_text(encoding='utf-8'))
        low_level = next(entry for entry in sources['repositories'] if entry['repository'] == 'mohitmishra786/low-level-dev-skills')
        self.assertEqual(low_level['license'], 'MIT')
        self.assertTrue(low_level['archive'])
        expected = {
            'agent-skill-mohitmishra786-cmake',
            'agent-skill-mohitmishra786-static-analysis',
            'agent-skill-mohitmishra786-sanitizers',
            'agent-skill-mohitmishra786-linux-perf',
            'agent-skill-mohitmishra786-cuda-profiling',
        }
        packages = {item['package'] for item in low_level['skills']}
        self.assertTrue(expected <= packages)
        kda = next(entry for entry in sources['repositories'] if entry['repository'] == 'NVlabs/kda')
        self.assertEqual(kda['license'], 'Apache-2.0')
        self.assertIn('agent-skill-nvlabs-kernel-profiling', {item['package'] for item in kda['skills']})
        for package in packages | {item['package'] for item in kda['skills']}:
            self.assertTrue((ROOT / 'skill-recipes' / package / 'recipe.yaml').is_file())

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
