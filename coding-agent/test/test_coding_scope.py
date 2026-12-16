import os
import unittest
from unittest.mock import patch
from aiw_worker.worker.process_worker import WorkerConfig
class CodingScopeTest(unittest.TestCase):
    def test_only_coding_related_roles_are_advertised(self):
        with patch.dict(os.environ, {"AIW_AGENT_RUNTIME":"codex-app-server","AIW_WORKER_SCOPE":"coding"}, clear=True), patch("aiw_worker.worker.process_worker.app_server_preflight"):
            c=WorkerConfig.from_env()
        self.assertIn("coding",c.capabilities)
        self.assertIn("workspace-work",c.capabilities)
        self.assertIn("requirement-analysis",c.capabilities)
        self.assertIn("solution-architecture",c.capabilities)
        self.assertIn("implementation-planning",c.capabilities)
        self.assertIn("verification",c.capabilities)
        self.assertNotIn("general-work",c.capabilities)
        self.assertNotIn("goal-discussion",c.capabilities)
    def test_default_is_coding(self):
        with patch.dict(os.environ,{"AIW_AGENT_RUNTIME":"codex-app-server"},clear=True),patch("aiw_worker.worker.process_worker.app_server_preflight"):
            c=WorkerConfig.from_env()
        self.assertNotIn("general-work",c.capabilities)
        self.assertEqual(c.scope,"coding")

    def test_explicit_workflow_mode_is_available(self):
        with patch.dict(os.environ,{"AIW_AGENT_RUNTIME":"codex-app-server","AIW_WORKER_SCOPE":"workflow"},clear=True),patch("aiw_worker.worker.process_worker.app_server_preflight"):
            c=WorkerConfig.from_env()
        self.assertIn("general-work",c.capabilities)
        self.assertEqual(c.scope,"workflow")

    def test_scope_is_frozen_into_native_fingerprint(self):
        from aiw_worker.runs.native_run import capabilities
        with patch.dict(os.environ, {"AIW_AGENT_RUNTIME": "codex-app-server"}, clear=True), patch("aiw_worker.worker.process_worker.app_server_preflight"):
            config = WorkerConfig.from_env()
            original = capabilities(config)
            os.environ["AIW_WORKER_SCOPE"] = "workflow"
            self.assertEqual(original, capabilities(config))
            workflow_config = WorkerConfig.from_env()
            self.assertNotEqual(original, capabilities(workflow_config))

    def test_factory_uses_registration_callback_without_replacing_client(self):
        import managed_worker
        from aiw_worker.worker import process_worker
        original_client = process_worker.ControlPlaneClient
        def main(on_registered):
            self.assertIs(process_worker.ControlPlaneClient, original_client)
            on_registered()
            return 0
        with patch.dict(os.environ, {"AIW_AGENT_RUNTIME": "codex-app-server"}, clear=True), patch.object(managed_worker, "status") as status, patch.object(process_worker, "main", side_effect=main):
            self.assertEqual(managed_worker.run(), 0)
        self.assertEqual([call.args for call in status.call_args_list], [("STARTING",), ("READY",), ("STOPPED",)])
        self.assertIs(process_worker.ControlPlaneClient, original_client)
