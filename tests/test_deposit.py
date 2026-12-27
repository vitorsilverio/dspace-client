"""Submissions, tasks and relationships. test_server_deposit.py checks the same on a real DSpace."""

import datetime
import json

import pytest
from conftest import DSO

from dspace import AccessCondition
from dspace import ClaimedTask
from dspace import CopyMetadata
from dspace import Metadata
from dspace import WorkflowItem
from dspace import WorkspaceItem

API = "/server/api"
SELF = {"self": {"href": "http://other-name.example.org/server/api/x"}}
SUBMISSION = {
    "id": 1,
    "type": "workspaceitem",
    "errors": [{"message": "error.validation.required", "paths": ["/sections/one/dc.title"]}],
    "sections": {
        "collection": "c",
        "one": {"dc.subject": [{"value": "physics"}]},
        "files": {"primary": None, "files": [{"uuid": "a", "metadata": {}}, {"uuid": "b", "metadata": {}}]},
        "license": {"granted": False, "url": None},
    },
    "_embedded": {"submissionDefinition": {"id": "short", "name": "short"}},
}
SECTIONS = {
    "one": "submission-form",
    "two": "submission-form",
    "files": "upload",
    "license": "license",
    "access": "accessCondition",
}


def form(name, *fields):
    rows = [{"fields": [{"label": field, "selectableMetadata": [{"metadata": field}]}]} for field in fields]
    return {"id": name, "name": name, "rows": rows}


@pytest.fixture
def submissions(server):
    """A server with a submission that has two forms."""
    sections = [{"id": name, "sectionType": kind} for name, kind in SECTIONS.items()]
    server.replies |= {
        ("GET", f"{API}/config/submissiondefinitions/short"): {
            "id": "short",
            "name": "short",
            "_embedded": {"sections": {"_embedded": {"sections": sections}}},
        },
        ("GET", f"{API}/config/submissionforms/one"): form("one", "dc.title", "dc.subject"),
        ("GET", f"{API}/config/submissionforms/two"): form("two", "dc.subject", "dc.description.abstract"),
        ("PATCH", f"{API}/submission/workspaceitems/1"): SUBMISSION,
        ("POST", f"{API}/submission/workspaceitems/1"): SUBMISSION,
        ("POST", f"{API}/submission/workspaceitems"): SUBMISSION,
        ("POST", f"{API}/workflow/workflowitems"): None,
    }
    return server


def test_reads_what_people_need_from_a_submission():
    submission = WorkspaceItem(**SUBMISSION)
    assert [value.value for value in submission.metadata["dc.subject"]] == ["physics"]
    assert [file.uuid for file in submission.files] == ["a", "b"]
    assert submission.errors[0].paths == ["/sections/one/dc.title"]


def test_fills_in_the_form_that_has_each_field(submissions, logged_in):
    submission = WorkspaceItem(**SUBMISSION)
    values = {"dc.title": "On light", "dc.description.abstract": "Text", "dc.subject": []}
    assert isinstance(logged_in.fill_submission(submission, values), WorkspaceItem)
    assert json.loads(submissions.last["body"]) == [
        {"op": "add", "path": "/sections/one/dc.title", "value": [{"value": "On light"}]},
        {"op": "add", "path": "/sections/two/dc.description.abstract", "value": [{"value": "Text"}]},
        {"op": "remove", "path": "/sections/one/dc.subject"},
    ]


def test_keeps_who_can_see_the_values_of_a_submission(submissions, logged_in):
    submissions.hides_languages = True
    submission = WorkspaceItem(**SUBMISSION)
    subjects = [{"value": "physics", "securityLevel": 1}, {"value": "optics", "securityLevel": 2}, {"value": "light"}]
    item = {
        **DSO,
        "inArchive": False,
        "discoverable": True,
        "withdrawn": False,
        "type": "item",
        "metadata": {"dc.subject": subjects},
    }
    submissions.replies["GET", f"{API}/submission/workspaceitems/1/item"] = item
    values = ["physics", "light", "new", Metadata(value="open", securityLevel=0)]
    logged_in.fill_submission(submission, {"dc.title": "On light", "dc.subject": values})
    title, subject = json.loads(submissions.last["body"])
    assert title["value"] == [{"value": "On light"}]
    levels = {"physics": 1, "light": 0, "new": 2, "open": 0}
    assert {value["value"]: value["securityLevel"] for value in subject["value"]} == levels

    # The server doesn't say that there is a value that this user can't see
    item["metadata"] = {}
    with pytest.raises(ValueError, match="hides values of dc.subject"):
        logged_in.fill_submission(submission, {"dc.subject": submission.metadata["dc.subject"]})
    logged_in.fill_submission(submission, {"dc.subject": Metadata(value="physics", securityLevel=2)})
    assert submissions.last["method"] == "PATCH"


def test_does_not_send_what_has_no_effect(submissions, logged_in):
    submission = WorkspaceItem(**SUBMISSION)
    logged_in.fill_submission(submission, {"dc.title": []})
    assert "PATCH" not in [request["method"] for request in submissions.requests]


def test_changes_the_right_file(submissions, logged_in):
    submission = WorkspaceItem(**SUBMISSION)
    embargo = AccessCondition(name="embargo", startDate=datetime.date(2030, 1, 31))
    logged_in.set_submission_file_access(submission, submission.files[1], [embargo])
    path = "/sections/files/files/1/accessConditions"
    value = [{"name": "embargo", "startDate": "2030-01-31"}]
    assert json.loads(submissions.last["body"]) == [{"op": "add", "path": path, "value": value}]
    logged_in.remove_submission_file(submission, "a")
    assert json.loads(submissions.last["body"]) == [{"op": "remove", "path": "/sections/files/files/0"}]
    with pytest.raises(ValueError, match="not in this submission"):
        logged_in.remove_submission_file(submission, "c")


def test_finds_the_section_by_its_type(submissions, logged_in):
    submission = WorkspaceItem(**SUBMISSION)
    logged_in.accept_submission_license(submission)
    assert json.loads(submissions.last["body"]) == [{"op": "add", "path": "/sections/license/granted", "value": True}]
    logged_in.set_submission_access(submission, discoverable=False)
    patch = {"op": "replace", "path": "/sections/access/discoverable", "value": False}
    assert json.loads(submissions.last["body"]) == [patch]
    with pytest.raises(ValueError, match="cclicense"):
        logged_in.set_submission_cc_license(submission, "https://creativecommons.org/licenses/by/4.0/")


def test_submission_that_is_archived_at_once(submissions, logged_in):
    assert logged_in.submit(WorkspaceItem(**SUBMISSION)) is None
    assert submissions.last["body"].decode() == f"{submissions.url}api/submission/workspaceitems/1"


def test_submission_from_an_external_source(submissions, logged_in):
    entry = {"id": "10.1/x y", "display": "On light", "metadata": {}, "_links": SELF}
    submissions.replies |= {
        ("GET", f"{API}/integration/externalsources/crossref/entries"): {
            "_embedded": {"externalSourceEntries": [entry]},
            "_links": {},
            "page": {"size": 20, "totalElements": 1, "totalPages": 1, "number": 0},
        }
    }
    found = logged_in.search_external_source("crossref", "light").objects[0]
    assert found.display == "On light"
    assert submissions.last["query"] == {"query": ["light"], "size": ["20"]}
    logged_in.create_submission_from_external_entry("c", found)
    # At the address given to the client, and not at the one in the link
    assert submissions.last["body"].decode() == f"{submissions.url}api/x"
    assert submissions.last["query"] == {"owningCollection": ["c"]}


def test_tasks(server, logged_in):
    server.replies["POST", f"{API}/workflow/claimedtasks/7"] = None
    task = ClaimedTask(id=7)
    logged_in.reject_task(task, "The date is wrong")
    assert server.last["body"] == b"submit_reject=true&reason=The+date+is+wrong"
    logged_in.score_task(task, 4, "Good")
    assert server.last["body"] == b"submit_score=true&score=4&review=Good"
    logged_in.select_reviewers(task, "u", "v")
    assert server.last["body"] == b"submit_select_reviewer=true&eperson=u&eperson=v"


def test_draft_version_in_the_review(server, logged_in):
    path = f"{API}/versioning/versionhistories/3/draftVersion"
    server.replies["GET", path] = {**SUBMISSION, "type": "workflowitem"}
    assert isinstance(logged_in.get_draft_version(3), WorkflowItem)


def test_deleting_a_relationship(server, logged_in):
    server.replies["DELETE", f"{API}/core/relationships/5"] = None
    logged_in.delete_relationship(5)
    assert server.last["query"] == {"copyVirtualMetadata": ["none"]}
    logged_in.delete_relationship(5, CopyMetadata.ALL)
    assert server.last["query"] == {"copyVirtualMetadata": ["all"]}


def test_entries_of_a_vocabulary_are_not_of_a_browse(server, logged_in):
    server.replies["GET", f"{API}/submission/vocabularies/types/entries"] = {
        "_embedded": {"entries": [{"display": "Book", "value": "Book", "type": "vocabularyEntry"}]},
        "_links": {},
        "page": {"size": 20, "totalElements": 1, "totalPages": 1, "number": 0},
    }
    entries = logged_in.get_vocabulary_entries("types", "Boo", exact=False)
    assert entries.objects[0].value == "Book"
    assert server.last["query"] == {"filter": ["Boo"], "exact": ["false"], "size": ["20"]}


def test_submission_from_a_file(server, logged_in):
    server.replies["POST", f"{API}/submission/workspaceitems"] = {"_embedded": {"workspaceitems": [SUBMISSION]}}
    submission = logged_in.create_submission_from_file(DSO["uuid"], b"@article{x}", "article.bib")
    assert submission.id == 1
    assert b'name="file"; filename="article.bib"' in server.last["body"]


def test_group_of_fields(submissions, logged_in):
    # As a DSpace 10 sends it
    inside = [
        {"label": name, "selectableMetadata": [{"metadata": name}]} for name in ("dc.contributor", "x.affiliation")
    ]
    group = {
        "label": "Authors",
        "input": {"type": "inline-group"},
        "rows": [{"fields": inside}],
        "uniqueType": "config.submissionform",
        "selectableMetadata": [{"metadata": "dc.contributor", "label": None, "closed": False}],
    }
    form_two = {"id": "two", "name": "two", "rows": [{"fields": [group]}]}
    submissions.replies["GET", f"{API}/config/submissionforms/two"] = form_two
    [field] = logged_in.get_submission_form("two").fields
    assert [one.label for row in field.rows for one in row.fields] == ["dc.contributor", "x.affiliation"]
    logged_in.fill_submission(WorkspaceItem(**SUBMISSION), {"x.affiliation": "University"})
    assert json.loads(submissions.last["body"])[0]["path"] == "/sections/two/x.affiliation"
