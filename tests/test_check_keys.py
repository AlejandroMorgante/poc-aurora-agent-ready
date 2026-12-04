import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_keys import check_keys


class ExistingKeysTest(unittest.TestCase):
    @patch("check_keys.aws")
    def test_backing_key_is_described_by_id(self, aws):
        aws.side_effect = [
            {"Aliases": [{"AliasName": "alias/aws/rds", "TargetKeyId": "existing-id"}]},
            {
                "KeyMetadata": {
                    "KeyState": "Enabled",
                    "KeyUsage": "ENCRYPT_DECRYPT",
                    "KeySpec": "SYMMETRIC_DEFAULT",
                }
            },
        ]
        check_keys({"rds": None})
        aws.assert_called_with("kms", "describe-key", "--key-id", "existing-id")

    def test_missing_targets_are_read_only(self):
        for aliases in ([], [{"AliasName": "alias/aws/rds"}]):
            for allow_first_use in (False, True):
                with (
                    self.subTest(aliases=aliases, allow_first_use=allow_first_use),
                    patch("check_keys.aws", return_value={"Aliases": aliases}) as aws,
                ):
                    if allow_first_use:
                        check_keys({"rds": None})
                    else:
                        with self.assertRaisesRegex(SystemExit, "no backing key"):
                            check_keys({"rds": None}, allow_first_use=False)
                    aws.assert_called_once_with("kms", "list-aliases")
