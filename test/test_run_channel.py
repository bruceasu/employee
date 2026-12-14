import hashlib
import asyncio
import json
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from aiw_worker.runs.run_channel import RunChannel, bind, encoded, local_read
from aiw_worker.runs.run_contract import RuntimeCapabilities


class RunChannelTest(unittest.TestCase):
    def view(self, phase="RUNNING", commands=None, ack=0):
        return {"protocol": "aiw.worker.loop.v1", "attemptId": "attempt", "revision": 1,
                "phase": phase, "acknowledgedSequence": ack, "commands": commands or []}

    def channel(self):
        client = SimpleNamespace(timeout=10, _post=Mock(return_value=self.view()))
        attempt = SimpleNamespace(check=Mock(), resource_uncertain=False, cancelled=threading.Event(),
                                  evidence=SimpleNamespace(observers=[]), cancel=Mock())
        broker = SimpleNamespace(client=client, attempt=attempt, base="/tasks/task", lease={"attemptId": "attempt"},
                                 task={"instructionRevision": 1})
        caps = RuntimeCapabilities("HOST", "HOST", "WORKER_PROJECTION", "TOOL", "NONE", "NONE", "TOOL",
                                   "BEST_EFFORT", "UNKNOWN", "BACKEND_TURN")
        with patch("aiw_worker.runs.run_channel.threading.Thread") as thread:
            thread.return_value.is_alive.return_value = False
            channel = RunChannel(broker, caps)
        self.addCleanup(channel.close)
        return channel

    def test_progress_warning_and_stop_use_safe_channel_metadata(self):
        from aiw_worker.runs.progress_monitor import ProgressMonitor
        channel = self.channel()
        channel.progress_events_supported = True
        evidence = SimpleNamespace(record=lambda event, **values: channel.observe(event, values))
        monitor = ProgressMonitor(evidence)
        def observe(call):
            return monitor.observe([
                {"type": "function_call", "call_id": str(call), "name": "read", "arguments": {"path": "private"}},
                {"type": "function_call_output", "call_id": str(call), "output": "private content"}])
        for call in range(6):
            observe(call)
        with self.assertRaisesRegex(RuntimeError, "MODEL_NO_PROGRESS"):
            observe(6)
        payloads = [event["payload"] for event in channel.queue]
        self.assertEqual(payloads, [
            {"status": "possible", "count": 3, "toolName": "read", "code": "REPEATED_READ_RESULT"},
            {"status": "failed", "count": 6, "toolName": "read", "code": "MODEL_NO_PROGRESS"}])
        self.assertNotIn("private", str(payloads))

    def test_pause_is_acknowledged_only_after_the_admitted_unit_finishes(self):
        channel = self.channel()
        channel.enter()
        command = {"status": "ACCEPTED", "action": "PAUSE", "sequence_no": 1}
        channel._accept(self.view("PAUSING", [command]))
        self.assertTrue(channel.paused)
        self.assertEqual(channel.pending_receipts, [{"sequence": 1, "status": "RECEIVED"}])
        command["status"] = "RECEIVED"
        channel._accept(self.view("PAUSING", [command]))
        self.assertEqual(channel.pending_receipts, [])
        channel.leave()
        channel._accept(self.view("PAUSING", [command]))
        self.assertEqual(channel.pending_receipts, [{"sequence": 1, "status": "APPLIED"}])

    def test_unknown_resource_never_reports_pause_applied(self):
        channel = self.channel()
        channel.attempt.resource_uncertain = True
        channel._accept(self.view("PAUSING", [{"status": "RECEIVED", "action": "PAUSE", "sequence_no": 1}]))
        self.assertEqual(channel.pending_receipts, [])

    def test_stale_control_closes_new_dispatch_without_resetting_the_deadline(self):
        channel = self.channel()
        channel.last_contact = time.monotonic() - 6
        channel.attempt.check.side_effect = [None, RuntimeError("ATTEMPT_CANCELLED")]
        with self.assertRaisesRegex(RuntimeError, "ATTEMPT_CANCELLED"):
            channel.enter()
        self.assertEqual(channel.active, 0)

    def test_metadata_keeps_order_and_digests_without_raw_inputs(self):
        channel = self.channel()
        channel.observe("context-component", {"bytes": 12, "digest": "a" * 64, "sourceKind": "messages",
                                               "path": "secret", "instruction": "private"})
        channel.observe("guard-start", {"tool": "READ", "operation": "OP-" + "b" * 32})
        self.assertEqual([item["sequence"] for item in channel.queue], [1, 2])
        self.assertNotIn("secret", encoded(channel.queue).decode())
        self.assertNotIn("private", encoded(channel.queue).decode())
        self.assertEqual(channel.queue[0]["payloadDigest"], hashlib.sha256(encoded(channel.queue[0]["payload"])).hexdigest())
        channel._accept(self.view(ack=1))
        self.assertEqual([item["sequence"] for item in channel.queue], [2])

    def test_workspace_lock_uses_plane_status_values(self):
        channel = self.channel()
        channel.observe("runtime-event", {"status": "preparing-workspace"})
        channel.observe("workspace-lock", {"status": "waiting", "code": "WORKSPACE_LOCK_BUSY", "path": "private"})
        channel.observe("workspace-lock", {"status": "acquired", "code": "WORKSPACE_LOCK_RECOVERED"})
        self.assertEqual([item["payload"] for item in channel.queue], [
            {"runtimeEvent": "preparing-workspace"},
            {"status": "pending", "code": "WORKSPACE_LOCK_BUSY"},
            {"status": "completed", "code": "WORKSPACE_LOCK_RECOVERED"}])

    def test_optional_worker_checklist_is_bounded_and_does_not_mark_workspace_progress(self):
        from agents.tool_context import ToolContext
        from aiw_worker.models.openai_api_runtime import _work_checklist_tool
        from aiw_worker.runs.progress_monitor import ProgressMonitor

        channel = self.channel()
        current = {"label": "Check output", "state": "current"}
        channel.observe("work-checklist", {"items": [current]})
        self.assertEqual(channel.queue, [])
        channel._accept({**self.view(), "workChecklistSupported": True})
        channel.attempt.run_channel = channel
        channel.attempt.evidence.record = Mock(side_effect=RuntimeError("EVIDENCE_FIELD_FORBIDDEN"))
        tool = _work_checklist_tool(channel.attempt)

        async def update(items):
            arguments = json.dumps({"items": items})
            context = ToolContext(context=None, tool_name=tool.name, tool_call_id="update", tool_arguments=arguments)
            return await tool.on_invoke_tool(context, arguments)

        asyncio.run(update([current]))
        asyncio.run(update([current]))
        self.assertIn("Invalid checklist", asyncio.run(update([current, {"label": "Other", "state": "current"}])))
        self.assertEqual(channel.attempt.work_checklist, [current])
        self.assertEqual(len(channel.queue), 1)
        self.assertEqual(channel.queue[0]["payload"], {"items": [current]})
        asyncio.run(update([]))
        self.assertEqual(channel.queue[-1]["payload"], {"items": []})

        monitor = ProgressMonitor(channel.attempt.evidence)
        monitor.observe([{"type": "function_call", "call_id": "update", "name": tool.name},
                         {"type": "function_call_output", "call_id": "update", "output": "recorded"}])
        self.assertFalse(monitor.may_have_changed)
        channel.attempt.evidence.record.assert_not_called()

    def test_seal_consumes_the_atomic_workbench_response(self):
        channel = self.channel()
        batch = {"phase": "RUNNING", "batchId": "boundary-1", "messages": [{"text": "follow up"}]}
        channel.client._post.side_effect = [self.view(), {"run": self.view(), "batch": batch}]
        self.assertEqual(channel.seal("boundary-1"), batch)
        paths = [call.args[0] for call in channel.client._post.call_args_list]
        self.assertEqual(paths[-2:], ["/tasks/task/execution-run/control", "/tasks/task/execution-run/seal"])

    def test_cancel_uses_the_existing_stop_reason_and_never_claims_quiescence(self):
        channel = self.channel()
        channel._accept(self.view("STOPPING", [{"status": "ACCEPTED", "action": "CANCEL", "sequence_no": 1}]))
        channel.attempt.cancel.assert_called_with("stop-requested")
        self.assertNotIn({"sequence": 1, "status": "APPLIED"}, channel.pending_receipts)

    def test_plain_native_task_does_not_gain_or_require_a_control_channel(self):
        attempt = SimpleNamespace(required_capabilities=frozenset())
        request = SimpleNamespace(attempt=attempt, broker=None)
        with patch.dict("os.environ", {"AIW_WORKER_LOOP_CONTROL": "true"}):
            bind(request, "codex-native")
        self.assertFalse(hasattr(attempt, "run_channel"))

    def test_task_requiring_loop_control_cannot_fall_back_to_native_execution(self):
        request = SimpleNamespace(attempt=SimpleNamespace(required_capabilities={"worker-loop-v1"}), broker=None)
        with patch.dict("os.environ", {"AIW_WORKER_LOOP_CONTROL": "true"}):
            with self.assertRaisesRegex(RuntimeError, "REQUIRES_GUARDED_TASK"):
                bind(request, "codex-native")

    def test_native_pause_waits_for_an_acknowledged_quiescence_event(self):
        channel = self.channel()
        channel.capabilities = RuntimeCapabilities("BACKEND", "BACKEND", "WORKER_PROJECTION", "TURN", "NONE", "NONE", "TURN", "BEST_EFFORT", "UNKNOWN", "BACKEND_TURN")
        command = {"status": "RECEIVED", "action": "PAUSE", "sequence_no": 1}
        channel._accept(self.view("PAUSING", [command]))
        self.assertEqual(channel.pending_receipts, [])
        channel.observe("execution-quiescent", {"complete": True, "count": 0})
        channel._accept(self.view("PAUSING", [command]))
        self.assertEqual(channel.pending_receipts, [])
        channel._accept(self.view("PAUSING", [command], ack=1))
        self.assertEqual(channel.pending_receipts, [{"sequence": 1, "status": "APPLIED"}])
        channel.observe("native-turn-started", {"status": "running"})
        channel._accept(self.view("PAUSING", [command], ack=1))
        self.assertEqual(channel.pending_receipts, [])


class LocalReadControlTest(unittest.TestCase):
    def test_local_source_read_waits_asynchronously_and_holds_the_same_activity_counter(self):
        fixture = RunChannelTest()
        channel = fixture.channel()
        self.addCleanup(fixture.doCleanups)
        channel.attempt.run_channel = channel
        channel.paused = True
        def read():
            self.assertEqual(channel.active, 1)
            return 'retained source'
        async def scenario():
            task = asyncio.create_task(local_read(channel.attempt, read))
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.assertEqual(channel.active, 0)
            channel.paused = False
            self.assertEqual(await asyncio.wait_for(task, 1), 'retained source')
            self.assertEqual(channel.active, 0)
        asyncio.run(scenario())

    def test_cancelled_waiting_source_read_never_leaks_admission_or_runs_the_read(self):
        fixture = RunChannelTest()
        channel = fixture.channel()
        self.addCleanup(fixture.doCleanups)
        channel.attempt.run_channel = channel
        channel.paused = True
        read = Mock()
        async def scenario():
            task = asyncio.create_task(local_read(channel.attempt, read))
            await asyncio.sleep(0)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertEqual(channel.active, 0)
            read.assert_not_called()
        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
