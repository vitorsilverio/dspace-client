# Async client

`AsyncDSpaceClient` has every method of `DSpaceClient`, with the same arguments and answers. The ones that ask the server
for something need an `await`, `iterate` goes in an `async for`, and `acting_as` in an `async with`. The
[guide](../guide.md#async) shows how to use it.

::: dspace.async_client.AsyncDSpaceClient
    options:
      show_root_full_path: false
      show_root_heading: true
      show_root_toc_entry: true
      members: [__init__, connect]
      merge_init_into_class: true
