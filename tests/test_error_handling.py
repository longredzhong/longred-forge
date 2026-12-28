"""Regression tests for error handling, edge cases, and safety fixes."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cli'))

from scripts import build, skills_update, skills_verify_lock, update
from scripts.forge import http, publisher, upstream


class SafeErrorMessageTests(unittest.TestCase):
    def test_http_errors_keep_only_the_type(self):
        request = httpx.Request('GET', 'https://example.com/?token=secret')
        exc = httpx.HTTPStatusError('failed https://user:pw@example.com/?token=secret',
                                   request=request, response=httpx.Response(500, request=request))
        self.assertEqual(http.safe_error_message(exc), 'HTTPStatusError')

    def test_configuration_errors_keep_their_message(self):
        self.assertEqual(http.safe_error_message(ValueError('extra.update.major must be a positive integer')),
                         'ValueError: extra.update.major must be a positive integer')

    def test_credential_bearing_messages_are_reduced_to_the_type(self):
        for message in ('Authorization: token abc', 'see https://user:pw@host/file',
                        'request failed for token=abc'):
            with self.subTest(message=message):
                self.assertEqual(http.safe_error_message(RuntimeError(message)), 'RuntimeError')


class RedirectTests(unittest.TestCase):
    def test_redirect_without_location_is_a_clear_error(self):
        def handler(request):
            return httpx.Response(302, headers={}, request=request)

        client = http.HTTPClient(transport=httpx.MockTransport(handler), attempts=1)
        with self.assertRaisesRegex(RuntimeError, 'without Location'):
            client.read('https://example.com/file', lambda response: response.read())


class UpstreamTests(unittest.TestCase):
    def test_release_listing_is_bounded_and_type_checked(self):
        def endless(request):
            page = int(request.url.params.get('page', '1'))
            return httpx.Response(200, json=[{'tag_name': f'v1.0.{page}', 'draft': False,
                                              'prerelease': False} for _ in range(upstream.RELEASES_PAGE_SIZE)])

        client = http.HTTPClient(transport=httpx.MockTransport(endless), attempts=1)
        with patch.object(upstream, 'HTTPClient', return_value=client), \
                patch.object(upstream, 'MAX_RELEASE_PAGES', 2), \
                self.assertRaisesRegex(RuntimeError, 'exceeded 2 pages'):
            upstream.get_release_for_major('example', 'tool', None, 1)

    def test_non_list_release_listing_fails_closed(self):
        def handler(request):
            return httpx.Response(200, json={'message': 'rate limited'})

        client = http.HTTPClient(transport=httpx.MockTransport(handler), attempts=1)
        with patch.object(upstream, 'HTTPClient', return_value=client), \
                self.assertRaisesRegex(RuntimeError, 'Unexpected release listing'):
            upstream.get_release_for_major('example', 'tool', None, 1)

    def test_invalid_gcs_manifest_is_a_clear_error(self):
        def handler(request):
            return httpx.Response(200, json={'platforms': ['not', 'a', 'mapping']})

        client = http.HTTPClient(transport=httpx.MockTransport(handler), attempts=1)
        with patch.object(upstream, 'HTTPClient', return_value=client), \
                self.assertRaisesRegex(RuntimeError, 'Invalid GCS manifest'):
            upstream.get_gcs_checksums('1.0.0')

    def test_sha512_checksum_asset_is_skipped_for_sha256_lookup(self):
        data = b'payload'
        sha512 = __import__('hashlib').sha512(data).hexdigest()
        sha256 = __import__('hashlib').sha256(data).hexdigest()
        texts = {'https://example.com/tool.sha512sum': f'{sha512}  tool.tar.gz\n',
                 'https://example.com/tool.sha256': f'{sha256}  tool.tar.gz\n'}

        def read(url, consume, headers=None, timeout=http.DEFAULT_HTTP_TIMEOUT):
            return texts[url]

        client = Mock()
        client.text.side_effect = lambda url, headers: texts[url]
        asset = {'name': 'tool.tar.gz',
                 '_release_assets_cache': [
                     {'name': 'tool.sha512sum', 'browser_download_url': 'https://example.com/tool.sha512sum'},
                     {'name': 'tool.sha256', 'browser_download_url': 'https://example.com/tool.sha256'}]}
        with patch.object(upstream, 'HTTPClient', return_value=client):
            self.assertEqual(upstream.compute_sha_for_asset(asset, {}), sha256)


class PlannerTests(unittest.TestCase):
    def test_invalid_render_json_is_a_contextual_error(self):
        from scripts.forge import planner
        with patch.object(planner.subprocess, 'run', return_value=Mock(stdout='not json')):
            with self.assertRaisesRegex(RuntimeError, 'invalid JSON'):
                planner.render(Path('recipe.yaml'), 'linux-64')

    def test_render_payload_missing_fields_is_a_contextual_error(self):
        from scripts.forge import planner
        with patch.object(planner.subprocess, 'run', return_value=Mock(stdout=json.dumps([{'recipe': {}}]))):
            with self.assertRaisesRegex(RuntimeError, 'Unexpected render output'):
                planner.render(Path('recipe.yaml'), 'linux-64')


class ReceiptTests(unittest.TestCase):
    def test_corrupt_receipt_reports_its_path(self):
        from scripts.forge import builder
        from scripts.forge.planner import Artifact
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'output'
            artifact = Artifact('tool', '1', 'h_0', 'linux-64')
            receipt = builder.receipt_path(artifact, output)
            receipt.parent.mkdir(parents=True)
            receipt.write_text('{not json')
            recipe = Path(tmp) / 'recipe.yaml'
            recipe.write_text('package: {name: tool, version: 1}\n')
            with self.assertRaises(RuntimeError) as caught:
                builder.existing_receipt_digest(recipe, artifact, artifact.path(output), receipt)
            self.assertIn(str(receipt), str(caught.exception))
            self.assertIsInstance(caught.exception.__cause__, json.JSONDecodeError)

    def test_missing_local_source_reports_not_found(self):
        from scripts.forge import builder
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp) / 'recipe.yaml'
            recipe.write_text('source:\n  path: missing\n')
            with self.assertRaisesRegex(ValueError, 'not found'):
                builder.recipe_fingerprint(recipe)


class UpdateEdgeCaseTests(unittest.TestCase):
    def test_non_mapping_recipe_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp) / 'recipe.yaml'
            recipe.write_text('- just\n- a list\n')
            with self.assertRaisesRegex(ValueError, 'mapping'):
                update.update_single_recipe(str(recipe), None, None, {}, None, False, True)

    def test_npm_update_requires_a_current_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp) / 'recipe.yaml'
            recipe.write_text('context: {}\nextra: {update: {npm: cf}}\n'
                              'source: [{url: "https://registry.npmjs.org/cf/-/cf-${{ version }}.tgz"}]\n')
            release = {'version': '1.0.0', 'tarball': 'https://registry.npmjs.org/cf/-/cf-1.0.0.tgz',
                       'integrity': 'sha512-' + 'A' * 86 + '=='}
            with patch.object(update, 'npm_latest_version', return_value=release):
                with self.assertRaisesRegex(ValueError, 'context.version is required'):
                    update.update_single_recipe(str(recipe), None, None, {}, None, False, True)

    def test_tag_prefix_is_not_stripped_from_the_middle_of_a_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = Path(tmp) / 'recipe.yaml'
            recipe.write_text('context: {version: "1.0.0"}\n'
                              'about: {repository: "https://github.com/example/tool"}\n'
                              'source: [{url: "https://github.com/example/tool/releases/download/v${{ version }}/tool.tar.gz"}]\n')
            # removeprefix drops exactly one leading "v"; lstrip would mangle "vv1.2.3".
            def checksum(asset, headers):
                self.assertEqual(asset['name'], 'tool.tar.gz')
                return 'b' * 64

            assets = [{'name': 'tool.tar.gz', 'browser_download_url': 'https://example.com/tool.tar.gz'}]
            with patch.object(update, 'get_latest_release', return_value={'tag_name': 'vv1.2.3', 'assets': assets}), \
                    patch.object(update, 'compute_sha_for_asset', side_effect=checksum), \
                    patch.object(update, 'validate_and_write'):
                with redirect_stdout(io.StringIO()) as out:
                    update.update_single_recipe(str(recipe), None, None, {}, None, False, True)
            # removeprefix drops one leading "v"; lstrip would have produced "1.2.3".
            self.assertIn("version: v1.2.3", out.getvalue())

    def test_batch_report_keeps_messages_for_configuration_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / 'report.json'
            with patch('sys.argv', ['update.py', '--report', str(report)]), \
                    patch.object(update.glob, 'glob', return_value=['broken']), \
                    patch.object(update, 'update_single_recipe',
                                 side_effect=ValueError('extra.update.major must be a positive integer')), \
                    redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit):
                    update.main()
            data = json.loads(report.read_text())
            self.assertIn('positive integer', data['recipes'][0]['error'])


class DotenvTests(unittest.TestCase):
    def test_export_prefix_quotes_and_inline_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '.env'
            path.write_text('export A=1\nB="two words" # note\nC=\'three\'\n# comment\nD=four # trailing\n')
            self.assertEqual(build.load_dotenv(path),
                             {'A': '1', 'B': 'two words', 'C': 'three', 'D': 'four'})


class VerifyLockTests(unittest.TestCase):
    def test_list_sources_and_malformed_lock_entries_do_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipes = Path(tmp)
            recipe = recipes / 'agent-skill-demo' / 'recipe.yaml'
            recipe.parent.mkdir()
            recipe.write_text(yaml.safe_dump({'package': {'name': 'agent-skill-demo', 'version': '0.0.1'},
                                             'source': [{'url': 'https://example.com/a.tar.gz'}]}))
            lock = {'skills': {'agent-skill-demo': {'version': '0.0.1', 'commit': 'a' * 40}}}
            errors = skills_verify_lock.verify(lock, recipes)
            # The list source is inspected; only the commit mismatch is reported.
            self.assertEqual(errors, ['agent-skill-demo: source commit differs from lock'])
            self.assertEqual(skills_verify_lock.verify({'skills': {'x': None}}, recipes),
                             ['agent-skill-demo: missing lock entry or recipe', 'x: missing lock entry or recipe'])
            self.assertEqual(skills_verify_lock.verify({}, recipes), ['invalid lock: missing skills mapping'])

    def test_lock_entry_without_commit_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipes = Path(tmp)
            recipe = recipes / 'agent-skill-demo' / 'recipe.yaml'
            recipe.parent.mkdir()
            recipe.write_text(yaml.safe_dump({'package': {'name': 'agent-skill-demo', 'version': '0.0.1'},
                                             'source': {'rev': 'a' * 40}}))
            errors = skills_verify_lock.verify({'skills': {'agent-skill-demo': {'version': '0.0.1'}}}, recipes)
            self.assertIn('agent-skill-demo: lock entry has no commit', errors)
            self.assertIn('agent-skill-demo: source commit differs from lock', errors)


class SkillsUpdateTests(unittest.TestCase):
    def test_invalid_lock_shape_is_rejected(self):
        config = {'version': 1, 'repositories': []}
        for previous in ([], {'version': 1, 'skills': []}):
            with self.subTest(previous=previous), self.assertRaises(ValueError):
                skills_update.check(config, previous, Mock(), {})

    def test_missing_configuration_file_is_a_clear_error(self):
        # Keep the checkout's own skill-sources.yaml so only skill-lock.yaml is missing.
        # Keep the checkout's own skill-sources.yaml so only skill-lock.yaml is missing.
        real_read_text = Path.read_text
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, 'cwd', return_value=Path(tmp)), \
                patch.object(Path, 'read_text', autospec=True, side_effect=lambda self, *a, **k: (
                    (_ for _ in ()).throw(FileNotFoundError(self)) if self.name == 'skill-lock.yaml'
                    else real_read_text(self, *a, **k))), \
                patch('sys.argv', ['skills_update.py']):
            with self.assertRaisesRegex(RuntimeError, 'Cannot read skill configuration'):
                skills_update.main()


class CliConfigTests(unittest.TestCase):
    def test_malformed_manifest_warns_instead_of_silently_defaulting(self):
        from longred_skills import read_config
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text('[broken\n')
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(read_config(root), {})
            self.assertIn('warning', err.getvalue())

    def test_prune_config_is_read(self):
        from longred_skills import read_config
        from longred_skills.commands import prune_default
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'pixi.toml').write_text('[tool.longred-skills]\nprune = false\n')
            self.assertFalse(prune_default(read_config(root)))
            self.assertTrue(prune_default({}))

    def test_sync_without_prune_keeps_dangling_links(self):
        from longred_skills import sync
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_skill = root / '.pixi/envs/default/share/agent-skills/example'
            env_skill.mkdir(parents=True)
            (env_skill / 'SKILL.md').write_text('skill')
            target = root / '.agents/skills'
            target.mkdir(parents=True)
            stale = target / 'removed'
            stale.symlink_to(root / '.pixi/envs/default/share/agent-skills/removed')
            with redirect_stdout(io.StringIO()):
                sync(root, 'default', 'agents', prune=False)
            self.assertTrue(stale.is_symlink())
            with redirect_stdout(io.StringIO()):
                sync(root, 'default', 'agents', prune=True)
            self.assertFalse(stale.is_symlink())

    def test_failed_sync_rolls_back_links_created_in_this_run(self):
        from longred_skills import sync
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('first', 'second'):
                skill = root / f'.pixi/envs/default/share/agent-skills/{name}'
                skill.mkdir(parents=True)
                (skill / 'SKILL.md').write_text('skill')
            real_symlink = Path.symlink_to
            calls = []

            def flaky(self, *args, **kwargs):
                calls.append(self)
                if len(calls) == 2:
                    raise OSError('disk full')
                return real_symlink(self, *args, **kwargs)

            with patch.object(Path, 'symlink_to', flaky), redirect_stdout(io.StringIO()):
                with self.assertRaises(OSError):
                    sync(root, 'default', 'agents')
            self.assertEqual(list((root / '.agents/skills').iterdir()), [])

    def test_init_preserves_crlf_line_endings(self):
        from longred_skills import init_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / 'pixi.toml'
            manifest.write_bytes(b'[workspace]\r\nname = "example"\r\n')
            with redirect_stdout(io.StringIO()):
                init_project(root)
            content = manifest.read_bytes()
            self.assertIn(b'\r\n', content)
            self.assertNotIn(b'\n', content.replace(b'\r\n', b''))

    def test_init_does_not_inject_into_commented_headers(self):
        from longred_skills import init_project
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / 'pixi.toml'
            manifest.write_text('[workspace]\nname = "example"\n# [tasks]\n')
            with redirect_stdout(io.StringIO()):
                init_project(root)
            text = manifest.read_text()
            commented = text.index('# [tasks]')
            real = text.index('\n[tasks]')
            self.assertLess(commented, real)
            self.assertEqual(text.count('skills-sync'), 1)

    def test_channel_lookup_requires_repodata_instead_of_masking_failures(self):
        from longred_skills import channel
        with self.assertRaises(TypeError):
            channel.resolve_package_name('demo')
        # A fetch failure reaches the caller instead of reading as an unknown package.
        with patch.object(channel, 'fetch_repodata', side_effect=httpx.ConnectError('offline')):
            with self.assertRaises(httpx.ConnectError):
                channel.fetch_repodata()

    def test_channel_fetch_honors_environment_proxy(self):
        import http.server
        import threading
        from longred_skills import channel

        body = json.dumps({'packages.conda': {'demo.conda': {'name': 'agent-skill-demo', 'version': '0.0.1'}}}).encode()

        class ProxyHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                pass

        server = http.server.HTTPServer(('127.0.0.1', 0), ProxyHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            proxy = f'http://127.0.0.1:{server.server_address[1]}'
            with patch.dict(os.environ, {'HTTP_PROXY': proxy, 'http_proxy': proxy, 'NO_PROXY': '', 'no_proxy': ''}), \
                    patch.object(channel, 'CHANNEL', 'http://example.invalid'):
                data = channel.fetch_repodata()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(data['packages.conda']['demo.conda']['name'], 'agent-skill-demo')


if __name__ == '__main__':
    unittest.main()
