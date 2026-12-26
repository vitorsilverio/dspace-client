"""ORCID, quality assurance, COAR Notify, harvesting and DOI on a real, disposable DSpace, like test_server.py.

The services on the other side are the ones in docker/fake_services.py.
"""

import json
import os
import uuid

import pytest
from test_server import DSpaceClient
from test_server import unique
from test_server import wait_for

from dspace import DSpaceApiError
from dspace import HarvestType
from dspace import Metadata
from dspace import MetadataPatch
from dspace import NotifyPattern
from dspace import OrcidMode
from dspace import OrcidProfileData
from dspace import PatchOperation
from dspace import ProcessStatus
from dspace import QualityEventStatus

pytestmark = pytest.mark.server
SERVER = os.environ.get("DSPACE_URL", "http://localhost:8080/server/")
INBOX = "http://idp:9000/inbox"
OAI = "http://idp:9000/oai"


@pytest.fixture(scope="module")
def client():
    with DSpaceClient(SERVER) as client:
        client.login("admin@example.org", "admin")
        yield client


@pytest.fixture(scope="module")
def version(client):
    """The number of the DSpace version, such as 10."""
    return int(client.api_info.dspaceVersion.split()[1].split(".")[0])


@pytest.fixture
def dspace_8(version):
    if version < 8:
        pytest.skip("Needs DSpace 8")


@pytest.fixture(scope="module")
def community(client):
    community = client.create_community({"dc.title": unique("Community")})
    yield community
    client.delete_community(community)


@pytest.fixture
def collection(client, community):
    return client.create_collection({"dc.title": unique("Collection")}, community)


@pytest.fixture
def people(client, community):
    return client.create_collection({"dc.title": unique("People"), "dspace.entity.type": "Person"}, community)


@pytest.fixture
def item(client, collection):
    return client.create_item({"dc.title": unique("Item")}, collection)


def run(client, process):
    """Wait for a script, and show what it wrote when it fails."""
    process = client.wait_for_process(process, timeout=60, interval=0.5)
    assert process.processStatus == ProcessStatus.COMPLETED, client.get_process_output(process)


# ORCID


@pytest.fixture
def profile_item(client, people):
    """The item of a profile of the administrator, connected with ORCID."""
    me = client.get_current_user()
    # A user can only claim an item with the same email
    person = {"dc.title": unique("Doe"), "dspace.entity.type": "Person", "person.email": me.email}
    client.claim_profile(client.create_item(person, people), me)
    client.connect_orcid(me, "0000-0002-1825-0097")
    yield client.get_profile_item(me)
    client.delete_profile(me)


def test_orcid_connection(client, profile_item):
    me = client.get_current_user()
    profile = client.get_profile(me)
    assert (profile.orcid, profile.orcidSynchronization.mode) == ("0000-0002-1825-0097", OrcidMode.MANUAL)
    with pytest.raises(DSpaceApiError, match="422"):
        client.connect_orcid(me, "wrong")

    chosen = client.set_orcid_preferences(
        me, mode=OrcidMode.BATCH, publications=True, fundings=False, profile=list(OrcidProfileData)
    ).orcidSynchronization
    assert (chosen.mode, chosen.publicationsPreference, chosen.fundingsPreference) == ("BATCH", "ALL", "DISABLED")
    assert set(chosen.profilePreferences) == set(OrcidProfileData)
    assert client.set_orcid_preferences(me, profile=[]).orcidSynchronization.profilePreferences == []
    assert client.disconnect_orcid(me).orcid is None


def test_orcid_queue(client, profile_item):
    client.set_orcid_preferences(client.get_current_user(), profile=[OrcidProfileData.BIOGRAPHICAL])
    words = [
        MetadataPatch(op=PatchOperation.ADD, path="/metadata/dc.subject/-", value=Metadata(value=word))
        for word in ("Libraries", "Archives")
    ]
    client.update_item_metadata(profile_item, words)
    queue = {entry.description: entry for entry in client.get_orcid_queue(profile_item).objects}
    assert set(queue) == {"Libraries", "Archives"}
    entry = client.get_orcid_queue_entry(queue["Libraries"])
    assert (entry.recordType, entry.operation, entry.entityId) == ("KEYWORDS", "INSERT", profile_item.uuid)

    sent = client.send_to_orcid(entry)
    assert (sent.successful, sent.putCode, sent.entityId) == (True, "1234", profile_item.uuid)
    assert client.get_orcid_history_entry(sent).id == sent.id
    client.delete_orcid_queue_entry(queue["Archives"])
    assert client.get_orcid_queue(profile_item).objects == []


# Quality assurance


def test_quality_events(client, dspace_8, collection, item):
    project = client.create_item({"dc.title": unique("Project")}, collection)
    events = [
        {
            "originalId": f"oai:www.openstarts.units.it:{item.handle}",
            "title": item.name,
            "topic": topic,
            "trust": trust,
            "message": message,
        }
        for topic, trust, message in (
            ("ENRICH/MISSING/ABSTRACT", 0.9, {"abstracts[0]": "What it is about"}),
            ("ENRICH/MISSING/PROJECT", 0.5, {"projects[0].title": "Some project", "projects[0].code": "1"}),
        )
    ]
    run(client, client.run_script("import-openaire-events", files={"-f": ("e.json", json.dumps(events).encode())}))

    # The search index takes a moment
    wait_for(lambda: client.get_quality_sources(item).objects)
    assert "openaire" in [source.id for source in client.get_quality_sources().objects]
    assert client.get_quality_source("openaire").totalEvents >= 2
    assert [source.totalEvents for source in client.get_quality_sources(item).objects] == [2]
    assert "ENRICH/MISSING/PROJECT" in [topic.name for topic in client.get_quality_topics("openaire").objects]
    assert client.get_quality_topic("openaire:ENRICH!MISSING!ABSTRACT").name == "ENRICH/MISSING/ABSTRACT"
    topics = {topic.name: topic for topic in client.get_quality_topics("openaire", item).objects}

    [abstract] = client.get_quality_events(topics["ENRICH/MISSING/ABSTRACT"]).objects
    assert (abstract.trust, abstract.message) == (0.9, {"abstract": "What it is about"})
    assert client.get_quality_event(abstract).status == QualityEventStatus.PENDING
    assert client.get_quality_event_item(abstract).uuid == item.uuid
    assert client.decide_quality_event(abstract, QualityEventStatus.ACCEPTED).status == QualityEventStatus.ACCEPTED
    assert client.get_item(item).metadata["dc.description.abstract"][0].value == "What it is about"

    [missing] = client.get_quality_events(topics["ENRICH/MISSING/PROJECT"]).objects
    assert client.get_quality_event_related_item(missing) is None
    client.set_quality_event_related_item(missing, project)
    assert client.get_quality_event_related_item(missing).uuid == project.uuid
    with pytest.raises(DSpaceApiError, match="422"):
        client.set_quality_event_related_item(missing, project)
    client.unset_quality_event_related_item(missing)
    assert client.get_quality_event_related_item(missing) is None
    client.decide_quality_event(missing, QualityEventStatus.REJECTED)


def test_correction_requests(client, dspace_8, item):
    assert {"request-withdrawn", "request-reinstate"} <= {kind.id for kind in client.get_correction_types().objects}
    assert client.get_correction_type("request-withdrawn").topic == "REQUEST/WITHDRAWN"
    assert client.find_correction_type("REQUEST/WITHDRAWN").id == "request-withdrawn"
    assert client.find_correction_type("Unknown") is None
    # What can be asked depends on the item
    assert [kind.id for kind in client.get_correction_types(item).objects] == ["request-withdrawn"]
    request = client.request_correction(item, "request-withdrawn", "The file is of another article")
    assert (request.source, request.message) == ("DSpaceUsers", {"reason": "The file is of another article"})
    wait_for(lambda: client.get_quality_sources(item).objects)
    client.delete_correction_request(request)
    wait_for(lambda: not client.get_quality_sources(item).objects)


def test_suggestions(client, dspace_8, version, collection, people):
    person = client.create_item({"dc.title": "Doe, Jane", "dspace.entity.type": "Person"}, people)
    script, options = "import-loader-suggestions", {"-l": "openaire", "-s": person.uuid}
    if version == 8:
        script, options = "import-openaire-suggestions", {"-s": person.uuid}

    def found():
        # The script only sees people who are already in the search index
        run(client, client.run_script(script, options))
        return client.find_suggestion_targets(person).objects

    [target] = wait_for(found)
    assert (target.source, target.display, target.total) == ("openaire", "Doe, Jane", 1)
    assert client.get_suggestion_target(target).total == 1
    assert client.get_suggestion_target_item(target).uuid == person.uuid
    assert target.id in [other.id for other in client.get_suggestion_targets("openaire").objects]
    assert "openaire" in [source.id for source in client.get_suggestion_sources().objects]
    assert client.get_suggestion_source("openaire").total >= 1

    [suggestion] = client.get_suggestions(person, "openaire").objects
    assert client.get_suggestion(suggestion).display == "Suggested publication"
    assert suggestion.evidences["AuthorNamesScorer"].score == 100
    submission = client.accept_suggestion(suggestion, collection)
    assert submission.metadata["dc.title"][0].value == "Suggested publication"
    client.delete_submission(submission)
    assert client.get_suggestions(person, "openaire").objects == []


def test_discards_a_suggestion(client, dspace_8, version, people):
    person = client.create_item({"dc.title": "Roe, Ann", "dspace.entity.type": "Person"}, people)
    script, options = "import-loader-suggestions", {"-l": "openaire", "-s": person.uuid}
    if version == 8:
        script, options = "import-openaire-suggestions", {"-s": person.uuid}

    def found():
        run(client, client.run_script(script, options))
        return client.get_suggestions(person, "openaire", best_first=False).objects

    [suggestion] = wait_for(found)
    client.discard_suggestion(suggestion)
    # It is not found again
    assert found() == []


# COAR Notify


@pytest.fixture
def reviews(client, dspace_8):
    # Only one service can have each inbox
    for service in client.get_notify_services(size=100).objects:
        client.delete_notify_service(service)
    service = client.create_notify_service(
        "Reviews", INBOX, "0.0.0.0", "255.255.255.255", patterns=[NotifyPattern(pattern="request-review")], score=0.5
    )
    yield service
    client.delete_notify_service(service)


def test_notify_services(client, reviews, version):
    assert (reviews.enabled, reviews.score) == (True, 0.5)
    assert client.find_notify_service(INBOX).id == reviews.id
    assert client.find_notify_service("http://example.org") is None
    assert [service.id for service in client.find_notify_services("request-review").objects] == [reviews.id]

    changes = {
        "name": "Other reviews",
        "description": "Open reviews",
        "url": "http://example.org",
        "ldnUrl": "http://example.org/inbox",
        "score": 0.75,
        "lowerIp": "10.0.0.1",
        "upperIp": "10.0.0.9",
        "enabled": False,
        "notifyServiceInboundPatterns": [
            NotifyPattern(pattern="request-review", automatic=True),
            NotifyPattern(pattern="request-endorsement", constraint="demo_filter"),
        ],
    }
    changed = client.update_notify_service(reviews.model_copy(update=changes))
    assert {name: getattr(changed, name) for name in changes} == changes
    assert client.find_notify_services("request-review").objects == []
    # Back to what it was, without a description
    assert client.update_notify_service(reviews) == reviews
    assert client.update_notify_service(reviews) == reviews


def test_notify_requests(client, collection, reviews):
    options = client.get_submission_notify_options()
    assert options in client.get_all_submission_notify_options().objects
    assert "request-review" in [option.pattern for option in options.patterns]
    submission = client.create_submission(collection)
    submission = client.fill_submission(
        submission, {"dc.title": unique("Article"), "dc.date.issued": "2026", "dc.type": "Article"}
    )
    submission = client.set_submission_notify_services(submission, "request-review", [reviews])
    assert submission.sections["coarnotify"] == {"request-review": [reviews.id]}
    submission = client.set_submission_notify_services(submission, "request-review", [])
    assert not submission.sections["coarnotify"]
    submission = client.set_submission_notify_services(submission, "request-review", [reviews])
    submission = client.upload_submission_file(client.accept_submission_license(submission), b"text", "text.txt")
    item = client.get_submission_item(submission)
    client.submit(submission)

    def messages():
        return [message for message in client.get_notify_messages(size=100).objects if message.object == item.uuid]

    [offer] = wait_for(messages)
    assert (offer.notificationType, offer.activityStreamType, offer.target) == ("Outgoing", "Offer", reviews.id)
    wait_for(lambda: client.get_notify_message(offer).queueAttempts, 30)
    # The service answers that it will do it
    answer = {
        "@context": ["https://www.w3.org/ns/activitystreams", "https://purl.org/coar/notify"],
        "id": f"urn:uuid:{uuid.uuid4()}",
        "type": ["Accept", "coar-notify:ReviewAction"],
        "actor": {"id": "http://example.org", "name": "Reviews", "type": "Service"},
        "origin": {"id": "http://example.org", "inbox": INBOX, "type": "Service"},
        "target": {"id": "http://localhost", "inbox": "http://localhost/ldn/inbox", "type": "Service"},
        "object": {"id": offer.id, "type": "Offer"},
        "inReplyTo": offer.id,
    }
    client.send_notification(answer)
    assert client.get_notify_message(answer["id"]).notificationType == "Incoming"
    assert client.retry_notify_message(answer["id"]).queueStatusLabel == "QUEUE_STATUS_QUEUED_FOR_RETRY"
    with pytest.raises(DSpaceApiError, match="400"):
        client.send_notification({**answer, "origin": {**answer["origin"], "inbox": "http://example.org"}})

    wait_for(lambda: client.get_notify_requests(item)[0].status == "ACCEPTED", 30)
    assert client.get_notify_requests(item)[0].serviceName == "Reviews"


# Harvesting, DOI and Signposting


def test_harvesting(client, collection):
    assert {"dc", "qdc", "dim"} <= {form.id for form in client.get_harvest_formats()}
    assert client.get_collection_harvest(collection).harvest_type == HarvestType.NONE
    settings = client.set_collection_harvest(collection, OAI, "articles")
    assert (settings.oai_source, settings.oai_set_id, settings.metadata_config_id) == (OAI, "articles", "dc")
    with pytest.raises(DSpaceApiError, match="422"):
        client.set_collection_harvest(collection, OAI, "books")
    run(client, client.run_harvest(collection))
    settings = client.get_collection_harvest(collection)
    assert settings.harvest_status == "READY", settings.harvest_message
    assert settings.last_harvested
    found = wait_for(lambda: client.search(scope=collection, dso_type="item").objects)
    assert [hit.object.name for hit in found] == ["Harvested publication"]
    client.unset_collection_harvest(collection)
    assert client.get_collection_harvest(collection).harvest_type == HarvestType.NONE


def test_doi(client, item):
    assert client.register_doi(item).value.startswith("doi:10.5072/")
    dois = [identifier for identifier in client.get_item_identifiers(item) if identifier.identifierType == "doi"]
    assert [doi.identifierStatus for doi in dois] == ["TO_BE_REGISTERED"]
    assert client.find_identifiers(item) == client.get_item_identifiers(item)
    with pytest.raises(DSpaceApiError, match="400"):
        client.register_doi(item)


def test_signposting(client, item):
    links = {link.rel: link for link in client.get_typed_links(item)}
    assert item.handle in links["cite-as"].href
    assert client.get_linkset(item)["linkset"][0]["cite-as"][0]["href"] == links["cite-as"].href
    assert links["cite-as"].href in client.get_linkset_text(item)
    assert item.name in client.get_description(item)
