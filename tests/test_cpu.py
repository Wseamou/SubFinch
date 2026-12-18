import unittest
from unittest.mock import patch
import pipeline as p

class EncodingBudget(unittest.TestCase):
    def test_vm_sizes(self):
        for count, threads in [(1,1),(6,4),(8,6),(12,9),(16,12),(32,12)]:
            with self.subTest(count=count), patch.object(p.os,'sched_getaffinity',return_value=set(range(count)),create=True):
                self.assertEqual(p.encode_threads(),threads)

    def test_no_affinity(self):
        with patch.object(p.os,'sched_getaffinity',side_effect=OSError,create=True),patch.object(p.os,'cpu_count',return_value=8):
            self.assertEqual(p.encode_threads(),6)
