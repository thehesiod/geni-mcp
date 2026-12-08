# geni-mcp-server

An MCP server that lets Claude (or any MCP client) **read and carefully edit a [Geni.com](https://www.geni.com) family tree** —
profiles, immediate family, ancestors, search, unions, and adding relatives.

It does not automate a browser. It calls the same web endpoints the geni.com site uses, with session cookies copied from your
own Chromium login, over [`curl_cffi`](https://github.com/lexiforest/curl_cffi) with Chrome TLS impersonation. Geni's
official `/api` needs a registered OAuth app; this server doesn't need one.

## Tools

| Tool | Endpoint | Reads/writes |
| - | - | - |
| `get_profile` | `GET /people/{slug}/{id}` (+ `/profile/edit_basics/{id}` with `detailed=true`) | Names, display name, gender, birth/baptism/death/burial, privacy, managers, immediate family with ids |
| `get_immediate_family` | `GET /people/{slug}/{id}` | Parents / partners / children / siblings with Geni's relation labels |
| `get_ancestors` | one profile page per person | BFS up to 6 generations |
| `search_profiles` | `GET /search?names=…` | Hits with id, AKA, place, years, family summary, managers; optional advanced filters |
| `get_unions` | `GET /profile/edit_relationships/{id}` | Parent unions (bio/adopt/foster) and partner unions (type, marriage/divorce date + place) |
| `list_inconsistencies` | `GET /inconsistencies` (+ `/inconsistencies/for_types` paging) | Consistency Checker: counts per type and each issue (message, field, profiles, tip, source/citation ids, autofix hints) |
| `get_profile_inconsistencies` | `GET /inconsistencies/for_profile/{id}` + Sources tab | One profile's issues; source conflicts joined to `{fact, profile_value, source_value, source_title}` |
| `get_profile_sources` | `GET /sources/source_tab?id={id}` | Cited sources with each fact's profile value vs source value and conflict flags |
| `list_merge_issues` | `GET /list/matches` | Match Center: profiles with pending tree / record / smart matches (optionally near a profile) |
| `update_profile_basics` | `POST /profile/edit_basics/{id}` | Names, AKAs, gender, living/private flags, occupation, cause of death, dates, places |
| `remove_relationships` | `GET /profile/deletable_relationships` → `POST /profile_actions/delete_relationships` | List a profile's removable parent/partner links; detach it from wrong unions (verified by re-reading) |
| `update_about` | `GET /profile/edit_about_me_lb/{id}` → `POST /profile/edit_about_me/{id}` | Replace the About text (sourced summary + Sources list) |
| `cite_source_facts` | `/sources/facts` or `/documents/facts` → `POST /sources/add_source_citation` | Mark which facts an existing source/document supports, with the source's value and a note |
| `update_document` | `/documents/update_document`, `/documents/save_document_content` | Edit a document's title, description, date, and text content |
| `upload_document_file` | `POST /document_upload/upload/profile-{id}` (multipart) → `/documents/update_document` | Upload an image/PDF as a source document, set title/description, cite facts |
| `get_profile_matches` | profile page Matches module | Pending tree / record / SmartMatch counts, what they add, links (details need Geni Pro / MyHeritage) |
| `search_projects` | `GET /project/search?q=` | Find Geni projects |
| `get_project` | `GET /projects/{slug}/{id}`, `/collaborators/{id}` | About, tags, related projects, counts, curators |
| `list_project_profiles` | `GET /projects/{slug}/people/{id}?page=` | Project profiles (paged, local surname filter) |
| `list_project_discussions` | `GET /discussions?discussion_type=project-{id}` | A project's discussions |
| `get_discussion` | `GET /discussions/{id}` | Read a discussion thread |
| `add_profile_to_project` | `POST /project-{id}/update` | Add deceased public profiles to a project (collaborators) |
| `list_source_suggestions` | `GET /source-assistant` (+ `get_more_items`) | Pending Source Assistant record suggestions |
| `get_source_suggestion` | `GET /source-assistant/review/{id}` | One suggestion: profile vs source value per fact |
| `review_source_suggestion` | `POST /source_assistant_queues/update_profile_data` | Accept (all or some facts) or reject a suggestion |
| `hide_source_conflicts` | `POST /sources/hide_unhide_or_ignore_inconsistencies_or_sources` | Hide/unhide source conflicts from your own view |
| `add_source_document` | `POST /documents/create` → `/documents/save_document_content` → cite | New text source (citation + transcription, optional URL) attached to a profile, with the facts it supports |
| `update_union` | `POST /profile/edit_relationships/{id}` | Union type, marriage/divorce date + place, parent modifier |
| `export_gedcom` | `GET /gedcom/request_export` → poll `/gedcom/download?task_id=` → `GET /download/task/{id}` | Geni's own GEDCOM export, saved under the genealogy folder (path, size, INDI/FAM counts) |
| `link_existing_child` | `process_ifs` placeholder → `GET /merge/compare/{id}?to=` → `POST /merge/merge?complete=1&ids=` | Attach an existing parentless profile as a child (Geni's add-then-merge route) |
| `add_parent` / `add_child` / `add_sibling` / `add_spouse` | `POST /profile/process_ifs/{id}` | Create a new relative (the site's "Add Family" dialog) |
| `check_auth_status` | — | Saved session, whether it still works (one read), and rate-limit usage |
| `save_session_from_browser` | CDP | Copies geni.com cookies from the logged-in Chromium |

### Writes are dry-run first

Every write tool defaults to `dry_run=true` and returns the exact field-level diff (`before` → `after`) without saving. The
client shows that diff to you, and only after you approve **that specific edit** does it repeat the call with `dry_run=false`.
Edits re-post the whole Geni form with only the requested fields changed. The `old_*` twin fields Geni uses for its revision
history are sent back unchanged. Date and place arguments replace the whole date or place. Clearing a place's coordinates
lets Geni re-geocode it.

## Rate limits

Geni rate-limits the web app per login session. Measured: about 10 page loads per rolling minute and about 3 writes per 10 seconds.
A 429 blocks the whole session, reads and writes alike, and the penalty grows on repeat violations (`Retry-After` 10 s, then 60 s).
The server therefore:

- keeps two sliding-window budgets, **8 reads / 60 s** and **2 writes / 10 s**, in a file-locked state file
  (`~/.geni-mcp/ratelimit.json`) shared by **every geni-mcp process** on the machine, so several Claude sessions can
  use it at once without bursting;
- waits instead of bursting. On a 429 it records the penalty for all processes and retries after exactly `Retry-After`;
- POSTs with redirects disabled (Geni's 302 means success), so a write doesn't spend a read on the redirect target.

Plan calls accordingly. For example, `get_ancestors` with 3 generations is about 15 reads, roughly 2 minutes.

## Setup

```bash
pip install geni-mcp-server   # or: uvx geni-mcp-server
```

### One-time auth

1. Launch a Chromium with a persistent profile and remote debugging:
   ```bash
   geni-auth-browser            # default account, random debug port (recorded in the browser profile)
   ```
2. Log into www.geni.com in that window.
3. Copy the cookies into the MCP store, either with the `save_session_from_browser` tool or:
   ```bash
   geni-mcp-server --extract-session default
   ```

Cookies are saved to `~/.geni-mcp/accounts/<account>/session.json`, and the browser profile to
`~/.geni-mcp/chrome-profiles/<account>/`. When the session expires, log in again in that window and re-extract.
`GENI_MCP_CHROMIUM=<path>` overrides Chromium auto-discovery.

### MCP client config

```json
{
  "mcpServers": {
    "geni": { "command": "geni-mcp-server" }
  }
}
```

Claude Code: `claude mcp add -s user geni -- geni-mcp-server`.

## Limitations

- Uses geni.com's internal web endpoints, which can change without notice.
- `detailed` profile reads, `get_unions` and all edits need edit rights on the profile (it is in your tree or managed by you).
- Uploading files or capturing webpages as documents, photos, merges, resolving/ignoring inconsistencies and "about me" are not supported yet
  (all read-only for now).
- Names are edited in one locale at a time (`en-US` by default).

## Development

```bash
uv sync
uv run pytest            # offline tests (mocked HTTP)
uv run pytest -m live    # read-only smoke tests against geni.com with the saved session
```

## License

MIT

mcp-name: io.github.thehesiod/geni
