"""Belge kuralları: görünürlük, varyant seçimi, üretim akışı, filigran (ADR-0028)."""

from __future__ import annotations

import uuid

import pytest

from pdf_service.application.use_cases import (
    DocumentNotFound,
    PreviewTooLarge,
    generate_document,
    open_document,
    render_preview,
)
from pdf_service.domain.model import (
    Document,
    DocumentType,
    Variant,
    Viewer,
    best_quote_document,
    file_path,
    watermark,
)

OWNER, TEAM = uuid.uuid4(), uuid.uuid4()


class FakeRenderer:
    def __init__(self, size: int = 10) -> None:
        self.calls: list[tuple] = []
        self.size = size

    def render(self, kind, data, watermark):
        self.calls.append((kind, watermark))
        return b"%PDF" + b"x" * self.size


class FakeStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def write(self, path, content):
        self.files[path] = content

    def read(self, path):
        return self.files[path]


class FakeRepo:
    def __init__(self) -> None:
        self.docs: list[Document] = []

    def exists(self, document_type, entity_id, version_no, variant):
        key = (document_type, entity_id, version_no, variant)
        return any(
            (d.document_type, d.entity_id, d.version_no, d.variant) == key for d in self.docs
        )

    def add(self, document, *, sha256, message_id, correlation_id):
        self.docs.append(document)

    def find(self, document_type, entity_id, version_no):
        return [d for d in self.docs if (d.document_type, d.entity_id, d.version_no)
                == (document_type, entity_id, version_no)]  # fmt: skip


def _generate(repo, storage, renderer, event_type, payload):
    return generate_document(repo, storage, renderer, event_type=event_type, payload=payload,
                             message_id=uuid.uuid4(), correlation_id="c-1")  # fmt: skip


@pytest.mark.parametrize(
    ("role", "user", "team", "visible"),
    [
        ("admin", uuid.uuid4(), None, True),
        ("manager", uuid.uuid4(), TEAM, True),
        ("manager", uuid.uuid4(), uuid.uuid4(), False),
        ("sales_rep", OWNER, TEAM, True),
        ("sales_rep", uuid.uuid4(), TEAM, False),
    ],
)
def test_visibility_follows_crm_scope(role, user, team, visible, make_quote, make_sale):
    assert Viewer(user, role, team).can_see(OWNER, TEAM) is visible


def test_watermarks_and_paths(make_quote, make_sale):
    assert watermark(Variant.DRAFT) == "TASLAK – ONAYLANMAMIŞTIR"
    assert watermark(Variant.FINAL) is None
    assert watermark(Variant.PREVIEW) == "ÖNİZLEME"
    entity = uuid.uuid4()
    assert file_path(DocumentType.QUOTE, entity, 2, Variant.FINAL) == f"quote/{entity}/v2-final.pdf"


def test_draft_then_final_and_best_document_prefers_final(make_quote, make_sale):
    repo, storage, renderer = FakeRepo(), FakeStorage(), FakeRenderer()
    payload = make_quote(OWNER, TEAM)
    draft = _generate(repo, storage, renderer, "QuoteCreated", payload)
    assert draft.variant is Variant.DRAFT
    assert best_quote_document(repo.docs) == draft

    final = _generate(repo, storage, renderer, "QuoteDecided", {**payload, "decision": "approved"})
    assert final.variant is Variant.FINAL
    assert best_quote_document(repo.docs) == final
    assert [w for _, w in renderer.calls] == ["TASLAK – ONAYLANMAMIŞTIR", None]
    assert set(storage.files) == {draft.file_path, final.file_path}


def test_rejected_decision_and_duplicate_event_produce_nothing(make_quote, make_sale):
    repo, storage, renderer = FakeRepo(), FakeStorage(), FakeRenderer()
    payload = make_quote(OWNER, TEAM)
    assert (
        _generate(repo, storage, renderer, "QuoteDecided", {**payload, "decision": "rejected"})
        is None
    )
    assert _generate(repo, storage, renderer, "QuoteCreated", payload) is not None
    assert _generate(repo, storage, renderer, "QuoteCreated", payload) is None
    assert len(renderer.calls) == 1


def test_sale_document_is_final(make_quote, make_sale):
    repo, storage, renderer = FakeRepo(), FakeStorage(), FakeRenderer()
    document = _generate(repo, storage, renderer, "SaleCompleted", make_sale(OWNER, TEAM))
    assert (document.document_type, document.variant, document.version_no) == (
        DocumentType.SALE, Variant.FINAL, 1)  # fmt: skip
    assert renderer.calls == [(DocumentType.SALE, None)]


def test_open_document_hides_out_of_scope_as_not_found(make_quote, make_sale):
    repo, storage, renderer = FakeRepo(), FakeStorage(), FakeRenderer()
    doc = _generate(repo, storage, renderer, "QuoteCreated", make_quote(OWNER, TEAM))
    found, content = open_document(repo, storage, Viewer(OWNER, "sales_rep", TEAM),
                                   DocumentType.QUOTE, doc.entity_id, 1)  # fmt: skip
    assert found == doc and content.startswith(b"%PDF")
    with pytest.raises(DocumentNotFound):
        open_document(repo, storage, Viewer(uuid.uuid4(), "sales_rep", TEAM),
                      DocumentType.QUOTE, doc.entity_id, 1)  # fmt: skip
    with pytest.raises(DocumentNotFound):
        open_document(repo, storage, Viewer(OWNER, "sales_rep", TEAM),
                      DocumentType.QUOTE, doc.entity_id, 2)  # fmt: skip


def test_preview_uses_preview_watermark_and_size_limit(make_quote, make_sale):
    renderer = FakeRenderer()
    assert render_preview(renderer, make_quote(OWNER)).startswith(b"%PDF")
    assert renderer.calls == [(DocumentType.QUOTE, "ÖNİZLEME")]
    with pytest.raises(PreviewTooLarge):
        render_preview(FakeRenderer(size=5 * 1024 * 1024), make_quote(OWNER))
