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
- [Logging in with a browser](#logging-in-with-a-browser)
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
To find an object by its handle or DOI:
```python
print(client.find_by_identifier(item.handle).name)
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
    print(field.element, field.qualifier, field.scopeNote)

print(client.get_bitstream_format(file).mimetype)
```
Administrators can also create, change and delete schemas, fields and formats.

## Users and groups
Administrators manage the users, which DSpace calls EPersons, and the groups that they are in:
```python
person = client.create_eperson("jane@example.org", "Jane", "Doe")
client.change_password(person, "A-long-passphrase-1")

group = client.create_eperson_group("Reviewers")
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
`client.get_features("core.item")` lists what can be asked for each type of object.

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

## Errors
A refused request raises `DSpaceApiError`:
```python
from dspace import DSpaceApiError

try:
    client.get_item("00000000-0000-0000-0000-000000000000")
except DSpaceApiError as error:
    print(error.dspace_error.status, error.dspace_error.message)
```
A wrong password raises `DSpaceAuthenticationError`, and a login that ran out raises `DSpaceSessionExpiredError`. When the
server can't be reached or takes too long, the exceptions come from [httpx](https://www.python-httpx.org/exceptions/).
`DSpaceClient(address, timeout=300)` waits longer than the usual 60 seconds.

Deleting a community deletes everything in it, and users and groups are deleted one by one:
```python
client.delete_community(community)
client.delete_eperson_group(group)
client.delete_eperson(person)
```
