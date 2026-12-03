Run `fetch` when a dataset record is mounted from another installation and this
machine needs to hold one of its resources. Give the dataset's address and a
`source`, either an absolute path or an HTTPS URL. Supply the exact declared
`resource` name for a multi-resource dataset. Fetch infers the name for a
single-resource declaration. It checks the source against the selected digest and requires
the `[fetch]` policy to allow it. It returns the holdings observation.

For a declared tree resource, use an attended session and supply an absolute
local directory. Fetch verifies the member names and bytes against the declared
tree digest before writing.
