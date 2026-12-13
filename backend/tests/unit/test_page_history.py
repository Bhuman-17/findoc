"""MASTER RUN 3, task 2: Portfolio check-up and Compare companies history (owner-only, newest first)."""
from __future__ import annotations

from test_authenticated_two_user_isolation import signed_workspace  # noqa: F401


def _seed(monkeypatch, w):
    from app.services import page_history
    from app.api.pages import router as pages_router
    monkeypatch.setattr(page_history, "SessionLocal", w.sessions)
    w.client.app.include_router(pages_router)          # the shared fixture app mounts only the core routers
    pf = lambda title, score, named: page_history.save("auth0|fixture-alice", "portfolio", title,
                                                       {"holdings": [{"name": "Maruti", "amount": 200000}], "risk": "medium"},
                                                       {"sections": {"summary": {"score": score}}}, score=score, named=named)
    first = pf("Maruti, ITC, Axis", 64, True)
    second = pf("3 holdings: Maruti, ITC +1 more", 66, False)
    cmp_id = page_history.save("auth0|fixture-alice", "compare", "Bajaj Auto vs Hero MotoCorp",
                               {"a": {"name": "Bajaj Auto"}, "b": {"name": "Hero MotoCorp"}}, {"sections": {"mode": "compare"}}, mode="compare")
    bob = page_history.save("auth0|fixture-bob", "compare", "Nestle India vs Britannia", {"a": {"name": "Nestle"}, "b": {"name": "Britannia"}},
                            {"sections": {}}, mode="compare")
    return first, second, cmp_id, bob


def test_history_lists_newest_first_and_opens_the_stored_result(signed_workspace, monkeypatch):
    w = signed_workspace
    first, second, cmp_id, _ = _seed(monkeypatch, w)
    alice = {"Authorization": "Bearer " + w.token("auth0|fixture-alice")}
    pf = w.client.get("/api/history/portfolio", headers=alice).json()
    assert [i["id"] for i in pf["items"]] == [second, first]                       # newest first
    assert pf["portfolios"] == [{"name": "Maruti, ITC, Axis", "last_score": 64, "last_at": pf["portfolios"][0]["last_at"],
                                 "last_id": first, "checkups": 1, "risk": "medium", "value": None}]
    item = w.client.get(f"/api/history/item/{first}", headers=alice).json()
    assert item["result"]["sections"]["summary"]["score"] == 64 and item["inputs"]["holdings"][0]["name"] == "Maruti"
    cmp = w.client.get("/api/history/compare", headers=alice).json()["items"]
    assert [c["title"] for c in cmp] == ["Bajaj Auto vs Hero MotoCorp"]


def test_save_portfolio_names_a_checkup_and_delete_removes_it(signed_workspace, monkeypatch):
    w = signed_workspace
    first, second, cmp_id, _ = _seed(monkeypatch, w)
    alice = {"Authorization": "Bearer " + w.token("auth0|fixture-alice")}
    assert w.client.patch(f"/api/history/item/{second}", headers=alice, json={"name": "Maruti, ITC, Axis"}).json()["named"] is True
    pfs = w.client.get("/api/history/portfolio", headers=alice).json()["portfolios"]
    assert pfs[0]["checkups"] == 2 and pfs[0]["last_score"] == 66                      # latest score shown
    assert w.client.delete(f"/api/history/item/{cmp_id}", headers=alice).status_code == 200
    assert w.client.get("/api/history/compare", headers=alice).json()["items"] == []
    assert w.client.delete("/api/history/portfolio", params={"name": "Maruti, ITC, Axis"}, headers=alice).json()["deleted"] == 2


def test_history_is_private_to_its_owner(signed_workspace, monkeypatch):
    w = signed_workspace
    first, second, cmp_id, bob_item = _seed(monkeypatch, w)
    bob = {"Authorization": "Bearer " + w.token("auth0|fixture-bob")}
    assert [i["title"] for i in w.client.get("/api/history/compare", headers=bob).json()["items"]] == ["Nestle India vs Britannia"]
    assert w.client.get("/api/history/portfolio", headers=bob).json() == {"items": [], "portfolios": []}
    for call in (lambda: w.client.get(f"/api/history/item/{first}", headers=bob),
                 lambda: w.client.patch(f"/api/history/item/{first}", headers=bob, json={"name": "mine now"}),
                 lambda: w.client.delete(f"/api/history/item/{cmp_id}", headers=bob)):
        assert call().status_code == 404
    assert w.client.get("/api/history/compare").status_code == 401


def test_history_kinds_are_not_fin_widgets():
    from app.services.storage_lifecycle import INTERNAL_KINDS
    assert {"portfolio-checkup", "company-compare"} <= set(INTERNAL_KINDS)


def test_portfolio_value_is_the_sum_of_valued_holdings_only():
    """MASTER RUN 4, 1.4: My portfolios cards show a total only when every holding has a rupee amount."""
    from app.services.page_history import _value
    sec = lambda hs: {"result": {"sections": {"summary": {"holdings": hs}}}}
    assert _value(sec([{"amount": 200000}, {"amount": 150000.5}])) == 350000.5
    assert _value(sec([{"amount": 200000}, {"amount": None}])) is None      # a weight-only holding: no total shown
    assert _value(sec([])) is None and _value({}) is None
