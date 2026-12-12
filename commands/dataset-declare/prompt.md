Use `dataset-declare` when the dataset's resource digests are already known
and you need its record before holding the bytes. Give a title and each
resource as `relative-name=DIGEST`. Supply declared domain facets when available,
and a locator only for measured values: it declares the resources an empirical
observation, so a file of labels (annotations, class assignments, predictions)
is declared without one. The returned dataset address can be cited immediately.
Provide the declared address to `fetch` to hold one resource per invocation.
Supply its declared name when the dataset has multiple resources.
