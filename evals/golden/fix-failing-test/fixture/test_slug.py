import unittest

from slug import slugify


class SlugTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_runs_of_symbols(self):
        self.assertEqual(slugify("  Fleet -- Harness!! "), "fleet-harness")


if __name__ == "__main__":
    unittest.main()
