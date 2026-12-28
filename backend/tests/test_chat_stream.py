"""Exercise streaming without a model, a warehouse or a persistent database."""

import asyncio
import json
from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.api.V1.chat import chat_events, chat_service
from app.main import app
from app.repositories.conversation_repository import ConversationConflictError
from app.schemas.analytics import ChatRequest
from app.services.chat_service import ConversationNotFoundError

QUESTION = "Show repeat customers in 2011."
PATH = "/api/v1/chat/stream"
pytestmark = pytest.mark.asyncio


def read_events(body: str) -> list[tuple[str, dict]]:
    events = []
    for block in body.strip().split("\n\n"):
        if block.startswith(":"):
            continue
        name, data = block.splitlines()
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


@pytest.fixture
def warehouse():
    with (
        patch("app.query_engine.executor.get_connection") as connection,
        patch("app.services.chat_service.get_cached_response", return_value=None),
        patch("app.services.chat_service.store_cached_response"),
    ):
        db = connection.return_value.__enter__.return_value
        cursor = db.cursor.return_value
        cursor.__enter__.return_value = cursor
        cursor.description = [("repeat_customers",), ("matched_records",)]
        cursor.fetchmany.return_value = [(2717, 4219)]
        yield cursor


async def test_authenticated_stream_reports_only_workflow_stages_and_one_result(warehouse):
    key = uuid4().hex
    with patch("app.security.auth.get_settings") as settings:
        settings.return_value.API_KEY_USER_A = SecretStr(key)
        settings.return_value.API_KEY_USER_B = None
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.post(PATH, json={"question": QUESTION})).status_code == 401
            client.headers["X-API-Key"] = key
            assert (await client.post(PATH, json={"question": ""})).status_code == 422
            unscoped = {"question": QUESTION, "client_request_id": str(uuid4())}
            assert (await client.post(PATH, json=unscoped)).status_code == 422
            response = await client.post(PATH, json={"question": QUESTION})
            plain = await client.post("/api/v1/chat", json={"question": QUESTION})

    assert response.status_code == plain.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["x-request-id"]
    events = read_events(response.text)
    assert events[:-1] == [
        ("progress", {"stage": stage})
        for stage in ("context", "routing", "planning", "validating", "querying", "composing")
    ]
    name, result = events[-1]
    assert name == "result"
    assert result["analytics"]["rows"] == plain.json()["analytics"]["rows"]
    assert result["answer"] == plain.json()["answer"]
    assert result["message_id"] is None
    assert result["client_request_id"] is None
    assert warehouse.execute.call_count == 2


@pytest.mark.parametrize(
    "error,status,code",
    [
        (ConversationNotFoundError("private"), 404, "CONVERSATION_NOT_FOUND"),
        (ConversationConflictError("private"), 409, "CONVERSATION_CONFLICT"),
        (RuntimeError("private"), 500, "CHAT_FAILED"),
    ],
)
async def test_errors_are_terminal_and_redacted(error, status, code):
    with patch.object(chat_service, "chat", side_effect=error) as handler:
        request = ChatRequest(question=QUESTION)
        body = "".join([chunk async for chunk in chat_events(request, "owner")])
        handler.assert_called_once_with(request, owner_id="owner")
    assert "private" not in body
    assert read_events(body) == [("error", {"status": status, "code": code})]


async def test_saved_reply_contains_the_real_id_after_the_save(warehouse):
    conversation_id, message_id = uuid4(), uuid4()
    request = ChatRequest(question=QUESTION, conversation_id=conversation_id)
    with (
        patch("app.services.chat_service.get_session_factory"),
        patch("app.services.chat_service.get_conversation"),
        patch("app.services.chat_service.get_conversation_messages", return_value=[]),
        patch("app.services.chat_service.get_latest_query_plan", return_value=None),
        patch(
            "app.services.chat_service.save_exchange", return_value=(Mock(), Mock(id=message_id))
        ) as save,
    ):
        body = "".join([chunk async for chunk in chat_events(request, "owner")])
    assert save.call_args.kwargs["owner_id"] == "owner"
    events = read_events(body)
    assert events[-2] == ("progress", {"stage": "saving"})
    assert events[-1][1]["message_id"] == str(message_id)
    assert events[-1][1]["conversation_id"] == str(conversation_id)


async def test_completed_retry_replays_without_querying_or_saving_twice(warehouse):
    request = ChatRequest(question=QUESTION, conversation_id=uuid4(), client_request_id=uuid4())
    message_id = uuid4()
    with (
        patch("app.services.chat_service.get_session_factory") as factory,
        patch("app.services.chat_service.get_conversation") as lock,
        patch("app.services.chat_service.get_conversation_messages", return_value=[]) as history,
        patch("app.services.chat_service.get_latest_query_plan", return_value=None),
        patch(
            "app.services.chat_service.save_exchange", return_value=(Mock(), Mock(id=message_id))
        ) as save,
    ):
        session = factory.return_value.return_value.__enter__.return_value
        session.scalar.return_value = None
        first = "".join([chunk async for chunk in chat_events(request, "owner")])
        result = read_events(first)[-1]
        payload = save.call_args.kwargs["response_payload"]
        assert payload["client_request_id"] == str(request.client_request_id)
        session.scalar.return_value = {**payload, "message_id": str(message_id)}

        replay = "".join([chunk async for chunk in chat_events(request, "owner")])
        assert read_events(replay) == [("progress", {"stage": "context"}), result]
        lock.assert_called_with(
            session=session, conversation_id=request.conversation_id, owner_id="owner", lock=True
        )

        changed = request.model_copy(update={"question": "What about 2010?"})
        with pytest.raises(ConversationConflictError):
            chat_service.chat(changed, owner_id="owner")

    history.assert_called_once()
    warehouse.execute.assert_called_once()
    save.assert_called_once()


async def test_disconnect_cancels_running_cursor_before_fetch_or_save(warehouse):
    started, cancelled, closed = Event(), Event(), Event()

    def execute(*args, **kwargs):
        started.set()
        assert cancelled.wait(5), "active cursor never received cancellation"

    warehouse.execute.side_effect = execute
    warehouse.cancel.side_effect = cancelled.set
    warehouse.__exit__.side_effect = lambda *_: closed.set()
    request = ChatRequest(question=QUESTION, conversation_id=uuid4())
    with (
        patch("app.services.chat_service.get_session_factory"),
        patch("app.services.chat_service.get_conversation"),
        patch("app.services.chat_service.get_conversation_messages", return_value=[]),
        patch("app.services.chat_service.get_latest_query_plan", return_value=None),
        patch("app.services.chat_service.save_exchange") as save,
    ):
        events = chat_events(request, "owner")
        async with asyncio.timeout(8):
            async for frame in events:
                if read_events(frame)[0] == ("progress", {"stage": "querying"}):
                    break
            assert await asyncio.to_thread(started.wait, 2)
            await events.aclose()
            assert await asyncio.to_thread(closed.wait, 3)
            assert cancelled.is_set()
            warehouse.cancel.assert_called_once()
            warehouse.fetchmany.assert_not_called()
            save.assert_not_called()
