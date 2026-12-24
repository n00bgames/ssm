"""Native/reference protocol and integration tests."""
import os
import unittest
from unittest.mock import patch
import seed_native

class NativeTests(unittest.TestCase):
    def test_reference_mode_or_native_selection(self):
        # Explicit nonexistent path must never quietly use Python.
        with patch.dict(os.environ, {"SEED_CORE_BIN": "/does/not/exist/seed-core"}):
            with self.assertRaises(RuntimeError):
                seed_native.native_path()

    def test_encoding_canonical_zero_and_control_characters(self):
        self.assertEqual(seed_native.encode((-0.0, "A\tB\nC")), seed_native.encode((0.0, "A\tB\nC")))
        self.assertNotIn("\n", seed_native.encode(("line\nbreak",)))

    def test_worker_protocol_with_mock(self):
        with patch("seed_native.native_path", return_value="/example/seed-core"), patch("seed_native.subprocess.run") as run:
            run.return_value.returncode=0
            run.return_value.stdout="0\t1\t2\n"
            self.assertEqual(seed_native.compare_overlap([(10,"x")],[(10,"y"),(10,"y")],10),(0,1,2))
            call=run.call_args
            self.assertEqual(call.args[0],["/example/seed-core","overlap","10"])
            self.assertIn('A\t10\t[10,"x"]',call.kwargs["input"])
            self.assertFalse(call.kwargs["shell"])

    def test_real_native_overlap_when_available(self):
        if seed_native.native_path() is None:
            self.skipTest("Rust binary not built in this environment")
        self.assertEqual(seed_native.compare_overlap([(9,1),(10,2),(10,2)],[(9,3),(10,2),(10,2),(10,4)],10),(2,1,2))
        self.assertEqual(seed_native.compare_overlap([(10,2),(10,2)],[(10,2),(10,2)],10),(0,0,0))

if __name__=="__main__":
    unittest.main()
