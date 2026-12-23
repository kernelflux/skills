# Remote only

Use the host's official remote Figma MCP with OAuth. The skill does not install a connector or store credentials. If the host supports sessions, follow its session and tool prerequisites. Respect read permissions, limits and the host's asset download rules.

1. Extract fileKey from `/design/<fileKey>/...` or use the branch key from `/branch/<branchKey>/...`. Convert hyphens in node-id to colons after URL decoding. If a shell is available, `python3 <script> tree '<url>' --source remote` returns these arguments with exit code 2. No network request is made by this command.
2. Actually call remote `get_metadata(fileKey,nodeId)`. Confirm the root and scope. For sparse sections, drill down into individual visible frames using full IDs. For implementation, request `get_design_context` with a screenshot, `get_screenshot` if needed and `get_variable_defs` when available. Report missing tools, access denial or quota errors specifically. Do not try Desktop unless the user chooses it.
3. When requested, use the host's supported asset channel. For a dedicated node export use `download_assets` if available, honoring its format and scale defaults. Keep exports, raw image fills, SVGs and preview images separate. Record node, format and size, verify actual files with `asset '<file>' --bytes <sizeBytes>`. Keep short-lived URLs private and out of reports and source control. If only an export record is available, say that the bytes have not been verified.
4. For analysis in chat, use the native results directly. If the host can safely transfer tool results to a private temporary file, the same offline analysis commands are also available. Pass an object with `fileKey`, `nodeId` and one MCP `content` array per tool. Preserve original IDs, redact URLs, and never invent data or retype binary payloads. Minimal tree example follows.

```json
{"fileKey":"Example","nodeId":"1:2","get_metadata":[{"type":"text","text":"<frame id=\"1:2\" name=\"Demo\" x=\"0\" y=\"0\" width=\"100\" height=\"80\"/>"}]}
```

Run `tree '<url>' --source remote --input response.json --save remote-tree.json`. For `collect` add the `get_design_context` array with bound reference code and a base64 image, or a separate `get_screenshot` array, and optional `get_variable_defs` array. Use `collect '<url>' --source remote --input response.json --out <new-folder>`. The importer validates declared file and node against the request and the XML root. It cannot authenticate a saved file. It never fetches URLs, including localhost. Inspect downloaded exports separately. If native results cannot be transferred, use native analysis and report which offline checks remain unavailable.
