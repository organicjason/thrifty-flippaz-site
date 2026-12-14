import unittest
from ci_failure import excerpt


class OpsScripts(unittest.TestCase):
    def test_excerpt_keeps_only_errors_with_context(self):
        log = '\n'.join(['2026-12-14T21:00:00.1Z noise %d' % i for i in range(50)] +
                        ['2026-12-14T21:00:01.1Z Joint review unresolved.', "{'Codex': 'pending', 'Claude': 'support'}",
                         '2026-12-14T21:00:02.1Z ##[error]Process completed with exit code 1.'] +
                        ['noise tail %d' % i for i in range(50)])
        out = excerpt(log, context=1)
        self.assertIn('Joint review unresolved.', out)
        self.assertIn('##[error]Process completed with exit code 1.', out)
        self.assertLess(len(out), 10)
        self.assertFalse(any(l.startswith('2026-') for l in out))

    def test_clean_log(self):
        self.assertEqual(excerpt('all good\nfine'), ['(no error lines found)'])


if __name__ == '__main__':
    unittest.main()
