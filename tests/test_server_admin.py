"""Scripts, alerts, statistics, subscriptions and requests on a real, disposable DSpace, like test_server.py."""

import datetime
import json
import os
import re
import urllib.request

import pytest
from test_server import DSpaceClient
from test_server import unique
from test_server import uuids
from test_server import wait_for

from dspace import AccessCondition
from dspace import DSpaceApiError
from dspace import Frequency
from dspace import ProcessStatus
from dspace import ReportCondition
from dspace import ReportFilter
from dspace import UsageReportType

pytestmark = pytest.mark.server
SERVER = os.environ.get("DSPACE_URL", "http://localhost:8080/server/")


@pytest.fixture(scope="module")
def client():
    with DSpaceClient(SERVER) as client:
        client.login("admin@example.org", "admin")
        yield client


@pytest.fixture(scope="module")
def version(client):
    """The number of the DSpace version, such as 10."""
    return int(client.api_info.dspaceVersion.split()[1].split(".")[0])


@pytest.fixture(scope="module")
def community(client):
    community = client.create_community({"dc.title": unique("Community")})
    yield community
    client.delete_community(community)


@pytest.fixture
def collection(client, community):
    return client.create_collection({"dc.title": unique("Collection")}, community)


@pytest.fixture
def item(client, collection):
    return client.create_item({"dc.title": unique("Item")}, collection)


@pytest.fixture
def bitstream(client, item):
    return client.upload_bitstream(client.create_bundle(item), b"%PDF-1.4 some text", name="text.pdf")


def run(client, process):
    """Wait for a script that has to work, and return it with what it wrote."""
    process = client.wait_for_process(process, timeout=60, interval=0.5)
    output = client.get_process_output(process)
    assert process.processStatus == ProcessStatus.COMPLETED, output
    return process, output


def emails(address, text):
    """The emails that the server sent to someone with a text in them, from fake_mail.py."""
    url = f"http://localhost:{os.environ.get('MAIL_PORT', '8025')}/"
    with urllib.request.urlopen(url) as response:
        return [mail["text"] for mail in json.load(response) if mail["to"] == address and text in mail["text"]]


def test_scripts_and_processes(client, item):
    names = [script.name for script in client.iterate(client.get_scripts(size=5))]
    assert "metadata-export" in names
    assert "-i" in [parameter.name for parameter in client.get_script("metadata-export").parameters]

    process, output = run(client, client.run_curation_task("noop", item.uuid))
    assert item.handle in output
    assert client.get_process(process).scriptName == "curate"
    assert process.processId in [other.processId for other in client.get_processes(size=100).objects]
    assert process.processId in [other.processId for other in client.get_own_processes(size=100).objects]
    me = client.get_current_user()
    found = client.find_processes("curate", me, ProcessStatus.COMPLETED, sort="startTime,desc").objects
    assert found[0].processId == process.processId

    client.delete_process(process)
    with pytest.raises(DSpaceApiError) as error:
        client.get_process(process)
    assert error.value.dspace_error.status == 404


def test_process_that_never_started(client):
    # The server refuses the parameters, but keeps the process
    with pytest.raises(DSpaceApiError, match="400"):
        client.run_script("curate", {"-t": "unknown", "-i": "unknown"})
    refused = next(process for process in client.get_processes(size=100).objects if process.processStatus is None)
    assert refused.processId in [process.processId for process in client.get_own_processes(size=100).objects]
    assert client.wait_for_process(refused, timeout=0).finished
    assert client.get_process_output(refused) == ""
    assert client.get_process_files(refused).objects == []
    client.delete_process(refused)


def test_metadata_in_a_spreadsheet(client, collection, item, tmp_path):
    process, _ = run(client, client.export_metadata(collection))
    assert "exportCSV" in client.get_process_file_types(process)
    exported = client.get_process_file(process, "exportCSV")
    assert exported.uuid in uuids(client.get_process_files(process))
    path = client.download_bitstream(exported, tmp_path)
    path.write_text(path.read_text().replace(item.name, "On sound"))

    run(client, client.import_metadata(path, validate_only=True))
    assert client.get_item(item).name == item.name
    run(client, client.import_metadata(path.read_bytes()))
    assert client.get_item(item).name == "On sound"


def test_items_in_a_zip_file(client, collection, item, bitstream):
    process, _ = run(client, client.export_items(collection, migrate=True))
    content = client.get_bitstream_content(client.get_process_file(process, "exportSAFZip"))
    run(client, client.import_items(collection, content))
    copies = wait_for(lambda: [hit for hit in client.search(scope=collection).hits if hit.object.uuid != item.uuid])
    assert [hit.object.name for hit in copies] == [item.name]


def test_changing_access_in_bulk(client, collection, item, bitstream):
    options = client.get_bulk_access_options()
    assert [found.id for found in client.get_all_bulk_access_options().objects] == [options.id]
    assert "embargo" in [option.name for option in options.itemAccessConditionOptions]
    until = datetime.date.today() + datetime.timedelta(days=100)
    run(
        client,
        client.change_access(
            collection,
            items=[AccessCondition(name="embargo", startDate=until)],
            files=[AccessCondition(name="administrator")],
        ),
    )
    assert [policy.name for policy in client.get_resource_policies(item).objects] == ["embargo"]
    assert [policy.name for policy in client.get_resource_policies(bitstream).objects] == ["administrator"]
    run(client, client.change_access([item], files=[], only_files=[bitstream]))
    assert [policy.name for policy in client.get_resource_policies(bitstream).objects] != ["administrator"]


def test_alerts(client):
    alerts = client.get_alerts().objects
    # There can only be one, and it can't be deleted
    alert = alerts[0] if alerts else client.create_alert("Closed at noon", active=False)
    alert.message, alert.active = "Closed today", True
    alert.countdownTo = datetime.datetime(2050, 1, 1, 12, tzinfo=datetime.UTC)
    saved = client.update_alert(alert)
    assert (saved.message, saved.countdownTo) == ("Closed today", alert.countdownTo)
    with DSpaceClient(SERVER) as visitor:
        assert [active.message for active in visitor.get_active_alerts().objects] == ["Closed today"]
    saved.active, saved.countdownTo = False, None
    client.update_alert(saved)
    assert client.get_active_alerts().objects == []
    assert client.get_alert(alert).countdownTo is None


def test_audit(client, version, community):
    if version < 10:
        pytest.skip("Since DSpace 10")
    events = wait_for(lambda: client.find_audit_events(community, sort="timeStamp,desc").objects)
    event = client.get_audit_event(events[0])
    assert event.subjectUUID == community.uuid
    assert event.epersonUUID == client.get_current_user().uuid
    assert client.get_audit_events(size=1).objects


def test_server_state(client, version):
    assert client.get_health("db").status == "UP"
    assert "db" in client.get_health().components
    assert client.get_server_info()["app"]["version"]
    with DSpaceClient(SERVER) as visitor:
        assert visitor.get_health().components == {}
    assert client.get_configuration("cc.license.jurisdiction")
    if version >= 8:
        filters = client.get_item_filters().objects
        assert client.get_item_filter(filters[0]).id == filters[0].id
    if version >= 10:
        assert client.get_metadata_security("Publication").metadataCustomSecurity == {}


def test_usage(client, item):
    with DSpaceClient(SERVER) as visitor:
        visitor.record_view(item, referrer="https://example.org/")
        visitor.record_search("light", visitor.search("light"), scope=None)
    reports = client.get_usage_reports(item).objects
    assert UsageReportType.TOTAL_DOWNLOADS in [report.reportType for report in reports]
    # The statistics only show what is new every ten seconds
    views = wait_for(
        lambda: client.get_usage_report(item, UsageReportType.TOTAL_VISITS).points[0].values["views"], seconds=30
    )
    assert views == 1
    assert client.get_usage_reports(client.get_sites().objects[0]).objects


def test_content_reports(client, version, collection, item, bitstream):
    if version < 8:
        pytest.skip("Since DSpace 8")
    report = client.get_collection_report([ReportFilter.HAS_PDF_ORIGINAL, ReportFilter.HAS_ONE_ORIGINAL])
    line = next(line for line in report.collections if line.handle == collection.handle)
    assert (line.nb_total_items, line.values["has_pdf_original"], line.all_filters_value) == (1, 1, 1)
    condition = ReportCondition(field="dc.title", operator="equals", value=item.name)
    report = client.get_item_report([condition], [ReportFilter.HAS_PDF_ORIGINAL], [collection])
    assert [found.uuid for found in report.items] == [item.uuid]
    assert report.items[0].owningCollection.uuid == collection.uuid
    assert client.get_item_report([condition], [ReportFilter.IS_WITHDRAWN]).items == []


def test_subscriptions(client, collection):
    me = client.get_current_user()
    subscription = client.create_subscription(me, collection, [Frequency.DAILY, Frequency.MONTHLY])
    assert client.get_subscription(subscription).frequencies == [Frequency.DAILY, Frequency.MONTHLY]
    assert client.update_subscription(subscription, [Frequency.WEEKLY]).frequencies == [Frequency.WEEKLY]
    assert [found.id for found in client.find_subscriptions(me, collection).objects] == [subscription.id]
    for page in client.find_subscriptions(me, size=100), client.get_subscriptions(size=100):
        assert subscription.id in [found.id for found in page.objects]
    assert client.get_subscription_user(subscription).uuid == me.uuid
    assert client.get_subscription_target(subscription).uuid == collection.uuid
    client.delete_subscription(subscription)
    assert client.find_subscriptions(me, collection).objects == []


def test_request_for_a_copy(client, version, item, bitstream):
    text = unique("Please")
    with DSpaceClient(SERVER) as visitor:
        visitor.request_copy(item, bitstream, "reader@example.org", "Reader", text)
    token = re.search(r"/request-a-copy/(\w+)", emails("admin@example.org", text)[0])[1]
    request = client.get_copy_request(token)
    assert (request.bitstreamId, request.requestName, request.decisionDate) == (bitstream.uuid, "Reader", None)
    answer = unique("Here it is")
    period = "+7DAYS" if version >= 9 else None
    assert client.answer_copy_request(token, True, answer, "Your copy", access_period=period).acceptRequest
    assert emails("reader@example.org", answer)
    if version >= 9:
        request = client.get_copy_request(token)
        assert request.accessExpiry > datetime.datetime.now(datetime.UTC)
        assert client.find_copy_request(request.accessToken).itemId == item.uuid


def test_feedback_and_captcha(client, version):
    text = unique("Nice")
    client.send_feedback("reader@example.org", text)
    assert emails("feedback@example.org", text)
    if version >= 9:
        assert client.solve_captcha()


def test_registration_by_email(client):
    address = f"{unique('new').replace(' ', '.')}@example.org"
    with DSpaceClient(SERVER) as visitor:
        visitor.request_registration(address)
        token = re.search(r"/register/(\w+)", emails(address, "register")[0])[1]
        assert visitor.find_registration(token).email == address
        person = visitor.create_eperson_from_registration(token, "Jane", "Doe", "A-long-passphrase-1")
        visitor.login(address, "A-long-passphrase-1")
        assert visitor.get_current_user().email == address
    client.delete_eperson(person)
