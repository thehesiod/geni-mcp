"""HTML form round-tripping: parse a Rails form exactly as a browser would serialize it, edit, diff.

Geni's edit endpoints expect the *whole* form back (including every `old_*` twin, which Geni diffs against
the new values to build the revision record). So the safest write is: GET the form, change only the fields
the caller asked for, POST everything else back untouched.

Fields are kept as an ordered list of (name, value) pairs because names repeat: a date's `circa` is a hidden
`false` followed by a checkbox `true`, and Rails keeps the *last* value for a non-array param.
"""

import copy
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Tag

_SKIP_INPUT_TYPES = {"submit", "button", "image", "reset", "file"}
_UNTRACKED = {"authenticity_token"}
_OLD_TWIN = re.compile(r"(^|\[)old_")


class FormNotFound(LookupError):
    pass


@dataclass
class HtmlForm:
    action: str
    method: str
    pairs: list[tuple[str, str]] = field(default_factory=list)
    # Every named control on the form, including unchecked radios/checkboxes that aren't in `pairs`.
    declared: set[str] = field(default_factory=set)

    def get(self, name: str) -> str | None:
        """Effective value as Rails sees it (last occurrence), or None if the field isn't submitted."""
        return next((v for n, v in reversed(self.pairs) if n == name), None)

    def has(self, name: str) -> bool:
        """True if the form declares a control called `name` (submitted or not)."""
        return name in self.declared or any(n == name for n, _ in self.pairs)

    def names(self) -> list[str]:
        return list(dict.fromkeys(n for n, _ in self.pairs))

    def set(self, name: str, value: str) -> None:
        """Set `name` to a single `value`: replaces the first occurrence and drops any later duplicates."""
        idx = next((i for i, (n, _) in enumerate(self.pairs) if n == name), None)
        if idx is None:
            self.pairs.append((name, value))
            return

        self.pairs = [p for i, p in enumerate(self.pairs) if i <= idx or p[0] != name]
        self.pairs[idx] = (name, value)

    def as_dict(self) -> dict[str, str]:
        return {n: v for n, v in self.pairs}

    def clone(self) -> "HtmlForm":
        return copy.deepcopy(self)


def _control_pairs(el: Tag) -> list[tuple[str, str]]:
    if el.has_attr("disabled") or not (name := el.get("name")):
        return []

    match el.name:
        case "input":
            kind = (el.get("type") or "text").lower()
            if kind in _SKIP_INPUT_TYPES:
                return []
            if kind in ("checkbox", "radio"):
                return [(name, el.get("value", "on"))] if el.has_attr("checked") else []
            return [(name, el.get("value", ""))]
        case "textarea":
            return [(name, el.text)]
        case "select":
            options = el.find_all("option")
            chosen = [o for o in options if o.has_attr("selected")]
            if not chosen and options and not el.has_attr("multiple"):
                chosen = options[:1]
            return [(name, o.get("value", o.text)) for o in chosen]
    return []


def parse_form(html: str, *, form_id: str | None = None, action_contains: str | None = None) -> HtmlForm:
    soup = BeautifulSoup(html, "html.parser")
    forms = soup.find_all("form")
    form = next(
        (f for f in forms
         if (form_id is None or f.get("id") == form_id)
         and (action_contains is None or action_contains in (f.get("action") or ""))),
        None,
    )
    if form is None:
        raise FormNotFound(f"form id={form_id!r} action~={action_contains!r} not found ({len(forms)} forms on page)")

    controls = form.find_all(["input", "select", "textarea"])
    return HtmlForm(
        action=form.get("action") or "",
        method=(form.get("method") or "get").lower(),
        pairs=[p for el in controls for p in _control_pairs(el)],
        declared={name for el in controls if (name := el.get("name"))},
    )


def diff_forms(before: HtmlForm, after: HtmlForm) -> list[dict[str, str | None]]:
    """Fields whose effective value changed, skipping CSRF and the `old_*` twins (which must never change)."""
    changes = []
    for name in dict.fromkeys(before.names() + after.names()):
        if name in _UNTRACKED or _OLD_TWIN.search(name):
            continue
        if (old := before.get(name)) != (new := after.get(name)):
            changes.append({"field": name, "before": old, "after": new})
    return changes
