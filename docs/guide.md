# Guide

This guide follows one repository from an empty community to a search. The examples run in order, and the project's tests
run them on a real DSpace.

- [Connecting](#connecting)
- [Reading lists](#reading-lists)
- [Metadata](#metadata)
- [Communities, collections and items](#communities-collections-and-items)
- [Files](#files)
- [Search](#search)
- [Browse](#browse)
- [Metadata fields and file formats](#metadata-fields-and-file-formats)
- [Users and groups](#users-and-groups)
- [Permissions](#permissions)
- [Submissions](#submissions)
- [Reviews](#reviews)
- [Versions](#versions)
- [Relationships](#relationships)
- [Vocabularies and other services](#vocabularies-and-other-services)
- [Scripts and spreadsheets](#scripts-and-spreadsheets)
- [Statistics and reports](#statistics-and-reports)
- [Subscriptions and requests](#subscriptions-and-requests)
- [Looking after the server](#looking-after-the-server)
- [ORCID](#orcid)
- [Quality assurance and suggestions](#quality-assurance-and-suggestions)
- [Working with other systems](#working-with-other-systems)
- [Logging in with a browser](#logging-in-with-a-browser)
- [Async](#async)
- [Errors](#errors)

Every method has a docstring, so `help(DSpaceClient.search)` and your editor explain its arguments.

## Connecting
```python
from dspace import DSpaceClient

client = DSpaceClient("https://demo.dspace.org/server/")
print(client.api_info.dspaceVersion)
```
The address is the one of the REST API, which usually ends in `/server`, and not the one of the website. Content that is
public can be read without logging in.

```python
client.login("dspacedemo+admin@gmail.com", "dspace")
```
The client renews the login while it is in use. To see the ways to log in that a server has, use
`client.get_login_methods()`. For Shibboleth, OIDC, ORCID and SAML, see [Logging in](https://github.com/vitorsilverio/dspace-client/blob/main/README.md#logging-in).

`logout()` ends every session of that user, in other programs too. To only close the connection, use `close()`, or a
`with` block:
```python
with DSpaceClient("https://demo.dspace.org/server/") as other_client:
    print(other_client.get_top_communities().page.totalElements)
```

## Reading lists
The server sends lists in pages. A page has its objects in `objects` and its place in the whole list in `page`:
```python
page = client.get_communities(size=5)
print(page.page.totalElements, [community.name for community in page.objects])
```
`iterate` goes from a page to the last one, and only asks for the next page when it is needed:
```python
for community in client.iterate(client.get_communities(size=100)):
    print(community.name)
```

## Metadata
Metadata goes in a dictionary, by field. A value can be a text, a `Metadata` with a language or authority, or a list:
```python
from dspace import Metadata

metadata = {
    "dc.title": "On light",
    "dc.contributor.author": ["Doe, Jane", "Roe, Ann"],
    "dc.description.abstract": Metadata(value="A study of light.", language="en"),
}
```

A field can have values in several languages, and the client always gets all of them. DSpace 10 and later leave some out
unless they are asked for all, which the client does.

Since DSpace 10, a value can also have a `securityLevel`, which says who sees it. The client keeps it when you write back
the `Metadata` that it read. A value that you write as a text, or as a new `Metadata` without a level, is for everyone.
The metadata of a submission comes without the levels. `fill_submission` keeps the ones that are there, and
`client.get_submission_item(submission)` has them.

!!! warning
    The server doesn't tell users that there are values they can't see. `replace_..._metadata` deletes those, and in
    `update_..._metadata` they take places too, so `/metadata/dc.title/0` can be another value than the first one that the
    user sees. Change metadata in these two ways only as an administrator, or on a server that doesn't restrict values.

## Communities, collections and items
Communities hold collections and other communities, and collections hold items. To say where something goes, pass the
object or its uuid:
```python
community = client.create_community({"dc.title": "Theses"})
collection = client.create_collection({"dc.title": "Physics"}, community)
item = client.create_item(metadata, collection)
print(item.uuid, item.handle)
```
`create_item` archives the item at once, which only administrators can do.

What comes from the server is a copy, so changing an attribute does not change the repository. Use the methods for that.
`replace_..._metadata` sets the whole metadata, and `update_..._metadata` changes only parts of it:
```python
from dspace import MetadataPatch, PatchOperation

item = client.update_item_metadata(
    item,
    [
        MetadataPatch(op=PatchOperation.REPLACE, path="/metadata/dc.title/0", value=Metadata(value="On visible light")),
        MetadataPatch(op=PatchOperation.ADD, path="/metadata/dc.subject", value=[Metadata(value="Optics")]),
        MetadataPatch(op=PatchOperation.REMOVE, path="/metadata/dc.contributor.author/1"),
    ],
)
print(item.name, item.metadata["dc.subject"][0].value)
```

Items can also be taken out of the repository and brought back, hidden from searches, and shown in more collections:
```python
client.withdraw_item(item)
client.reinstate_item(item)
client.set_item_discoverable(item, True)

highlights = client.create_collection({"dc.title": "Highlights"}, community)
client.map_item(item, highlights)
```

## Files
The files of an item, called bitstreams, are in bundles. The ones that people download go in the bundle `ORIGINAL`:
```python
bundle = client.create_bundle(item, "ORIGINAL")
file = client.upload_bitstream(bundle, "thesis.pdf", metadata={"dc.description": "Final version"})
print(file.name, file.sizeBytes, file.checkSum.value)
```
Besides a path, `upload_bitstream` takes bytes or an open file. To download, give a path or a folder that exists:
```python
client.download_bitstream(file, "copy.pdf")
```
`download_bitstream` can also tell its progress, be cancelled, and refuse to replace a file that is there already.

Since DSpace 10, `client.replace_bitstream(file, "corrected.pdf")` puts a new version in the place of a file, with the same
metadata and permissions. The server needs `replace-bitstream.enabled`.

To find the files of an item:
```python
for bundle in client.iterate(client.get_item_bundles(item)):
    for file in client.iterate(client.get_bundle_bitstreams(bundle)):
        print(bundle.name, file.name)
```

## Search
```python
from dspace import SearchFilter

results = client.search(
    "light",
    dso_type="item",
    scope=community,
    filters=[SearchFilter(name="author", value="Doe, Jane")],
    sort="dc.date.accessioned,desc",
)
print(results.page.totalElements)
for hit in client.iterate(results):
    print(hit.object.name, hit.hitHighlights)
```
New content can take a moment to appear. `client.get_search_configuration()` lists the filters, their operators and the
sort options of the server.

Facets count the results by author, subject and other fields:
```python
for facet in client.search_facets("light"):
    print(facet.name, [(value.label, value.count) for value in facet.values])
```
To find an object by its handle or DOI, or by its uuid when you don't know what it is:
```python
print(client.find_by_identifier(item.handle).name)
print(client.find_object(item.uuid).type)
```
A search can also be a feed in Atom or RSS, such as the newest items of a collection:
```python
print(client.get_feed(scope=collection, size=10))
```

## Browse
```python
for entry in client.get_browse_entries("author", starts_with="Doe").objects:
    print(entry.value, entry.count)

for found in client.get_browse_items("title", sort="title,asc").objects:
    print(found.name)
```
`client.get_browse_indexes()` lists the indexes, such as `title`, `author` and `dateissued`.

## Metadata fields and file formats
```python
for field in client.get_metadata_fields("dc", size=5).objects:
    print(field.full_name, field.scopeNote)

print(client.get_bitstream_format(file).mimetype)
```
Administrators can also create, change and delete schemas, fields and formats.

## Users and groups
Administrators manage the users, which DSpace calls EPersons, and the groups that they are in:
```python
person = client.create_eperson("jane@example.org", "Jane", "Doe")
client.change_password(person, "A-long-passphrase-1")

group = client.create_eperson_group("Physics reviewers")
client.add_group_member(group, person)
print([member.email for member in client.get_group_members(group).objects])
```
Communities and collections have groups for each role. The role starts when the group is created, and everyone in it has
it:
```python
from dspace import EndpointGroup

submitters = client.create_collection_role(collection, EndpointGroup.SUBMITTERS)
client.add_subgroup(submitters, group)
```
`client.create_community_admin_group(community)` does the same for the administrators of a community.

## Permissions
`is_authorized` says whether the current user may do something, so that a program can hide what is not for them:
```python
if client.is_authorized("withdrawItem", item):
    print("Can withdraw it")
```
`client.get_features("core.item")` lists what can be asked for each type of object. To ask about several objects or things
at once, use `get_authorizations_of_objects`.

Each permission of an object is a resource policy. This keeps a file closed to everyone until a date, but opens it for a
group now:
```python
import datetime

from dspace import PolicyAction

anonymous = client.find_eperson_groups("Anonymous").objects[0]
for policy in client.get_resource_policies(file, PolicyAction.READ).objects:
    client.delete_resource_policy(policy)
client.create_resource_policy(file, PolicyAction.READ, group=anonymous, start_date=datetime.date(2035, 1, 1))
client.create_resource_policy(file, PolicyAction.READ, group=group)
```

## Submissions
`create_item` archives an item at once, and only administrators can use it. Everyone else submits it, with the forms, the
license and the review of the collection:
```python
submission = client.create_submission(collection)
submission = client.fill_submission(
    submission,
    {"dc.title": "On heat", "dc.date.issued": "2024", "dc.type": "Thesis", "dc.subject": ["physics", "heat"]},
)
submission = client.upload_submission_file(submission, "thesis.pdf")
```
Each change returns the submission as it is now, with what is still missing in `errors`:
```python
for error in submission.errors:
    print(error.message, error.paths)
```
Here it is the license. `client.get_collection_license(collection)` has its text, which the submitter has to agree with:
```python
submission = client.accept_submission_license(submission)
new_item = client.get_submission_item(submission)
in_review = client.submit(submission)
```
`submit` returns `None` when the collection has no review, because the item is already archived.

To draw the forms in a program of your own, `client.find_submission_definition(collection)` has the steps, and
`client.get_submission_form(name)` has the fields of a step.

A submission can also start from a file that describes a publication, such as BibTeX:
```python
bibtex = b"@article{light, title={On light}, author={Doe, Jane}, year={2023}}"
imported = client.create_submission_from_file(collection, bibtex, "light.bib")
print(imported.metadata["dc.title"][0].value)
client.delete_submission(imported)
```

## Reviews
A collection has a review when there is someone to do it:
```python
me = client.get_current_user()
editors = client.create_collection_role(collection, EndpointGroup.WORKFLOW_EDITOR)
client.add_group_member(editors, me)

submission = client.create_submission(collection)
submission = client.fill_submission(submission, {"dc.title": "On sound", "dc.date.issued": "2024", "dc.type": "Thesis"})
submission = client.upload_submission_file(submission, "thesis.pdf")
client.submit(client.accept_submission_license(submission))
```
A reviewer takes a task, looks at the submission, and approves or rejects it:
```python
for task in client.get_pool_tasks(me).objects:
    in_review = client.get_task_workflow_item(task)
    print(in_review.metadata["dc.title"][0].value)
    claimed = client.claim_task(task)
    client.approve_task(claimed)
```
`client.reject_task(claimed, "The date is wrong")` sends it back to the submitter, and `client.return_task(claimed)` leaves
it for another reviewer. `fill_submission` also works with `in_review`.

## Versions
A new version is a submission that starts as a copy of the item:
```python
version = client.create_version(new_item, "Fixed the title")
history = client.get_version_history(version)
draft = client.get_draft_version(history)
draft = client.fill_submission(draft, {"dc.title": "On heat and light"})
```
Submit it like any other. `client.get_versions(history)` lists the ones that are archived.

## Relationships
On servers that use them, items of different kinds can be related, such as a publication and its authors:
```python
people = client.create_collection({"dc.title": "People", "dspace.entity.type": "Person"}, community)
works = client.create_collection({"dc.title": "Works", "dspace.entity.type": "Publication"}, community)
jane = client.create_item({"dc.title": "Doe, Jane", "dspace.entity.type": "Person"}, people)
work = client.create_item({"dc.title": "On light", "dspace.entity.type": "Publication"}, works)

types = client.iterate(client.get_relationship_types("Publication"))
author = next(type for type in types if type.leftwardType == "isAuthorOfPublication")
client.create_relationship(author, work, jane)
print(client.get_item_relationships(work).page.totalElements)
```
The type says which kind of item is on the left and which on the right.

## Vocabularies and other services
A vocabulary has the values to choose from. Some are trees:
```python
vocabulary = client.find_vocabulary("dc.subject", collection)
for entry in client.get_top_vocabulary_entries(vocabulary).objects:
    print(entry.id, entry.display)
print([entry.value for entry in client.get_vocabulary_entries(vocabulary, "optics").objects])
```
DSpace can also search other services, such as ORCID and Crossref, and start a submission from what it finds:
```py
found = client.search_external_source("crossref", "on light").objects
client.create_submission_from_external_entry(collection, found[0])
```

## Scripts and spreadsheets
DSpace has scripts for work on many items at once. They run on the server, and go on after the method returns:
```python
process = client.export_metadata(collection)
process = client.wait_for_process(process)
print(process.processStatus, client.get_process_output(process))

spreadsheet = client.get_process_file(process, "exportCSV")
client.download_bitstream(spreadsheet, "physics.csv")
```
After changing the file, `import_metadata` updates the items. With `validate_only` it only says what would change:
```python
process = client.wait_for_process(client.import_metadata("physics.csv", validate_only=True))
print(client.get_process_output(process))
```
`change_access` changes who can open many items or files, `export_items` and `import_items` use ZIP files, and
`run_curation_task` checks the content. `run_script` runs any other script:
```python
for script in client.iterate(client.get_scripts()):
    print(script.name, [parameter.name for parameter in script.parameters])

process = client.run_script("metadata-export", {"-i": item.handle, "-a": True})
client.delete_process(client.wait_for_process(process))
```

## Statistics and reports
How much an item, a collection or a community was used:
```python
for report in client.get_usage_reports(item).objects:
    print(report.reportType, [(point.label, point.values) for point in report.points])
```
A program that shows the items to people can count the visits, with `client.record_view(item)`.

Since DSpace 8, administrators can also find items by what they have or lack, if the server has it on
(`contentreport.enable`):
```py
report = client.get_item_report(
    [ReportCondition(field="dc.description.abstract", operator="doesnt_exist")], [ReportFilter.HAS_PDF_ORIGINAL]
)
print([found.name for found in report.items])
```

## Subscriptions and requests
A subscription sends a user an email about what is new:
```python
from dspace import Frequency

subscription = client.create_subscription(client.get_current_user(), collection, [Frequency.WEEKLY])
print(subscription.frequencies)
client.delete_subscription(subscription)
```
Readers can ask for a file that is not open to them. Whoever is responsible for the item gets an email with a link, and
the last part of the link is the token to answer with:
```py
client.request_copy(item, bitstream, "reader@example.org", "A reader", "I need it for my thesis")
client.answer_copy_request(token, accept=True, message="Here it is")
```

## Looking after the server
```python
health = client.get_health()
for name, part in health.components.items():
    print(name, part.status)
```
`create_alert` shows a warning to everyone on the site, and `update_alert` changes it or turns it off:
```py
alert = client.create_alert("Closed for maintenance at noon")
alert.active = False
client.update_alert(alert)
```
Since DSpace 10, `client.find_audit_events(item)` tells who changed something and when, if the server has it on
(`audit.enabled`).

## ORCID
A researcher can connect their profile with ORCID, if the server has it on (`orcid.synchronization-enabled`). They agree
on the site of ORCID, which sends the browser back with a code:
```py
me = client.get_current_user()
client.connect_orcid(me, code)
client.set_orcid_preferences(me, publications=True, profile=[OrcidProfileData.BIOGRAPHICAL])
```
From then on, what changes in the repository waits in a queue. Only the owner of the profile can see it and send it:
```py
for entry in client.get_orcid_queue(client.get_profile_item(me)).objects:
    sent = client.send_to_orcid(entry)
    print(entry.description, "sent" if sent.successful else sent.responseMessage)
```
With `mode=OrcidMode.BATCH` the server sends them by itself, when its script `orcid-bulk-push` runs. DSpace 7 to 9 only
fill the queue if `event.dispatcher.default.consumers` has `orcidqueue` in it.

## Quality assurance and suggestions
Since DSpace 8, services such as OpenAIRE can tell what is missing in the items, if the server has it on
(`qaevents.enabled`). Accepting an event changes the item:
```py
for topic in client.get_quality_topics("openaire").objects:
    for event in client.get_quality_events(topic).objects:
        print(event.title, event.topic, event.trust, event.message)
        if event.trust > 0.9:
            client.decide_quality_event(event, QualityEventStatus.ACCEPTED)
```
Users can also ask for an item to be withdrawn, or to come back, and it gets to the managers in the same way:
```py
client.request_correction(item, "request-withdrawn", "This is an older version of the article")
```
The server can look for publications of the people in the repository too. Each one becomes a submission or is discarded:
```py
for suggestion in client.get_suggestions(person, "openaire").objects:
    if suggestion.score > 80:
        client.accept_suggestion(suggestion, collection)
    else:
        client.discard_suggestion(suggestion)
```

## Working with other systems
A collection can copy its items from another repository through OAI-PMH:
```py
client.set_collection_harvest(collection, "https://demo.dspace.org/server/oai/request", metadata_format="dim")
client.wait_for_process(client.run_harvest(collection))
print(client.get_collection_harvest(collection).harvest_message)
```
With COAR Notify, since DSpace 8, the repository exchanges messages with other systems, such as to ask for a peer review.
An administrator says which systems those are, and people choose them in a submission:
```py
reviews = client.create_notify_service(
    "Reviews",
    "https://reviews.example.org/inbox",
    lower_ip="192.0.2.1",
    upper_ip="192.0.2.9",
    patterns=[NotifyPattern(pattern="request-review")],
)
client.set_submission_notify_services(submission, "request-review", [reviews])
article = client.get_submission_item(submission)
client.submit(submission)
for request in client.get_notify_requests(article):
    print(request.serviceName, request.status)
```
Until [a fault in DSpace](https://github.com/DSpace/DSpace/issues/13373) is fixed, the server only delivers the first
message after it starts, and shows the others as sent too.

`client.register_doi(item)` gives an item a DOI, on servers with a provider for them, and Signposting tells machines what
is around an item:
```python
for link in client.get_typed_links(item):
    print(link.rel, link.href)
```

## Outside the contract
These methods use parts of DSpace that are not in the [REST Contract](https://github.com/DSpace/RestContract), but that
its own web interface needs. DSpace can change them in any version without a warning, and so can this library:

| Method | What it uses | Where the web interface needs it |
| --- | --- | --- |
| `client.replace_bitstream` | `PUT /api/core/bitstreams/{uuid}/content`, since DSpace 10 | The page and the submission step that replace a file |
| `client.get_feed` | `/opensearch/search` | The feed button of the lists and searches |
| `client.get_opensearch_description` | `/opensearch/service` | The search engine that it offers to browsers |
| `client.get_iiif_manifest` | `/iiif/{uuid}/manifest` | The image viewer |
| `client.get_sitemap` | `/sitemaps/{name}` | The sitemap for search engines |
| `client.find_object` | `/api/dso/find` | The addresses that only have a uuid |
| `client.find_correction_type` | `/api/config/correctiontypes/search/findByTopic`, since DSpace 8 | Its code can ask for it, but no page does yet |
| `client.delete_eperson` | `DELETE /api/eperson/epersons/{uuid}` | The page of the users |

Everything else in the library follows the contract.

## Logging in with a browser
With Shibboleth, OIDC, ORCID and SAML, another site asks for the password. The client opens a window for it, waits for the
login to finish, and closes it:
```
pip install dspace-client[browser]
```
```py
client.login_with_browser()
print(client.get_current_user().email)
```
It uses the Chrome of the computer. `browser="msedge"` uses Edge, and `browser="firefox"` works after
`playwright install firefox`. When the server has more than one of these logins, say which one, as in
`client.login_with_browser("orcid")`. The window doesn't have the logins that are saved in the user's own browser.

When the server refuses the login, the window closes and `DSpaceAuthenticationError` says why, as far as the server tells.
For example, the other site may have refused the user, or DSpace may have no account for them.

## Async
`AsyncDSpaceClient` is for programs with asyncio, such as a web server or an interface that can't stop while it waits. It
has the same methods, with the same arguments and answers. The ones that ask the server for something need an `await`:
```python
import asyncio

from dspace import AsyncDSpaceClient


async def main():
    async with AsyncDSpaceClient("https://demo.dspace.org/server/") as async_client:
        results = await async_client.search("water", dso_type="item")
        print(results.page.totalElements)

        # iterate goes in an async for, and asks for the next pages as needed
        async for community in async_client.iterate(await async_client.get_communities(size=50)):
            print(community.name)


asyncio.run(main())
```
It connects at the start of the `async with` block. Without a block, use
`client = await AsyncDSpaceClient(address).connect()`, and `await client.close()` at the end.

One client can do several things at the same time. A limit keeps the server from getting too many requests at once:
```python
async def count_files():
    limit = asyncio.Semaphore(5)

    async with AsyncDSpaceClient("https://demo.dspace.org/server/") as async_client:

        async def count(item):
            async with limit:
                bundles = await async_client.get_item_bundles(item)
                return item.name, len(bundles.objects)

        found = await async_client.search(dso_type="item", size=20)
        return await asyncio.gather(*(count(hit.object) for hit in found.hits))


print(asyncio.run(count_files()))
```
`async with client.acting_as(user)` only counts for the task that it is in and the ones started inside it. The files that
are uploaded or saved are read and written a piece at a time in the same thread, so a slow disk can hold up the rest.

## Errors
A refused request raises `DSpaceApiError`:
```python
from dspace import DSpaceApiError

try:
    client.get_item("00000000-0000-0000-0000-000000000000")
except DSpaceApiError as error:
    print(error.dspace_error.status, error.dspace_error.message)
```
A wrong password raises `DSpaceAuthenticationError`, and a login that ran out raises `DSpaceSessionExpiredError`.
`DSpaceClient` raises `DSpaceAddressError` when the address is not the one of a DSpace REST API. When the server can't be
reached or takes too long, the exceptions come from [httpx](https://www.python-httpx.org/exceptions/).
`DSpaceClient(address, timeout=300)` waits longer than the usual 60 seconds.

Deleting a community deletes everything in it, and users and groups are deleted one by one:
```python
client.delete_community(community)
client.delete_eperson_group(group)
client.delete_eperson(person)
```
