"""Oráculo independente e cobertura da campanha."""

from pathlib import Path
import tempfile
import unittest

from bancada.campaign import AVAILABLE, SQLiteOracle, configurations
from bancada.phj import ExperimentConfig, run_configurations


class CampaignTests(unittest.TestCase):
    def test_all_available_layouts_and_sqlite_oracle(self):
        self.assertEqual(len(AVAILABLE), 20)
        self.assertEqual(len(list(configurations())), 360)
        with tempfile.TemporaryDirectory() as directory:
            oracle = SQLiteOracle()
            configs = [ExperimentConfig(organization=organization,
                                        access_scenario=access,
                                        secondary_r=secondary_r, secondary_s=secondary_s,
                                        small_size=12, buffer_pages=5,
                                        memory_pages=3)
                       for organization, access, secondary_r, secondary_s in AVAILABLE]
            results = run_configurations(Path(directory) / 'small.csv', configs,
                                         oracle=oracle, verbose=False)
            self.assertEqual(oracle.validations, len(AVAILABLE))
            self.assertTrue(all(r.validation_status == 'ok' for r in results))
            self.assertEqual(len({(r.result_count, r.result_checksum)
                                  for r in results}), 1)


if __name__ == '__main__':
    unittest.main()
