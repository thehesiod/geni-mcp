"""Parsers for geni.com HTML pages → plain JSON-able dicts."""

import json
import re
import unicodedata
from typing import Any

from bs4 import BeautifulSoup, Comment, Tag
from yarl import URL

from geni_mcp_server.forms import HtmlForm

_PROFILE_ID_RE = re.compile(r"/people/[^/]+/(\d+)")
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([.,;:!?])")

# "Daughter of", "Wife of", "Mother of", "Half sister of", "Ex-husband of" … → relation group.
_HANDPRINT_GROUPS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(daughter|son|child)\b", re.I), "parents"),
    (re.compile(r"\b(mother|father|parent)\b", re.I), "children"),
    (re.compile(r"\b(sister|brother|sibling)\b", re.I), "siblings"),
    (re.compile(r"\b(wife|husband|partner|spouse|fianc)", re.I), "partners"),
]


def _text(el: Tag | None) -> str | None:
    if el is None:
        return None

    # get_text(" ") pads inline tags, leaving "conflict ." — glue punctuation back on.
    return _SPACE_BEFORE_PUNCT.sub(r"\1", " ".join(el.get_text(" ", strip=True).split())) or None


def _profile_id_from_href(href: str) -> str | None:
    return m.group(1) if (m := _PROFILE_ID_RE.search(URL(href).path)) else None


def _person_link(a: Tag) -> dict[str, str | None]:
    href = a.get("href", "")
    return {"id": a.get("data-profile-id") or _profile_id_from_href(href), "name": _text(a),
            "url": str(URL("https://www.geni.com").join(URL(href).with_query(None)))}


def own_profile_id(html: str) -> str | None:
    """The logged-in user's profile id from the header's "View Your Profile" link (None when logged out)."""
    soup = BeautifulSoup(html, "html.parser")
    a = next((a for a in soup.find_all("a", href=True) if _text(a) == "View Your Profile"), None)
    return _profile_id_from_href(a["href"]) if a else None


def _parse_handprint(row: Tag) -> dict[str, list[dict]]:
    """Immediate-family row: one line per relation ("Daughter of A and B", "Mother of C; D and E")."""
    family: dict[str, list[dict]] = {"parents": [], "partners": [], "children": [], "siblings": [], "other": []}
    if (td := row.find("td")) is None:
        return family

    label = ""
    for node in td.descendants:
        if isinstance(node, Tag):
            if node.name == "br":
                label = ""
            elif node.name == "a" and node.get("href", "").startswith("/people/"):
                group = next((g for pat, g in _HANDPRINT_GROUPS if pat.search(label)), "other")
                # subject_is = the *profile's* role toward this relative, as Geni words it ("Daughter of").
                family[group].append(_person_link(node) | {"subject_is": label.strip()})
        elif not label and (s := str(node).strip()) and s not in (";", "and", ","):
            label = s
    return family


def _event(td: Tag, kind: str) -> dict[str, str | None]:
    """Birth/baptism have `itemprop={kind}Place`; the Death row has none — its place is bare text after the `<br>`,
    followed by "(cause of death)" (before the `<br>` sits the age, "(71)")."""
    date = td.find(attrs={"itemprop": f"{kind}Date"})
    event: dict[str, str | None] = {"date": _text(date), "date_iso": date.get("content") if date else None}
    if place := td.find(attrs={"itemprop": f"{kind}Place"}):
        return event | {"place": _text(place)}

    after = (br.next_siblings if (br := td.find("br", recursive=False)) else td.children)
    lines = [line for s in after if isinstance(s, str) and not isinstance(s, Comment)
             for line in (ln.strip() for ln in s.splitlines()) if line]
    event["place"] = next((ln for ln in lines if not ln.startswith("(")), None)
    if kind == "death" and br and (causes := [ln[1:-1] for ln in lines if ln.startswith("(") and ln.endswith(")")]):
        event["cause_of_death"] = causes[-1]
    return event


def parse_profile_page(html: str, url: str) -> dict[str, Any]:
    """`GET /people/{slug}/{id}`: names, gender, events, managers, immediate family (with relation labels)."""
    soup = BeautifulSoup(html, "html.parser")
    profile_id = _profile_id_from_href(url)
    h1 = soup.find("h1", attrs={"itemprop": "name"})
    full = soup.find("h2") and soup.find("h2").find(attrs={"itemprop": "name"})
    desc = soup.find("meta", attrs={"name": "description"})
    privacy = soup.find(id=f"shared_icon_{profile_id}")

    profile: dict[str, Any] = {
        "id": profile_id,
        "url": url,
        "name": _text(h1),
        "display_name": _text(full),
        "title": (soup.title.string or "").removeprefix("Geni - ").strip() if soup.title else None,
        "summary": desc.get("content") if desc else None,
        "privacy": privacy.get("class", [""])[0].removeprefix("privacy-icon-") if privacy else None,
    }
    # `.profile-decoration[data-deceased][data-privacy]` — present on every profile page, editable or not.
    if deco := soup.select_one(f".profile-decoration[data-profile-id='{profile_id}'][data-deceased]"):
        profile["deceased"] = deco["data-deceased"] == "true"
        profile["privacy"] = profile["privacy"] or deco.get("data-privacy")

    family: dict[str, list[dict]] = {}
    if table := soup.find("table", class_="data_table"):
        for row in table.find_all("tr", recursive=False) or table.find_all("tr"):
            if row.get("id") == "family_handprint":
                family = _parse_handprint(row)
                continue
            if (th := row.find("th")) is None or (td := row.find("td")) is None:
                continue
            key = _text(th).rstrip(":").strip().lower().replace(" ", "_")
            match key:
                case "birth" | "death" | "baptism" | "burial":
                    profile[key] = _event(td, key)
                case "gender":
                    profile["gender"] = _text(td)
                case "added_by" | "managed_by":
                    profile[key] = [_person_link(a) for a in td.find_all("a", href=True)]
                    if key == "added_by":
                        profile["added_on"] = _text(td).split(" on ", 1)[-1] if " on " in (_text(td) or "") else None
                case _:
                    profile[key] = _text(td)
    # "Place of Burial:" is its own plain-text row; expose it as burial.place like the other events.
    if pob := profile.get("place_of_burial"):
        burial = profile.setdefault("burial", {"date": None, "date_iso": None, "place": None})
        burial["place"] = burial.get("place") or pob
    profile["family"] = family
    profile["matches"] = parse_profile_matches(soup)
    return profile


_MATCH_ACCESS = {
    "tree": "Geni tree match: the match page (/search/matches?id=) only says \"appears in N other trees\" — the matched "
            "tree/person need Geni Pro",
    "record": "MyHeritage record match: details live on myheritage.com (the link signs in via a one-time token); "
              "not readable by this MCP (MyHeritage bot protection), usually needs a MyHeritage subscription",
    "smart": "MyHeritage SmartMatch: details live on myheritage.com (the link signs in via a one-time token); "
             "not readable by this MCP (MyHeritage bot protection), usually needs a MyHeritage subscription",
}


def parse_profile_matches(soup: BeautifulSoup) -> dict[str, Any] | None:
    """Profile page "Matches" module (`.profile-matches-module`): pending tree / record / smart match counts, each
    button's `data-value-summary` ("Adds child(ren)."), its link, plus the "Confirmed Matches" carousel count.
    Per-match details are not on Geni (see `_MATCH_ACCESS`)."""
    module = soup.find(class_="profile-matches-module")
    if module is None:
        return None

    pending = []
    for a in module.select("a.match-button"):
        kind = next((c.removesuffix("-match") for c in a.get("class", []) if c.endswith("-match")), None)
        if kind is None:
            continue
        summary = BeautifulSoup(a.get("data-value-summary") or "", "html.parser")
        href = str(URL("https://www.geni.com").join(URL(a["href"])))
        pending.append({"type": kind, "count": int(a.get("data-count") or 0), "adds": _text(summary) or None,
                        "url": href, "details_access": _MATCH_ACCESS.get(kind)})
    total = module.find(class_="match-buttons")
    research = module.find("a", class_="research-this-person")
    carousel = soup.find(class_="profile-matches-carousel-module")
    return {
        "total_pending": int(total["data-match-total"]) if total and total.get("data-match-total") else None,
        "pending": pending,
        "confirmed_count": int(carousel["data-match-count"]) if carousel and carousel.get("data-match-count") else None,
        "research_url": research["href"] if research else None,
    }


def parse_search_results(html: str) -> list[dict[str, Any]]:
    """`GET /search?names=…`: one `tr[data-profile-id]` per hit."""
    soup = BeautifulSoup(html, "html.parser")
    results = []
    for row in soup.find_all("tr", attrs={"data-profile-id": True}):
        cell = row.find("td", class_="name_cell")
        link = cell.find("a", href=re.compile(r"^/people/")) if cell else None
        smalls = [_text(d) for d in cell.find_all("div", class_="small", recursive=False)] if cell else []
        smalls = [s for s in smalls if s and not s.startswith("Name:")]
        family = row.find("td", class_="immediate-family-grid-area")
        manager = row.find("td", class_="manager-grid-area")
        results.append({
            "id": row["data-profile-id"],
            "name": _text(link),
            "url": _person_link(link)["url"] if link else None,
            "deceased": row.get("data-deceased") == "true",
            "privacy": row.get("data-privacy"),
            "details": smalls,  # AKA in quotes, location, (birth - death) years
            "family": [ln.strip() for ln in (family.get_text("\n") if family else "").splitlines()
                       if ln.strip() and ln.strip() != "Family:"],
            "managed_by": [_person_link(a) for a in manager.find_all("a", href=True)] if manager else [],
        })
    return results


def parse_unions(html: str, form: HtmlForm) -> dict[str, Any]:
    """`GET /profile/edit_relationships/{id}`: parent unions (with chosen/alternative options) and partner unions."""
    soup = BeautifulSoup(html, "html.parser")
    parents = []
    for sel in soup.find_all("select", attrs={"name": re.compile(r"^parent_unions\[")}):
        uid = sel["name"][len("parent_unions["):-1]
        chosen = sel.find("option", selected=True)
        parents.append({
            "union_id": uid,
            "parents": _text(chosen),
            "modifier": form.get(f"parent_modifiers[{uid}]"),
            # NOT parents of this profile: nearby unions the UI offers to MOVE the child into (only `selected` is real).
            "move_to_candidates": [{"union_id": o.get("value"), "label": _text(o)}
                                   for o in sel.find_all("option") if o is not chosen],
        })

    partners = []
    valid = json.loads(form.get("valid_union_ids") or "[]")
    for uid in valid:
        prefix = f"marriage[{uid}]"
        if not form.has(f"{prefix}[union_type]"):
            continue
        partners.append({
            "union_id": uid,
            "partner": _partner_label(soup, uid),
            "union_type": form.get(f"{prefix}[union_type]"),
            "marriage_date": _date_fields(form, f"{prefix}[marriage_date]"),
            "marriage_location": _location_fields(form, f"{prefix}[marriage_location]"),
            "divorce_date": _date_fields(form, f"{prefix}[divorce_date]"),
            "divorce_location": _location_fields(form, f"{prefix}[divorce_location]"),
        })
    return {"valid_union_ids": valid, "parent_unions": parents, "partner_unions": partners}


_PARTNER_LABEL_TAIL = re.compile(r"\s+was\s+(his|her|their)\s*$", re.IGNORECASE)


def _partner_label(soup: BeautifulSoup, uid: str) -> str | None:
    """Partner name from the union_type select's `<label for=…>` ("Suzana Mohr was his"). The page has no partner
    link/id — any `/people/` link nearby is the page's own Cancel link (that bug returned "Cancel")."""
    sel = soup.find("select", attrs={"name": f"marriage[{uid}][union_type]"})
    if sel is None or not sel.get("id") or (label := soup.find("label", attrs={"for": sel["id"]})) is None:
        return None

    return _PARTNER_LABEL_TAIL.sub("", _text(label) or "") or None


DATE_PARTS = ("range", "year", "month", "day", "circa", "end_year", "end_month", "end_day", "end_circa")
LOCATION_PARTS = ("place_name", "street_address1", "street_address2", "street_address3", "city", "postal_code",
                  "county", "state", "country", "latitude", "longitude")


def _date_fields(form: HtmlForm, prefix: str) -> dict[str, str] | None:
    parts = {p: v for p in DATE_PARTS if (v := form.get(f"{prefix}[{p}]")) not in (None, "")}
    return parts if parts.keys() - {"range", "circa", "end_circa"} else None


def _location_fields(form: HtmlForm, prefix: str) -> dict[str, str] | None:
    return {p: v for p in LOCATION_PARTS if (v := form.get(f"{prefix}[{p}]"))} or None


NAME_PARTS = ("title", "first_name", "middle_name", "last_name", "maiden_name", "suffix", "display_name", "nicknames")
EVENTS = ("birth", "baptism", "death", "burial")


def date_prefix(form: HtmlForm, event: str) -> str:
    """Date fields live under `page_profile[...]` on edit_basics but top-level on the add-relative form."""
    nested = f"page_profile[{event}_date]"
    return nested if form.has(f"{nested}[range]") or form.has(f"{nested}[year]") else f"{event}_date"


def location_prefix(form: HtmlForm, event: str) -> str:
    return "current_residence" if event == "current_residence" else f"{event}_location"


def flag_name(form: HtmlForm, flag: str) -> str:
    """`is_alive` / `private` / `gender` / `occupation` / `cause_of_death` field name on either form."""
    for candidate in (f"page_profile[{flag}]", f"page_profile_{flag}", flag):
        if form.has(candidate):
            return candidate
    return f"page_profile[{flag}]"


def parse_basics_form(form: HtmlForm, locale: str = "en-US") -> dict[str, Any]:
    """Structured view of `/profile/edit_basics/{id}` — exactly what's stored, field by field."""
    names = {p: v for p in NAME_PARTS if (v := form.get(f"page_profile[names][{locale}][{p}]"))}
    if aka := names.get("nicknames"):
        names["nicknames"] = [n.strip() for n in aka.split(",") if n.strip()]
    gender = form.get(flag_name(form, "gender"))
    data: dict[str, Any] = {
        "locales": (form.get("already_added_locales") or locale).split(","),
        "names": names,
        "gender": {"m": "male", "f": "female", "u": "unknown"}.get(gender or "", gender),
        **{flag: form.get(flag_name(form, flag)) for flag in ("is_alive", "private", "occupation", "cause_of_death")},
    }
    for event in EVENTS:
        data[f"{event}_date"] = _date_fields(form, date_prefix(form, event))
        data[f"{event}_location"] = _location_fields(form, location_prefix(form, event))
    data["current_residence"] = _location_fields(form, "current_residence")
    return data


def parse_ifs_unions(html: str) -> dict[str, list[dict[str, str | None]]]:
    """`/profile/ifs_lb?add_onto_id={id}` add-relative lightbox: union choices (-1 = create a new union)."""
    soup = BeautifulSoup(html, "html.parser")
    out: dict[str, list[dict[str, str | None]]] = {}
    for row in soup.find_all(class_="choose-marriage-row"):
        group = next((p.get("id") for p in row.parents if (p.get("id") or "").startswith("choose_")), "unknown")
        out.setdefault(group.removeprefix("choose_"), []).append(
            {"union_id": row.get("data-union-id"), "label": _text(row)})
    return out


# --- consistency checker / sources / matches ---------------------------------------------------------

_INCONSISTENCY_ID_RE = re.compile(r"^inconsistency-(\d+)$")
_FOCUS_RE = re.compile(r"focus_source_id=(\d+)&(?:amp;)?focus_citation_id=(\d+)")
_COUNT_RE = re.compile(r"^(.*?)\s*\((\d+)\)\s*$")
_CONFLICT_ARGS_RE = re.compile(r"closeSourceConflict\('(\d+)',\s*'(\d+)'\)")
_REMOVE_SOURCE_RE = re.compile(r"removeSource\('\d+',\s*(\[[^\]]*\]),\s*'(\d+)'\)")


def _clean_tip(actions: Tag | None) -> str | None:
    if actions is None or (tip := actions.find(id="tip-and-autofix-options")) is None:
        return None

    return _text(tip)


def parse_inconsistency_row(row: Tag, type_: str | None) -> dict[str, Any]:
    details = row.find(class_="inconsistency-row--details")
    severity = next((c.removeprefix("inconsistency-") for c in row.get("class", [])
                     if c.startswith("inconsistency-") and c != "inconsistency-row"), None)
    item: dict[str, Any] = {
        "id": m.group(1) if (m := _INCONSISTENCY_ID_RE.match(row.get("id", ""))) else None,
        "type": type_,
        "severity": severity,
        "message": _text(details),
        "field": _text(details.find("strong")) if details else None,
        "profiles": [_person_link(a) for a in (details.find_all("a", attrs={"data-profile-id": True}) if details else [])],
        "tip": _clean_tip(row.find(class_="inconsistency-row--actions")),
        "ignored": "unignorable" in row.get("class", []),
    }
    for a in row.find_all("a", href=True):
        href = a["href"]
        if m := _FOCUS_RE.search(href):
            item |= {"source_id": m.group(1), "citation_id": m.group(2)}
        elif href.startswith("/merge/resolve/"):
            item["data_conflict_url"] = f"https://www.geni.com{href}"
        elif href.startswith("/inconsistencies/autofix/"):
            item.setdefault("autofixes", []).append({"label": _text(a), "url": f"https://www.geni.com{href}"})
    return item


def parse_inconsistencies_page(html: str) -> dict[str, Any]:
    """`/inconsistencies` and `/inconsistencies/for_profile/{id}`: per-type counts + the rows rendered server-side."""
    soup = BeautifulSoup(html, "html.parser")
    count_el = soup.find(class_="inconsistency-index--count")
    types: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    for group in soup.find_all(id="inconsistency-group"):
        header = group.find(class_="inconsistency-group--header")
        type_ = header.get("data-type") if header else None
        button = header.find("button") if header else None
        label, count = (m.group(1), int(m.group(2))) if (m := _COUNT_RE.match(_text(button) or "")) else (_text(button), None)
        all_rows = group.find_all(class_="inconsistency-row")
        rows = [parse_inconsistency_row(r, type_) for r in all_rows if _INCONSISTENCY_ID_RE.match(r.get("id", ""))]
        offset = _rows_consumed(all_rows)
        types.append({"type": type_, "label": label, "count": count, "loaded": len(rows), "offset": offset})
        items += rows
    return {"summary": _text(count_el), "types": types, "inconsistencies": items}


def _rows_consumed(rows: list[Tag]) -> int:
    """Pagination offset as the page JS computes it: hidden placeholders count as data-hidden-count rows."""
    return sum(int(r.get("data-hidden-count") or 1) for r in rows)


def inconsistency_rows_consumed(html: str) -> int:
    """How far a `/inconsistencies/for_types` fragment advances the offset (visible rows + hidden placeholders)."""
    return _rows_consumed(BeautifulSoup(html, "html.parser").find_all(class_="inconsistency-row"))


def parse_inconsistency_rows(html: str, type_: str) -> list[dict[str, Any]]:
    """`/inconsistencies/for_types?...` pagination fragment."""
    soup = BeautifulSoup(html, "html.parser")
    return [parse_inconsistency_row(r, type_) for r in soup.find_all(class_="inconsistency-row")
            if _INCONSISTENCY_ID_RE.match(r.get("id", ""))]


def _strip_parens(s: str | None) -> str | None:
    return s[1:-1].strip() if s and s.startswith("(") and s.endswith(")") else s


def parse_source_tab(html: str) -> dict[str, Any]:
    """`/sources/source_tab?id={profile_id}`: each cited source with its facts (profile value vs source value)."""
    # Geni emits `<span class='dd-source-values actual_fact_value' class='wrap_rules'>` — keep the FIRST class attr.
    soup = BeautifulSoup(html, "html.parser", on_duplicate_attribute="ignore")
    sources = []
    for row in soup.find_all("tr", class_="source-list-grid-row"):
        meta = row.find(class_="source-details-grid")
        meta_lines = [_text(li) for li in meta.find_all("li")] if meta else []
        # On real pages the title sits in its own <tr> just before the grid row.
        title = row.find(class_="source_list_title") or (
            prev.find(class_="source_list_title") if (prev := row.find_previous_sibling("tr")) else None)
        doc_id, citation_ids = None, []
        if (ctrl := row.find(class_="source_edit_controls")) and (m := _REMOVE_SOURCE_RE.search(str(ctrl))):
            citation_ids, doc_id = json.loads(m.group(1).replace("&quot;", '"')), m.group(2)

        facts, context = [], None
        facts_cell = row.find(class_="source-facts-grid")
        for el in facts_cell.find_all(["li", "div"]) if facts_cell else []:
            if "union_group" in el.get("class", []):
                context = _text(el)
            elif el.name == "li" and "source_list" in el.get("class", []):
                cols = el.find_all("div", recursive=False)
                if not cols:
                    continue
                label_col = cols[0]
                actual = label_col.find(class_=re.compile(r"actual_(values|fact_value)"))
                conflict = label_col.find(attrs={"data-icon": "error"})
                label_bits = [s.strip() for s in label_col.find_all(string=True, recursive=False)
                              if s.strip() and not isinstance(s, Comment)]
                fact: dict[str, Any] = {
                    "fact": " ".join(label_bits) or None,
                    "profile_value": _strip_parens(_text(actual)),
                    "source_value": _text(cols[1]) if len(cols) > 1 else None,
                    "group": context,
                    "conflict": conflict is not None,
                }
                if conflict is not None and (m := _CONFLICT_ARGS_RE.search(conflict.get("data-onclick", ""))):
                    fact["citation_id"] = m.group(2)
                facts.append(fact)

        sources.append({
            "doc_id": doc_id,
            "title": _text(title),
            "meta": [line for line in meta_lines if line],
            "citation_ids": citation_ids,
            "facts": facts,
        })
    count = soup.find(id="count_of_citation_inconsistencies")
    return {"conflict_summary": _text(count), "sources": sources}


def parse_matches(html: str) -> dict[str, Any]:
    """`/list/matches[?filter=…&focus_id=…&page=N]`: profiles with pending tree/record/smart matches."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for row in soup.find_all("tr", id=re.compile(r"^match-row-\d+$")):
        name_cell = row.find(class_="name-area-grid")
        link = name_cell.find("a", href=re.compile(r"^/people/")) if name_cell else None
        counts: dict[str, int] = {}
        for a in row.select("a.match-button"):
            kind = next((c.removesuffix("-match") for c in a.get("class", []) if c.endswith("-match")), None)
            if kind:
                counts[kind] = int(a.get("data-count") or 0)
        summary = row.find(class_="value-summary")
        manager = row.find(class_="manager-area-grid")
        updated = row.find(class_="update-on-area-grid")
        rows.append({
            "profile_id": row["id"].removeprefix("match-row-"),
            "name": _text(link),
            "url": _person_link(link)["url"] if link else None,
            "relationship": _text(row.find(class_="relationship-area-grid")),
            "managers": [_person_link(a) for a in manager.find_all("a", href=True)] if manager else [],
            "updated": (_text(updated) or "").removeprefix("Updated On:").strip() or None,
            "match_counts": counts,
            "tree_matches_url": f"https://www.geni.com/search/matches?id={row['id'].removeprefix('match-row-')}",
            "adds": _text(summary),
        })
    tabs = {label: a["href"] for a in soup.find_all("a", href=re.compile(r"^/list/(matches|requested_merges)\?"))
            if _COUNT_RE.match(label := _text(a) or "")}
    next_link = soup.find("a", string=re.compile(r"^\s*Next"), href=re.compile(r"page="))
    return {
        "tabs": [{"label": k, "url": f"https://www.geni.com{v}"} for k, v in tabs.items() if k],
        "matches": rows,
        "has_next_page": next_link is not None,
    }


def parse_deletable_relationships(html: str) -> dict[str, Any]:
    """`GET /profile/deletable_relationships?id={pid}`: the profile's connections that can be removed.

    `ul.remove_list > li#{union_id}_{child|partner}` with checkbox `remove_connection_{union_id}` and a label like
    "Parents: A (1876 - 1959) & B (1884 - 1948)" or "Wife: C (1922 - 2014)".
    """
    soup = BeautifulSoup(html, "html.parser")
    connections = []
    for li in soup.select("ul.remove_list > li[id]"):
        union_id, _, role = li["id"].partition("_")
        connections.append({"union_id": union_id, "role": role, "label": _text(li.find("label"))})
    return {"summary": _text(soup.find("h2")), "connections": connections}


_SA_SOURCE_TITLE_RE = re.compile(r"^(.*?)\s+in\s+(.+)$")
_SA_SHOWING_RE = re.compile(r"Showing\s+(\d+)\s+of\s+(\d+)")
_SA_REVIEW_ID_RE = re.compile(r"/source-assistant/review/(\d+)")


def _labelled_pairs(container: Tag | None, label_cls: str, value_cls: str) -> dict[str, str | None]:
    if container is None:
        return {}

    return {(_text(lab) or "").rstrip(":").strip(): _text(lab.find_next_sibling(class_=value_cls))
            for lab in container.find_all(class_=label_cls)}


GRAVE_NOT_ON_GENI = ("plot, GPS and memorial URL are not on Geni's pages (the record link goes through MyHeritage, "
                     "which is bot-protected) — read them on the BillionGraves / Find a Grave record and add them "
                     "to the burial place or a source document by hand")


def place_parts(place: str | None) -> list[str]:
    return [p.strip() for p in (place or "").split(",") if p.strip()]


def repeated_place_part(place: str | None) -> str | None:
    """First part repeated back-to-back ("Brusque, Brusque, …") — Geni's city + county (município) pattern."""
    parts = place_parts(place)
    return next((a for a, b in zip(parts, parts[1:]) if a.casefold() == b.casefold()), None)


def grave_location(cemetery: str | None, place: str | None) -> dict[str, str] | None:
    """A LocationSpec for update_profile_basics' burial_location: cemetery in place_name, the rest split as
    city, [county,] state, country (only 3- or 4-part places; anything else is left to the caller)."""
    parts = place_parts(place)
    keys = {3: ("city", "state", "country"), 4: ("city", "county", "state", "country")}.get(len(parts))
    if keys is None:
        return None

    return ({"place_name": cemetery} if cemetery else {}) | dict(zip(keys, parts))


def grave_details(cemetery: str | None, place: str | None) -> dict[str, Any]:
    return {"cemetery": cemetery, "place": place, "plot": None, "gps": None, "memorial_url": None,
            "suggested_burial_location": grave_location(cemetery, place), "note": GRAVE_NOT_ON_GENI}


def parse_source_assistant_list(html: str) -> dict[str, Any]:
    """`/source-assistant` (and `/source_assistant_queues/get_more_items` fragments): one `.review-item` card per
    pending suggestion — the profile card (`.profile-details-grid`) and the record card
    (`.source-assistant-source-card`: "<strong>Name</strong> in BillionGraves", `.source-match-label|value` pairs,
    `.source-adds-details` "New Information", Review form action `/source-assistant/review/{queue_id}`)."""
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for card in soup.select(".review-item"):
        profile_a = card.select_one(".profile-details .profile-name a")
        source = card.select_one(".source-assistant-source-card")
        if profile_a is None or source is None:
            continue

        review = source.select_one("form[action*='/source-assistant/review/']")
        queue_id = (m.group(1) if review and (m := _SA_REVIEW_ID_RE.search(review["action"])) else None) or (
            (d := source.select_one("[data-delete-id]")) and d["data-delete-id"])
        title = _text(source.select_one(".source-details-title")) or ""
        record_name, source_type = (m.group(1), m.group(2)) if (m := _SA_SOURCE_TITLE_RE.match(title)) else (title, None)
        thumb = source.select_one(".source-thumbnail img")
        items.append({
            "queue_id": queue_id,
            "profile_id": _profile_id_from_href(profile_a["href"]),
            "profile_name": _text(profile_a),
            "profile_summary": [t for d in card.select(".profile-details > .flt_l") if (t := _text(d))],
            "profile_family": _labelled_pairs(card.select_one(".source-assistant-profile-grid"),
                                              "source-assistant-profile-label", "source-assistant-profile-value"),
            "source_type": source_type,
            "record_name": record_name,
            "matched_on": _text(source.select_one(".source-match-detail-matched-on")),
            "record_fields": _labelled_pairs(source.select_one(".source-match-detail-grid"),
                                             "source-match-label", "source-match-value"),
            "new_information": _text(source.select_one(".source-adds-details")),
            "grave": _list_grave(_labelled_pairs(source.select_one(".source-match-detail-grid"),
                                                 "source-match-label", "source-match-value").get("Burial")),
            "image_url": thumb and (thumb["src"] if thumb["src"].startswith("http") else "https:" + thumb["src"]),
            "review_url": f"https://www.geni.com/source-assistant/review/{queue_id}?redirect=false",
        })
    showing = _SA_SHOWING_RE.search(_text(soup.select_one(".pagination-sa-items")) or "")
    more = soup.select_one(".template-node[data-template-params]")
    return {"items": items, "shown": int(showing.group(1)) if showing else len(items),
            "total": int(showing.group(2)) if showing else None,
            "next_page": json.loads(more["data-template-params"]).get("page") if more else None}


def _list_grave(burial: str | None) -> dict[str, Any] | None:
    """List card "Burial: Cemitério X - Brusque, Brusque, Santa Catarina, Brazil" → cemetery + place."""
    if not burial:
        return None

    cemetery, sep, place = burial.partition(" - ")
    return grave_details(cemetery, place) if sep else grave_details(None, burial)


def review_grave(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Review rows: BillionGraves puts the cemetery, in parentheses, into "Date of Burial"; the place is
    "Place of Burial". None when the record has neither."""
    values = {r["field"]: r["source_value"] for r in rows}
    date, place = values.get("Date of Burial"), values.get("Place of Burial")
    cemetery = (m.group(1).strip() if date and (m := re.search(r"\(([^()]*[^\d\s()][^()]*)\)\s*$", date))
                and not re.search(r"\d", m.group(1)) else None)
    if cemetery is None and place is None:
        return None

    return grave_details(cemetery, place)


def parse_source_assistant_review(html: str) -> dict[str, Any]:
    """`/source-assistant/review/{queue_id}`: `table.source-assistant-table[data-assistant-id]` — header `th`s
    (tree vs source name), profile/record info, then one `tr[data-citation-id]` per fact under category rows
    (Basic Information / Relationships "(A & B)"). A row is copyable when it has `button.single-copy-over`
    (`data-src` = the source id, `data-poruid` = profile/union id); rows with a conflict lack `no-conflict-table-row`.
    Rows whose copy needs a profile / union / address choice carry `.manual-edit-container`, `.matching-container`,
    `.unmatched_container` or an address-builder form — those only work in the UI."""
    soup = BeautifulSoup(html, "html.parser")
    table = soup.select_one("table.source-assistant-table[data-assistant-id]")
    if table is None:
        raise ValueError("no Source Assistant table on the page (already reviewed, or not your queue item?)")

    headers = [_text(th) for th in table.select("tr.source-assistant-table-row-header th")]
    profile_a = table.select_one(".source-assistant-profile-name a")
    record_a = table.select_one(".source-assistant-record-name a")
    thumb = table.select_one(".source-assistant-thumbnail img")
    rows, category, source_id = [], None, None
    for tr in table.select("tr.source-assistant-table-row-compare"):
        if tr.get("data-citation-id") is None:
            cat = tr.select_one(".source-assistant-table-profile-side .category")
            category = " ".join(filter(None, (_text(d) for d in cat.find_all("div", class_="flt_l")))) if cat else None
            continue

        profile_td = tr.select_one("td.source-assistant-table-profile-side")
        source_td = tr.select_one("td.source-assistant-table-source-side")
        button = tr.select_one("button.single-copy-over")
        source_id = source_id or (button and button.get("data-src"))
        needs_ui = bool(tr.select_one(".manual-edit-container, .matching-container, .unmatched_container, "
                                      "form[id^='address-builder']"))
        rows.append({
            "citation_id": tr["data-citation-id"],
            "category": category,
            "field": (_text(profile_td.select_one(".profile-field")) or "").rstrip(":"),
            "profile_value": _text(profile_td.select_one(".profile-value")),
            "source_value": _text(source_td.select_one(".citation-value")),
            "differs": "no-conflict-table-row" not in profile_td.get("class", []),
            "copyable": button is not None and not needs_ui,
            "needs_ui": needs_ui,
            "target_id": button and button.get("data-poruid"),
        })
    skip = table.select_one("input.checkbox-skip[id^='skip-this_']")
    return {
        "queue_id": table["data-assistant-id"],
        "source_type": headers[-1] if len(headers) > 1 else None,
        "source_id": source_id or (skip and skip["id"].removeprefix("skip-this_")),
        "profile_id": profile_a and profile_a.get("data-profile-id"),
        "profile_name": _text(profile_a),
        "profile_details": _text(table.select_one(".source-assistant-profile-details")),
        "profile_family": _text(table.select_one(".source-assistant-profile-family")),
        "record_name": _text(record_a),
        "record_link": record_a and str(URL("https://www.geni.com").join(URL(record_a["href"]))),
        "image_url": thumb and thumb.get("src"),
        "adds_or_changes": _text(table.select_one(".source-assistant-adds-or-changes")),
        "cited": _text(table.select_one(".source-assistant-source-desc")),
        "rows": rows,
        "grave": review_grave(rows),
    }


# --- projects & discussions ------------------------------------------------------------------------

_PROJECT_URL_RE = re.compile(r"/projects/([^/]+)/(\d+)/?$")
_RANGE_RE = re.compile(r"(\d+)\s*-\s*(\d+)\s+of\s+([\d,]+)")
_DISCUSSION_RE = re.compile(r"^/discussions/(\d+)$")
_DESCRIPTION_LIMIT = 6000


def fold(text: str | None) -> str:
    """Case- and accent-insensitive form for name matching ("Conceição" ~ "conceicao")."""
    return "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).casefold()


def project_ref(href: str) -> dict[str, str] | None:
    if (m := _PROJECT_URL_RE.search(URL(href).path)) is None:
        return None

    return {"project_id": m.group(2), "slug": m.group(1), "url": f"https://www.geni.com/projects/{m.group(1)}/{m.group(2)}"}


def _range(soup: BeautifulSoup) -> dict[str, int] | None:
    text = " ".join(soup.find_all(string=_RANGE_RE)[:1])
    if (m := _RANGE_RE.search(text)) is None:
        return None

    return {"first": int(m.group(1)), "last": int(m.group(2)), "total": int(m.group(3).replace(",", ""))}


def _tags(container: Tag | None) -> list[str]:
    return [li["data-tag"] for li in container.select("li[data-tag]")] if container else []


def parse_project_search(html: str) -> dict[str, Any]:
    """`GET /project/search?q=…[&page=N]`: `li#project_{id}` rows (25 per page, "1-25 of 69 projects")."""
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for li in soup.select("li[id^='project_']"):
        a = li.select_one("h4 a[href]")
        if a is None or (ref := project_ref(a["href"])) is None:
            continue

        items.append(ref | {"name": _text(a), "description": _text(li.select_one("[itemprop=description]")),
                            "tags": _tags(li.select_one(".project-tag-list"))})
    return {"range": _range(soup), "items": items}


def parse_project_page(html: str, url: str) -> dict[str, Any]:
    """`GET /projects/{slug}/{id}`: names per locale, description per locale (`.project-description-locale[lang]`),
    tags (`#project_display_list li[data-tag]`), related projects (`#related_projects_container`), sidebar counts,
    top surnames, and whether you are a collaborator (non-collaborators get a "Join Project" `/project-{id}/join_lb`
    link and no "Add Profiles" control)."""
    soup = BeautifulSoup(html, "html.parser")
    ref = project_ref(url) or {}
    names = {d["lang"]: _text(d.find("h1")) for d in soup.select(".project-name-locale[lang]")}
    descriptions = {}
    for d in soup.select(".project-description-locale[lang]"):
        text = d.get_text("\n", strip=True)
        descriptions[d["lang"]] = text if len(text) <= _DESCRIPTION_LIMIT else (
            text[:_DESCRIPTION_LIMIT] + f"… [truncated, {len(text)} chars]")
    counts = {}
    for a in soup.select(".project-show-side-menu a.strong"):
        label = _text(a) or ""
        if m := re.match(r"([\d,]+\+?)\s+(.*)", label):
            counts[m.group(2)] = m.group(1)
    related = []
    if box := soup.select_one("#related_projects_container"):
        seen = set()
        for a in box.select("a[href*='/projects/']"):
            if (r := project_ref(a["href"])) and r["project_id"] not in seen and r["project_id"] != ref.get("project_id"):
                seen.add(r["project_id"])
                related.append(r | {"name": _text(a)})
    surnames = next((m for m in soup.select(".profile_module") if _text(m.find("h4")) == "Top Surnames"), None)
    published = soup.select_one("[itemprop=datePublished]")
    modified = soup.select_one("[itemprop=dateModified]")
    return ref | {
        "name": next(iter(names.values()), None), "names": names, "descriptions": descriptions,
        "tags": _tags(soup.select_one("#project_display_list")), "counts": counts,
        "top_surnames": [_text(a) for a in surnames.select(".bd a[href^='/surnames/']")] if surnames else [],
        "related_projects": related,
        "is_collaborator": soup.select_one("a[href$='/join_lb']") is None,
        "created": published and published.get("content"), "updated": modified and modified.get("content"),
    }


def parse_project_profiles(html: str) -> dict[str, Any]:
    """`GET /projects/{slug}/people/{id}?page=N` (GET works; the list's own paging POSTs `filter_form`): 20
    `tr.list_row.desktop[data-profile-id][data-deceased][data-privacy]` rows, "1-20 of 7158 people"."""
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for tr in soup.select("tr.list_row.desktop[data-profile-id]"):
        a = tr.select_one(".name_about-area p.strong a[href]")
        added = tr.select_one(".date_added_to_project-area")
        rows.append({
            "id": tr["data-profile-id"], "name": _text(a), "url": a and str(URL("https://www.geni.com").join(URL(a["href"]))),
            "deceased": tr.get("data-deceased") == "true", "privacy": tr.get("data-privacy"),
            "lifespan": _text(tr.select_one(".name_about-area p.strong span.quiet")),
            "aka": _text(tr.select_one(".name_about-area p.small")),
            "added_to_project": _text(added) and _text(added).removeprefix("Added to Project:").strip(),
        })
    return {"range": _range(soup), "profiles": rows}


def parse_project_collaborators(html: str) -> dict[str, Any]:
    """`GET /projects/{slug}/collaborators/{id}[?page=N]`: `tr.project-collaborators-profile[data-profile-id]`;
    Geni curators carry `i.curator-tag` ("C"), Pro users `i.pro-tag`."""
    soup = BeautifulSoup(html, "html.parser")
    people = []
    for tr in soup.select("tr.project-collaborators-profile[data-profile-id]"):
        a = tr.select_one(".name_cell a[href]")
        people.append({"id": tr["data-profile-id"], "name": _text(a),
                       "url": a and str(URL("https://www.geni.com").join(URL(a["href"]))),
                       "curator": tr.select_one("i.curator-tag") is not None, "pro": tr.select_one("i.pro-tag") is not None})
    return {"range": _range(soup), "collaborators": people}


def parse_discussion_list(html: str) -> dict[str, Any]:
    """`GET /discussions?discussion_type=project-{id}[&page=N]`: `.discussion_index_row[itemprop=itemListElement]`
    (author, topic `[itemprop=headline][content]` = full title, message count, last message + date)."""
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for row in soup.select(".discussion_index_row[itemprop=itemListElement]"):
        topic = row.select_one(".discussion_topic[itemprop=headline]")
        link = topic and topic.find("a", href=True)
        author = row.select_one(".discussion_creator [itemprop=author] a[href]")
        last = row.select_one(".discussion_last_message")
        when = last and last.select_one("[itemprop=datePublished]")
        items.append({
            "discussion_id": (m.group(1) if link and (m := _DISCUSSION_RE.match(URL(link["href"]).path)) else None),
            "topic": (topic.get("content") if topic else None) or _text(link),
            "author": author and _person_link(author),
            "messages": int(n) if (n := _text(row.select_one(".discussion_message_count"))) and n.isdigit() else n,
            "last_message": {"excerpt": _text(last.find("a")) if last else None, "date": when and when.get("content")},
        })
    pages = [int(m.group(1)) for a in soup.select("a[href*='page=']") if (m := re.search(r"[?&]page=(\d+)", a["href"]))]
    return {"discussions": items, "last_page_seen": max(pages, default=1)}


def parse_discussion(html: str, url: str) -> dict[str, Any]:
    """`GET /discussions/{id}[?page=N]`: `h1` title, the project/profile it belongs to (`.strong.em` "started on
    … discussion page" link), "Showing all N posts", `.message-row` (author, `[itemprop=datePublished][content]`,
    `.message-body` text with line breaks)."""
    soup = BeautifulSoup(html, "html.parser")
    origin = soup.select_one(".strong.em[title] a[href]")
    messages = []
    for row in soup.select("#message_thread .message-row"):
        author = row.select_one(".message-author-name [itemprop=author] a[href]")
        when = row.select_one(".message-author-name [itemprop=datePublished]")
        body = row.select_one(".message-body")
        messages.append({
            "message_id": body["id"].removeprefix("message_body_") if body and body.get("id") else None,
            "author": author and _person_link(author), "date": when and when.get("content"),
            "text": body.get_text("\n", strip=True) if body else None,
        })
    return {"discussion_id": m.group(1) if (m := re.search(r"/discussions/(\d+)", url)) else None, "url": url,
            "title": _text(soup.find("h1")), "posted_on": origin and {"name": _text(origin), "url": origin["href"]},
            "showing": _text(soup.select_one("#paged_content .pagination_hd")), "messages": messages}


# --- merge -------------------------------------------------------------------------------------------

_MERGE_PATH_RE = re.compile(r"""attr\('action',\s*"(/merge/merge\?[^"]+)"\)""")


def parse_merge_compare(html: str) -> dict[str, Any]:
    """`GET /merge/compare/{base}?to={other}` side-by-side page.

    Mergeable: the page's `yesClick()` re-points `form#compare_form` at `/merge/merge?complete=1&ids={other},{base}`
    ("Yes, merge these profiles"). Refused (e.g. parent vs child): no yes button, reason in `#flash_error`
    ("Cannot merge this profile with his son"). `.side_by_side_warnings` lists Geni's doubts ("Names do not appear
    to match") — shown, but they don't block the merge.
    """
    soup = BeautifulSoup(html, "html.parser")
    yes = soup.find(id="yes_button")
    m = _MERGE_PATH_RE.search(html) if yes else None
    warn = soup.select_one(".side_by_side_warnings")
    return {
        "merge_path": m.group(1).replace("&amp;", "&") if m else None,
        "blocked": None if m else (_text(soup.find(id="flash_error")) or "Geni shows no 'Yes, merge' button"),
        "warning": _text(warn.find("h3")) if warn else None,
        "warnings": [t for li in warn.find_all("li") if (t := _text(li))] if warn else [],
    }
