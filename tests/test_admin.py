"""Scripts, alerts, statistics and requests. test_server_admin.py checks the same on a real DSpace."""

import base64
import datetime
import hashlib
import json
from email import message_from_bytes

import pytest

from dspace import AccessCondition
from dspace import DSpaceCollection
from dspace import Frequency
from dspace import ProcessStatus
from dspace import ReportCondition
from dspace import ReportFilter
from dspace import SystemWideAlert

API = "/server/api"


def process(status, number=1):
    return {"processId": number, "scriptName": "curate", "processStatus": status, "parameters": []}


def sent_form(server):
    """The parameters and the files of the last request that started a script."""
    request = server.last
    content_type = request["headers"]["Content-Type"]
    message = message_from_bytes(f"Content-Type: {content_type}\r\n\r\n".encode() + request["body"])
    parameters, files = [], {}
    for part in message.get_payload():
        if part.get_param("name", header="Content-Disposition") == "properties":
            parameters = [(item["name"], item.get("value")) for item in json.loads(part.get_payload(decode=True))]
        else:
            files[part.get_filename()] = part.get_payload(decode=True)
    return parameters, files


@pytest.fixture
def scripts(server):
    for name in "x", "curate", "metadata-import", "import", "export", "bulk-access-control":
        server.replies["POST", f"{API}/system/scripts/{name}/processes"] = process("SCHEDULED")
    return server


def test_writes_the_parameters_of_a_script(scripts, logged_in):
    started = logged_in.run_script("x", {"-a": True, "-b": False, "-c": None, "-u": ["1", "2"], "-n": 0})
    assert (started.id, started.finished) == (1, False)
    assert sent_form(scripts) == ([("-a", None), ("-u", "1"), ("-u", "2"), ("-n", "0")], {})


def test_sends_the_files_of_a_script(scripts, logged_in, tmp_path):
    path = tmp_path / "items.csv"
    path.write_text("id")
    logged_in.import_metadata(path, validate_only=True)
    assert sent_form(scripts) == ([("-v", None), ("-f", "items.csv")], {"items.csv": b"id"})
    logged_in.run_script("x", files={"-z": ("other.zip", b"1"), "-m": b"2"})
    assert sent_form(scripts) == ([("-z", "other.zip"), ("-m", "m")], {"other.zip": b"1", "m": b"2"})


def test_exports_what_it_is_given(scripts, logged_in):
    logged_in.export_items(DSpaceCollection(id="c", uuid="c", type="collection", archivedItemsCount=0), migrate=True)
    assert sent_form(scripts)[0] == [("-t", "COLLECTION"), ("-i", "c"), ("-n", "1"), ("-m", None)]


def test_curation_takes_a_handle(scripts, logged_in):
    logged_in.run_curation_task("noop")
    assert sent_form(scripts)[0] == [("-t", "noop"), ("-i", "all")]
    logged_in.run_curation_task("noop", "123456789/1")
    assert sent_form(scripts)[0] == [("-t", "noop"), ("-i", "123456789/1")]


def test_changes_access_in_bulk(scripts, logged_in):
    embargo = AccessCondition(name="embargo", startDate=datetime.date(2030, 1, 31))
    logged_in.change_access("i", items=[embargo], files=[], only_files=["b"])
    parameters, files = sent_form(scripts)
    assert parameters == [("-u", "i"), ("-f", "access.json")]
    assert json.loads(files["access.json"]) == {
        "item": {"mode": "replace", "accessConditions": [{"name": "embargo", "startDate": "2030-01-31"}]},
        "bitstream": {"mode": "replace", "accessConditions": [], "constraints": {"uuid": ["b"]}},
    }
    logged_in.change_access(["i", "j"], items=[embargo], replace=False)
    parameters, files = sent_form(scripts)
    assert parameters[:2] == [("-u", "i"), ("-u", "j")]
    assert list(json.loads(files["access.json"])) == ["item"]
    with pytest.raises(ValueError):
        logged_in.change_access("i")
    with pytest.raises(ValueError):
        logged_in.change_access("i", items=[], only_files=["b"])


def test_waits_for_a_process(server, logged_in):
    server.replies["GET", f"{API}/system/processes/1"] = process("RUNNING")
    with pytest.raises(TimeoutError, match="RUNNING"):
        logged_in.wait_for_process(1, timeout=0.05, interval=0.02)
    server.replies["GET", f"{API}/system/processes/1"] = process("FAILED")
    assert logged_in.wait_for_process(1).processStatus == ProcessStatus.FAILED
    # The server keeps the ones that it refused to start
    server.replies["GET", f"{API}/system/processes/1"] = process(None)
    assert logged_in.wait_for_process(1).processStatus is None


def test_output_that_does_not_exist_yet(server, logged_in):
    server.replies["GET", f"{API}/system/processes/1/output"] = None
    assert logged_in.get_process_output(1) == ""


def test_the_time_of_an_alert_has_a_zone(server, logged_in):
    alert = {"alertId": 1, "message": "Closed", "active": True, "allowSessions": "all", "type": "systemwidealert"}
    server.replies["POST", f"{API}/system/systemwidealerts"] = alert
    zone = datetime.timezone(datetime.timedelta(hours=-3))
    assert logged_in.create_alert("Closed", countdown_to=datetime.datetime(2030, 1, 1, 12, tzinfo=zone)).id == 1
    assert json.loads(server.last["body"])["countdownTo"] == "2030-01-01T15:00:00+00:00"
    server.replies["PUT", f"{API}/system/systemwidealerts/1"] = alert
    logged_in.update_alert(SystemWideAlert(**alert))
    # Without it, the countdown goes away
    assert json.loads(server.last["body"])["countdownTo"] is None


def test_refuses_report_filters_that_the_server_would_ignore(server, logged_in):
    with pytest.raises(ValueError):
        logged_in.get_collection_report(["has_a_typo"])
    server.replies["GET", f"{API}/contentreport/filtereditems"] = {"items": [], "itemCount": 0}
    condition = ReportCondition(field="dc.title", operator="contains", value="light, or sound")
    logged_in.get_item_report([condition], [ReportFilter.HAS_JPEG_ORIGINAL], ["c"], size=5)
    assert server.last["query"] == {
        "queryPredicates": ["dc.title:contains:light, or sound"],
        "filters": ["has_jpg_original"],
        "collections": ["c"],
        "pageNumber": ["0"],
        "pageLimit": ["5"],
    }


def test_subscription(server, logged_in):
    parameters = [{"name": "frequency", "value": "D"}, {"name": "frequency", "value": "W"}]
    body = {"subscriptionType": "content", "subscriptionParameterList": parameters}
    server.replies["POST", f"{API}/core/subscriptions"] = {"id": 1, **body}
    subscription = logged_in.create_subscription("u", "c", [Frequency.DAILY, "W"])
    assert subscription.frequencies == [Frequency.DAILY, Frequency.WEEKLY]
    assert server.last["query"] == {"eperson_id": ["u"], "resource": ["c"]}
    assert json.loads(server.last["body"]) == body


def test_request_for_every_file(server, client):
    server.replies["POST", f"{API}/tools/itemrequests"] = None
    client.request_copy("i", email="a@example.org", captcha="solved")
    assert json.loads(server.last["body"]) == {"itemId": "i", "allfiles": True, "requestEmail": "a@example.org"}
    assert server.last["headers"]["x-captcha-payload"] == "solved"


def test_answer_always_says_whether_to_open_the_files(server, logged_in):
    server.replies["PUT", f"{API}/tools/itemrequests/t"] = {"id": 1, "acceptRequest": False}
    logged_in.answer_copy_request("t", False)
    # The server fails when it is missing
    assert json.loads(server.last["body"])["suggestOpenAccess"] is False


def test_solves_a_captcha(server, client):
    challenge = {"algorithm": "SHA-256", "salt": "ab", "signature": "s"}
    challenge["challenge"] = hashlib.sha256(b"ab1234").hexdigest()
    server.replies["GET", f"{API}/captcha/challenge"] = challenge
    assert json.loads(base64.b64decode(client.solve_captcha())) == {**challenge, "number": 1234}
