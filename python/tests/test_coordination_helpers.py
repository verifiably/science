import pytest

from science.refusal import Refused


def _refused(call, code="invalid-input"):
    with pytest.raises(Refused) as caught:
        call()
    assert caught.value.refusal.code == code
    return caught.value.refusal


@pytest.mark.parametrize("text", [
    "version: science.view-query.v1\nclauses: []\n",
    '{"version": "science.view-query.v1", "clauses": []}',
])
def test_query_text_parses_yaml_or_json_to_a_mapping(text):
    from science.coordination import parse_query_text
    assert parse_query_text(text) == {"version": "science.view-query.v1", "clauses": []}


@pytest.mark.parametrize("text", ["- a\n", "3", "", "{unclosed"])
def test_query_text_that_is_not_a_mapping_refuses(text):
    from science.coordination import parse_query_text
    _refused(lambda: parse_query_text(text))


def test_addresses_parse_by_shape():
    from science.coordination import parse_address
    project, local = "a" * 32, "b" * 32
    assert str(parse_address(f"coord:{project}", subordinate=False)) == f"coord:{project}"
    assert str(parse_address(f"coord:{project}/{local}", subordinate=True)) == f"coord:{project}/{local}"
    _refused(lambda: parse_address(f"coord:{project}", subordinate=True))
    _refused(lambda: parse_address(f"coord:{project}/{local}@{'c' * 32}", subordinate=True))
    _refused(lambda: parse_address("health", subordinate=False))


def test_current_project_refuses_without_a_selection(certified_work):
    from helpers.world import build_fixture_world
    from science.config import ReadContext
    refusal = _refused(lambda: ReadContext.open(build_fixture_world(certified_work)).current_project(),
                       code="no-current-project")
    assert "project-select" in refusal.message and "reuse" not in refusal.message


def test_content_strips_every_identity_field_by_name():
    from beliefs import stored
    from nodes.core.node import Node

    from science.coordination import content_of

    shared = Node(id="question:" + "a" * 32 + "." + "c" * 32, uid="c" * 32, kind="question", title="q", body="b",
                  facets={stored.COORDINATION_FACET: {"view_id": "a" * 32, "author": "x", "at": "t", "query": {}}})
    scoped = Node(id="task:" + "a" * 32 + "." + "b" * 32 + "." + "c" * 32, uid="c" * 32, kind="task", title="t",
                  body="", facets={stored.COORDINATION_FACET: {"project": "a" * 32, "local": "b" * 32,
                                                               "author": "x", "at": "t", "status": "open"}})
    assert content_of(shared) == {"name": "q", "body": "b", "author": "x", "at": "t", "query": {}}
    assert content_of(scoped) == {"name": "t", "body": "", "author": "x", "at": "t", "status": "open"}


@pytest.mark.parametrize("divergent", [False, True])
def test_a_project_input_refuses_a_shared_root_naming_its_kind(certified_work, divergent):
    from beliefs.coordination import CoordinationAddress
    from helpers.world import coordination_rig, fork_view, mint_view
    from science.coordination import resolve_project_ref

    with coordination_rig(certified_work, ("question", "revise"), coordination=4) as (d, ctx):
        view = mint_view(d)
        if divergent:
            fork_view(ctx, view)
        refusal = _refused(lambda: resolve_project_ref(ctx, str(view)), code="unknown-project")
    assert refusal.data["kind"] == "question" and "question" in refusal.message
    assert isinstance(view, CoordinationAddress) and (len(refusal.data.get("tips", ())) == 2) == divergent
