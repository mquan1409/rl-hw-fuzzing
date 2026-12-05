import json
import tempfile
import unittest
from pathlib import Path

from seed_corpus import load, seal


class SeedTest(unittest.TestCase):
    def test_manifest_order_hashes_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inputs = [root / "x.hex", root / "y.hex"]
            for file, data in zip(inputs, (b"first\n", b"second\n")):
                file.write_bytes(data)
            corpus = root / "corpus"
            seal(corpus, inputs)
            self.assertEqual([path.read_bytes() for path in load(corpus)], [b"first\n", b"second\n"])
            manifest = json.loads((corpus / "seeds.json").read_text())
            self.assertEqual(manifest[0]["name"], "seed-0000.hex")
            (corpus / manifest[0]["name"]).write_bytes(b"changed\n")
            with self.assertRaisesRegex(ValueError, "hash"):
                load(corpus)


if __name__ == "__main__":
    unittest.main()
