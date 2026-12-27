"""Submissions, workflow, versions and relationships on a real, disposable DSpace, like test_server.py."""

import datetime
import os

import pytest
from test_server import DSpaceClient
from test_server import unique
from test_server import uuids
from test_server import wait_for

from dspace import AccessCondition
from dspace import CopyMetadata
from dspace import DSpaceApiError
from dspace import EndpointGroup
from dspace import Metadata
from dspace import SupervisionType
from dspace import WorkflowItem
from dspace import WorkspaceItem

pytestmark = pytest.mark.server
METADATA = {"dc.title": "On light", "dc.date.issued": "2020", "dc.type": "Article"}
BIBTEX = b"@article{x, title={On sound}, author={Doe, Jane}, year={2021}}"


@pytest.fixture(scope="module")
def client():
    with DSpaceClient(os.environ.get("DSPACE_URL", "http://localhost:8080/server/")) as client:
        client.login("admin@example.org", "admin")
        yield client


@pytest.fixture(scope="module")
def version(client):
    """The number of the DSpace version, such as 10."""
    return int(client.api_info.dspaceVersion.split()[1].split(".")[0])


@pytest.fixture
def community(client):
    community = client.create_community({"dc.title": unique("Community")})
    yield community
    client.delete_community(community)


@pytest.fixture
def collection(client, community):
    return client.create_collection({"dc.title": unique("Collection")}, community)


@pytest.fixture
def reviewed_collection(client, collection):
    editors = client.create_collection_role(collection, EndpointGroup.WORKFLOW_EDITOR)
    client.add_group_member(editors, client.get_current_user())
    return collection


@pytest.fixture
def people(client, community):
    return client.create_collection({"dc.title": "People", "dspace.entity.type": "Person"}, community)


@pytest.fixture
def publications(client, community):
    return client.create_collection({"dc.title": "Works", "dspace.entity.type": "Publication"}, community)


def complete(client, collection, **metadata):
    submission = client.create_submission(collection)
    submission = client.fill_submission(submission, METADATA | metadata)
    submission = client.upload_submission_file(submission, b"%PDF-1.4", "thesis.pdf")
    submission = client.accept_submission_license(submission)
    assert submission.errors == []
    return submission


def test_submission_without_review(client, collection):
    submission = client.create_submission(collection)
    missing = {path.split("/")[-1] for error in submission.errors for path in error.paths}
    # Later versions ask for the type too
    assert missing - {"dc.type"} == {"dc.title", "dc.date.issued", "upload", "license"}
    with pytest.raises(DSpaceApiError, match="422"):
        client.submit(submission)

    submission = complete(client, collection)
    assert submission.metadata["dc.title"][0].value == "On light"
    item = client.get_submission_item(submission)
    assert client.get_submission_collection(submission).uuid == collection.uuid
    assert client.get_submission_submitter(submission).email == "admin@example.org"
    assert client.find_submission_of_item(item).id == submission.id
    me = client.get_current_user()
    assert submission.id in [s.id for s in client.iterate(client.get_eperson_submissions(me))]
    assert submission.id in [s.id for s in client.iterate(client.get_submissions())]

    assert client.submit(submission) is None
    archived = client.get_item(item)
    assert archived.inArchive
    assert archived.name == "On light"


def test_searching_submissions_and_reviews(client, collection, reviewed_collection):
    submission = client.fill_submission(client.create_submission(collection), {"dc.title": "Draft"})
    in_review = client.submit(complete(client, reviewed_collection))

    def find(obj, configuration):
        hits = client.iterate(client.search(configuration=configuration, size=100))
        return next((hit.object for hit in hits if type(hit.object) is type(obj) and hit.object.id == obj.id), None)

    # Its title takes a moment to be in the search index, and the submission itself comes from the database
    found = wait_for(lambda: find(submission, "workspace"))
    assert found.metadata["dc.title"][0].value == "Draft"
    task = client.find_pool_task(client.get_submission_item(in_review))
    found = wait_for(lambda: find(task, "workflow"))
    assert client.get_task_workflow_item(found).id == in_review.id
    client.delete_submission(submission)


def test_filling_in(client, collection):
    submission = client.create_submission(collection)
    submission = client.fill_submission(submission, {"dc.title": "One", "dc.subject": ["a", "b"]})
    assert [value.value for value in submission.metadata["dc.subject"]] == ["a", "b"]
    submission = client.fill_submission(submission, {"dc.title": "Two", "dc.subject": [], "dc.language.iso": []})
    assert submission.metadata["dc.title"][0].value == "Two"
    assert "dc.subject" not in submission.metadata
    with pytest.raises(ValueError, match="dc.unknown"):
        client.fill_submission(submission, {"dc.unknown": "x"})
    assert client.get_submission(submission).metadata["dc.title"][0].value == "Two"
    client.delete_submission(submission)
    with pytest.raises(DSpaceApiError, match="404"):
        client.get_submission(submission)


def test_files_of_a_submission(client, collection):
    submission = client.create_submission(collection)
    submission = client.upload_submission_file(submission, b"one", "one.txt")
    submission = client.upload_submission_file(submission, b"two", "two.txt")
    one, two = submission.files
    assert two.sizeBytes == 3
    submission = client.set_submission_file_metadata(submission, two, {"dc.title": "2.txt", "dc.description": "Second"})
    assert submission.files[1].metadata["dc.title"][0].value == "2.txt"

    embargo = AccessCondition(name="embargo", startDate=datetime.date.today() + datetime.timedelta(days=30))
    submission = client.set_submission_file_access(submission, two, [embargo])
    assert submission.files[1].accessConditions[0].startDate == embargo.startDate
    submission = client.set_submission_file_access(submission, two, [])
    assert submission.files[1].accessConditions == []

    submission = client.remove_submission_file(submission, one)
    assert [file.uuid for file in submission.files] == [two.uuid]
    client.delete_submission(submission)


def test_primary_file(client, collection, version):
    if version < 8:
        pytest.skip("needs DSpace 8")
    submission = client.upload_submission_file(client.create_submission(collection), b"one", "one.txt")
    file = submission.files[0]
    submission = client.set_submission_primary_file(submission, file)
    assert submission.sections["upload"]["primary"] == file.uuid
    submission = client.set_submission_primary_file(submission, None)
    assert submission.sections["upload"]["primary"] is None


def test_submission_from_a_file(client, collection):
    submission = client.create_submission_from_file(collection, BIBTEX, "article.bib")
    assert submission.metadata["dc.title"][0].value == "On sound"
    assert submission.metadata["dc.contributor.author"][0].value == "Doe, Jane"


def test_review(client, reviewed_collection):
    submission = complete(client, reviewed_collection)
    item = client.get_submission_item(submission)
    in_review = client.submit(submission)
    assert client.get_workflow_item(in_review).metadata["dc.title"][0].value == "On light"
    assert client.find_workflow_item_of_item(item).id == in_review.id
    assert client.find_submission_of_item(item) is None
    assert client.get_workflow_item_step(in_review).id == "editstep"
    me = client.get_current_user()
    assert in_review.id in [w.id for w in client.iterate(client.get_workflow_items())]
    assert in_review.id in [w.id for w in client.iterate(client.get_eperson_workflow_items(me))]

    task = client.find_pool_task(item)
    assert task.id in [t.id for t in client.iterate(client.get_pool_tasks(me))]
    assert [t.id for t in client.get_item_pool_tasks(item).objects] == [task.id]
    assert client.get_pool_task(task).id == task.id
    assert client.get_task_workflow_item(task).id == in_review.id
    assert client.get_task_step(task).id == "editstep"
    assert client.get_task_group(task).name.endswith("editor")
    assert client.get_task_eperson(task) is None
    assert "traditional" == client.get_definition_of_submission(in_review).id

    claimed = client.claim_task(task)
    assert client.find_pool_task(item) is None
    assert client.find_claimed_task(item).id == claimed.id
    assert claimed.id in [t.id for t in client.iterate(client.get_claimed_tasks(me))]
    assert [t.id for t in client.get_item_claimed_tasks(item).objects] == [claimed.id]
    assert client.get_claimed_task(claimed).id == claimed.id
    assert client.get_task_owner(claimed).uuid == me.uuid
    assert client.get_task_workflow_item(claimed).id == in_review.id
    assert client.get_task_step(claimed).id == "editstep"
    assert client.get_submission_collection(in_review).uuid == reviewed_collection.uuid
    assert {"submit_approve", "submit_reject"} <= set(client.get_task_action(claimed).options)
    client.return_task(claimed)
    assert client.find_claimed_task(item) is None

    client.reject_task(client.claim_task(client.find_pool_task(item)), "The date is wrong")
    submission = client.fill_submission(client.find_submission_of_item(item), {"dc.date.issued": "2019"})
    in_review = client.submit(submission)
    claimed = client.claim_task(client.find_pool_task(item))
    changed = client.fill_submission(in_review, {"dc.title": "On heat"})
    assert isinstance(changed, WorkflowItem)
    client.approve_task(claimed)
    archived = client.get_item(item)
    assert (archived.name, archived.inArchive) == ("On heat", True)


def test_taking_a_submission_out_of_the_review(client, reviewed_collection):
    submission = complete(client, reviewed_collection)
    item = client.get_submission_item(submission)
    client.return_to_submitter(client.submit(submission))
    submission = client.find_submission_of_item(item)
    client.delete_workflow_item(client.submit(submission))
    with pytest.raises(DSpaceApiError, match="404"):
        client.get_item(item)


def review(client, handle):
    """Send a submission to one of the collections with another workflow. start-dspace.sh sets them up."""
    submission = complete(client, client.find_by_identifier(handle))
    item = client.get_submission_item(submission)
    client.submit(submission)
    return item, client.find_pool_task(item)


def test_choosing_a_reviewer(client):
    me = client.get_current_user()
    # DSpace looks for groups with these names, and remembers the second one until it restarts, so they stay
    for name in ["ReviewManagers", "Reviewers"]:
        groups = [group for group in client.find_eperson_groups(name).objects if group.name == name]
        client.add_group_member(groups[0] if groups else client.create_eperson_group(name), me)
    item, task = review(client, "123456789/4")
    client.select_reviewers(client.claim_task(task), me)
    assigned = client.find_claimed_task(item)
    assert "submit_approve" in client.get_task_action(assigned).options
    client.approve_task(assigned)
    assert client.get_item(item).inArchive
    client.delete_item(item)


def test_scoring(client):
    collection = client.find_by_identifier("123456789/5")
    group = client.create_collection_role(collection, EndpointGroup.WORKFLOW_SCOREREVIEWERS)
    # It needs two reviewers
    other = client.create_eperson(f"{unique('').strip()}@example.org", "Jane", "Doe")
    client.add_group_member(group, client.get_current_user(), other)
    item, task = review(client, "123456789/5")
    claimed = client.claim_task(task)
    action = client.get_task_action(claimed)
    assert "submit_score" in action.options
    assert action.advancedInfo[0]["maxValue"] == 5
    client.score_task(claimed, 4, "Good")
    # The workflow waits for the score of another reviewer
    assert client.find_claimed_task(item) is None
    assert client.get_item(item).inArchive is False
    client.delete_workflow_item(client.find_workflow_item_of_item(item))
    client.delete_group(collection, EndpointGroup.WORKFLOW_SCOREREVIEWERS)
    client.delete_eperson(other)


def test_access_and_creative_commons(client, collection, version):
    submission = client.create_submission(collection)
    today = datetime.date.today()
    lease = AccessCondition(name="lease", endDate=today + datetime.timedelta(days=30))
    submission = client.set_submission_access(submission, [lease], discoverable=False)
    access = submission.sections["itemAccessConditions"]
    assert access["discoverable"] is False
    assert access["accessConditions"][0]["endDate"].startswith(str(lease.endDate))
    submission = client.set_submission_access(submission, [])
    assert submission.sections["itemAccessConditions"]["accessConditions"] == []
    if version >= 10:
        # Earlier versions ask creativecommons.org for the licenses
        assert client.get_cc_license("license265").fields[0].id == "commercial"
        assert "license265" in [cc.id for cc in client.get_cc_licenses().objects]
        uri = client.find_cc_license_uri("license265", {"commercial": "n", "derivatives": "sa"})
        assert "by-nc-sa/4.0" in uri
        submission = client.set_submission_cc_license(submission, uri)
        assert submission.sections["cclicense"]["uri"] == uri
        submission = client.set_submission_cc_license(submission, None)
        assert submission.sections["cclicense"]["uri"] is None
    client.delete_submission(submission)


def test_workflow_settings(client, collection):
    definition = client.find_workflow_definition(collection)
    assert definition.name in [d.name for d in client.get_workflow_definitions().objects]
    assert client.get_workflow_definition(definition.name).isDefault
    steps = [step.id for step in client.get_workflow_steps(definition.name).objects]
    assert "editstep" in steps
    assert "editaction" in [action.id for action in client.get_workflow_step("editstep").actions]
    assert "submit_approve" in client.get_workflow_action("editaction").options
    assert client.get_workflow_collections(definition.name).page.totalElements >= 0


def test_submission_settings(client, collection):
    definition = client.find_submission_definition(collection)
    assert definition.isDefault
    assert "upload" in [section.id for section in definition.sections]
    sections = client.iterate(client.get_submission_definition_sections(definition, size=3))
    assert [section.id for section in sections] == [section.id for section in definition.sections]
    assert definition.id in [d.id for d in client.iterate(client.get_submission_definitions())]
    assert client.get_submission_section("upload").sectionType == "upload"
    assert "upload" in [section.id for section in client.iterate(client.get_submission_sections())]

    title = next(f for f in client.get_submission_form("traditionalpageone").fields if f.label == "Title")
    assert title.mandatory
    assert title.selectableMetadata[0].metadata == "dc.title"
    assert "traditionalpageone" in [form.id for form in client.iterate(client.get_submission_forms())]
    assert "embargo" in [option.name for option in client.get_submission_upload_options().accessConditionOptions]
    assert client.get_submission_uploads().objects
    assert "dc.title" in [f.selectableMetadata[0].metadata for f in client.get_submission_file_form().fields]
    assert client.get_submission_access_options().canChangeDiscoverable


def test_supervision(client, collection):
    submission = client.create_submission(collection)
    item = client.get_submission_item(submission)
    group = client.create_eperson_group(unique("Supervisors"))
    order = client.create_supervision_order(item, group, SupervisionType.OBSERVER)
    assert [o.id for o in client.get_item_supervision_orders(item).objects] == [order.id]
    assert order.id in [o.id for o in client.iterate(client.get_supervision_orders())]
    assert client.get_supervision_order(order).id == order.id
    assert [o.id for o in client.get_submission_supervision_orders(submission).objects] == [order.id]
    assert client.get_definition_of_submission(submission).id == client.find_submission_definition(collection).id
    assert client.get_supervision_order_item(order).uuid == item.uuid
    assert client.get_supervision_order_group(order).uuid == group.uuid
    client.delete_supervision_order(order)
    assert client.get_item_supervision_orders(item).objects == []
    client.delete_submission(submission)
    client.delete_eperson_group(group)


def test_group_of_fields(client, collection, version):
    if version < 10:
        pytest.skip("needs DSpace 10")
    group = next(f for f in client.get_submission_form("traditionalpagetwo").fields if f.label == "Editors")
    assert group.input["type"] == "inline-group"
    assert [field.label for row in group.rows for field in row.fields] == ["Name", "Affiliation"]
    editors = {"dc.contributor.editor": ["Doe, Jane", "Roe, Ann"], "oairecerif.editor.affiliation": ["One", "Two"]}
    submission = client.fill_submission(client.create_submission(collection), editors)
    metadata = client.get_submission_item(submission).metadata
    assert {name: [value.value for value in metadata[name]] for name in editors} == editors
    client.delete_submission(submission)


def test_submission_with_values_that_not_everyone_sees(client, collection, version):
    if version < 10:
        pytest.skip("Values have a security level since DSpace 10")

    def subjects(submission):
        values = client.get_submission_item(submission).metadata["dc.subject"]
        return [(value.value, value.securityLevel or 0) for value in values]

    submission = complete(client, collection)
    secret = [Metadata(value="secret", securityLevel=2), Metadata(value="open", securityLevel=0)]
    submission = client.fill_submission(submission, {"dc.subject": secret})
    submission = client.fill_submission(submission, {"dc.subject": submission.metadata["dc.subject"]})
    assert subjects(submission) == [("secret", 2), ("open", 0)]
    submission = client.fill_submission(submission, {"dc.subject": ["open", "new"]})
    assert subjects(submission) == [("open", 0), ("new", 2)]
    client.delete_submission(submission)


def test_duplicates(client, collection, version):
    if version < 9:
        pytest.skip("needs DSpace 8.1")
    title = unique("Twin")
    first = client.create_item({"dc.title": title}, collection)
    second = client.create_item({"dc.title": title}, collection)
    assert wait_for(lambda: uuids(client.find_duplicates(first))) == [second.uuid]


def test_editing_an_archived_item(client, collection, version):
    if version < 10:
        pytest.skip("needs DSpace 10")
    submission = complete(client, collection)
    item = client.get_submission_item(submission)
    client.submit(submission)
    mode = client.get_edit_modes(item).objects[0]
    assert client.get_edit_mode(item, mode.name).name == mode.name
    edit = client.get_edit_item(item, mode.name)
    client.fill_submission(edit, {"dc.title": "Changed"})
    assert client.get_item(item).name == "Changed"
    assert item.uuid in [
        e.id.split(":")[0] for e in client.iterate(client.get_eperson_edit_items(client.get_current_user()))
    ]


def test_versions(client, collection):
    submission = complete(client, collection)
    item = client.get_submission_item(submission)
    client.submit(submission)
    assert client.get_item_version(item) is None

    version = client.create_version(item, "Fixed the title")
    assert version.summary == "Fixed the title"
    history = client.get_version_history(version)
    assert history.draftVersion is True
    assert client.get_version_history_by_id(history).id == history.id
    draft = client.get_draft_version(history)
    assert isinstance(draft, WorkspaceItem)
    assert client.get_version_item(version).uuid == client.get_submission_item(draft).uuid
    client.fill_submission(draft, {"dc.title": "On better light"})
    client.submit(client.accept_submission_license(draft))
    assert client.get_draft_version(history) is None

    assert [v.version for v in client.get_versions(history).objects] == [2, 1]
    assert client.get_item_version(item).version == 1
    assert client.set_version_summary(version, "Other").summary == "Other"
    assert not client.set_version_summary(version, None).summary
    assert client.get_version(version).version == 2
    found = client.get_authorizations_of_objects([version], client.get_current_user(), ["canEditVersion"])
    assert len(found.objects) == 1
    assert client.is_authorized("canEditVersion", version)


def test_relationships(client, people, publications):
    work = client.create_item({"dc.title": "On light", "dspace.entity.type": "Publication"}, publications)
    name = {"person.familyName": "Doe", "person.givenName": "Jane"}
    jane = client.create_item({"dc.title": "Doe, Jane", "dspace.entity.type": "Person"} | name, people)
    john = client.create_item({"dc.title": "Doe, John", "dspace.entity.type": "Person"} | name, people)
    assert client.get_entity_type("Person").label == "Person"
    assert client.get_entity_type_by_id(client.get_entity_type("Person")).label == "Person"
    assert "Publication" in [t.label for t in client.get_entity_types().objects]
    kinds = client.get_relationship_types_of(client.get_entity_type("Person")).objects
    assert "isAuthorOfPublication" in [kind.leftwardType for kind in kinds]
    assert "Publication" in [t.label for t in client.find_entity_types_to_submit().objects]
    assert client.find_entity_types_to_import().page.totalElements >= 0

    person = client.get_entity_type("Person").id
    author = next(
        t
        for t in client.iterate(client.get_relationship_types("Publication"))
        if t.leftwardType == "isAuthorOfPublication" and t.links["rightType"].href.endswith(f"/{person}")
    )
    assert client.get_relationship_type(author).rightwardType == "isPublicationOfAuthor"
    assert author.id in [t.id for t in client.iterate(client.get_relationship_types())]

    relationship = client.create_relationship(author, work, jane, rightward_value="J. Doe")
    assert client.get_relationship(relationship).rightwardValue == "J. Doe"
    assert client.get_type_of_relationship(relationship).id == author.id
    assert relationship.id in [r.id for r in client.iterate(client.get_relationships())]
    assert [r.id for r in client.get_item_relationships(work).objects] == [relationship.id]
    assert [r.id for r in client.get_item_relationships(work, "isAuthorOfPublication").objects] == [relationship.id]
    found = client.find_relationships(author, "isAuthorOfPublication", work, [jane, john])
    assert [r.id for r in found.objects] == [relationship.id]
    assert client.get_item(work).metadata["dc.contributor.author"][0].value == "J. Doe"

    relationship.rightwardValue = None
    assert client.update_relationship(relationship).rightwardValue is None
    client.set_relationship_right_item(relationship, john)
    assert client.get_item_relationships(jane).objects == []
    other = client.create_item({"dc.title": "On heat", "dspace.entity.type": "Publication"}, publications)
    client.set_relationship_left_item(relationship, other)
    assert client.get_item_relationships(work).objects == []
    client.delete_relationship(relationship, CopyMetadata.LEFT)
    assert client.get_item_relationships(other).objects == []
    assert client.get_item(other).metadata["dc.contributor.author"]


def test_vocabularies(client, collection):
    assert client.find_vocabulary("dc.subject", collection).id == "srsc"
    assert client.find_vocabulary("dc.title", collection) is None
    assert client.get_vocabulary("srsc").hierarchical
    assert "common_types" in [v.id for v in client.get_vocabularies().objects]
    assert "Article" in [e.value for e in client.get_vocabulary_entries("common_types").objects]
    assert [e.value for e in client.get_vocabulary_entries("common_types", "Article", exact=True).objects] == [
        "Article"
    ]
    assert client.get_vocabulary_entries("srsc", "Theology").objects

    top = client.get_top_vocabulary_entries("srsc").objects[0]
    child = client.get_vocabulary_entry_children(top).objects[0]
    assert client.get_vocabulary_entry_parent(child).id == top.id
    assert client.get_vocabulary_entry(child).value == child.value
    assert client.get_vocabulary_entry_parent(top) is None or client.get_vocabulary_entry_parent(top).id != top.id


def test_external_sources(client):
    # Searching them needs the network, and the unit tests cover it
    assert client.get_external_source("orcid").id == "orcid"
    assert "orcid" in [s.id for s in client.iterate(client.get_external_sources())]
    assert "orcid" in [s.id for s in client.iterate(client.get_external_sources("Person"))]
    assert "Person" in [t.label for t in client.get_external_source_entity_types("orcid").objects]
