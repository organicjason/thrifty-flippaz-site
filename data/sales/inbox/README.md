# Sales hub inbox

The scheduled collector reads authorized source deliveries from this directory.

- `<source-id>-*.json`: `{ "sales": [...] }` using the normalized fields documented in issue #167.
- `<source-id>-*.eml`: an RFC822 message received from an official saved-search alert or organizer newsletter.

Do not commit private reply addresses, tokens, unpublished addresses, or full copyrighted listing text. Production email collection writes temporary `.eml` files during the workflow and uploads only the normalized preview/report artifacts.

- `discovery-YYYY-MM-DD.json`: dated manual public-source review receipts with `searchedOn`, a window, explicit per-zone search attempts, and normalized `sales` with source URLs. Mark shared list/index URLs with `index: true` so they can never merge unrelated sales. Aged receipts may carry future leads, but never count as today's search. Mark unknown hours and address separately; `routeReady` is derived from a usable street address.

The scheduled workflow stages a calendar PR only when authorized input delivers material new/changed records. It does not auto-merge or publish an empty preview. Site check and 390/1280 browser proof still gate the existing production PR release. No new source is treated as automated merely because it is registered.

Dec 18: the Gmail connector returned zero matching current sale alerts. The dated public review is separate from scheduled feed success. A complete automatic source network still needs verified saved-search deliveries or explicitly permitted feeds; report missing inputs rather than labeling them searched.
