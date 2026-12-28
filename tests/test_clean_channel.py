import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

from scripts import clean_channel


def variant(name, version, subdir='linux-64', build=None, size=100,
            created='2026-12-01T00:00:00+00:00'):
    build = build or f'h{subdir.replace("-", "")}_0'
    return {
        'name': name,
        'version': version,
        'platform': subdir,
        'filename': f'{name}-{version}-{build}.conda',
        'size': size,
        'createdAt': created,
    }


class CleanChannelTests(unittest.TestCase):
    def test_keep_per_name_keeps_all_platforms_of_newest_versions(self):
        rows = [
            variant('tool', '1.0.0', 'linux-64'), variant('tool', '1.0.0', 'win-64'),
            variant('tool', '2.0.0', 'linux-64'), variant('tool', '2.0.0', 'win-64'),
            variant('tool', '2.1.0rc.1', 'linux-64'),
            variant('other', '1.0', 'noarch'),
        ]
        stale = clean_channel.select_stale(rows, set(), 2, None, None)
        self.assertEqual([(r['platform'], r['filename']) for r in stale],
                         [('linux-64', 'tool-1.0.0-hlinux64_0.conda'),
                          ('win-64', 'tool-1.0.0-hwin64_0.conda')])

    def test_older_than_can_be_restricted_to_one_platform(self):
        old = '2026-01-01T00:00:00+00:00'
        rows = [
            variant('tool', '1.0', 'linux-64', created=old),
            variant('tool', '1.0', 'win-64', created=old),
            variant('tool', '2.0', 'linux-64'),
        ]
        cutoff = datetime(2026, 6, 1, tzinfo=timezone.utc)
        stale = clean_channel.select_stale(rows, set(), None, cutoff, 'linux-64')
        self.assertEqual([(r['platform'], r['filename']) for r in stale],
                         [('linux-64', 'tool-1.0-hlinux64_0.conda')])

    def test_removed_names_ignore_platform_filter_and_honor_protect(self):
        rows = [variant('retired', '1.0', 'linux-64'), variant('retired', '1.0', 'noarch'),
                variant('keep', '1.0', 'linux-64')]
        stale = clean_channel.select_stale(rows, {'retired'}, None, None, 'win-64',
                                           {'retired-1.0-hlinux64_0.conda'})
        self.assertEqual([(r['platform'], r['filename']) for r in stale],
                         [('noarch', 'retired-1.0-hnoarch_0.conda')])

    def test_fetch_variants_pages_packages_and_variants(self):
        page0 = {'totalCount': 1, 'pages': 2, 'page': [
            {'name': 'tool', 'totalSize': 200, 'variants': {
                'totalCount': 2, 'pages': 2, 'page': [variant('tool', '1.0')]}},
        ]}
        page1 = {'totalCount': 1, 'pages': 2, 'page': [
            {'name': 'other', 'totalSize': 100, 'variants': {
                'totalCount': 1, 'pages': 1, 'page': [variant('other', '1.0', 'noarch')]}},
        ]}
        responses = [
            {'channel': {'size': 300, 'packages': page0}},
            {'package': {'variants': {'page': [variant('tool', '2.0')]}}},
            {'channel': {'size': 300, 'packages': page1}},
        ]
        with patch.object(clean_channel, '_graphql', side_effect=responses) as graphql:
            rows, size = clean_channel.fetch_variants('longred-forge')
        self.assertEqual(size, 300)
        self.assertEqual([r['filename'] for r in rows],
                         ['tool-1.0-hlinux64_0.conda', 'tool-2.0-hlinux64_0.conda',
                          'other-1.0-hnoarch_0.conda'])
        self.assertEqual(graphql.call_count, 3)

    def test_delete_variants_encodes_channel_path_and_reports_failures(self):
        client = Mock()
        response = Mock()
        error_response = Mock(status_code=403)
        response.raise_for_status.side_effect = [None, httpx.HTTPStatusError(
            '403', request=Mock(), response=error_response)]
        client.delete.return_value = response
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        entries = [variant('tool', '1.0', 'osx-64'), variant('tool', '1.0', 'linux-64')]
        with patch.object(clean_channel.httpx, 'Client', return_value=client):
            deleted, failures = clean_channel.delete_variants(entries, 'acme/forge', 'token')
        self.assertEqual(deleted, 1)
        self.assertEqual(len(failures), 1)
        self.assertIn('acme%2Fforge/osx-64', client.delete.call_args_list[0].args[0])

    def test_main_dry_run_never_requires_token(self):
        rows = [variant('retired', '1.0')]
        with patch.object(clean_channel, 'fetch_variants', return_value=(rows, 100)), \
             patch.object(clean_channel, 'delete_variants') as delete:
            self.assertEqual(clean_channel.main(['--remove-name', 'retired', '--json']), 0)
        delete.assert_not_called()

    def test_main_delete_requires_token(self):
        with patch.object(clean_channel, 'load_dotenv', return_value={}), \
             patch.object(clean_channel.os, 'environ', {}), \
             patch.object(clean_channel, 'fetch_variants', return_value=([], 0)):
            with self.assertRaises(SystemExit):
                clean_channel.main(['--remove-name', 'retired', '--delete'])

    def test_removed_names_file_and_json_plan(self):
        import io
        from contextlib import redirect_stdout
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            names_file = Path(tmp) / 'retired.txt'
            names_file.write_text('# comment\nretired  # inline\n\n')
            rows = [variant('retired', '1.0'), variant('active', '1.0')]
            out = io.StringIO()
            with patch.object(clean_channel, 'fetch_variants', return_value=(rows, 200)), \
                 redirect_stdout(out):
                self.assertEqual(clean_channel.main([
                    '--remove-names-file', str(names_file), '--json']), 0)
            plan = json.loads(out.getvalue())
            self.assertEqual(plan['delete_count'], 1)
            self.assertEqual(plan['variants'][0]['name'], 'retired')
            self.assertEqual(plan['delete_bytes'], 100)


if __name__ == '__main__':
    unittest.main()
