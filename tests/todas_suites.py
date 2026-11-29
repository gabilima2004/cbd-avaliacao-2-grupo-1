"""Todas as suítes atuais, incluindo a B+ primária fora da pasta tests."""
import unittest


def main():
    loader = unittest.TestLoader()
    suite = unittest.TestSuite([
        loader.discover('tests', top_level_dir='.'),
        loader.loadTestsFromName('arvore_b.tests.test_bplustree'),
    ])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())


if __name__ == '__main__':
    main()
