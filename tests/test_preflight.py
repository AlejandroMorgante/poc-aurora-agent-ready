import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


import preflight  # noqa: E402


class CatalogPreflightTest(unittest.TestCase):
    def run_preflight(self, registered, defaults):
        account = "000000000000"
        catalog = {
            "CreateDatabaseDefaultPermissions": defaults,
            "CreateTableDefaultPermissions": defaults,
        }
        region = (ROOT / "infra/region.txt").read_text().strip()
        arn = f"arn:aws:s3tables:{region}:{account}:bucket/{registered}"
        responses = [
            {"Account": account},
            {"Catalog": catalog},
            {"ResourceInfoList": [{"ResourceArn": arn}] if registered else []},
        ]
        with (
            patch.dict("os.environ", {"CHECK_NETWORK_SUBNETS": ""}),
            patch(
                "subprocess.check_output", return_value=json.dumps({"DataRules": []})
            ),
            patch("preflight.aws", side_effect=responses),
        ):
            preflight.main()

    def test_iam_and_lake_formation_modes(self):
        iam = [
            {
                "Principal": {"DataLakePrincipalIdentifier": "IAM_ALLOWED_PRINCIPALS"},
                "Permissions": ["ALL"],
            }
        ]
        self.run_preflight(False, iam)
        self.run_preflight("unrelated", iam)
        for registered, defaults in [
            (False, []),
            ("*", iam),
            ("aurora-agent-ready-raw", iam),
            ("aurora-agent-ready-analytics", iam),
        ]:
            with (
                self.subTest(registered=registered),
                self.assertRaisesRegex(SystemExit, "requires IAM"),
            ):
                self.run_preflight(registered, defaults)
