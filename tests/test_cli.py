import subprocess
import sys
import unittest


class ScrapeCliTest(unittest.TestCase):
    def test_scrape_help_contains_expected_flags(self):
        proc = subprocess.run(
            [sys.executable, "scripts/run_scrape.py", "--help"],
            capture_output=True, text=True,
        )
        out = proc.stdout
        for flag in ("--start", "--size", "--with-locations", "--workers", "--max-salary-pages", "--cs-only"):
            self.assertIn(flag, out)


class DiscoverCliTest(unittest.TestCase):
    def test_discover_help_contains_expected_flags(self):
        proc = subprocess.run(
            [sys.executable, "scripts/run_discover.py", "--help"],
            capture_output=True, text=True,
        )
        out = proc.stdout
        for flag in ("--max-pages", "--target", "--locations", "--no-locations"):
            self.assertIn(flag, out)


if __name__ == "__main__":
    unittest.main()
