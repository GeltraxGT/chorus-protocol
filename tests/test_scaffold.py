import os
import unittest


class ScaffoldTest(unittest.TestCase):
    def test_contract_present(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertTrue(os.path.exists(os.path.join(root, "CONTRACT.md")))
        self.assertTrue(os.path.exists(os.path.join(root, "LICENSE")))


if __name__ == "__main__":
    unittest.main()
