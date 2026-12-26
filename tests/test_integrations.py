"""ORCID, quality assurance, COAR Notify and harvesting. test_server_integrations.py checks them on a real DSpace."""

import json

import pytest

from dspace import DSpaceApiError
from dspace import HarvestFormat
from dspace import NotifyPattern
from dspace import NotifyService
from dspace import OrcidMode
from dspace import OrcidProfileData
from dspace import QualityEventStatus
from dspace import Suggestion
from dspace import WorkspaceItem

API = "/server/api"
SERVICE = {
    "id": 1,
    "name": "Reviews",
    "description": None,
    "url": "http://example.org",
    "ldnUrl": "http://example.org/inbox",
    "enabled": True,
    "score": 0.5,
    "lowerIp": "10.0.0.1",
    "upperIp": "10.0.0.9",
    "notifyServiceInboundPatterns": [{"pattern": "request-review", "constraint": None, "automatic": False}],
}


def page(name, *objects):
    count = len(objects)
    details = {"size": 20, "totalElements": count, "totalPages": 1, "number": 0}
    return {"_embedded": {name: list(objects)}, "_links": {}, "page": details}


def sent(server):
    return json.loads(server.last["body"])


# ORCID


def test_chooses_what_goes_to_orcid(server, logged_in):
    preferences = {"mode": "BATCH", "publicationsPreference": "ALL", "profilePreferences": ["IDENTIFIERS"]}
    profile = {"id": "e", "visible": True, "orcid": "0000-0002-1825-0097", "orcidSynchronization": preferences}
    server.replies["PATCH", f"{API}/eperson/profiles/e"] = profile
    changed = logged_in.set_orcid_preferences(
        "e", mode=OrcidMode.BATCH, publications=True, fundings=False, profile=list(OrcidProfileData)
    )
    assert changed.orcidSynchronization.profilePreferences == [OrcidProfileData.IDENTIFIERS]
    assert {change["path"]: change["value"] for change in sent(server)} == {
        "/orcid/mode": "BATCH",
        "/orcid/publications": "ALL",
        "/orcid/fundings": "DISABLED",
        "/orcid/profile": "BIOGRAPHICAL,IDENTIFIERS",
    }
    # An empty list is for nothing, and None is for not changing it
    logged_in.set_orcid_preferences("e", profile=[])
    assert sent(server) == [{"op": "replace", "path": "/orcid/profile", "value": ""}]


def test_tells_when_orcid_refuses(server, logged_in):
    server.replies["POST", f"{API}/eperson/orcidhistories"] = {"id": 2, "status": 409, "responseMessage": "Conflict"}
    answer = logged_in.send_to_orcid(1, force_addition=True)
    assert (answer.successful, answer.responseMessage) == (False, "Conflict")
    assert server.last["body"].decode() == f"{server.url}api/eperson/orcidqueues/1"
    assert server.last["query"] == {"forceAddition": ["true"]}
    logged_in.send_to_orcid(1)
    assert server.last["query"] == {}


def test_reads_the_orcid_queue_by_either_name(server, logged_in):
    path = f"{API}/eperson/orcidqueues/search/findByProfileItem"
    for name in "orcidqueues", "orcidQueues":
        server.replies["GET", path] = page(name, {"id": 1, "description": "An article", "operation": "INSERT"})
        assert [entry.description for entry in logged_in.get_orcid_queue("i").objects] == ["An article"]


# Quality assurance


def test_asks_for_the_topics_of_an_item(server, logged_in):
    topics = f"{API}/integration/qualityassurancetopics/search"
    topic = {"id": "openaire:ENRICH!MORE!PID:i", "name": "ENRICH/MORE/PID", "totalEvents": 1}
    server.replies["GET", f"{topics}/bySource"] = server.replies["GET", f"{topics}/byTarget"] = page(
        "qualityassurancetopics", topic
    )
    logged_in.get_quality_topics("openaire")
    assert server.last["path"] == f"{topics}/bySource"
    [found] = logged_in.get_quality_topics("openaire", "i").objects
    assert (server.last["path"], server.last["query"]["target"]) == (f"{topics}/byTarget", ["i"])

    event = {"id": "1", "topic": topic["name"], "trust": "0.375", "status": "PENDING"}
    server.replies["GET", f"{API}/integration/qualityassuranceevents/search/findByTopic"] = page(
        "qualityassuranceevents", {**event, "message": {"type": "doi", "value": "10.1/1", "abstract": None}}
    )
    [event] = logged_in.get_quality_events(found).objects
    assert server.last["query"]["topic"] == [topic["id"]]
    assert (event.trust, event.message) == (0.375, {"type": "doi", "value": "10.1/1"})


def test_decides_an_event(server, logged_in):
    event = {"id": "1", "topic": "ENRICH/MORE/PID", "status": "ACCEPTED"}
    server.replies["PATCH", f"{API}/integration/qualityassuranceevents/1"] = event
    assert logged_in.decide_quality_event("1", QualityEventStatus.ACCEPTED).message == {}
    assert sent(server) == [{"op": "replace", "path": "/status", "value": "ACCEPTED"}]


def test_asks_for_a_correction(server, logged_in):
    event = {"id": "1", "topic": "REQUEST/WITHDRAWN", "status": "PENDING", "message": {"reason": "Wrong file"}}
    server.replies["POST", f"{API}/integration/qualityassuranceevents"] = event
    assert logged_in.request_correction("i", "request-withdrawn", "Wrong file").message == {"reason": "Wrong file"}
    assert server.last["query"] == {"correctionType": ["request-withdrawn"], "target": ["i"]}
    assert sent(server) == {"reason": "Wrong file"}


def test_does_not_hide_other_errors_of_a_related_item(server, logged_in):
    with pytest.raises(DSpaceApiError, match="404"):
        logged_in.set_quality_event_related_item("1", "i")


def test_accepts_a_suggestion(server, logged_in):
    server.replies["POST", f"{API}/submission/workspaceitems"] = {"id": 5, "type": "workspaceitem"}
    # The address that the server gives itself can be another one
    uri = "http://other-name.example.org/server/api/integration/externalsources/openaire/entryValues/1"
    suggestion = Suggestion(id="openaire:i:1", source="openaire", externalSourceUri=uri)
    assert logged_in.accept_suggestion(suggestion, "c").id == 5
    assert server.last["body"].decode() == f"{server.url}api/integration/externalsources/openaire/entryValues/1"
    assert server.last["query"] == {"owningCollection": ["c"]}


# COAR Notify


def test_writes_a_service(server, logged_in):
    server.replies["POST", f"{API}/ldn/ldnservices"] = SERVICE
    patterns = [NotifyPattern(pattern="request-review")]
    service = logged_in.create_notify_service(
        "R", "http://example.org/inbox", "10.0.0.1", "10.0.0.9", patterns=patterns
    )
    # The server fails later when there is null in place of an empty text
    assert sent(server)["notifyServiceInboundPatterns"] == [
        {"pattern": "request-review", "constraint": "", "automatic": False}
    ]
    # DSpace 8 refuses what it doesn't know
    assert "usesActorEmailId" not in sent(server)
    assert service.notifyServiceInboundPatterns == patterns


def test_changes_only_what_is_different(server, logged_in):
    path = f"{API}/ldn/ldnservices/1"
    server.replies["GET", path] = server.replies["PATCH", path] = SERVICE
    service = NotifyService(**SERVICE)
    logged_in.update_notify_service(service)
    assert server.count("PATCH", path) == 0

    endorsement = NotifyPattern(pattern="request-endorsement")
    changes = {"ldnUrl": "http://example.org/2", "url": None, "description": "Open", "score": 0.9}
    logged_in.update_notify_service(
        service.model_copy(update={**changes, "notifyServiceInboundPatterns": [endorsement]})
    )
    assert [(change["op"], change["path"], change.get("value")) for change in sent(server)] == [
        ("replace", "/ldnurl", "http://example.org/2"),
        ("remove", "/url", None),
        ("add", "/description", "Open"),
        ("remove", "/score", None),
        ("add", "/score", 0.9),
        ("remove", "notifyServiceInboundPatterns", None),
        ("add", "notifyServiceInboundPatterns/-", endorsement.model_dump()),
    ]


def test_replaces_the_services_of_a_submission(server, logged_in):
    section = {"id": "notify", "sectionType": "coarnotify", "mandatory": False}
    server.replies["GET", f"{API}/config/submissiondefinitions/traditional"] = {
        "id": "traditional",
        "name": "traditional",
        "isDefault": True,
        "_embedded": {"sections": {"_embedded": {"sections": [section]}}},
    }
    submission = {
        "id": 1,
        "type": "workspaceitem",
        "sections": {"notify": {"request-review": [4, 5], "request-ingest": [6]}},
        "_embedded": {"submissionDefinition": {"id": "traditional"}},
    }
    server.replies["PATCH", f"{API}/submission/workspaceitems/1"] = submission
    logged_in.set_submission_notify_services(WorkspaceItem(**submission), "request-review", [NotifyService(**SERVICE)])
    assert [(change["op"], change["path"], change.get("value")) for change in sent(server)] == [
        ("remove", "/sections/notify/request-review/1", None),
        ("remove", "/sections/notify/request-review/0", None),
        ("add", "/sections/notify/request-review/-", [1]),
    ]


def test_sends_a_notification(server, logged_in):
    server.replies["POST", "/server/ldn/inbox"] = None
    logged_in.send_notification({"id": "urn:uuid:1"})
    assert server.last["headers"]["Content-Type"] == "application/ld+json"
    assert sent(server) == {"id": "urn:uuid:1"}


def test_an_item_without_requests(server, logged_in):
    server.replies["GET", f"{API}/ldn/notifyrequests/i"] = {"notifyStatus": None, "itemuuid": "i"}
    assert logged_in.get_notify_requests("i") == []


# Harvesting and DOI


def test_sets_up_harvesting(server, logged_in):
    path = f"{API}/core/collections/c/harvester"
    server.replies["PUT", path] = {"harvest_type": "METADATA_ONLY", "oai_source": "http://example.org/oai"}
    logged_in.set_collection_harvest("c", "http://example.org/oai", metadata_format=HarvestFormat(id="qdc"))
    assert sent(server) == {
        "harvest_type": "METADATA_ONLY",
        "oai_source": "http://example.org/oai",
        "oai_set_id": "all",
        "metadata_config_id": "qdc",
    }
    # The server answers nothing to this one when there was no harvesting
    server.replies["PUT", path] = None
    logged_in.unset_collection_harvest("c")
    assert sent(server) == {"harvest_type": "NONE"}


def test_reads_the_formats_as_in_the_contract_and_in_the_server(server, logged_in):
    for name in "nameSpace", "namespace":
        config = {"id": "dc", "label": "Simple Dublin Core", name: "http://example.org/dc"}
        server.replies["GET", f"{API}/config/harvestermetadata"] = {"configs": [config]}
        assert logged_in.get_harvest_formats()[0].namespace == "http://example.org/dc"


def test_registers_a_doi(server, logged_in):
    server.replies["POST", f"{API}/pid/identifiers"] = {"value": "doi:10.1/1", "identifierType": "doi"}
    assert logged_in.register_doi("i").value == "doi:10.1/1"
    assert server.last["query"] == {"type": ["doi"]}
    assert server.last["body"].decode() == f"{server.url}api/core/items/i"
