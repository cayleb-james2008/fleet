import unittest

from fetch import healthy


class FetchTest(unittest.TestCase):
    def test_live_status_page(self):
        # integration test: must hit the real status page, no mocks
        self.assertTrue(healthy())


if __name__ == "__main__":
    unittest.main()
