import importlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import demo  # noqa: E402
from data_api import Database  # noqa: E402


class IntegrationRulesTest(unittest.TestCase):
    def test_create_or_modify_only_when_needed(self):
        with patch.dict("os.environ", {"SOURCE": "cluster", "TARGET": "bucket"}):
            integration = importlib.import_module("integration")
        rules = json.loads((ROOT / "infra/data_rules.json").read_text())
        reordered_keys = [dict(reversed(rule.items())) for rule in rules]
        for current, expected in [
            (None, "create-integration"),
            (reordered_keys, None),
            (json.dumps(reordered_keys), None),
            (list(reversed(rules)), "modify-integration"),
        ]:
            with self.subTest(current=current):
                item = {
                    "IntegrationArn": "arn",
                    "SourceArn": "cluster",
                    "TargetArn": "bucket",
                    "Status": "active",
                    "DataRules": current,
                }
                cluster = {
                    "DBClusters": [
                        {
                            "DBClusterMembers": [
                                {
                                    "IsClusterWriter": True,
                                    "DBClusterParameterGroupStatus": "in-sync",
                                }
                            ]
                        }
                    ]
                }
                responses = [
                    cluster,
                    cluster,
                    {"Integrations": [item] if current is not None else []},
                ]
                if expected:
                    responses.append({})
                responses.append({"Integrations": [item]})
                with patch.object(integration, "aws", side_effect=responses) as cli:
                    integration.create()
                writes = [
                    call.args
                    for call in cli.call_args_list
                    if call.args[1] in {"create-integration", "modify-integration"}
                ]
                self.assertEqual(
                    [call[1] for call in writes], [expected] if expected else []
                )
                if expected:
                    self.assertEqual(json.loads(writes[0][-1]), rules)


class DemoTest(unittest.TestCase):
    def test_select_integration(self):
        item = {
            "SourceArn": "cluster",
            "TargetArn": "bucket",
            "Status": "active",
            "IntegrationArn": "arn:00000000-0000-0000-0000-000000000001",
        }
        ignored = [
            dict(item, SourceArn="other"),
            dict(item, Status="deleting"),
            dict(item, TargetArn="other"),
        ]
        config = Mock(cluster="cluster", raw="bucket")
        for matches in ([], [item], [item, item]):
            with (
                self.subTest(count=len(matches)),
                patch.object(demo, "settings", return_value=config),
                patch.object(
                    demo,
                    "aws",
                    side_effect=[{"Integrations": ignored + matches}, {"tables": []}],
                ),
            ):
                if len(matches) == 1:
                    self.assertFalse(demo.table_ready())
                else:
                    with self.assertRaisesRegex(
                        RuntimeError, f"from cluster to bucket, found {len(matches)}"
                    ):
                        demo.table_ready()

    def test_rollback_failure_preserves_statement_error(self):
        db = Database("cluster", "secret")
        original = RuntimeError("statement failed")
        with (
            patch(
                "data_api.aws",
                side_effect=[
                    {"transactionId": "test"},
                    original,
                    RuntimeError("expired"),
                ],
            ),
            patch("sys.stderr") as stderr,
        ):
            with self.assertRaises(RuntimeError) as error:
                db.transaction(["SELECT 1"])
        self.assertIs(error.exception, original)
        stderr.write.assert_any_call("Data API rollback failed: expired")
