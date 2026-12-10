# Geni MCP Server

MCP server (v0.1, built 2026-11-30) for reading and per-edit-approved editing of a Geni family tree through the
web app's own cookie-authenticated endpoints. This file is also the running log of how geni.com's endpoints work,
captured by driving the real UI in a logged-in browser and reading the network requests it makes
(same method as aa-mcp / sequoia-mcp). Update it every time a new endpoint is confirmed.

Real profile names/ids, task ids and local paths behind the examples here are kept out of git in `private/notes.md`
(loaded via the gitignored `CLAUDE.local.md`). Keep this file generic: put new live cases there, not here.

## Architecture

```
src/geni_mcp_server/
  server.py        — MCP tools (MCPServer, stdio, async). Write tools default dry_run=True.
  api.py           — GeniAPI: profile/family/ancestors/search/unions reads; edit_basics, edit_relationships,
                     process_ifs writes (form round-trip + diff); DateSpec/LocationSpec/ProfileFields TypedDicts
  client.py        — GeniClient: curl_cffi AsyncSession (impersonate="chrome"), redirects always manual,
                     429 → tenacity retry after Retry-After, login-redirect → GeniAuthExpired, 5-min edit-form cache
  ratelimit.py     — SharedRateLimiter: sliding windows + 429 "blocked_until" in ~/.geni-mcp/ratelimit.json (filelock),
                     shared by every geni-mcp process; waits via tenacity, never bursts
  forms.py         — HtmlForm: browser-exact serialization as ordered (name, value) pairs; set() collapses duplicates;
                     diff_forms() ignores authenticity_token and old_* twins
  parsers.py       — profile page, search results, edit_basics → structured, edit_relationships unions, ifs_lb unions,
                     consistency checker rows, sources tab (citation vs profile values), match center,
                     Source Assistant list + review table
  auth.py          — CDP Network.getAllCookies → ~/.geni-mcp/accounts/<account>/session.json (geni.com / *.geni.com
                     cookies only, 0600; account names ^[A-Za-z0-9_-]{1,64}$); client sends them domain-scoped and
                     refuses redirects off https://(www.)geni.com; ids are validated numeric before URL building
  auth_browser.py  — geni-auth-browser: Chromium with a random --remote-debugging-port (0; read back from
                     <profile>/DevToolsActivePort by save_session_from_browser), profile ~/.geni-mcp/chrome-profiles/<acct> (0700)
tests/             — offline (mocked HTTP, synthetic fixtures in tests/fixtures.py); `-m live` = read-only smoke tests
```

- Registered in Claude Code at user scope as `geni` (`uv run --directory <repo> geni-mcp-server`).
- Write flow: dry run → show diff → user approves that edit → same call with `dry_run=false`. The edit form is cached
  (`FORM_CACHE_TTL` 300 s, dropped after each write), so `get_profile(detailed)` + dry run + write = 1 form read + 1 POST.
- Real-page fixtures (family data) go in `tests/live_fixtures/` — gitignored; committed fixtures are synthetic.
- Verified live 2026-11-30: save_session_from_browser (12 cookies: `prod_gsession`, `prod_usr`, Incapsula `incap_ses_*`/
  `visid_incap_*`/`nlbi_*` …), check_auth_status (own profile), get_profile(detailed),
  update_profile_basics dry run (exact diff, no POST), get_profile_inconsistencies (death date: profile vs a
  BillionGraves record), `pytest -m live`.
- An already-running `geni` MCP process keeps the code it started with — restart the Claude session after code changes.

## Gotchas

- **Clear every form a save changes.** Forms are cached 5 min; after a POST that changes a profile through another
  page (e.g. the Source Assistant), drop that profile's `/profile/edit_basics/{id}` too, or the next edit posts the
  stale form back and undoes the save. The rate-limit state file is written atomically (temp + `os.replace`).
- The Chromium debug port has no authentication: anything local that can reach it can read the geni.com cookies.
  geni-auth-browser therefore uses a random port (not a fixed one); on a shared machine, close the login window
  after save_session_from_browser.

- **No edit permission = 302 → `/error`** (200, `#errorExplanation` "You don't have permission to view this page").
  Seen 2026-12-01 on a profile this account added but its subject later claimed: the profile page
  reads fine but `/profile/edit_basics/{id}` is refused, so get_profile(detailed) and every edit fail. The client
  raises `GeniPermissionDenied` with the hops + Geni's message. There is no separate curator form — and the
  account is not a curator per Geni (`G.User.isCurator: false` on every page). Fix is on Geni's side: the
  profile's manager (or a curator) must add the account as manager/collaborator.
- **Claimed / other-managed profiles answer some writes with a silent HTTP 200** (a profile claimed by
  its subject, 2026-12-02): `/profile/deletable_relationships` lists its 4 links and `/profile/edit_relationships/{id}` serves its
  form, but `/profile/edit_basics/{id}` → 302 `/error` "You don't have permission to view this page", and branch A's
  delete_relationships POST returned 200 without removing anything. So `GeniAPI.require_editable` (GET edit_basics,
  cached) gates `remove_relationships` (dry run too) and `update_union`, raising "claimed or managed by someone else …
  not one of its managers" + Geni's message; `remove_relationships` still re-reads and raises with Geni's response text
  if links survive; `post_form` raises `GeniPermissionDenied` on any POST redirected to `/error`.
- Geocoder: after a place edit Geni fills `county` from the city, so Brazilian places display as
  "Brusque, Brusque, Santa Catarina, Brazil" (município = county). Branch A also found a stale county "Brazil" on
  a death place — check `stored_fields` (get_profile detailed) before/after place edits.

- Family entries carry `subject_is` = the *profile's* role toward that relative ("Daughter of", "Mother of"), not the
  relative's role — Geni's handprint is worded from the subject's side.
- Sources tab HTML has duplicate attributes (`class='dd-source-values actual_fact_value' class='wrap_rules'`); parse with
  `on_duplicate_attribute="ignore"` (keep first). Its fact labels contain HTML comments — skip `Comment` nodes. The source
  title is in its own `<tr>` before `tr.source-list-grid-row`.
- `get_text(" ")` pads inline tags ("conflict ."); `_text()` glues punctuation back.
- Windows: curl_cffi warns "Proactor event loop does not implement add_reader" and adds a selector thread — harmless.
- Public on GitHub (https://github.com/thehesiod/geni-mcp, history starts clean 2026-12-07 — keep PII in `private/`).
  Not published yet: PyPI `geni-mcp-server`, MCP Registry `io.github.thehesiod/geni` are
  prepared (pyproject, server.json, publish.yml, README `mcp-name:` line) — **ask the owner before pushing/publishing**.
  Release flow is the same as aa-mcp (bump pyproject + server.json, bare-semver tag).

## Two API surfaces

### 1. Official REST API (`https://www.geni.com/api/...`, docs at `/platform/developer/help`)

- OAuth2 only. Browser session cookies are **not** accepted: `GET /api/profile` with a logged-in cookie jar →
  `401 {"message":"You must have an access token in order to call this API"}`.
- Needs an app registered at `/platform/developer/apps` (page exists and loads while logged in).
- Known coverage (per docs / prior-art clients): profile get / update-basics / add-child|parent|partner|sibling /
  delete / merge, union, search, immediate-family, ancestors, documents, photos, projects.
- Prior art to borrow from: `bryndin/geni` (Python OAuth client), `j-s-au/geni-mcp` (TS; writes logged + dry-run),
  `raphink/geni-mcp` (TS; OAuth-as-tools), `liuyao12/GeniBot` (implicit-token URL trick).

### 2. Web-app endpoints (cookie-authenticated, discovered via UI)

All require the logged-in session cookie jar. Rails app: forms carry `authenticity_token` (CSRF) —
take it from the GET of the same form page (also exposed as `Tr8n.csrfToken` in page JS).

#### Profile edit — `GET/POST /profile/edit_basics/{profile_id}` ✅ confirmed (write)

- GET returns the HTML edit form; parse `<form action="/profile/edit_basics/{id}" method=post>`
  (`application/x-www-form-urlencoded`).
- POST the **entire** form back with modified fields → `302` to `/people/{New-Slug}/{id}` (slug reflects new name).
  Round-tripping every field (including `old_*` twins) is what the UI does; send them unchanged.
- Name fields are per-locale: `page_profile[names][en-US][first_name|middle_name|last_name|maiden_name|
  suffix|title|display_name|nicknames]`. `nicknames` = "Also Known As", **comma-separated**.
  `already_added_locales=en-US`; other locales added via `/profile/language_chooser` (not yet explored).
- Each field has an `old_*` twin (`page_profile[names][en-US][old_last_name]`) — Geni diffs old vs new to build
  the revision record.
- Flags: `page_profile[private]` (true|false radio), `page_profile[is_alive]` (true|false radio), `page_profile[gender]`
  (radio **m|f|u**, same codes as the add-relative form). Also `new_email`, `custom_label`,
  `settings[send_bday_notifications]` checkbox — no LabelMaker placeholder values in this form (verified 2026-11-30).
- Dates: `page_profile[{birth,baptism,death,burial}_date][range|month|day|year|circa|end_month|end_day|end_year|end_circa]`
  — `range` = exact|before|after|between; `circa` boolean.
- Places: `{birth,baptism,death,burial}_location[place_name|street_address1..3|city|postal_code|
  county|state|country|latitude|longitude]`; residence is `current_residence[…]` (no `_location`, re-checked live
  2026-12-07 after a review claimed otherwise).
- Also: `page_profile[occupation]`, `page_profile[cause_of_death]`, `locked_fields`, `unlocked_fields`, `redirect_tab`.

- **Visible boxes are unnamed — direct POSTs only need the named fields** (checked raw HTML 2026-11-30):
  place search boxes `input#{kind}_location_tagger.edit_location_tagger` (kind = birth|baptism|death|burial|current_residence)
  and date boxes `input#page_profile_{event}_date_date_input` / `…_date_end_input` (`.date_input`) have NO `name`, so the
  browser never submits them and the server cannot read them. The server reads only `{kind}_location[...]` and
  `page_profile[{event}_date][range|day|month|year|circa|end_*]`. In the UI, page JS (location tagger,
  `Geni.UI.DateFields.renderAll()` on submit) re-derives the hidden fields FROM the visible boxes — which is why branch B
  had to fill the visible box too when driving the UI: editing only hidden inputs gets overwritten at submit. The MCP posts
  the hidden/named fields directly (no JS), as the earlier fetch-based edits did ("between 1880 and 1881", places). Unnamed
  inputs (16 on edit_basics) are skipped by `forms.parse_form`, matching browser serialization.
- Location sub-forms are top-level (NOT under `page_profile`): `birth_location[place_name|city|state|country|...]`,
  `old_birth_location[...]`. Server geocodes (fills county/lat/long) from city/state/country.
- Date ranges: `range=between` + `year` + `end_year` (confirmed: "between 1880 and 1881").
- POST with `redirect:'manual'` → `opaqueredirect` = success (avoids the follow-up GET costing a rate-limit slot).

#### Relationships / union (marriage) edit — `GET/POST /profile/edit_relationships/{profile_id}` ✅ confirmed (write)

- Same full-form round-trip pattern. `valid_union_ids=["<union_id>", ...]` (JSON array string) lists the profile's unions.
- Partner unions: `marriage[{union_id}][union_type]` (spouse|...), `[marriage_date][day|month|year|range|circa|end_*]`,
  `[marriage_location][place_name|city|county|state|country|latitude|longitude]`, `[divorce_date][...]`, each with `old_*` twin.
- Parent unions: `parent_unions[{union_id}]`, `parent_modifiers[{union_id}]=bio|adopt|foster`. The `parent_unions` select's
  selected option text is "Father & Mother". **Only the selected option is the child's actual parent union.** The other
  options are nearby unions in the family offered as *move-to* targets (re-parenting), NOT additional parent sets — e.g.
  one man's dropdown listed his sister's marriage, which branch A misread as a second set
  of parents. The page's "multiple sets of biological parents" wording is template help text, not data.
  `get_unions` returns them as `move_to_candidates` for that reason. Real parent links are also listed by
  `GET /profile/deletable_relationships` (role `child`) and the profile page handprint ("Son of …").
- Partner name: only in `<label for="partner_N">Jane Doe was his</label>` of the union_type select (no partner link or
  id on the page; the only `/people/` links are the header and the page's "Cancel"). `hidden_partner_N` = union id.
- Raw HTML has all date parts as server-rendered hidden inputs (`…[marriage_date][month|day|year]`), `[circa]` = hidden
  `false` + checkbox `true` (Rails keeps the last value), plus `hidden_partner_N` / `hidden_marriage_date_N` markers.
- Other edit tabs (same pattern, not yet exercised): `/profile/edit_about_me|edit_personal|edit_work|edit_schools/{id}`,
  `/profile/birth_order/{id}`, `/profile/language_chooser`.

#### About tab — `GET /profile/edit_about_me_lb/{id}` → `POST /profile/edit_about_me/{id}` ✅ (branch A saved real edits)

- Lightbox (≈4 KB): `form#edit_form` action `/profile/edit_about_me/{id}` with `authenticity_token`,
  `page_profile[detail_strings][en-US][about_me]` (textarea), `…[old_about_me]`, `locked_fields`, `unlocked_fields`.
  MCP `update_about` uses this path (accepts 200 or 302).
- The full page `GET /profile/edit_about_me/{id}` (≈65 KB) has the same fields but its form posts to
  `/profile/edit_basics/{id}` (+ `redirect_tab`) — avoid: bigger, and a partial edit_basics post is riskier.
- Stored text uses CRLF (browser textarea submission); `update_about` normalizes to CRLF so diffs show real changes only.

#### Citing facts — `GET /sources/facts` / `/documents/facts` → `POST /sources/add_source_citation` ✅ (dry run verified live)

- Record source on a profile: `GET /sources/facts?id=profile-{pid}&source_id={doc_id}&more=1` (GET works; the site POSTs
  via Geni.Updater). Geni document: `GET /documents/facts?id=profile-{pid}&doc_id={doc_id}&more=1`.
- Renders `form#form_cite_source` (no action): `id`, `source_id`, `lightbox`, `union_ids`/`profile_ids` (JSON),
  checkboxes `fact_names[{Fact}][{profile_id}]=1` (Title, First Name, Middle Name, Last Name, Suffix, Birth Surname,
  Display Name, Also Known As, Nicknames, Date/Place of Birth, Date/Place of Baptism, Last Residence, Date/Place of Burial,
  Date/Place of Death, Cause of Death, Current Location, Living Status, Gender, Occupation, Ethnicity), union facts
  `fact_names[Date of Marriage|Place of Marriage|Date of Divorce|Place of Divorce|Relationship Status][{union_id}]`,
  family `fact_names[Name|Parent Relationship][{relative_id}][{union_id}]`; the source's values
  `source_citation[{Fact-With-Dashes}][{key}][value|note]` (name facts add `[en-US]` before `[value]`).
  Already-cited facts come pre-checked.
- Save: `docLightbox.submitCite('form_cite_source')` → `Geni.Request('/sources/add_source_citation', serializeObject())`
  (POST, 200 + JS). MCP `cite_source_facts` round-trips the form, only adding the requested facts/values.
- Remove: `POST /sources/remove_source_citation {id, citation_id, field_name, union_id, document_id}` (not wired).

#### Hide / unhide source conflicts — `POST /sources/hide_unhide_or_ignore_inconsistencies_or_sources` (captured 2026-11-30, dry run only)

- Sources tab → "N Source Conflicts" (`#/tab/source.inconsistencies`) → Hide → confirm. Inline JS
  `hideUnhideOrIgnoreCitationsOrSources(inconsistency_ids, source_id, action_name)` → `Geni.Request` POST (jQuery.param,
  arrays as `key[]`): `inconsistencies[]={id}…`, `profile={pid}`, `source={doc_id}`, `user={G.User.user_id}`,
  `action_name`, `authenticity_token`. `action_name` = hide | hide_for_all | unhide | unhide_for_all | ignore |
  ignore_for_all | unignore | unignore_for_all (ignore* act on the whole source, `inconsistencies` empty).
- Response JSON: `counts {hidden, ignored}`, `hidden_count`, `unhidden_or_unignored_id`, `notify_hidden_or_ignored_for_all`
  (set on unhide of something hidden-for-all → UI re-asks with `unhide_for_all`). The UI then POSTs
  `/profile/refresh_source_citation_inconsistencies/{id}` + `/profile/refresh_inconsistencies_count/{id}` (re-render only; MCP skips).
- `user` is the account's internal user id (a small number), NOT its profile id — in every full page as
  `G.User = { id: "<profile id>", user_id: "<user id>", … }`; the client caches it like the CSRF token.
- Conflict rows: `tr.inconsistency_row[data-citation][data-inconsistency]` (`.hidden_row` when hidden) inside
  `#inconsistency_container[{doc_id}]`. MCP `hide_source_conflicts` exposes only hide/unhide (own view); *_for_all and
  ignore are left to the UI. Tested on a "Living Status" Deceased vs deceased
  conflict (hidden by branch A).

#### Source Assistant — `/source-assistant` (read live 2026-12-01; accept/reject dry-run only, no save yet)

- Pending items = confirmed record matches (BillionGraves …) with values Geni offers to copy. Count also in
  `/notification/alert` `source_assistant_count`. All server-rendered HTML; page JS = `assets/source-assistant-*.js`.
- List `GET /source-assistant`: one `.review-item` per item — profile card (`.profile-details .profile-name a`,
  "Born:/Death:" lines, `.source-assistant-profile-label|value` Parents/Siblings/Children) + record card
  `.source-assistant-source-card` (`.source-details-title` "<strong>Name</strong> in BillionGraves", thumbnail,
  `.source-match-label|value` Birth/Death/Burial/"Wife (implied)", `.source-adds-details` "New Information", Review
  form action `/source-assistant/review/{queue_id}?redirect=false&sort_by=recent&node_index=0`, delete X
  `[data-delete-id={queue_id}]`). "Showing N of M" in `.pagination-sa-items`; more via the template node
  `/source_assistant_queues/get_more_items?page={page}&sort_by=recent` (`data-template-params {"page":1}`) — NOT
  exercised (the account had 1 item). Sort: `POST /source_assistant_queues/get_and_sort_list {sort_by: recent|profile_last_name,
  node_index}`. No per-profile list — MCP filters locally.
- Review `GET /source-assistant/review/{queue_id}?redirect=false` (GET works; list's button POSTs):
  `table.source-assistant-table[data-assistant-id]`, header `th`s "Geni World Family Tree" | "BillionGraves",
  category rows (Basic Information / Relationships "(A & B)"), fact rows `tr[data-citation-id]`: profile side
  `.profile-field` / `.profile-value`, source side `.citation-value` (dates shown "10/12/1921 (Oct 12 1921)"),
  `no-conflict-table-row` class when equal. Copyable rows have `button.single-copy-over[data-id=citation][data-poruid=
  profile|union][data-src=source doc id]`; rows needing a relative/union/address choice use `.manual-edit-container`,
  `/sources/get_unmatched_choices` and extra `unmatchedCopy[…]`/`addressCopy[…]`/`selected-pids` inputs — UI only.
- Save = `form#source-assistant-data` → `POST /source_assistant_queues/update_profile_data?user_id={user_id}` (plain form
  submit): `authenticity_token`, `source-assistant-redirect`(false), `-redirect-url`, `-redirect-sort-by`,
  `-redirect-node-index`, comma lists `source-assistant-citation-ids` (green-arrow rows), `-extract-all-ids` ("Extract
  all information" queue ids), `-ignore-ids` ("Ignore All" queue ids), `-skipped-ids` ("Skip for now"),
  `-queue-ids` (pre-filled). The table's own hidden inputs sit outside the form and are not sent. Response not yet
  seen (MCP accepts 200/302/303). Remove card from list only: `POST /source_assistant_queues/remove_from_list {deleteID}`
  ("will not delete the source"; not wired).
- MCP: `list_source_suggestions`, `get_source_suggestion`, `review_source_suggestion` (accept all = citation-ids of all
  copyable rows + extract-all-ids; partial = chosen citation-ids; reject = ignore-ids). Accept checks `is_alive` from
  edit_basics (1 read) and refuses living/unknown unless `allow_living`; warns on date fields whose source value has no
  digits. On a live BillionGraves item the only copyable row is Date of Burial =
  "(Cemitério Luterano Bom Pastor)" — a cemetery name, so accepting would be wrong; reject or leave it.
- Grave data: Geni shows only what the record citation holds — BillionGraves puts the cemetery in "Date of Burial"
  (in parens on the review page; "Burial: {cemetery} - {place}" on the list card) and the place in "Place of Burial".
  Plot, GPS and memorial URL are NOT on Geni (record link → MyHeritage SSO, bot-protected; not scraped). Output
  `grave` {cemetery, place, plot/gps/memorial_url = null, suggested_burial_location (cemetery → place_name, 3/4-part
  place → city[, county], state, country)}. `review_source_suggestion(burial_location=…)` also runs update_basics
  (`citation_ids=[]` = burial place only); an identical stored place is reported `unchanged` (NoChanges). Warnings:
  non-date text in date fields, back-to-back repeated place parts ("Brusque, Brusque").
- Every copied row must target the item's profile (`data-poruid`); rows aimed at a union/other relative are refused
  because the living check covers only that profile.
- Burial place = cemetery works via edit_basics: a stored `burial_location` already had the cemetery as place_name
  plus city/county/state/country (checked 2026-12-01); the Source Assistant table
  shows only city/state/country, so it looks unset there.

#### Projects & discussions (read live 2026-12-01 on 10498 "Portuguese immigration in Brazil"; add-profile NOT run)

- Search: header search "Projects" mode → `GET /project/search?q={query}&page=N` (25/page, "1-25 of 69 projects";
  range text absent on some single-page results). Rows `li#project_{id}`: `h4 a` (url `/projects/{slug}/{id}`),
  `[itemprop=description]`, `.project-tag-list li[data-tag]`. Relevance is Geni's (country portals rank high).
- Project page `GET /projects/{slug}/{id}` (≈230 KB; `/project-{id}` 302s there — MCP caches the slug):
  `.project-name-locale[lang] h1`, About text `.project-description-locale[lang]` (all locales rendered, others hidden),
  tags `#project_display_list li[data-tag]`, side menu `.project-show-side-menu a.strong` ("20+ Project Discussions",
  "7158 Project Profiles", "175 Project Collaborators", "Photos and Documents" → `/projects/{slug}/media/{id}`),
  `#related_projects_container` (first ~10; "show all" = `/project/show_all_related_projects`, not wired),
  "Top Surnames" `.profile_module a[href^='/surnames/']`, `meta geni_family_tree:project_profiles`, revisions
  `/revisions/project/{id}`. Non-collaborators see "Join Project" `/project-{id}/join_lb` → `form#join_project_form`
  `POST /project-{id}/join {authenticity_token, message}` ("Request to join … If accepted you can edit profiles
  associated with this project") — outward-facing, NOT wired; the user does it themselves.
- Profiles `GET /projects/{slug}/people/{id}?page=N` (GET works; the page's own paging POSTs `filter_form`
  `list_type=ProjectProfileList`, `group=tagged_profiles`): 20 rows `tr.list_row.desktop[data-profile-id]
  [data-deceased][data-privacy=public|master|private]`, newest additions first, "1-20 of 7158 people". Filters in the form:
  claimed/living/gender/shared status, matches, dates/places by year & location, managed/curated/added by — **no name
  filter** (MCP's `surname` filters fetched pages locally). Profile pages also carry
  `.profile-decoration[data-profile-id][data-deceased][data-privacy]` (now parsed into `deceased`/`privacy`).
- Collaborators `GET /projects/{slug}/collaborators/{id}?page=N` (20/page): `tr.project-collaborators-profile
  [data-profile-id]`; Geni curators `i.curator-tag` ("C"), Pro `i.pro-tag`. "Curators" of a project = these flags
  (there is no separate project-curator list).
- Discussions `GET /discussions?discussion_type=project-{id}&page=N` (10/page): `.discussion_index_row
  [itemprop=itemListElement]` (author, `.discussion_topic[itemprop=headline][content]` full title, count, last message
  `[itemprop=datePublished][content]`). Thread `GET /discussions/{id}[?page=N]`: `h1`, origin link `.strong.em[title] a`,
  `#paged_content .pagination_hd` ("Showing all N posts"), `#message_thread .message-row` (author, date,
  `.message-body#message_body_{msg}`). Reply form `POST /discussions/{id}/reply`, new `POST /discussions`, follow
  `POST /discussions/follow/{id}` — NOT wired (public posting is the user's).
- Add profiles (collaborators only): hidden lightbox `#project_people_form form` → `POST /project-{id}/update`
  {`_method=put`, `authenticity_token`, `project[tagged_profiles][]`…} — the PeopleTagger appends one hidden input per
  chosen profile (`excludeClaimed`, `excludePrivate`; `excludeIds` = profiles already shown). MCP
  `add_profile_to_project` refuses non-collaborators, living/unknown and private profiles; first real POST should
  confirm the profile count +1 (the UI posts only the new ids, so the update is additive).

#### New source documents (UI "Add Source" → "Add A New Document") ✅ text-document path exercised live 2026-11-30

- DocLightbox paths (application.js): `/documents/upload_lightbox` (POST, `section=upload|download|create`),
  `/documents/select`, `/sources/select_and_cite`, `/sources/add_source_citation`, `/documents/edit`,
  `/documents/update_document`, `/documents/check_status`, `/documents/associate`, `/documents/profiles`,
  `/documents/view_and_edit_lightbox`.
- Three tabs: **Upload** (`POST /document_upload/upload/profile-{id}?origin=citations_lb`, multipart, `document[file_input_0..9]`),
  **Capture a Webpage** (`POST /document_upload/download/profile-{id}?origin=citations_lb`, multipart, `url_input_0`,
  `event_id`, `lightbox=true` — Geni fetches the page; response not captured), **Create a New Document** (text). All
  "public by default, can be made private" (`/media/set_media_privacy {media_id, public}`, not wired).
- Text document flow (done once via the UI with the user's approval — a 1916 marriage certificate):
  1. `POST /documents/create/profile-{id}?origin=citations_lb` urlencoded `authenticity_token`, `document[profiles][]={id}`,
     `document[title]` (submitted into iframe `document_upload_frame`) → **302** to
     `/documents/upload_response?origin=citations_lb&response={"documents":"<doc_id>","edit":true}`.
  2. Editor lightbox (`POST /documents/view_and_edit_lightbox`) has `form#document_content_form`:
     `POST /documents/save_document_content` {`authenticity_token`, `document[id]`, `document[content]`} → 200 from the UI's
     XHR, **302** from the MCP's plain POST (branch D — text was saved). Both = success.
  3. Citing: the UI then loads `POST /sources/facts` with **`source_id = doc_id`** — a Geni document is just a source.
     (`/documents/facts?doc_id=` GET → 500; not needed.) Then `POST /sources/add_source_citation` as above.
- The account had no documents before this one; BillionGraves items on profiles are record sources (also via /sources/facts).
- MCP `add_source_document` does 1→2→3 (validates fact labels first so a doc is never created then left uncited);
  `cite_source_facts` does 3 alone. The authenticity_token is session-wide (`Tr8n.csrfToken` on every page; client caches it).
- First real MCP write (2026-11-30, approved): cite_source_facts Date of Marriage "9 Sep 1916" on a union → saved;
  Sources tab shows profile 9/9/1916 vs source "9 Sep 1916", no conflict.

#### Editing an existing document — `update_document` (forms read live 2026-12-01; dry run verified live)

- Details: `GET /documents/edit?doc_id={doc}&lightbox=true` (the `id=profile-…` param is optional — without it the hidden
  `id` defaults to the user's own profile) → `form#edit_document_form` → `POST /documents/update_document?doc_id={doc}`
  (`_method=put`; title, description, collection, date `document[day|month|year|circa]` — no `document[range]`, location).
- Text content: `GET /documents/view_and_edit_lightbox?document={doc}&mode=edit` (UI POSTs it with `id`, `origin`; GET
  works) → `form#document_content_form` → `POST /documents/save_document_content` {`document[id]`, `document[content]`}.
  Content is stored with LF line breaks (as add_source_document saves it). Uploaded-file documents have no such form.
- MCP posts each form only if its diff is non-empty.

#### Uploading a file as a source document — `upload_document_file` (forms read 2026-12-01; real upload NOT yet run)

- **Local-file safeguards** (approved 2026-12-01; `upload_file_info`, applies to every upload tool): uploads are
  public, so only files inside the upload folder `GENI_MCP_UPLOAD_DIR` (default `~/genealogy`)
  are accepted. The path is resolved (`resolve(strict=True)`) and must equal the literal absolute path — any symlink or
  NTFS junction in the chain is refused — and must be inside the resolved root. Content must match the extension
  (magic bytes): JPEG `FF D8 FF`, PNG `89 50 4E 47 0D 0A 1A 0A`, GIF `GIF87a|GIF89a`, WebP `RIFF....WEBP`,
  TIFF `II*\0|MM\0*`, PDF `%PDF-`. BMP dropped. Research sessions save files under ~/genealogy before uploading.
- Upload lightbox `GET /documents/upload_lightbox?section=upload&id=profile-{id}&origin=citations_lb` (GET works; UI POSTs):
  `form#form_document` action `/document_upload/upload/profile-{id}?origin=citations_lb`, multipart, target iframe
  `document_upload_frame`: `authenticity_token`, `event_id` (""), `lightbox=true`, `document[file_input_0..9]`
  (`accept="image/*, application/pdf"`).
- Response handling (DocLightbox.evalUploadResponse in application.js): the iframe lands on
  `/documents/upload_response?response={JSON}` — `documents` (comma ids), `edit`, `processing`, `error` + `response`
  (message). If `processing`: poll `GET /documents/check_status?docs[]={ids}` → `{"pending": [...]}` until empty (UI every
  1 s; MCP every 3 s, max 10). Expected 302 + that JSON by analogy with `/documents/create` — confirm on the first real upload.
- Title/description: `GET /documents/edit?doc_id={doc}&id=profile-{id}&lightbox=true` → `form#edit_document_form` action
  `/documents/update_document?doc_id={doc}` (`_method=put`, `doc_id`, `id`, `lightbox`, `document[title]`,
  `document[description]` textarea, `document[collection]` select — Birth 6000000008319205203, Census …202, Death …205,
  Immigration …207, Marriage …204, Military …206, Newspapers …208, Other …209 — date `document[day|month|year|circa|range…]`,
  `document[location][…]`, `document[event]` (filled by JS), `old_document[…]` twins). UI: `DocLightbox.submitEdit` →
  Geni.Request POST (XHR). MCP sets title + description only, then cites via cite_source_facts.
- Other DocLightbox paths: associate an existing doc `POST /documents/associate {id: "profile-{id}", "doc_ids[]", lightbox}`;
  profiles tagged on a doc `/documents/profiles?doc_id=` (submits to update_document).

#### Profile photos (forms read 2026-12-01; NOT built — follow-up steps need one real upload)

- Media tab (`GET /profile/media_tab?id={id}`) links "Click here" → `/photo/upload/{id}?tag_profile=true`.
- That page: `form#form_upload_photo` action `/photo_upload/upload/{id}?authenticity_token=…&tag_profile=true`, multipart,
  `album_id` select (default album "{Name}'s photos"), `new_album_name`, `files[]` (multiple). Sent by
  jQuery fileupload (`X-Requested-With: XMLHttpRequest`, types bmp|gif|jpe?g|pdf|png|tiff?, client-side resize to 2048 px);
  the response BODY is a URL the page navigates to (default `/photo/tag_uploaded`) — where caption / tagging happen.
  Caption, tag, set-as-primary (mugshot) endpoints are only reachable after a real upload. Tag existing media:
  `form#browse_existing_form` → `POST /media/profile_tag_media?profile_id={id}` {media_id, albums}; untag `/photo/remove_multi_tags`;
  privacy `/media/set_media_privacy`.

#### Sources / documents (discovered via UI, not yet exercised end-to-end)

- Profile "Sources" tab loads via `POST /sources/source_tab`; "Add Source" dialog → `POST /sources/select_and_cite`, then
  `GET /sources/select?controller=sources&id=profile-{id}&only_documents=true&show_all=false&list_only=true&first_load=true&collection=&authenticity_token=…`
  (lists documents to cite).
- "Add A New Document" → `POST /document_upload/upload/profile-{id}?origin=citations_lb`, `multipart/form-data`,
  fields `event_id`, `lightbox=true`, `document[file_input_0..9]` (up to 10 files). Follow-up steps (title/description,
  privacy, which facts it supports) not yet captured.
- Site-wide document list: `/documents?collection=`; Source Assistant: `/source-assistant` (see its section).

#### Profile read — `GET /people/{slug}/{profile_id}` (HTML, ~87 KB) ✅ parsed by `parse_profile_page`

- Slug is cosmetic; the id is authoritative. `/people/x/{id}` → **302** to the canonical slug (costs a 2nd read), so
  `GeniAPI._paths` remembers canonical URLs learned from family/search links.
- Raw server HTML (no JS needed) has: `<h1 itemprop="name">` (name), `<h2><span itemprop="name">` (display, maiden in parens),
  `#shared_icon_{id}` class `privacy-icon-public|private`, `<meta name="description">` ("Also known as …. Added by … Born …"),
  and `table.data_table` rows `Gender:` / `Birth:` (`itemprop=birthDate content="1893-uu-uu"` + `birthPlace`) /
  `Death:` (NO `deathPlace` itemprop: place is bare text after the `<br>`, then "(cause of death)"; the age "(71)" sits
  before the `<br>`) / `Place of Burial:` (plain text) / `Immediate Family:` (`tr#family_handprint`) / `Added by:` / `Managed by:`.
- Handprint: one line per relation separated by `<br>` — "Daughter of A and B", "Wife of C", "Mother of D; E and F",
  "Sister of …"; links carry `data-profile-id` and `?through={id}`.
- NOT in raw HTML: the "Immediate Family" photo module with per-person labels, "Personal / Also Known As", stats — those
  come from page-JS `POST /profile/overview_tab` (+ `relationship_path_pathway`, `load_more_actions`, `stats_module`).
- Display masks: "Jane Smith (Doe)" = `maiden_name` in parens.

#### Remove relationships — `GET /profile/deletable_relationships` + `POST /profile_actions/delete_relationships` (discovered 2026-11-30, not yet POSTed)

- Edit Relationships page loads `GET /profile/deletable_relationships?id={pid}&ignore_split=false` (≈2 KB) into `#cycle_list`:
  `h2` "{Name} is connected to your tree in 2 ways."; `ul.remove_list > li#{union_id}_{child|partner}` with checkbox
  `remove_connection_{union_id}` and label "Parents: A (1876 - 1959) & B (1884 - 1948)" / "Wife: C (1922 - 2014)".
  `#split_warning` "Removing these connections will split the tree." (shown client-side by RelationshipDeleter).
- Save: `removeConnections(pid)` → `Geni.Updater('#edit_relationships_form', '/profile_actions/delete_relationships?id={pid}&uids={u1,u2}', {method: post, parameters: {authenticity_token}})`
  → HTML fragment (then the page re-runs fetchCycles). `child` = detach from that parents' union; `partner` = from that marriage.
- MCP `remove_relationships`: lists (no union_ids), dry-run diff, then POST + re-read to verify the links are gone.
- Checked 2026-11-30: a couple offered in the Edit Relationships parent-union dropdown is just an *option* (it lists
  every couple in the family) — only deletable_relationships shows real links.

#### Search — `GET /search?names={query}[&page=N]` ✅ confirmed (read)

- Results: one `tr.profile-layout-grid[data-profile-id][data-deceased][data-privacy]` per hit. `td.name_cell` has the
  name link + `div.small` lines (AKA in quotes, location, "(aft.1893 - d.)"); `td.immediate-family-grid-area` has
  "Daughter of …"-style lines; `td.manager-grid-area` the managers.
- Advanced search is the same GET with `search_advanced`, `first_name`, `last_names`, `maiden_name`, `living_status`,
  `gender`, `birth[year]`, `birth[year_range]`, `birth[location]`, `death[...]`, `parent_names`, `partner_names`, … .

#### Add relative — `GET /profile/ifs_lb?add_onto_id={id}` + `POST /profile/process_ifs/{id}?from=ifs_lb` ✅ confirmed (branch A added 4 parents via the browser, 2026-11-30)

- The *standalone* `/profile/ifs_lb?add_onto_id=` page's Save doesn't work in a browser (its jQuery submit handler is only
  wired inside the profile page's Add Family dialog — branch B round 2). Irrelevant to the MCP: it only reads that page's
  `#add_form` and POSTs `/profile/process_ifs/{id}?from=ifs_lb` itself with `x-requested-with: XMLHttpRequest` (branch A ✅).
- "Add Family" (`openIFSLightbox(id)`) loads the lightbox via `POST /profile/ifs_lb?add_onto_id={id}`; the UI's "add another"
  path uses `GET` with the same params, which is what the MCP does.
- `form#add_form` (action `#`, submitted by jQuery `$.ajax` with `jQuery('#add_form').serialize()`):
  `relationship` = parent|spouse|ex_spouse|partner|ex_partner|fiance|other|sibling|child, `relationship_modifier` = bio|adopt|foster,
  `union_id` (`-1` = new union), names `page_profile[names][en-US][…]` (no display_name/nicknames), `page_profile_is_alive`
  (radio true|false), `gender` (radio **m|f|u**), `private`, `primary_email` (placeholder text "enter email" — UI clears it),
  **top-level** `birth_date[…]`, `birth_location[…]`, `death_*`, `burial_location`, `current_residence`, `occupation`,
  `cause_of_death`, `marriage_date[…]`/`marriage_location[…]`/`divorce_*` (partner adds), `add_more` checkbox.
- Union choices: `.choose-marriage-row[data-union-id]` inside `#choose_parent_marriage` (for parent/sibling),
  `#choose_partner_marriage` (for child/partner; includes "New Partner" `-1`), `#choose_ghost_marriage`.
  UI defaults: partner/child → last partner union, sibling → parent union, parent → `-1`; after adding one parent the UI
  re-opens with `union_id` = the new parent union to add the other parent into it.
- Response JSON: `{status, text, profile_id, union_id, warn_public_id, revision_ids}`; `status == "ALERT"` = refused
  (`text` is the message); `text == "NOTINVITED"` = added but email invite failed.
- Real-world confirmation (branch A, browser fetch): take `#add_form` fields, add the unchecked radios yourself
  (`gender`, `page_profile_is_alive`), `relationship=parent`, `union_id=-1` for the first parent, then the `union_id`
  returned by that call for the second parent; header `x-requested-with: XMLHttpRequest`; response JSON
  `{text:"OK", profile_id, union_id, revision_ids}` (no `status` key on success). MCP `add_relative` matches this
  (form.set appends the unchecked radios; `new_union_id` in the result feeds the second add_parent call).
- MCP `_pick_union` never guesses: explicit `union_id` required when ambiguous (several partners, or parent with an existing union).

#### GEDCOM export — `/gedcom/export` → `request_export` → poll `/gedcom/download` → `/download/task/{task}` ✅ (one live export 2026-12-02)

- `GET /gedcom/export[?id={pid}]`: `form#gedcom-export-form` (GET → `/gedcom/request_export`): `id`, radio `walk` =
  BloodTree (default) | Bio (DNA relatives) | Ancestors | Descendants | Forest ("may take several days"), `max_profiles`
  ("between 1 and 716 profiles" — page JS `var exportLimit = 716` on a free account; that is the cap, consistent
  with "4x profiles added"), `destination` = Ftb80 (UI default) | Default (GEDCOM 5.5.1) | Paf52, `name_format` 0 = birth
  surname | 1 = last name, `locale` en-US|pt, `include_bom=1`, `obscure_private=1` (unchecked). Help text: you may only
  export focused on yourself or profiles you added. MCP requires the form's `id` to echo the requested profile.
- Submit → 302 `/gedcom/download?task_id={task}` "Your GEDCOM file is being created … an email with a download link will
  be sent"; progress over the Hermes websocket (`task:{task}`), page reloads when done. Ready page: "Your GEDCOM File is
  Ready to Download" + link `/gedcom/request_download?task_id=` (200 HTML, `<meta http-equiv="refresh"
  content="0;url=/download/task/{task}">`, "If it has not started, you may click to download") → **`GET
  /download/task/{task}`** → 200 `application/octet-stream`, `attachment; filename="export-geni.zip"` (zip with one .ged).
- **Fetch `request_download` first.** 2026-12-03 (after a PC reboot; session cookies were fine)
  the MCP went straight to `/download/task/{task}` → **HTTP 404** (logged-in HTML page). In the first test the browser had
  opened request_download before the download, so it evidently prepares the file. The MCP now GETs request_download and
  follows its refresh URL; collecting that task this way worked (303 KB, 174 INDI / 60 FAM). Not proven in isolation:
  the probe had opened request_download just before. The follow-up retry's "failed: ! Geni requires JavaScript" was the
  poll misreading an unrecognized page through `_form_errors` (it picks up the hidden "!" share marker and the
  `<noscript>` flash). Now in-progress = `#export-progress` / `task:{id}` subscription / "being created", and any other
  page is reported by its own headings (`_page_headline`).
- A brand-new task's download page first says "Your GEDCOM file is not found" (seen twice 2026-12-04; both were
  ready on the next call). The poll treats that as in progress for
  `GEDCOM_NOT_FOUND_GRACE_SECONDS` (120) from the start of polling, then raises.
- Even after "ready" + request_download, `/download/task/{id}` can 404 briefly (2026-12-04; the
  next call worked). `client.download` raises `GeniNotFound` on 404 and the export retries just that up to
  `GEDCOM_DOWNLOAD_TRIES` (3) times, `GEDCOM_DOWNLOAD_RETRY_SECONDS` (15) apart; other HTTP errors aren't retried.
- Live test (own profile, BloodTree, 716 cap, 5.5.1): ready in < 2 min; zip 63 KB,
  .ged 313 KB, **182 INDI / 63 FAM** (cap not hit). Ids: `0 @I{geni_id}@ INDI` + `1 RFN geni:{geni_id}`, families
  `@F{union_id}@`; `NAME Given /BirthSurname/` + `2 _MARNM {current last name}`; deceased = `1 DEAT` (often no date);
  places as `PLAC` or `ADDR`/`CITY`/`STAE`/`CTRY`; also EMAIL/ADDR/NOTE/photo URLs (signed media links) — private data,
  keep the .ged in `~/genealogy/tree-data` only. A blood-relatives export includes the subject's partner but not the
  partner's ancestors.
- MCP `export_gedcom(profile_id, out_dir, scope, task_id?, max_profiles?, wait_minutes=10)`: out_dir must resolve inside
  the genealogy root (`GENI_MCP_UPLOAD_DIR`, no links); polls every 20 s (read bucket); `status=pending` + task_id to
  resume; writes `geni-{pid}-{scope}-{task}.ged`; returns size and INDI/FAM counts, warns when the cap was hit.

#### Linking an EXISTING profile as a child — placeholder + merge (pages read live 2026-12-02; no merge POSTed yet)

- Geni's UI has no "add an existing person" picker: the Add Family form (`ifs_lb`) only creates new profiles (its help
  text for duplicate parents: "click the conflict icon … to resolve the duplicates"); Edit Relationships offers no parent
  select for a profile without parents and only moves a child between existing
  unions otherwise. The supported route is add-then-merge.
- Merge UI: profile page "Merge This Profile" → `GET /merge/with_lb/{base}` (PeopleTagger → hidden `to`, "merge into
  {base}") → `form#compare_form` POST `/merge/compare/{base}`; **`GET /merge/compare/{base}?to={other}` renders the same
  side-by-side page** (read bucket). Mergeable: `a#yes_button` "Yes, merge these profiles", whose `yesClick()` re-points
  the form at **`POST /merge/merge?complete=1&ids={other}%2C{base}`** {authenticity_token, return=""}; `noClick()` →
  `/profile/index/{other}` (no merge). `.side_by_side_warnings` h3 + `li`s ("Names do not appear to match", "Living status
  does not match") are advisory. Refused: no yes button, reason in `#flash_error` ("Cannot merge this profile with his son"). Merge response (302 target, `/merge/resolve/{id}` data conflicts?, merge *request* when another
  manager must approve?) NOT yet seen — capture on the first real link.
- MCP `link_existing_child(parent_id, child_id, union_id?, relationship_modifier)`: reads child edit_basics (Geni's
  permission error surfaces as-is), refuses if `deletable_relationships` already shows a `child` role (second parent
  set), dry-runs add_child with the child's first/middle/last/maiden name + gender + is_alive; on approval: process_ifs
  placeholder → compare page (stop with placeholder id + compare URL if blocked) → merge POST using the page's own
  yes-path (ids checked) → re-read deletable_relationships and require the new parent union. 3 reads (dry run) + 2 writes
  + 2 reads. Live dry run 2026-12-02 (not saved) parsed correctly.

#### Consistency Checker — `GET /inconsistencies[?group=…]` ✅ parsed (read), discovered 2026-11-30

- `group` select: `max_family` (My Relatives, default) | `relatives` | `followed` | `managed` (page reload param — not yet
  verified that `?group=` is honored server-side). Summary: `.inconsistency-index--count` ("10 unresolved inconsistencies
  found and 1 hidden or ignored").
- One `div#inconsistency-group` per type; header `.inconsistency-group--header[data-type]` with button "Label (count)".
  Types seen: `MissingBirthSurname`, `ChildrenWithDifferentLastNames`, `EventBeforeBirth`, `CitationMismatch`
  ("Profile data conflicts with source"), `SuffixInName`.
- Rows: `div#inconsistency-{id}.inconsistency-row.inconsistency-{Notice|Warning}.ignorable|unignorable`;
  `.inconsistency-row--details` = message (`<strong>` = field, e.g. "date of death"; links carry `data-profile-id`);
  `#tip-and-autofix-options` = tip + autofix links `/inconsistencies/autofix/{id}?autofix[autofix]={surname}&autofix[message]=…`;
  "Data Conflict" link `/merge/resolve/{profile_id}`; source conflicts link
  `/people/{slug}/{id}#/tab/source.inconsistencies¿focus_source_id={doc_id}&focus_citation_id={citation_id}/scroll`.
  Hidden rows are placeholders `.template-node-replace[data-hidden-count]` with `data-template-params={"inc_ids":"…"}`.
- Server renders ≤5 rows per type (`#inconsistency-group-limit`=5); the rest load via
  `GET /inconsistencies/for_types?types={Type}&group=&offset={rows so far, hidden placeholders count data-hidden-count}&limit=5&show_mugshots=true&profile_ids=&autoscroll=1`
  (+ `id={profile_id}` on the per-profile page) → HTML fragment of more rows, empty when exhausted.
- Per profile: `GET /inconsistencies/for_profile/{id}` — same markup inside `#for_profile`, count text
  "2 inconsistencies found for X". Re-check: `/inconsistencies/check/{id}` (not exercised).
- Row actions (POST, `id` + `authenticity_token`, NOT wired up): `/inconsistencies/ignore`, `/unignore`, `/hide_for_user`,
  `/unhide_for_user`. Profile page refreshers: `/profile/refresh_source_citation_inconsistencies/{id}`,
  `/profile/refresh_inconsistencies_count/{id}`.

#### Sources tab — `GET /sources/source_tab?id={profile_id}` ✅ parsed (read)

- Page JS POSTs it (`profile_tabs.source`), but GET works and stays in the read bucket. Other tabs follow the same pattern:
  `/profile/overview_tab`, `/timeline/timeline_tab?profile_id=`, `/discussions/discussion_tab`, `/revisions/profile`, …
- `span#count_of_citation_inconsistencies` ("2 Source Conflicts"). One `tr.source-list-grid-row` per cited source:
  `.source_list_title` (title), `.source-details-grid li` (By / Collection / Cited date), `.source_edit_controls` with
  `removeSource('{profile_id}', ["citation ids"…], '{doc_id}')` and `openDocs('cite', {doc_id, union_focus_id})`.
- Facts: `li.source_list` → 1st div = fact label + `.dd-source-values.actual_values|actual_fact_value` "(profile value)" +
  conflict marker `span[data-icon=error][data-onclick="closeSourceConflict('{doc_id}', '{citation_id}')"]`;
  2nd div = the source's value. `div.union_group` lines ("A & B") start relationship sub-groups.
- `focus_source_id` in inconsistency links == the source's `doc_id`; `focus_citation_id` == the conflicting fact's citation.

#### Matches / merge issues — `GET /list/matches[?filter=tree_matches|record_matches|smart_matches][&focus_id={id}][&page=N]` ✅ parsed (read)

- Profile page "View Nearby Merge Issues" → `/list/matches?focus_id={id}`; header "Matches" count → `/list/matches`.
  `/merge/center` does NOT exist (404). Requested merges: `/list/requested_merges`.
- Rows `tr#match-row-{profile_id}`: `.name-area-grid` link, `.relationship-area-grid`, `.manager-area-grid`,
  `.update-on-area-grid`, `.buttons-area-grid a.match-button.{tree|record|smart}-match[data-count]`
  (tree → `/search/matches?id={id}`, record/smart → `/fwd/myheritage?...match_type=…`), `.value-summary` ("Adds …").
  20 per page, "Next" link `?page=N`. Ignore: `ignoreMatches('{id}')` (not wired up).
- **Per-profile matches** (profile page, raw HTML — no extra request): `.profile-matches-module` → `span.match-buttons
  [data-match-total]` with `a.match-button.{tree|record|smart}-match[data-count][data-value-summary]` ("Adds
  <strong>child(ren)</strong>."); links: tree → `/search/matches?id={pid}`, record/smart →
  `/fwd/myheritage?profile_id={pid}&match_type=record|smart`; `a.research-this-person` (MyHeritage search URL);
  "Confirmed Matches" carousel `.profile-matches-carousel-module[data-match-count][data-mh-url]` is filled from MyHeritage
  by page JS. MCP `get_profile_matches` (and `get_profile` → `matches`) parse this. Checked 2026-12-01 on a profile with tree 0,
  record 1, smart 2 ("Adds child(ren).").
- **Details are not reachable** (checked 2026-12-01, 4 reads total):
  - `/fwd/myheritage?...` → 302 to `https://www.myheritage.com/matchingresult-{hash}?auth=…&callback_token=…#smart_matches`
    (one-time SSO token — treat as a secret, never log). A plain client gets MyHeritage's Imperva bot challenge
    (212-byte page loading `/_Incapsula_Resource`); bypassing bot detection is off-limits, so no MyHeritage scraping.
  - `/search/matches?id={pid}` (Geni tree matches, 86 KB) shows only the subject row + "appears in N other tree(s)" under
    a Geni Pro "Free Trial Offer" — matched tree/person are paywalled on this (free) account.
  - So match review = counts + "Adds …" + links for the user to open in their own browser. Confirm/reject/merge not wired.
- `GET /notification/alert` (page JS POSTs it) returns JSON counts: `new_notifications`, `pending_requests_count`,
  `match_count`, `source_assistant_count`, `discussions_count`, `invite_count` … (no merge-issue count).

#### Account privacy — `GET /account_settings/profile_privacy`

- No per-field (e.g. maiden-name) hiding exists; privacy is per-profile (`private` flag). Living profiles default private.

#### Not yet captured (TODO — drive the UI and record)

- First real `process_ifs` POST (needs the user's approval of a real new profile); document upload follow-up steps + citing facts;
  discussions; inconsistency ignore/hide/autofix + merge actions (endpoints noted above, not wired); Research/Matches (MyHeritage SmartMatch, `/fwd/myheritage?...`);
  language_chooser (adding pt-BR / de name variants); whether page-JS POSTs (`overview_tab` etc.) count toward the write bucket.

## Rate limiting (measured 2026-11-30, web endpoints, logged-in session)

- 429 is issued by the Rails app (has `x-geni-rails-*` timing headers; Imperva CDN `x-cdn: Imperva` sits in front)
  with an HTML body and a **`Retry-After` header** (seconds). No `X-RateLimit-*` headers on 200s.
- Measurements (GET `/people/...` and `/profile/edit_basics/...` appear to share one bucket):
  - Burst after 15 s idle: **10 OK** in 11 s, 11th → 429 `Retry-After: 60`.
  - Paced 1 req / ~3.8 s: **10 OK** over 36 s, 11th (t=39 s) → 429 `Retry-After: 60`.
  - Earlier first 429 had `Retry-After: 10`, later ones 60 → penalty appears to **escalate** on repeat violations.
  - ⇒ Working model: **~10 requests per rolling 60 s window** for HTML page endpoints.
- **Writes have a separate, tighter limit** (measured 2026-11-30, 66 s idle first):
  - POST burst at 1 s spacing: **3 OK**, 4th → 429 `Retry-After: 10`.
  - While write-penalized, **GETs also 429** (penalty is session-wide, not per-bucket).
  - After 15 s wait, POSTs at ~5.5 s spacing: 4/4 OK.
  - ⇒ Working model: **~3 writes per ~10 s** (≈1 per 3.5–5 s sustained) on top of the 10 GET/60 s page budget.
- Not yet measured: official `/api/*` (OAuth) limits — expected to be separate and to return its own rate headers.
- Implementation (`ratelimit.py`): read bucket **8 / 60 s**, write bucket **2 / 10 s** (margin under the measured limits),
  state shared across processes via `~/.geni-mcp/ratelimit.json` + `.lock`. On 429 the client writes `blocked_until`
  (all processes stall), then tenacity retries after exactly `Retry-After` (max 3 attempts, `reraise=True`). GET redirects
  are followed manually so each hop takes a read slot; POSTs never follow (302 = success). Never burst — escalation
  makes a burst cost more than pacing. Not counted: anything a human or another tool does in a browser on the same account.

## Discovery method (repeatable)

1. Log into geni.com in the built-in browser (persistent profile).
2. Perform the action once through the UI (e.g. Edit Basics → change field → Save & Close).
3. `read_network_requests` filtered by profile id to find the method + URL; inspect the form/DOM
   (`new FormData(form)`) to get the exact body shape.
4. Replay via `fetch` from the page with one more profile to confirm, then record it here.
