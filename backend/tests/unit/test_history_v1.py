"""MASTER RUN 4, 1.1: one paged history API for Ask, Board, Portfolio and Compare (own rows only)."""
from __future__ import annotations

from test_authenticated_two_user_isolation import signed_workspace  # noqa: F401

ALICE, BOB = "auth0|fixture-alice", "auth0|fixture-bob"


def _setup(monkeypatch, w):
    from app.api.history_v1 import router
    from app.services import conversation_service as cs, history_index, page_history
    for module in (page_history, history_index, cs):
        monkeypatch.setattr(module, "SessionLocal", w.sessions)
    w.client.app.include_router(router)
    pf = [page_history.save(ALICE, "portfolio", f"Portfolio {i}", {"holdings": [{"name": "TCS", "amount": 1000}], "risk": "low"},
                            {"sections": {"summary": {"score": 50 + i, "headline": f"Check {i}"}}}, score=50 + i, named=False) for i in range(5)]
    cmp_ = page_history.save(ALICE, "compare", "TCS vs Infosys", {"a": {"name": "TCS"}, "b": {"name": "Infosys"}},
                             {"sections": {"summary": {"verdict": "TCS is stronger"}}}, mode="compare")
    conv = cs.conversation_service.create(ALICE, "Explain EBITDA margin", "TechVision Corporation").conversation_uid
    bob_conv = cs.conversation_service.create(BOB, "Bob's private question", "TechVision Corporation").conversation_uid
    bob_cmp = page_history.save(BOB, "compare", "Nestle vs Britannia", {"a": {}, "b": {}}, {"sections": {}}, mode="compare")
    return pf, cmp_, conv, bob_conv, bob_cmp


def _h(w, sub):
    return {"Authorization": "Bearer " + w.token(sub)}


def test_paged_newest_first_with_load_older(signed_workspace, monkeypatch):
    w = signed_workspace
    pf, *_ = _setup(monkeypatch, w)
    first = w.client.get("/api/v1/history/portfolio", params={"limit": 2}, headers=_h(w, ALICE)).json()
    assert [i["id"] for i in first["items"]] == [pf[4], pf[3]] and first["remaining"] == 3 and first["total"] == 5
    second = w.client.get("/api/v1/history/portfolio", params={"limit": 2, "cursor": first["next_cursor"]}, headers=_h(w, ALICE)).json()
    assert [i["id"] for i in second["items"]] == [pf[2], pf[1]] and second["remaining"] == 1
    assert first["items"][0]["subtitle"].startswith("54/100")


def test_pin_puts_an_item_first_and_rename_and_search_work(signed_workspace, monkeypatch):
    w = signed_workspace
    pf, cmp_, conv, *_ = _setup(monkeypatch, w)
    assert w.client.patch(f"/api/v1/history/portfolio/{pf[0]}", json={"pinned": True}, headers=_h(w, ALICE)).status_code == 200
    items = w.client.get("/api/v1/history/portfolio", headers=_h(w, ALICE)).json()["items"]
    assert items[0]["id"] == pf[0] and items[0]["pinned"] is True
    # Conversations: native rename, pin kept as metadata.
    assert w.client.patch(f"/api/v1/history/ask/{conv}", json={"title": "EBITDA basics", "pinned": True}, headers=_h(w, ALICE)).status_code == 200
    ask = w.client.get("/api/v1/history/ask", headers=_h(w, ALICE)).json()["items"]
    assert ask[0]["title"] == "EBITDA basics" and ask[0]["pinned"] is True
    assert [i["title"] for i in w.client.get("/api/v1/history/compare", params={"q": "infosys"}, headers=_h(w, ALICE)).json()["items"]] == ["TCS vs Infosys"]
    assert w.client.get("/api/v1/history/compare", params={"q": "zzz"}, headers=_h(w, ALICE)).json()["items"] == []


def test_delete_and_pdf(signed_workspace, monkeypatch):
    w = signed_workspace
    pf, cmp_, conv, *_ = _setup(monkeypatch, w)
    pdf = w.client.get(f"/api/v1/history/compare/{cmp_}/pdf", headers=_h(w, ALICE))
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert w.client.delete(f"/api/v1/history/compare/{cmp_}", headers=_h(w, ALICE)).status_code == 200
    assert w.client.get("/api/v1/history/compare", headers=_h(w, ALICE)).json()["items"] == []
    assert w.client.delete(f"/api/v1/history/ask/{conv}", headers=_h(w, ALICE)).status_code == 200


def test_history_is_private_to_its_owner(signed_workspace, monkeypatch):
    w = signed_workspace
    pf, cmp_, conv, bob_conv, bob_cmp = _setup(monkeypatch, w)
    alice = _h(w, ALICE)
    assert all(i["id"] != bob_conv for i in w.client.get("/api/v1/history/ask", headers=alice).json()["items"])
    assert [i["id"] for i in w.client.get("/api/v1/history/compare", headers=alice).json()["items"]] == [cmp_]
    for call in (lambda: w.client.patch(f"/api/v1/history/compare/{bob_cmp}", json={"pinned": True}, headers=alice),
                 lambda: w.client.patch(f"/api/v1/history/ask/{bob_conv}", json={"title": "mine"}, headers=alice),
                 lambda: w.client.delete(f"/api/v1/history/ask/{bob_conv}", headers=alice),
                 lambda: w.client.delete(f"/api/v1/history/compare/{bob_cmp}", headers=alice),
                 lambda: w.client.get(f"/api/v1/history/compare/{bob_cmp}/pdf", headers=alice)):
        assert call().status_code == 404
    bob = w.client.get("/api/v1/history/ask", headers=_h(w, BOB)).json()["items"]
    assert [i["title"] for i in bob] == ["Bob's private question"]           # Alice's attempts changed nothing
    assert w.client.get("/api/v1/history/ask").status_code == 401


def test_meta_rows_are_not_fin_widgets():
    from app.services.storage_lifecycle import INTERNAL_KINDS
    assert "history-meta" in INTERNAL_KINDS
