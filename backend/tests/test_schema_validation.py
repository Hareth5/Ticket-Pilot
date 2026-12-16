import unittest
from importlib import import_module
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError


class SchemaValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        uid = "a2345678-1234-5678-1234-567812345678"
        cases = (
            ("ai_feedback", "AIFeedback", {
                "decision": "accepted",
            }),
            ("ai_suggestion", "AISuggestion", {
                "ticket_id": uid, "kind": "draft_reply", "model": "test-model",
                "prompt_version": "v1", "output": {},
            }),
            ("category", "Category", {"name": "Support", "team_id": uid}),
            ("kb_article", "KBArticle", {
                "title": "Help", "content": "Article content",
                "category_id": uid,
            }),
            ("kb_chunk", "KBChunk", {
                "article_id": uid, "content": "Chunk content",
                "chunk_index": 0, "embedding": [0.0] * 384,
            }),
            ("team", "Team", {"name": "Support"}),
            ("ticket", "Ticket", {
                "subject": "Help", "body": "Ticket content", "category_id": uid,
            }),
            ("ticket_event", "TicketEvent", {"ticket_id": uid, "event_type": "created"}),
            ("ticket_message", "TicketMessage", {
                "body": "Message content",
            }),
            ("user", "User", {
                "email": "customer@example.com",
                "full_name": "Test Customer",
            }),
        )
        cls.cases = []
        with patch.dict("os.environ", {
            "DEBUG": "false",
            "DATABASE_URL": "sqlite+aiosqlite://",
            "JWT_SECRET": "schema-test-secret-only-1234567890123456",
            "CLAUDE_API_KEY": "unused-test-key",
        }):
            for module_name, name, valid_create in cases:
                model = getattr(import_module(f"app.models.{module_name}"), name)
                schemas = import_module(f"app.schemas.{module_name}")
                cls.cases.append((
                    model, getattr(schemas, f"{name}Create"),
                    getattr(schemas, f"{name}Update"), valid_create,
                ))

    def test_updates_reject_null_for_every_nonnullable_database_column(self):
        for model, _, update, _ in self.cases:
            for field in update.model_fields:
                if not model.__table__.columns[field].nullable:
                    with self.subTest(schema=update.__name__, field=field):
                        with self.assertRaises(ValidationError) as error:
                            update.model_validate({field: None})
                        self.assertEqual(error.exception.errors()[0]["loc"], (field,))

    def test_updates_allow_omission_without_writing_nulls(self):
        for _, _, update, _ in self.cases:
            with self.subTest(schema=update.__name__):
                self.assertEqual(update().model_dump(exclude_unset=True), {})

    def test_nullable_fields_can_be_explicitly_cleared(self):
        for model, _, update, _ in self.cases:
            for field in update.model_fields:
                if model.__table__.columns[field].nullable:
                    with self.subTest(schema=update.__name__, field=field):
                        value = update.model_validate({field: None})
                        self.assertEqual(value.model_dump(exclude_unset=True), {field: None})

    def test_creates_reject_null_for_every_nonnullable_database_column(self):
        for model, create, _, valid_data in self.cases:
            with self.subTest(schema=create.__name__, case="valid input"):
                create.model_validate(valid_data)
            for field in create.model_fields:
                if not model.__table__.columns[field].nullable:
                    with self.subTest(schema=create.__name__, field=field):
                        with self.assertRaises(ValidationError):
                            create.model_validate({**valid_data, field: None})

    def test_false_zero_and_empty_json_are_valid_updates(self):
        values = {
            "Category": {"is_active": False},
            "KBArticle": {"is_published": False},
            "KBChunk": {"chunk_index": 0},
            "AISuggestion": {"output": {}},
        }
        for model, _, update, _ in self.cases:
            if model.__name__ in values:
                with self.subTest(schema=update.__name__):
                    data = values[model.__name__]
                    self.assertEqual(update(**data).model_dump(exclude_unset=True), data)

    def test_user_full_name_required_on_create_and_optional_on_update(self):
        _, create, update, valid_data = next(
            case for case in self.cases if case[0].__name__ == "User"
        )
        without_name = {key: value for key, value in valid_data.items() if key != "full_name"}
        with self.assertRaises(ValidationError):
            create.model_validate(without_name)
        self.assertEqual(update().model_dump(exclude_unset=True), {})
        self.assertEqual(
            update(full_name="Updated Name").model_dump(exclude_unset=True),
            {"full_name": "Updated Name"},
        )

    def test_fastapi_returns_422_and_preserves_partial_updates(self):
        TicketUpdate = next(update for model, _, update, _ in self.cases if model.__name__ == "Ticket")
        app = FastAPI()

        @app.patch("/tickets/{ticket_id}")
        def update_ticket(ticket_id: str, body: TicketUpdate):
            return body.model_dump(exclude_unset=True)

        with TestClient(app) as client:
            response = client.patch("/tickets/example", json={"status": None})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["detail"][0]["loc"], ["body", "status"])
            response = client.patch("/tickets/example", json={"assigned_agent_id": None})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"assigned_agent_id": None})
            response = client.patch("/tickets/example", json={"status": "in_progress"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "in_progress"})

    def test_event_create_preserves_old_and_new_values(self):
        from app.schemas.ticket_event import TicketEventCreate
        event = TicketEventCreate(
            ticket_id="a2345678-1234-5678-1234-567812345678",
            event_type="status_changed", old_value="open", new_value="in_progress",
        )
        self.assertEqual(event.model_dump()["old_value"], "open")
        self.assertEqual(event.model_dump()["new_value"], "in_progress")

    def test_required_text_rejects_empty_and_whitespace_values(self):
        text_fields = {
            "AISuggestion": ("model", "prompt_version"), "Category": ("name",),
            "KBArticle": ("title", "content"), "KBChunk": ("content",),
            "Team": ("name",), "Ticket": ("subject", "body"),
            "TicketEvent": ("event_type",), "TicketMessage": ("body",),
            "User": ("full_name",),
        }
        for model, create, update, valid_data in self.cases:
            for field in text_fields.get(model.__name__, ()):
                for value in ("", " \t\n "):
                    with self.subTest(schema=create.__name__, field=field, value=value):
                        with self.assertRaises(ValidationError):
                            create.model_validate({**valid_data, field: value})
                        if field in update.model_fields:
                            with self.assertRaises(ValidationError):
                                update.model_validate({field: value})

    def test_negative_measurements_and_invalid_suggestion_kinds_are_rejected(self):
        for model, create, update, valid_data in self.cases:
            field = {"AISuggestion": "latency_ms", "KBChunk": "chunk_index"}.get(model.__name__)
            if field:
                with self.subTest(schema=create.__name__, field=field):
                    with self.assertRaises(ValidationError):
                        create.model_validate({**valid_data, field: -1})
                    with self.assertRaises(ValidationError):
                        update.model_validate({field: -1})
            if model.__name__ == "AISuggestion":
                with self.assertRaises(ValidationError):
                    create.model_validate({**valid_data, "kind": "unknown"})
                with self.assertRaises(ValidationError):
                    update.model_validate({"kind": "unknown"})

    def test_public_requests_reject_server_managed_fields(self):
        forbidden = {
            "User": {"role": "admin", "is_active": False, "team_id": None},
            "Ticket": {"customer_id": "a2345678-1234-5678-1234-567812345678",
                       "team_id": None, "status": "closed", "ai_status": "done"},
            "TicketMessage": {"author_id": None, "ticket_id": None, "is_internal_note": True},
            "KBArticle": {"created_by": None},
            "AIFeedback": {"agent_id": None, "suggestion_id": None},
        }
        for model, create, _, valid_data in self.cases:
            for field, value in forbidden.get(model.__name__, {}).items():
                with self.subTest(schema=create.__name__, field=field):
                    with self.assertRaises(ValidationError):
                        create.model_validate({**valid_data, field: value})

    def test_admin_and_agent_schemas_keep_their_explicit_fields(self):
        from app.schemas.user import AdminUserUpdate, UserUpdate
        from app.schemas.ticket_message import AgentTicketMessageCreate, AgentTicketMessageUpdate
        self.assertEqual(AdminUserUpdate(role="agent").model_dump(exclude_unset=True), {"role": "agent"})
        self.assertFalse(AdminUserUpdate(is_active=False).is_active)
        self.assertTrue(AgentTicketMessageCreate(body="Agent note", is_internal_note=True).is_internal_note)
        self.assertFalse(AgentTicketMessageUpdate(is_internal_note=False).is_internal_note)
        with self.assertRaises(ValidationError):
            UserUpdate(role="admin")
        with self.assertRaises(ValidationError):
            AdminUserUpdate(role=None)

    def test_agent_creation_requires_a_team(self):
        from app.schemas.user import AdminUserCreate

        data = {"email": "agent@example.com", "full_name": "Agent", "password": "correct-password", "role": "agent"}
        for fields in ({}, {"team_id": None}):
            with self.subTest(fields=fields):
                with self.assertRaises(ValidationError):
                    AdminUserCreate(**data, **fields)
        team_id = "a2345678-1234-5678-1234-567812345678"
        self.assertEqual(str(AdminUserCreate(**data, team_id=team_id).team_id), team_id)
        for role in ("customer", "admin"):
            self.assertIsNone(AdminUserCreate(**{**data, "role": role}).team_id)

    def test_update_json_schema_matches_null_validation(self):
        for model, _, update, _ in self.cases:
            schema = update.model_json_schema()
            for name in update.model_fields:
                if not model.__table__.columns[name].nullable:
                    with self.subTest(schema=update.__name__, field=name):
                        field_schema = schema["properties"][name]
                        self.assertNotIn({"type": "null"}, field_schema.get("anyOf", []))
                        self.assertNotEqual(field_schema.get("type"), "null")
                        self.assertNotIn(name, schema.get("required", []))


if __name__ == "__main__":
    unittest.main()
