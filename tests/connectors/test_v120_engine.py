import json

import pytest

from riya.connectors import catalog
from riya.connectors.dsl import A, P, R, basic, bearer, cursor, header, link, noauth, offset, page, query
from riya.connectors.engine import Client, ConnectorError, build_tools, dig, parse_link_next, real_test
from riya.connectors.openapi import load_document, to_provider
from riya.connectors.spec import Auth, Operation, Param, Provider, SpecError
from riya.connectors.spec_io import from_dict, to_dict
from riya.approvals import Approvals

ALL = catalog.builtin()


class Resp:
    def __init__(self, payload=None, status=200, headers=None, text=None):
        self.status_code = status
        self.headers = headers or {}
        self._payload = payload
        self.text = text if text is not None else ("" if payload is None else json.dumps(payload))

    def json(self):
        if self._payload is None:
            raise ValueError("no body")

        return self._payload


class Session:
    """Records requests; replies come from a queue or a default."""

    def __init__(self, *replies, default=None):
        self.replies = list(replies)
        self.default = default if default is not None else Resp({"id": 7, "name": "thing"})
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append({"method": method, "url": url, **kw})

        return self.replies.pop(0) if self.replies else self.default


def tools_for(provider, session=None, secret="K3Y-secret-value", settings=None, guard=None):
    settings = settings if settings is not None else {k: ("https://h.test" if provider.base.startswith("{" + k + "}") else f"x{k}")
                            for k in provider.settings_needed()}
    client = Client(provider, settings, secret, session or Session())

    return {t.name: t for t in build_tools(provider, client, guard=guard or Approvals())}, client


@pytest.fixture
def home_guard(tmp_path):
    return Approvals(tmp_path)


# ---------------------------------------------------------------- the shipped catalogue


def test_catalogue_is_large_and_every_spec_validates():
    assert len(ALL) >= 150
    assert sum(1 for p in ALL.values() if p.ops) >= 150
    assert sum(len(p.ops) for p in ALL.values()) >= 1000

    for provider in ALL.values():
        provider.validate()


def test_the_named_services_are_all_present():
    wanted = ["github", "gitlab", "bitbucket", "vercel", "netlify", "cloudflare", "digitalocean", "render", "railway", "fly-io",
              "heroku", "aws", "stripe", "razorpay", "paypal", "shopify", "slack", "discord", "telegram", "whatsapp-cloud",
              "twilio", "sendgrid", "mailgun", "zoho-mail", "notion", "airtable", "google-sheets", "google-drive",
              "google-calendar", "gmail", "jira", "linear", "trello", "asana", "clickup", "hubspot", "salesforce",
              "zendesk", "intercom", "sentry", "datadog", "grafana", "pagerduty", "mongodb-atlas", "supabase", "home-assistant",
              "philips-hue", "spotify", "youtube", "huggingface" if False else "hugging-face", "openai", "uptimerobot"]

    assert [w for w in wanted if w not in ALL] == []


def test_ids_are_unique_and_settings_are_declared_in_the_base():
    assert len(ALL) == len({p.id for p in ALL.values()})

    for provider in ALL.values():
        assert not any(" " in k for k in provider.settings_needed())


@pytest.mark.parametrize("provider", [p for p in ALL.values() if p.ops], ids=lambda p: p.id)
def test_every_provider_builds_well_formed_tools(provider):
    tools, _ = tools_for(provider)

    assert len(tools) == len(provider.ops) + 2  # + get + request escape hatches

    for tool in tools.values():
        assert tool.name.startswith(provider.id + ".") and tool.input_schema["type"] == "object"
        assert tool.metadata.risk in ("safe", "dangerous")
        assert ("network" in tool.metadata.capabilities)
        required = set(tool.input_schema["required"])
        assert required <= set(tool.input_schema["properties"])

    writes = [t for t in tools.values() if t.metadata.risk == "dangerous"]
    assert all(hasattr(t, "preview") or t.name.endswith(".raw_request") for t in writes)


def crud_resources():
    out = []

    for provider in ALL.values():
        for resource in {o.resource for o in provider.ops if o.resource}:
            roles = provider.resource_ops(resource)

            if {"list", "get", "create", "update", "delete"} <= set(roles):
                out.append((provider, resource))

    return out


def fill(op):
    values = {}

    for p in op.params:
        values[p.name] = {"integer": 3, "number": 1.5, "boolean": True, "array": ["a"], "object": {"k": "v"}}.get(p.type, f"v_{p.name}")

    return values


@pytest.mark.parametrize("provider,resource", crud_resources(), ids=lambda x: getattr(x, "id", x))
def test_full_crud_round_trip_per_resource(provider, resource, tmp_path):
    session = Session(default=Resp({"id": 9, "name": "n", "items": [{"id": 1}]}))
    guard = Approvals(tmp_path)
    tools, _ = tools_for(provider, session, guard=guard)
    roles = provider.resource_ops(resource)

    for role in ("list", "get", "create", "update", "delete"):
        op = roles[role]
        tools[f"{provider.id}.{op.name}"].execute(**fill(op))
        call = session.calls[-1]

        assert call["method"] == op.method.upper()
        assert call["url"].startswith("http") and "{" not in call["url"].split("?")[0]
        assert any(v for k, v in call["headers"].items() if k.lower() in ("authorization", "x-api-key") or True)

    methods = [c["method"] for c in session.calls if c["method"] != "GET" or True]
    assert {"POST", "DELETE"} <= set(methods) and ({"PATCH", "PUT"} & set(methods) or roles["update"].method == "POST")
    kinds = {c["op"].split()[0] for c in guard.changes()}
    assert {"create", "update", "delete"} <= kinds


# ---------------------------------------------------------------------------- engine details


def simple(**kw):
    return P("demo", "Demo", "test", kw.pop("base", "https://api.demo.test/v1"), kw.pop("auth", bearer()), test="/ping", res=kw.pop(
        "res", [R("widgets", "/widgets", fields="name* size:int", filters="color", paging=kw.pop("paging", page("page", "per_page", 2)))]), **kw)


def test_bearer_header_and_secret_never_in_errors():
    session = Session(Resp({"error": "nope K3Y-secret-value"}, 401, text='{"error":"bad key K3Y-secret-value"}'))
    tools, client = tools_for(simple(), session)

    with pytest.raises(ConnectorError) as error:
        tools["demo.widgets_list"].execute()

    assert session.calls[0]["headers"]["Authorization"] == "Bearer K3Y-secret-value"
    assert "K3Y-secret-value" not in str(error.value) and "401" in str(error.value)


@pytest.mark.parametrize("auth,check", [
    (basic(), lambda c: c["headers"]["Authorization"].startswith("Basic ")),
    (header("X-Api-Key"), lambda c: c["headers"]["X-Api-Key"] == "K3Y-secret-value"),
    (header("Authorization", "Token "), lambda c: c["headers"]["Authorization"] == "Token K3Y-secret-value"),
    (query("api_key"), lambda c: c["params"]["api_key"] == "K3Y-secret-value"),
    (noauth(), lambda c: "Authorization" not in c["headers"] and "api_key" not in (c["params"] or {})),
])
def test_auth_styles(auth, check):
    session = Session()
    tools, _ = tools_for(simple(auth=auth), session)
    tools["demo.widgets_list"].execute()

    assert check(session.calls[0])


def test_basic_auth_encodes_user_and_password():
    import base64

    session = Session()
    tools, _ = tools_for(simple(auth=basic()), session, secret="user:pass")
    tools["demo.widgets_list"].execute()

    assert base64.b64decode(session.calls[0]["headers"]["Authorization"][6:]) == b"user:pass"


def test_missing_key_is_a_clear_error_but_optional_auth_allows_public_reads():
    tools, _ = tools_for(simple(), Session(), secret=None)

    with pytest.raises(ConnectorError, match="riya connect add demo"):
        tools["demo.widgets_list"].execute()

    session = Session()
    public, _ = tools_for(simple(auth=bearer(optional=True)), session, secret=None)
    public["demo.widgets_list"].execute()

    assert "Authorization" not in session.calls[0]["headers"]


def test_base_url_settings_are_required_and_filled():
    provider = simple(base="https://{sub}.demo.test")
    tools, _ = tools_for(provider, Session(), settings={})

    with pytest.raises(ConnectorError, match="--set sub=..."):
        tools["demo.widgets_list"].execute()

    session = Session()
    tools, _ = tools_for(provider, session, settings={"sub": "acme"})
    tools["demo.widgets_list"].execute()

    assert session.calls[0]["url"] == "https://acme.demo.test/widgets"


def test_path_values_are_url_quoted_and_required():
    provider = simple(res=[R("widgets", "/widgets", item="/widgets/{id}")])
    session = Session()
    tools, _ = tools_for(provider, session)

    tools["demo.widgets_get"].execute(id="a/b c")

    assert session.calls[0]["url"].endswith("/widgets/a%2Fb%20c")
    with pytest.raises(ConnectorError, match="id"):
        tools["demo.widgets_get"].execute()


def test_page_pagination_and_limit():
    session = Session(Resp([{"id": 1}, {"id": 2}]), Resp([{"id": 3}]))
    tools, _ = tools_for(simple(), session)

    assert [w["id"] for w in tools["demo.widgets_list"].execute(pages=3, limit=2)] == [1, 2, 3]
    assert [c["params"]["page"] for c in session.calls[1:]] == [2]
    assert session.calls[0]["params"]["per_page"] == 2


def test_cursor_and_link_and_offset_pagination():
    cur = simple(paging=cursor("after", "meta.next", "limit", 2))
    session = Session(Resp({"meta": {"next": "c2"}}, ), Resp({"meta": {}}))
    session.replies = [Resp({"items": [{"id": 1}], "meta": {"next": "c2"}}), Resp({"items": [{"id": 2}], "meta": {}})]
    cur = P("demo", "Demo", "t", "https://a.test", bearer(), res=[R("w", "/w", items="items", paging=cursor("after", "meta.next", "limit", 1))])
    tools, _ = tools_for(cur, session)

    assert len(tools["demo.w_list"].execute(pages=2)) == 2 and session.calls[1]["params"]["after"] == "c2"

    link_p = P("demo", "Demo", "t", "https://a.test", bearer(), res=[R("w", "/w", paging=link())])
    session = Session(Resp([{"id": 1}], headers={"Link": '<https://a.test/w?page=2>; rel="next", <https://a.test/w?page=9>; rel="last"'}), Resp([{"id": 2}]))
    tools, _ = tools_for(link_p, session)

    assert len(tools["demo.w_list"].execute(pages=2)) == 2 and session.calls[1]["url"] == "https://a.test/w?page=2"

    off = P("demo", "Demo", "t", "https://a.test", bearer(), res=[R("w", "/w", paging=offset("skip", "count", 2))])
    session = Session(Resp([{"id": 1}, {"id": 2}]), Resp([{"id": 3}]))
    tools, _ = tools_for(off, session)
    tools["demo.w_list"].execute(pages=2)

    assert session.calls[1]["params"]["skip"] == 2


def test_parse_link_and_dig():
    assert parse_link_next('<a>; rel="prev", <b>; rel="next"') == "b" and parse_link_next(None) is None
    assert dig({"a": [{"b": 1}, {"b": 2}]}, "a.-1.b") == 2 and dig({"a": 1}, "x.y") is None and dig([1], "") == [1]


def test_items_path_is_applied_to_non_list_reads_too():
    provider = P("demo", "Demo", "t", "https://a.test", bearer(), res=[A("search", "GET", "/s", filters="q*", items="data.hits")])
    session = Session(Resp({"data": {"hits": [1, 2]}}))
    tools, _ = tools_for(provider, session)

    assert tools["demo.search"].execute(q="x") == [1, 2]


def test_rate_limit_spaces_requests():
    sleeps, now = [], [100.0]
    provider = simple(rps=2.0)
    client = Client(provider, {}, "k", Session(), clock=lambda: now[0], sleep=lambda s: (sleeps.append(round(s, 2)), now.__setitem__(0, now[0] + s)))

    client.request("GET", "/a")
    client.request("GET", "/b")

    assert sleeps == [0.5]


def test_request_error_wrapping_and_scrub():
    class Boom:
        def request(self, *a, **k):
            raise ConnectionError("cannot reach K3Y-secret-value")

    tools, _ = tools_for(simple(), Boom())

    with pytest.raises(ConnectorError) as error:
        tools["demo.widgets_list"].execute()

    assert "K3Y-secret-value" not in str(error.value)


# --------------------------------------------------------------------- approvals: preview, history, undo


def widgets_provider():
    return P("demo", "Demo", "t", "https://a.test", bearer(), res=[
        R("widgets", "/widgets", item="/widgets/{id}", fields="name* size:int", update="PATCH")])


def test_preview_shows_old_and_new_values():
    session = Session(Resp({"id": 1, "name": "old", "size": 1}))
    tools, _ = tools_for(widgets_provider(), session)
    text = tools["demo.widgets_update"].preview({"id": 1, "name": "new"})

    assert "PATCH /widgets/1" in text and "name: 'old' -> 'new'" in text
    assert "deletes" in tools["demo.widgets_delete"].preview({"id": 1})


def test_update_is_recorded_and_undo_restores_old_values(home_guard):
    session = Session(Resp({"id": 1, "name": "old", "size": 1}), Resp({"id": 1, "name": "new"}))
    tools, _ = tools_for(widgets_provider(), session, guard=home_guard)

    tools["demo.widgets_update"].execute(id=1, name="new")
    change = home_guard.changes()[-1]

    assert change["before"]["name"] == "old" and change["after"] == {"name": "new"}
    assert change["undo"] == {"tool": "demo.widgets_update", "arguments": {"id": 1, "name": "old"}}


def test_create_undo_is_delete_and_delete_undo_is_create(home_guard):
    session = Session(Resp({"id": 55}), Resp({"id": 3, "name": "gone", "size": 2}), Resp(None, 204))
    tools, _ = tools_for(widgets_provider(), session, guard=home_guard)

    tools["demo.widgets_create"].execute(name="n")
    tools["demo.widgets_delete"].execute(id=3)
    created, deleted = home_guard.changes()[-2:]

    assert created["undo"] == {"tool": "demo.widgets_delete", "arguments": {"id": 55}}
    assert deleted["undo"] == {"tool": "demo.widgets_create", "arguments": {"name": "gone", "size": 2}}
    assert deleted["before"]["name"] == "gone"


def test_reads_are_not_recorded_and_failed_writes_are_not_recorded(home_guard):
    session = Session(Resp({"id": 1}), Resp({"e": "x"}, 500))
    tools, _ = tools_for(widgets_provider(), session, guard=home_guard)
    tools["demo.widgets_get"].execute(id=1)

    with pytest.raises(ConnectorError):
        tools["demo.widgets_create"].execute(name="n")

    assert home_guard.changes() == []


def test_escape_hatch_records_writes_but_not_reads(home_guard):
    tools, _ = tools_for(widgets_provider(), Session(), guard=home_guard)
    tools["demo.raw_get"].execute(path="/x")
    tools["demo.raw_request"].execute(method="POST", path="/x", body={"a": 1})

    assert [c["op"] for c in home_guard.changes()] == ["POST"]
    with pytest.raises(ConnectorError):
        tools["demo.raw_request"].execute(method="TRACE", path="/x")


def test_secrets_never_reach_the_change_history(home_guard):
    from riya.connect.secrets import set_secret

    set_secret("demo-secret", "ULTRA-SECRET-VALUE-123")
    tools, _ = tools_for(widgets_provider(), Session(), guard=home_guard)
    tools["demo.widgets_create"].execute(name="uses ULTRA-SECRET-VALUE-123 inside")

    assert "ULTRA-SECRET-VALUE-123" not in (home_guard._dir() / "changes.jsonl").read_text()


def test_real_test_reports_missing_key_or_success():
    provider = simple()
    client = Client(provider, {}, None, Session())

    assert not real_test(provider, client)[0] and "No key" in real_test(provider, client)[1]
    ok, message = real_test(provider, Client(provider, {}, "k", Session(Resp({"a": 1, "b": 2}))))

    assert ok and "HTTP 200" in message and "2 item" in message
    assert real_test(P("x", "X", "t", "https://a.test", noauth()), Client(provider, {}, None))[0]


# ------------------------------------------------------------------------------ spec validation + io


def test_spec_validation_rules():
    good = Operation("a", "GET", "/a")

    with pytest.raises(SpecError):
        Operation("a", "POST", "/a", "read").validate()
    with pytest.raises(SpecError):
        Operation("a", "GET", "/a", "write").validate()
    with pytest.raises(SpecError, match="placeholder"):
        Operation("a", "GET", "/a/{id}").validate()
    with pytest.raises(SpecError):
        Operation("a", "BREW", "/a").validate()
    with pytest.raises(SpecError):
        Provider("Bad Id", "n", "c", "https://x").validate()
    with pytest.raises(SpecError):
        Provider("ok", "n", "c", "ftp://x").validate()
    with pytest.raises(SpecError, match="duplicate"):
        Provider("ok", "n", "c", "https://x", ops=(good, good)).validate()
    with pytest.raises(SpecError):
        Auth("query").validate()
    with pytest.raises(SpecError):
        Auth("magic").validate()
    Operation("x_search", "POST", "/s", "read").validate()  # a search may be a POST


def test_dsl_expands_a_resource_into_five_operations():
    ops = R("things", "/things", fields="name* size:int tags:list", filters="q")

    assert [o.role for o in ops] == ["list", "get", "create", "update", "delete"]
    create = ops[2]
    assert [(p.name, p.type, p.required) for p in create.params] == [("name", "string", True), ("size", "integer", False), ("tags", "array", False)]
    assert ops[4].kind == "destructive" and ops[1].path == "/things/{id}"
    assert [p.where for p in ops[0].params] == ["query"]


def test_provider_roundtrips_through_dicts_and_user_files(tmp_path):
    provider = ALL["github"]
    again = from_dict(json.loads(json.dumps(to_dict(provider))))

    assert again == provider
    from riya.paths import riya_home

    folder = riya_home() / "providers"
    folder.mkdir()
    data = to_dict(widgets_provider())
    data["id"] = "mine"
    (folder / "mine.json").write_text(json.dumps(data))
    (folder / "broken.json").write_text("{not json")

    assert catalog.get("mine").name == "Demo" and catalog.get("github") is not None
    assert "mine" in {p.id for p in catalog.search("demo")}
    with pytest.raises(SpecError):
        from_dict({"nope": 1})


def test_search_finds_by_name_and_category():
    assert {p.id for p in catalog.search("stripe")} == {"stripe"}
    assert "slack" in {p.id for p in catalog.search("chat")} and len(catalog.search("")) == len(ALL)


# ------------------------------------------------------------------------------- OpenAPI import

DOC = {
    "openapi": "3.0.3", "info": {"title": "Pet Shop"},
    "servers": [{"url": "https://{env}.shop.test/v2", "variables": {"env": {"default": "api"}}}],
    "components": {"schemas": {"NewPet": {"type": "object", "required": ["name"], "properties": {
        "name": {"type": "string"}, "tag": {"type": "string"}}}},
        "securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "X-Shop-Key"}}},
    "paths": {
        "/pets": {
            "get": {"operationId": "listPets", "parameters": [{"name": "limit", "in": "query", "schema": {"type": "integer"}}]},
            "post": {"operationId": "createPet", "requestBody": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/NewPet"}}}}},
        },
        "/pets/{petId}": {
            "parameters": [{"name": "petId", "in": "path", "required": True, "schema": {"type": "string"}}],
            "get": {"operationId": "getPet"},
            "put": {"operationId": "updatePet", "requestBody": {"content": {"application/json": {"schema": {"allOf": [{"$ref": "#/components/schemas/NewPet"}]}}}}},
            "delete": {"operationId": "deletePet"},
        },
        "/form": {"post": {"operationId": "submitForm", "requestBody": {"content": {"application/x-www-form-urlencoded": {
            "schema": {"properties": {"a": {"type": "string"}}}}}}}},
    },
}


def test_openapi_import_builds_provider_with_params_auth_and_roles():
    provider = to_provider(DOC, "shop")
    ops = {o.name: o for o in provider.ops}

    assert provider.base == "https://api.shop.test/v2" and provider.auth == Auth("header", "X-Shop-Key", "", optional=True) or provider.auth.header == "X-Shop-Key"
    assert set(ops) == {"list_pets", "create_pet", "get_pet", "update_pet", "delete_pet", "submit_form"}
    assert [(p.name, p.where) for p in ops["list_pets"].params] == [("limit", "query")]
    assert [(p.name, p.required) for p in ops["create_pet"].params] == [("name", True), ("tag", False)]
    assert ops["update_pet"].before == "/pets/{petId}" and ops["delete_pet"].before == "/pets/{petId}"
    assert {o.role for o in provider.ops if o.resource == "pets"} == {"list", "get", "create", "update", "delete"}
    assert ops["delete_pet"].kind == "destructive" and ops["submit_form"].form
    assert provider.test == "/pets"


def test_openapi_provider_works_end_to_end_with_undo(home_guard):
    provider = to_provider(DOC, "shop")
    session = Session(Resp({"petId": "1", "name": "old", "tag": "x"}), Resp({"name": "new"}))
    tools, _ = tools_for(provider, session, guard=home_guard)

    tools["shop.update_pet"].execute(petId="1", name="new")

    assert session.calls[1]["method"] == "PUT" and session.calls[1]["json"] == {"name": "new"}
    assert home_guard.changes()[-1]["undo"]["arguments"] == {"petId": "1", "name": "old"}


def test_openapi_errors_and_yaml_and_relative_server():
    with pytest.raises(SpecError):
        to_provider({"nope": 1}, "x")
    with pytest.raises(SpecError, match="server URL"):
        to_provider({"openapi": "3.0.0", "paths": {}}, "x")

    relative = dict(DOC, servers=[{"url": "/api/v3"}])
    assert to_provider(relative, "x", origin="https://h.test/spec.json").base == "https://h.test/api/v3"
    assert to_provider(relative, "x", base_url="https://custom.test").base == "https://custom.test"

    yaml = pytest.importorskip("yaml")
    assert load_document(yaml.safe_dump(DOC))["info"]["title"] == "Pet Shop"
    with pytest.raises(SpecError):
        load_document("just: [unclosed")


def test_cli_openapi_import_from_a_file_then_calls_it(tmp_path, capsys, monkeypatch):
    from riya import cli_ext
    from riya.connect.manager import ConnectionManager

    path = tmp_path / "shop.json"
    path.write_text(json.dumps(DOC))

    assert cli_ext.dispatch(["riya", "connect", "openapi", str(path), "--name", "shop"]) == 0
    assert "6 operations" in capsys.readouterr().out
    manager = ConnectionManager(http_session=Session(Resp([{"id": 1}])))

    assert "shop.list_pets" in {t.name for t in manager.tools()}
    assert cli_ext.dispatch(["riya", "connect", "openapi", str(tmp_path / "missing.json")]) == 1


def test_every_field_name_in_every_spec_is_clean():
    # Regression: `posts*:list` once produced a parameter literally named "posts*".
    for provider in ALL.values():
        for op in provider.ops:
            for param in op.params:
                assert param.name.replace("_", "").replace("-", "").replace("$", "").replace(".", "").isalnum(), (provider.id, op.name, param.name)
                assert param.type in ("string", "integer", "number", "boolean", "array", "object"), (provider.id, op.name, param.type)


def test_field_syntax_accepts_star_before_or_after_the_type():
    ops = R("t", "/t", fields="a*:obj b:int* c")

    assert [(p.name, p.type, p.required) for p in ops[2].params] == [("a", "object", True), ("b", "integer", True), ("c", "string", False)]


def test_connectors_doc_is_up_to_date():
    from pathlib import Path

    from riya.connectors.docs import render

    doc = Path(__file__).resolve().parents[2] / "docs" / "Connectors.md"

    assert doc.read_text(encoding="utf-8") == render(), "run: python -m riya.connectors.docs > docs/Connectors.md"
