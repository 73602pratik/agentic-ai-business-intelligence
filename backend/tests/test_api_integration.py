"""Integration tests for the running FastAPI backend."""

import os
from decimal import Decimal
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.V1.health import readiness_check
from app.database.connection import get_engine
from app.database.models import Conversation, Message
from app.database.session import get_session_factory
from app.repositories.conversation_repository import save_exchange

BASE_URL = os.getenv(
    "BI_TEST_BASE_URL",
    "http://127.0.0.1:8000",
).rstrip("/")

pytestmark = pytest.mark.skipif(
    os.getenv("BI_RUN_INTEGRATION") != "1",
    reason="Integration tests must be explicitly enabled.",
)


@pytest.fixture
def client():
    """Create an authenticated HTTP client."""

    api_key = os.getenv("BI_TEST_API_KEY")

    if not api_key:
        pytest.fail("BI_TEST_API_KEY is required.")

    with httpx.Client(
        base_url=BASE_URL,
        headers={
            "X-API-Key": api_key,
        },
        timeout=120.0,
    ) as http_client:

        yield http_client


def create_test_conversation(client):
    """Create a dedicated conversation for testing."""

    response = client.post(
        "/api/v1/conversations",
        json={
            "title": f"Integration test {uuid4()}"
        },
    )

    assert response.status_code in (200, 201)

    payload = response.json()

    assert "id" in payload

    return str(payload["id"])


def get_messages(client, conversation_id):
    """Retrieve messages from a test conversation."""

    response = client.get(
        f"/api/v1/conversations/{conversation_id}/messages"
    )

    assert response.status_code == 200

    payload = response.json()

    if isinstance(payload, list):
        return payload

    assert isinstance(payload, dict)
    assert "messages" in payload

    return payload["messages"]


def test_api_contract(client):
    """Verify required API endpoints are registered."""

    response = client.get("/openapi.json")

    assert response.status_code == 200

    specification = response.json()

    paths = specification["paths"]

    assert "post" in paths["/api/v1/chat"]

    assert "post" in paths["/api/v1/conversations"]

    assert "get" in paths[
        "/api/v1/conversations/{conversation_id}/messages"
    ]
    assert "put" in paths[
        "/api/v1/conversations/{conversation_id}/messages/{message_id}/feedback"
    ]


def test_authenticated_metric_catalog(client):
    response = client.get("/api/v1/analytics/metrics")

    assert response.status_code == 200
    assert any(metric["metric_id"] == "net_revenue" for metric in response.json())


def test_postgresql_connection():
    """Verify an actual PostgreSQL connection."""

    engine = get_engine()

    with engine.connect() as connection:

        result = connection.execute(
            text("SELECT 1")
        ).scalar_one()

        assert result == 1


def test_public_health_probes():
    with httpx.Client(base_url=BASE_URL, timeout=10) as public:
        for path, status in (("/health", "healthy"), ("/health/ready", "ready")):
            response = public.get("/api/v1" + path)
            assert response.status_code == 200
            assert response.json()["status"] == status
            assert response.headers["X-Request-ID"]
            assert float(response.headers["X-Response-Time-MS"]) >= 0


@pytest.mark.parametrize("failure", ["configuration", "schema"])
def test_readiness_failure_is_generic(failure):
    with patch("app.api.V1.health.get_engine") as engine:
        if failure == "configuration":
            engine.side_effect = ValueError("private configuration")
        else:
            connection = engine.return_value.connect.return_value.__enter__.return_value
            connection.exec_driver_sql.side_effect = [None, SQLAlchemyError("private schema")]

        with pytest.raises(HTTPException) as error:
            readiness_check()

    assert error.value.status_code == 503
    assert error.value.detail == "Service unavailable"


def test_invalid_chat_request(client):
    """Verify invalid chat requests are rejected."""

    response = client.post(
        "/api/v1/chat",
        json={
            "question": ""
        },
    )

    assert response.status_code == 422


def test_create_conversation(client):
    """Verify conversation creation and initial history."""

    conversation_id = create_test_conversation(
        client
    )

    messages = get_messages(
        client,
        conversation_id,
    )

    assert messages == []


@pytest.fixture
def saved_exchange(client):
    """Seed an isolated exchange without contacting a model or warehouse."""
    conversation_id = UUID(create_test_conversation(client))
    question = "How much revenue?"
    answer = "Which year should I use?"
    with get_session_factory().begin() as session:
        conversation = session.get(Conversation, conversation_id)
        assert conversation is not None
        user, assistant = save_exchange(
            session,
            conversation_id,
            question,
            answer,
            owner_id=conversation.owner_id,
            expected_updated_at=conversation.updated_at,
            response_payload={
                "conversation_id": str(conversation_id),
                "client_request_id": str(uuid4()),
                "status": "clarification",
                "question": question,
                "answer": answer,
                "selected_agent": "sales",
                "routing_reason": "Revenue question",
                "planning_decision": {"status": "clarification", "plan": None, "message": answer},
            },
        )
        return conversation_id, user.id, assistant.id


def test_retry_returns_the_stored_response_and_rejects_a_changed_question(client, saved_exchange):
    conversation_id, _, _ = saved_exchange
    messages = get_messages(client, conversation_id)
    expected = messages[-1]["response_payload"]
    request = {key: expected[key] for key in ("question", "conversation_id", "client_request_id")}
    response = client.post("/api/v1/chat", json=request)
    assert response.status_code == 200
    assert response.json() == expected
    conflict = client.post("/api/v1/chat", json={**request, "question": "What about 2010?"})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "CONVERSATION_CONFLICT"
    assert get_messages(client, conversation_id) == messages


def test_answer_feedback_persists_without_reordering(client, saved_exchange):
    conversation_id, _, assistant_id = saved_exchange
    path = f"/api/v1/conversations/{conversation_id}"
    before = client.get(path).json()["updated_at"]
    user, answer = get_messages(client, conversation_id)
    assert user["rating"] is answer["rating"] is None
    assert answer["response_payload"]["message_id"] == answer["id"] == str(assistant_id)

    for rating in ("up", "up", "down", None):
        response = client.put(f"{path}/messages/{assistant_id}/feedback", json={"rating": rating})
        assert response.status_code == 200
        assert response.json() == {"rating": rating}
        assert get_messages(client, conversation_id) == [user, {**answer, "rating": rating}]
        assert client.get(path).json()["updated_at"] == before


def test_answer_feedback_requires_an_owned_assistant_message(client, saved_exchange):
    conversation_id, user_id, assistant_id = saved_exchange
    other_id = create_test_conversation(client)
    body = {"rating": "up"}
    path = f"/api/v1/conversations/{conversation_id}/messages/{assistant_id}/feedback"
    for invalid in ({}, {"rating": "other"}, {"rating": True}, {"rating": "up", "owner_id": "a"}):
        assert client.put(path, json=invalid).status_code == 422

    for chat, message in (
        (conversation_id, user_id),
        (conversation_id, uuid4()),
        (other_id, assistant_id),
        (uuid4(), assistant_id),
    ):
        url = f"/api/v1/conversations/{chat}/messages/{message}/feedback"
        assert client.put(url, json=body).status_code == 404
    assert all(item["rating"] is None for item in get_messages(client, conversation_id))


def test_answer_feedback_is_private(client, saved_exchange):
    second_key = os.getenv("BI_TEST_SECOND_API_KEY")
    if not second_key:
        pytest.skip("Second independent API key required.")
    conversation_id, _, assistant_id = saved_exchange
    path = f"/api/v1/conversations/{conversation_id}/messages/{assistant_id}/feedback"
    assert client.put(path, json={"rating": "up"}).status_code == 200
    response = client.put(path, headers={"X-API-Key": second_key}, json={"rating": None})
    assert response.status_code == 404
    assert get_messages(client, conversation_id)[-1]["rating"] == "up"


def test_rating_constraint_rejects_invalid_writes(saved_exchange):
    _, user_id, assistant_id = saved_exchange
    for message_id, rating in ((user_id, "up"), (assistant_id, "bad")):
        statement = update(Message).where(Message.id == message_id).values(rating=rating)
        with get_engine().connect() as connection, pytest.raises(IntegrityError):
            connection.execute(statement)


@pytest.mark.skipif(
    os.getenv("BI_RUN_LIVE_CHAT") != "1",
    reason="Live LLM and Databricks test is optional.",
)
def test_chat_history_persistence(client):
    """Verify a real analytical exchange is persisted."""

    conversation_id = create_test_conversation(
        client
    )

    question = "What was our total net revenue in 2011?"

    response = client.post(
        "/api/v1/chat",
        json={
            "question": question,
            "conversation_id": conversation_id,
        },
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["status"] == "success"

    assert payload["selected_agent"] == "sales"

    assert payload["conversation_id"] == conversation_id

    assert payload["analytics"]["metric_id"] == (
        "net_revenue"
    )

    revenue = Decimal(
        str(
            payload["analytics"]["rows"][0]["net_revenue"]
        )
    )

    assert revenue == Decimal("9020933.034000")

    # Retrieve persisted discussion.
    messages = get_messages(
        client,
        conversation_id,
    )

    assert len(messages) == 2

    user_message = next(
        message
        for message in messages
        if message["role"] == "user"
    )

    assistant_message = next(
        message
        for message in messages
        if message["role"] == "assistant"
    )

    assert user_message["content"] == question

    stored_payload = assistant_message["response_payload"]

    assert stored_payload is not None

    assert stored_payload["status"] == "success"

    assert stored_payload["analytics"]["metric_id"] == (
        "net_revenue"
    )

    assert assistant_message["content"] == payload["answer"]
    assert payload["message_id"] == assistant_message["id"] == stored_payload["message_id"]

@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-API-Key": "invalid-test-key"},
    ],
    ids=[
        "missing_key",
        "invalid_key",
    ],
)
def test_missing_or_invalid_api_key(client, headers):
    """Reject unauthorized requests before conversation or metric lookup."""

    conversation_id = create_test_conversation(client)

    with httpx.Client(
        base_url=BASE_URL,
        headers=headers,
        timeout=15.0,
    ) as unauthorized_client:

        assert unauthorized_client.get("/api/v1/analytics/metrics").status_code == 401
        assert unauthorized_client.put(
            f"/api/v1/conversations/{conversation_id}/messages/{uuid4()}/feedback",
            json={"rating": "up"},
        ).status_code == 401

        # An unknown metric keeps this test offline even if authentication regresses.
        query = unauthorized_client.post(
            "/api/v1/analytics/query",
            json={
                "metric": "unknown_metric",
                "start_date": "2011-01-01",
                "end_date_exclusive": "2012-01-01",
            },
        )
        assert query.status_code == 401
        assert query.json()["detail"]["code"] == "UNAUTHORIZED"

        response = unauthorized_client.get(
            f"/api/v1/conversations/"
            f"{conversation_id}/messages"
        )

    assert response.status_code in (401, 403)

def test_cross_user_conversation_isolation(client):
    """Different owners must not access each other's data."""

    second_key = os.getenv("BI_TEST_SECOND_API_KEY")

    if not second_key:
        pytest.skip("Second independent API key required.")

    assert second_key != os.getenv("BI_TEST_API_KEY")

    conversation_a = create_test_conversation(client)

    with httpx.Client(
        base_url=BASE_URL,
        headers={"X-API-Key": second_key},
        timeout=120.0,
    ) as client_b:

        # Verify second key is independently authorized.
        conversation_b = create_test_conversation(
            client_b
        )

        assert get_messages(
            client_b,
            conversation_b,
        ) == []

        # User B attempts to read User A's conversation.
        response = client_b.get(
            f"/api/v1/conversations/"
            f"{conversation_a}/messages"
        )

        assert response.status_code in (403, 404)

        # User A attempts to read User B's conversation.
        response = client.get(
            f"/api/v1/conversations/"
            f"{conversation_b}/messages"
        )

        assert response.status_code in (403, 404)

        # User B attempts to write to User A's conversation.
        response = client_b.post(
            "/api/v1/chat",
            json={
                "question": "What was net revenue in 2011?",
                "conversation_id": conversation_a,
            },
        )

        assert response.status_code in (403, 404)

        stream = client_b.post(
            "/api/v1/chat/stream",
            json={"question": "What was net revenue in 2011?", "conversation_id": conversation_a},
        )
        assert "event: error" in stream.text and "CONVERSATION_NOT_FOUND" in stream.text
        assert "event: result" not in stream.text and "querying" not in stream.text
        assert get_messages(client, conversation_a) == []
