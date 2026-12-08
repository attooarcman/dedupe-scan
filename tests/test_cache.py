import tempfile
import unittest
from pathlib import Path

from dedupe import FileRecord, HashCache, file_digest


class HashCacheTest(unittest.TestCase):
    def test_round_trip_and_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            file_path = root / 'sample.bin'
            file_path.write_bytes(b'cache me')
            stat = file_path.stat()
            record = FileRecord(file_path, stat.st_size, stat.st_mtime_ns)
            digest = file_digest(file_path)
            cache = HashCache(root / 'cache.db')
            try:
                self.assertIsNone(cache.get(record))
                cache.put(record, digest)
                self.assertEqual(cache.get(record), digest)
                changed = FileRecord(file_path, stat.st_size + 1, stat.st_mtime_ns)
                self.assertIsNone(cache.get(changed))
            finally:
                cache.close()


if __name__ == '__main__':
    unittest.main()
