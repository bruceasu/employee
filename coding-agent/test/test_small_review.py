"""Fault-path regressions for the second Small Software review."""
import importlib.util
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, MagicMock, patch

from aiw_worker.tools.execution_guard import GuardBroker, PROTOCOL
from aiw_worker.worker.process_worker import ControlPlaneClient, LeaseHeartbeat, ProtocolError


class LeaseTest(unittest.TestCase):
    def test_network_and_json_errors_have_protocol_codes(self):
        client = ControlPlaneClient.__new__(ControlPlaneClient)
        client.base = "http://localhost"
        client.token = client.model_proof = None
        client.timeout = 1
        client.http = Mock()
        with patch("aiw_worker.worker.process_worker.current_attempt", return_value=None):
            client.http.open.side_effect = TimeoutError("timed out")
            with self.assertRaisesRegex(ProtocolError, "RESPONSE_UNKNOWN"):
                client._post("/heartbeat", {})
            client.http.open.side_effect = None
            response = MagicMock()
            response.__enter__.return_value = response
            response.status = 200
            response.read.return_value = b"{invalid json"
            client.http.open.return_value = response
            with self.assertRaisesRegex(ProtocolError, "RESPONSE_INVALID"):
                client._post("/heartbeat", {})
            response.status = 204
            self.assertEqual(client._post("/heartbeat", {}), {})
            self.assertIsNone(client._post("/claim", {}, allow_no_content=True))

    def heartbeat(self):
        client, attempt, handle = Mock(), Mock(), Mock()
        client.timeout = 1
        heartbeat = LeaseHeartbeat(client, {"taskId": "task"}, "worker", 0.5, attempt)
        heartbeat.active_turn.set(handle)
        return heartbeat, client, attempt, handle

    def test_failed_heartbeat_cannot_resume_same_lease(self):
        for error in (TimeoutError(), ValueError(), ProtocolError(409, "REJECTED")):
            with self.subTest(error=type(error).__name__):
                hb, client, attempt, handle = self.heartbeat()
                client.task_heartbeat.side_effect = error
                self.assertFalse(hb._heartbeat())
                self.assertTrue(hb.ownership_lost.is_set())
                attempt.cancel.assert_called_once_with("lease-lost")
                handle.interrupt.assert_called_once()
                client.task_heartbeat.side_effect = None
                client.task_heartbeat.return_value = {}
                new_handle = Mock()
                hb.set_session("new", new_handle)
                client.task_heartbeat.assert_called_once()
                new_handle.interrupt.assert_called_once()

    def test_invalid_heartbeat_body_fails_closed(self):
        hb, client, attempt, _ = self.heartbeat()
        client.task_heartbeat.return_value = []
        self.assertFalse(hb._heartbeat())
        self.assertTrue(hb.ownership_lost.is_set())
        attempt.cancel.assert_called_once_with("lease-lost")

    def test_background_heartbeat_exits_on_unexpected_transport_error(self):
        hb, client, attempt, _ = self.heartbeat()
        hb.interval = 0.001
        cancelled = threading.Event()
        attempt.cancel.side_effect = lambda reason: cancelled.set()
        client.task_heartbeat.side_effect = TimeoutError()
        hb.start()
        try:
            self.assertTrue(cancelled.wait(2))
            self.assertTrue(hb.ownership_lost.is_set())
        finally:
            hb.close()
        self.assertFalse(hb.thread.is_alive())

    def test_valid_heartbeat_and_stop_requested(self):
        hb, client, attempt, handle = self.heartbeat()
        client.task_heartbeat.return_value = {}
        self.assertTrue(hb._heartbeat())
        attempt.cancel.assert_not_called()
        client.task_heartbeat.return_value = {"stopRequested": True}
        self.assertTrue(hb._heartbeat())
        self.assertFalse(hb.ownership_lost.is_set())
        attempt.cancel.assert_called_once_with("stop-requested")
        handle.interrupt.assert_called_once()


class GuardTest(unittest.TestCase):
    def test_explicit_repository_must_match_frozen_context(self):
        frozen = {"instruction": "Work", "instructionRevision": 1, "repositoryRef": "repo-a"}
        client = Mock()
        client._post.return_value = {"protocol": PROTOCOL, "snapshot": {"task": frozen, "inputs": []}}
        task = {"taskId": "t", "attemptId": "a", "leaseToken": "token", "instruction": "Work",
                "instructionRevision": 1, "workspace": {"repositoryRef": "repo-b"}}
        with self.assertRaisesRegex(RuntimeError, "FIXED_TASK_CONTEXT_CHANGED"):
            GuardBroker(client, task, "worker", Mock())
        # Mismatched snapshots must not rewrite input manifests.
        self.assertNotIn("inputs", task)
        for workspace in ({"repositoryRef": "repo-a"}, None):
            task["workspace"] = workspace
            broker = GuardBroker(client, task, "worker", Mock())
            self.assertEqual(broker.repository, "repo-a")

    def test_command_lookup_enforces_exact_original_and_current_policy(self):
        broker = GuardBroker.__new__(GuardBroker)
        command = {"id": "test", "argv": ["python", "-m", "unittest"]}
        broker.context = {"originalPolicy": {"commands": [command]}, "currentPolicy": {"commands": [dict(command)]}}
        broker.commands_run = []
        broker.root, broker.attempt = None, Mock()
        self.assertEqual(broker._configured_command("test"), command)
        with patch("aiw_worker.tools.guarded_command.run_command", return_value={"exitCode": 0}) as run:
            self.assertEqual(broker._execute("run_command", {"commandId": "test"}), {"exitCode": 0})
            run.assert_called_once_with(None, command, broker.attempt)
            broker.context["currentPolicy"]["commands"] = [{**command, "argv": ["other"]}]
            with self.assertRaisesRegex(RuntimeError, "GUARD_COMMAND_DENIED"):
                broker._requires_approval("COMMAND", "test", {"commandId": "test"})
            with self.assertRaisesRegex(RuntimeError, "GUARD_COMMAND_DENIED"):
                broker._execute("run_command", {"commandId": "test"})
            run.assert_called_once()
        self.assertEqual(len(broker.commands_run), 1)
        self.assertEqual(broker.commands_run[0]["exitCode"], 0)


@unittest.skipUnless(importlib.util.find_spec("agents") and importlib.util.find_spec("openai"), "SDK dependencies unavailable")
class ApiLifecycleTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from aiw_worker.models.openai_api_runtime import ApiRuntimeConfig, OpenAIApiRuntime, ToolContext
        config = ApiRuntimeConfig("fake-key", None, "test-model", "", 1000, 5, 1048576, 24000, 1000)
        self.runtime = OpenAIApiRuntime(config)
        self.request = SimpleNamespace(attempt=Mock(), reference_materials=(), model_images=(),
            model_only=False, broker=None, credential_provider=None, model="test-model", reasoning_effort="",
            service_tier=None, profile=SimpleNamespace(primary_skill="coder", writable=True), instruction="Test")
        self.request.attempt.handoff_reports = ()
        self.request.attempt.text_workspace = False
        self.request.attempt.shared_tools = ()
        self.request.attempt.evidence.identity = {"attemptId": "test-attempt"}
        self.request.attempt.workflow_inputs = None
        self.context = ToolContext(self.request, 24000, 1000)
        self.client = SimpleNamespace(close=AsyncMock())
        self.model = SimpleNamespace(close=AsyncMock())

    async def test_setup_failure_closes_model_client_and_sources(self):
        with (patch("aiw_worker.runs.run_channel.bind"),
              patch("openai.DefaultAsyncHttpxClient"),
              patch("openai.AsyncOpenAI", return_value=self.client),
              patch("agents.OpenAIProvider") as provider,
              patch("aiw_worker.models.openai_api_runtime._create_tools", side_effect=RuntimeError("TOOLS_FAILED"))):
            provider.return_value.get_model.return_value = self.model
            with self.assertRaisesRegex(RuntimeError, "TOOLS_FAILED"):
                await self.runtime._run(self.request, self.context, Mock())
        self.model.close.assert_awaited_once()
        self.client.close.assert_awaited_once()
        self.assertTrue(self.request.attempt.context_sources.closed)

    async def test_oauth_does_not_construct_unused_api_client(self):
        self.request.credential_provider = Mock()
        with (patch("aiw_worker.runs.run_channel.bind"),
              patch("openai.AsyncOpenAI") as client,
              patch("aiw_worker.models.chatgpt_responses_runtime.sdk_model", return_value=self.model),
              patch("aiw_worker.models.openai_api_runtime._create_tools", side_effect=RuntimeError("TOOLS_FAILED"))):
            with self.assertRaisesRegex(RuntimeError, "TOOLS_FAILED"):
                await self.runtime._run(self.request, self.context, Mock())
        client.assert_not_called()
        self.model.close.assert_awaited_once()

    async def test_history_summary_never_accepts_tool_calls(self):
        from aiw_worker.models.openai_api_runtime import _GuardedModel
        self.model.get_response = AsyncMock(return_value={"output": [{"type": "function_call", "name": "read", "call_id": "a", "arguments": "{}"}]})
        guarded = _GuardedModel(self.model, self.request, self.runtime.config, self.context, {"read": {}})
        guarded._summary_tracing = None
        guarded._request_check = Mock()
        guarded._begin = Mock(return_value="operation")
        guarded._usage_begin = Mock(return_value=None)
        guarded._usage_end = Mock()
        guarded._finish = Mock()
        guarded._settle_failed_request = Mock()
        with self.assertRaisesRegex(RuntimeError, "MODEL_FINAL_REPORT_TOOL_CALL"):
            await guarded._summarize("history", "source")
        guarded._finish.assert_not_called()
        self.assertEqual(guarded._settle_failed_request.call_args.args[0], "operation")

    async def test_refusal_is_not_overwritten_by_later_message_or_tool_call(self):
        self.request.model_only = True
        output = [{"type": "message", "content": [{"type": "refusal", "refusal": "No"}]},
                  {"type": "message", "content": [{"type": "output_text", "text": "PASS"}]},
                  {"type": "function_call", "name": "read", "call_id": "a", "arguments": "{}"}]
        with (patch("aiw_worker.runs.run_channel.bind"),
              patch("openai.DefaultAsyncHttpxClient"),
              patch("openai.AsyncOpenAI", return_value=self.client),
              patch("agents.OpenAIProvider") as provider,
              patch("aiw_worker.models.openai_api_runtime._model_turn", AsyncMock(return_value=output)),
              patch("aiw_worker.models.openai_api_runtime._tool_batch", AsyncMock()) as batch):
            provider.return_value.get_model.return_value = self.model
            with self.assertRaisesRegex(RuntimeError, "MODEL_REFUSAL"):
                await self.runtime._run(self.request, self.context, Mock())
        batch.assert_not_called()
        self.client.close.assert_awaited_once()
        self.request.attempt.remove_cancel_callback.assert_called_once()


if __name__ == "__main__":
    unittest.main()
