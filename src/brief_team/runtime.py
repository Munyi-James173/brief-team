"""Run the workflow on ADK's Runner: start until the human pause, then resume with a decision."""
import json
from dataclasses import dataclass, field
from typing import Any, Callable

from google.adk import Workflow
from google.adk.runners import InMemoryRunner
from google.adk.utils._function_call_names import REQUEST_INPUT_FUNCTION_CALL_NAME
from google.adk.workflow.utils._workflow_hitl_utils import create_request_input_response
from google.genai import types

from .config import APP_NAME
from .schemas import TaskRequest

USER_ID = "founder"


@dataclass
class RunHandle:
    runner: InMemoryRunner
    session_id: str
    invocation_id: str | None = None
    interrupt_id: str | None = None
    approval_message: str | None = None
    events: list[Any] = field(default_factory=list)

    @property
    def paused(self) -> bool:
        return self.interrupt_id is not None

    async def state(self) -> dict:
        s = await self.runner.session_service.get_session(
            app_name=self.runner.app_name, user_id=USER_ID, session_id=self.session_id)
        return dict(s.state)


def _scan(handle: RunHandle, ev: Any, on_event: Callable | None) -> None:
    handle.events.append(ev)
    handle.invocation_id = ev.invocation_id or handle.invocation_id
    if ev.content and ev.content.parts:
        for part in ev.content.parts:
            fc = part.function_call
            if fc and fc.name == REQUEST_INPUT_FUNCTION_CALL_NAME:
                handle.interrupt_id = fc.id
                handle.approval_message = (fc.args or {}).get("message")
    if on_event:
        on_event(ev)


async def start(wf: Workflow, request: TaskRequest, on_event: Callable | None = None) -> RunHandle:
    runner = InMemoryRunner(node=wf, app_name=APP_NAME)
    session = await runner.session_service.create_session(app_name=APP_NAME, user_id=USER_ID)
    handle = RunHandle(runner=runner, session_id=session.id)
    msg = types.Content(role="user", parts=[types.Part(text=request.request)])
    async for ev in runner.run_async(
        user_id=USER_ID, session_id=session.id, new_message=msg,
        state_delta={"request": request.model_dump()},
    ):
        _scan(handle, ev, on_event)
    return handle


async def resume(handle: RunHandle, decision: str, on_event: Callable | None = None) -> RunHandle:
    """Answer the open human-approval request. Anything not 'approve' leaves nothing sent."""
    if not handle.paused:
        raise RuntimeError("run is not waiting for input")
    part = create_request_input_response(handle.interrupt_id, {"result": decision})
    handle.interrupt_id = None
    handle.approval_message = None
    async for ev in handle.runner.run_async(
        user_id=USER_ID, session_id=handle.session_id, invocation_id=handle.invocation_id,
        new_message=types.Content(role="user", parts=[part]),
    ):
        _scan(handle, ev, on_event)
    return handle


def node_outputs(handle: RunHandle) -> list[tuple[str, Any]]:
    """(node name, output) for every node that produced an output, in order."""
    out = []
    for ev in handle.events:
        if ev.output is not None:
            name = ev.node_info.path.split("/")[-1].split("@")[0]
            out.append((name, ev.output))
    return out


def short(x: Any, n: int = 400) -> str:
    s = json.dumps(x, ensure_ascii=False, default=str) if not isinstance(x, str) else x
    return s if len(s) <= n else s[:n] + " …"
