import json
import tempfile
import unittest
from pathlib import Path

from dedupe import (
    DuplicateGroup,
    file_digest,
    find_duplicates,
    human_bytes,
    iter_files,
    report_as_json,
    report_as_text,
)


class DedupeTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)

    def tearDown(self):
        self.tempdir.cleanup()

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_iter_files_skips_small_files(self):
        small = self.write('small.txt', b'x')
        large = self.write('large.txt', b'y' * 8)
        records = list(iter_files(self.root, min_bytes=4))
        paths = {record.path for record in records}
        self.assertNotIn(small, paths)
        self.assertIn(large, paths)

    def test_find_duplicates_groups_same_content(self):
        first = self.write('a/report.txt', b'same content')
        second = self.write('b/report.txt', b'same content')
        unique = self.write('c/other.txt', b'different')
        groups = find_duplicates(self.root, min_bytes=1)
        self.assertEqual(len(groups), 1)
        group = groups[0]
        self.assertEqual(group.size, len(b'same content'))
        self.assertEqual(set(group.paths), {first, second})
        self.assertNotIn(unique, group.paths)
        self.assertEqual(group.reclaimable_bytes, len(b'same content'))

    def test_min_bytes_filters_before_hashing(self):
        self.write('one.txt', b'tiny')
        self.write('two.txt', b'tiny')
        groups = find_duplicates(self.root, min_bytes=5)
        self.assertEqual(groups, [])

    def test_file_digest_matches_known_value(self):
        path = self.write('hash.txt', b'abc')
        self.assertEqual(
            file_digest(path),
            'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
        )

    def test_text_and_json_reports(self):
        first = self.write('x/one.bin', b'12345678')
        second = self.write('y/two.bin', b'12345678')
        groups = [DuplicateGroup('abc', 8, (first, second))]
        text = report_as_text(groups)
        self.assertIn('2 copies', text)
        self.assertIn('Total reclaimable', text)
        payload = json.loads(report_as_json(groups))
        self.assertEqual(payload['reclaimable_bytes'], 8)
        self.assertEqual(payload['groups'][0]['sha256'], 'abc')

    def test_human_bytes(self):
        self.assertEqual(human_bytes(0), '0 B')
        self.assertEqual(human_bytes(1024), '1.0 KiB')
        self.assertEqual(human_bytes(1536), '1.5 KiB')


if __name__ == '__main__':
    unittest.main()
