# Sales hub inbox

The scheduled collector reads authorized source deliveries from this directory.

- `<source-id>-*.json`: `{ "sales": [...] }` using the normalized fields documented in issue #167.
- `<source-id>-*.eml`: an RFC822 message received from an official saved-search alert or organizer newsletter.

Do not commit private reply addresses, tokens, unpublished addresses, or full copyrighted listing text. Production email collection writes temporary `.eml` files during the workflow and uploads only the normalized preview/report artifacts.
