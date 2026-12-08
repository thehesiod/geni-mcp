"""Synthetic HTML modeled on geni.com markup captured 2026-11-30 (structure only; people are made up)."""

PROFILE_PAGE = """<html><head><title>Geni - Anna Maria Schmidt (Weber) (1893-d.)</title>
<meta name="description" content="Also known as Anna Weber. Added by Karl Schmidt on June 25, 2007. Born 1893.">
</head><body>
<div id="header"><a href="/people/Me-Myself/111">View Your Profile</a></div>
<h1 itemprop="name"> Anna Maria Schmidt </h1>
<h2> <span class="strong quiet" itemprop="name"> Anna Maria Schmidt (Weber) </span>
<span class="privacy-icon-public" id="shared_icon_100"><img></span></h2>
<table class="data_table" cellspacing="0"><tbody>
<tr><th>Gender:</th><td><span itemprop="gender"> Female </span></td></tr>
<tr><th>Birth:</th><td><span itemprop="birthDate" content="1893-uu-uu"> between 1893 and 1894 </span>
  <span itemprop="birthPlace"><br> Russia (Russian Federation) </span></td></tr>
<tr><th>Death:</th><td><span itemprop="deathDate" content="1950-03-02"> March 2, 1950 </span>
  (57)
  <br>
  Brusque, SC, Brazil

  (Arteriosclerosis (arterio-esclerose))
<img alt="Citation_note" class="source_marker" id="facts_cause_of_death_death_date_death_location"></td></tr>
<tr id="family_handprint"><th class="nowrap"> Immediate Family: </th><td>
<p>Daughter of <a href="/people/Hans-Weber/201?through=100" data-profile-id="201">Hans Weber</a> and
<a href="/people/Luise-Weber/202?through=100" data-profile-id="202">Luise Weber</a> <br>
Wife of <a href="/people/Karl-Schmidt/300?through=100" data-profile-id="300">Karl Schmidt</a> <br>
Mother of <a href="/people/Eva-Mohr/401?through=100" data-profile-id="401">Eva Mohr (Schmidt)</a>;
<a href="/people/Otto-Schmidt/402?through=100" data-profile-id="402">Otto Schmidt</a> and
<a href="/people/Paul-Schmidt/403?through=100" data-profile-id="403">Paul Schmidt</a> <br>
Half sister of <a href="/people/Berta-Weber/501?through=100" data-profile-id="501">Berta Weber</a> </p>
</td></tr>
<tr><th>Added by:</th><td><a href="/people/Karl-Schmidt/300?through=100" data-profile-id="300">Karl Schmidt</a>
 on June 25, 2007 </td></tr>
<tr><th>Managed by:</th><td><a href="/people/Karl-Schmidt/300?through=100" data-profile-id="300">Karl Schmidt</a></td></tr>
</tbody></table></body></html>"""

SEARCH_PAGE = """<html><body><table>
<tr class="profile-layout-grid" data-profile-id="100" data-deceased="true" data-privacy="public">
<td class="profile-grid-area"><a href="/people/Anna-Schmidt/100"><img></a></td>
<td class="large name_cell name-grid-area"><div class="small area-title">Name:</div>
<div><span class="strong"><a href="/people/Anna-Schmidt/100">Anna Maria Schmidt</a></span></div>
<div class="small">"Anna Maria Weber"</div><div class="small">Brazil</div>
<div class="small quiet">(aft.1893 - d.)</div></td>
<td class="small immediate-family-grid-area"><div class="small area-title">Family:</div>
Daughter of Hans Weber and Luise Weber <br>
Wife of Karl Schmidt <br></td>
<td class="small manager-grid-area"><div class="small area-title">Managed By:</div>
<a href="/people/Karl-Schmidt/300" data-profile-id="300">Karl Schmidt</a></td>
</tr></table></body></html>"""

_DATE = """
<input type="hidden" name="old_{p}[range]" value="{range}">
<select name="{p}[range]"><option value="exact" {ex}>exact</option><option value="between" {bt}>between</option></select>
<input type="hidden" name="{p}[month]" value="{month}"><input type="hidden" name="{p}[day]" value="">
<input type="hidden" name="{p}[year]" value="{year}">
<input type="hidden" name="{p}[circa]" value="false"><input type="checkbox" name="{p}[circa]" value="true">
<input type="hidden" name="{p}[end_year]" value="{end_year}">
<input type="hidden" name="{p}[end_circa]" value="false"><input type="checkbox" name="{p}[end_circa]" value="true">
"""


def _date(prefix: str, *, range_: str = "exact", year: str = "", month: str = "", end_year: str = "") -> str:
    return _DATE.format(p=prefix, range=range_, ex='selected="selected"' if range_ == "exact" else "",
                        bt='selected="selected"' if range_ == "between" else "", year=year, month=month,
                        end_year=end_year)


_LOC = """
<input type="text" name="{p}[place_name]" value="{place}"><input type="text" name="{p}[city]" value="{city}">
<input type="text" name="{p}[state]" value=""><input type="text" name="{p}[country]" value="{country}">
<input type="hidden" name="{p}[latitude]" value="{lat}"><input type="hidden" name="{p}[longitude]" value="{lat}">
<input type="hidden" name="old_{p}[city]" value="{city}">
"""

EDIT_BASICS_PAGE = f"""<html><body>
<form action="/search" method="get"><input name="names"></form>
<form action="/profile/edit_basics/100" method="post">
<input type="hidden" name="authenticity_token" value="tok123">
<input type="hidden" name="already_added_locales" value="en-US">
<input type="text" name="page_profile[names][en-US][first_name]" value="Anna">
<input type="hidden" name="page_profile[names][en-US][old_first_name]" value="Anna">
<input type="text" name="page_profile[names][en-US][middle_name]" value="Maria">
<input type="hidden" name="page_profile[names][en-US][old_middle_name]" value="Maria">
<input type="text" name="page_profile[names][en-US][last_name]" value="Schmidt">
<input type="hidden" name="page_profile[names][en-US][old_last_name]" value="Schmidt">
<input type="text" name="page_profile[names][en-US][maiden_name]" value="Weber">
<input type="hidden" name="page_profile[names][en-US][old_maiden_name]" value="Weber">
<input type="text" name="page_profile[names][en-US][nicknames]" value="Anna Weber, Ana Weber">
<input type="hidden" name="page_profile[names][en-US][old_nicknames]" value="Anna Weber, Ana Weber">
<input type="radio" name="page_profile[gender]" value="m"><input type="radio" name="page_profile[gender]" value="f" checked>
<input type="radio" name="page_profile[is_alive]" value="true"><input type="radio" name="page_profile[is_alive]" value="false" checked>
<input type="radio" name="page_profile[private]" value="true"><input type="radio" name="page_profile[private]" value="false" checked>
<input type="text" name="page_profile[occupation]" value="">
{_date("page_profile[birth_date]", range_="between", year="1893", end_year="1894")}
{_date("page_profile[death_date]", year="1950", month="3")}
{_LOC.format(p="birth_location", place="Russia", city="", country="Russia", lat="61.5")}
{_LOC.format(p="death_location", place="", city="", country="", lat="")}
<input type="submit" name="commit" value="Save">
<input type="text" name="disabled_thing" value="x" disabled>
</form></body></html>"""

EDIT_RELATIONSHIPS_PAGE = f"""<html><body>
<form action="/profile/edit_relationships/100" method="post">
<input name="authenticity_token" type="hidden" value="tok123">
<input id="valid_union_ids" name="valid_union_ids" type="hidden" value="[&quot;900&quot;, &quot;800&quot;]">
<select name="parent_unions[800]"><option value="800" selected="selected">Hans Weber &amp; Luise Weber</option>
<option value="801">Berta Weber &amp; Unknown</option></select>
<select name="parent_modifiers[800]"><option value="bio" selected="selected">Biological</option>
<option value="adopt">Adoptive</option></select>
<dl class="field medium_field"><dt class="field_hd strong">Partner</dt><dd class="field_bd">
<label for="partner_0">Karl Schmidt was her</label>
<select id="partner_0" name="marriage[900][union_type]"><option value="spouse" selected>spouse</option><option value="partner">partner</option></select>
{_date("marriage[900][marriage_date]", year="1916", month="9")}
{_LOC.format(p="marriage[900][marriage_location]", place="Brusque, SC", city="Brusque", country="Brazil", lat="-27.1")}
{_date("marriage[900][divorce_date]")}
<input id="hidden_partner_0" name="hidden_partner_0" type="hidden" value="900"/></dd></dl>
<a href="/people/Anna-Schmidt/100">Cancel</a>
<input type="hidden" name="redirect_tab" value="">
</form></body></html>"""

IFS_LIGHTBOX = f"""<div id="lightbox">
<div id="choose_parent_marriage"><div class="choose-marriage-row" data-union-id="800">Hans Weber (deceased) Luise Weber (deceased)</div></div>
<div id="choose_partner_marriage"><div class="choose-marriage-row" data-union-id="900">Karl Schmidt Anna Schmidt</div>
<div class="choose-marriage-row" data-union-id="-1">New Partner Anna Schmidt</div></div>
<div id="choose_ghost_marriage"><div class="choose-marriage-row" data-union-id="-1">New marriage</div></div>
<form id="add_form" action="#" method="post">
<input type="hidden" name="authenticity_token" value="tok123">
<input type="hidden" name="union_id" id="add_form_union_id" value="">
<select name="relationship"><option value="">Select...</option><option value="parent">parent</option>
<option value="child">child</option><option value="sibling">sibling</option><option value="spouse">spouse</option></select>
<select name="relationship_modifier"><option value="bio">bio</option><option value="adopt">adopt</option></select>
<input type="text" name="page_profile[names][en-US][first_name]" value="">
<input type="hidden" name="page_profile[names][en-US][old_first_name]" value="">
<input type="text" name="page_profile[names][en-US][last_name]" value="">
<input type="radio" name="page_profile_is_alive" value="true"><input type="radio" name="page_profile_is_alive" value="false">
<input type="radio" name="gender" value="m"><input type="radio" name="gender" value="f"><input type="radio" name="gender" value="u">
<input type="text" name="primary_email" value="enter email">
<input type="radio" name="private" value="false"><input type="radio" name="private" value="" checked>
{_date("birth_date")}
{_LOC.format(p="birth_location", place="", city="", country="", lat="")}
{_date("marriage_date")}
<input type="text" name="occupation" value="">
<input type="checkbox" name="add_more" value="1" checked>
<button id="submit_ifs" type="submit">Save</button>
</form></div>"""

_INC_ROW = """<div id='inconsistency-{id}' class='inconsistency-row inconsistency-{sev} ignorable'><div>
<div id="mugshot" class='inconsistency-row--mugshots mugshot'><a href="/people/{slug}/{pid}"><img></a>{extra_mug}</div>
<div id="inconsistency-details" class='inconsistency-row--details'>{details}</div></div>
<div id="inconsistency-actions" class="inconsistency-row--actions"><div id="tip-and-autofix-options" class="inconsistency-show">{tip}</div>
<div id="ignore-message" class="ignore-message"><a href="#" class="ignore-link">Ignore</a></div></div></div>"""

_CONFLICT_DETAILS = """The <strong>date of {what}</strong> value in a source citation doesn't match the information in the profile for
<strong><a href="/people/Otto-Schmidt/402" data-profile-id="402">Otto Schmidt</a></strong> resulting in a source conflict.
<a href="/people/Otto-Schmidt/402#/tab/source.inconsistencies¿focus_source_id=6000000000000000001&amp;focus_citation_id={cit}/scroll">Review the conflict</a>."""


def _group(type_: str, label: str, count: int, rows: str, load_more: bool = False) -> str:
    more = '<div class="inconsistency_load_more_link">Click here to load more</div>' if load_more else ""
    return f"""<div id='inconsistency-group' class='template-container' data-template-url='/inconsistencies/for_types?inc_ids={{inc_ids}}'>
<div class='inconsistency-group--header' data-type='{type_}'><div class='inconsistency-picker'>
<button class="inconsistency-picker-button">{label} ({count})</button></div></div>
<div id='inconsistency-group-content' class='inconsistency-group-content'>{rows}{more}</div></div>"""


INCONSISTENCIES_PAGE = "<html><body><div class='inconsistency-index--count'> 4 unresolved inconsistencies found and 1 hidden or ignored </div>" + _group(
    "MissingBirthSurname", "Birth surname is missing", 1,
    _INC_ROW.format(id=11, sev="Notice", slug="Eva-Mohr", pid=401, extra_mug="",
                    details='<strong><a href="/people/Eva-Mohr/401" data-profile-id="401">Eva Mohr</a></strong> has no birth surname.',
                    tip='Tip: enter her birth surname. <a href="/inconsistencies/autofix/11?autofix%5Bautofix%5D=Schmidt">Use the Schmidt surname</a>'),
) + _group(
    "ChildrenWithDifferentLastNames", "Children have different last names", 1,
    "<div class='template-node-replace inconsistency-row unhideable hide-from-view' data-hidden-count='1'>"
    "<div class='txt_c template-node' data-template-params='{\"inc_ids\":\"99\"}'></div></div>",
) + _group(
    "CitationMismatch", "Profile data conflicts with source", 3,
    _INC_ROW.format(id=21, sev="Notice", slug="Otto-Schmidt", pid=402, extra_mug="",
                    details=_CONFLICT_DETAILS.format(what="death", cit=501), tip="")
    + _INC_ROW.format(id=22, sev="Warning", slug="Otto-Schmidt", pid=402,
                      extra_mug='<a href="/merge/resolve/402" class="data-conflict-text">Data Conflict</a>',
                      details=_CONFLICT_DETAILS.format(what="burial", cit=502), tip=""),
    load_more=True,
) + "</body></html>"

INCONSISTENCY_MORE = _INC_ROW.format(id=23, sev="Notice", slug="Otto-Schmidt", pid=402, extra_mug="",
                                     details=_CONFLICT_DETAILS.format(what="birth", cit=503), tip="")

SOURCE_TAB = """<div class="content_bd"><span id="count_of_citation_inconsistencies">2 Source Conflicts</span><table>
<tr><td><div class="source_list_title"><strong><a href="/fwd/x">BillionGraves</a></strong></div></td></tr>
<tr class="source-list-grid-row" data-source-row="1">
<td class="name_cell source-details-grid">
<div class="quiet small mts"><ul><li>By: <a href="/people/Me/111">Me</a></li><li></li><li>Collection: <a href="/fwd/y">BillionGraves</a></li><li>Cited: 11/30/2026</li></ul></div></td>
<td colspan="3" class="source-facts-grid"><ul>
<div id="source_list_header"><div id="fact_informational_header">Facts</div><div id="additional_information_header">Source Information</div></div>
<li class="source_list"><div class="wrap_rules"> Himself <!-- Are there any actual values? --> <br><span class='dd-source-values actual_fact_value' class='wrap_rules'>(Otto Schmidt)</span></div>
<div class="wrap_rules"><div class="wrap_rules"> Otto Schmidt </div></div></li>
<li class="source_list"><div class="wrap_rules"> Date of Birth <br><div class='dd-source-values actual_values'>(10/12/1921)</div></div>
<div><div class="wrap_rules"> Oct 12 1921 </div></div></li>
<li class="source_list"><div class="wrap_rules"> Date of Death
<span class="info tipped-tip orange small" data-icon="error" data-onclick="closeSourceConflict('6000000000000000001', '501')"></span>
<br><div class='dd-source-values actual_values'>(7/31/2007)</div></div>
<div><div class="wrap_rules"> Aug 1 2007 </div></div></li>
<li class="source_list"><div class="wrap_rules"> Date of Burial
<span class="info" data-icon="error" data-onclick="closeSourceConflict('6000000000000000001', '502')"></span></div>
<div><div class="wrap_rules"> Lutheran Cemetery </div></div></li>
<div id="relationship_groups_source_list" class="union_group"> Otto Schmidt &amp; Erna Schmidt </div>
<li class="source_list"><div class="wrap_rules"> Wife <br><span class="dd-source-values actual_fact_value">(Erna Schmidt)</span></div>
<div class="wrap_rules"><div class="wrap_rules"> Erna Schmidt </div></div></li>
</ul></td>
<td class="source_edit_controls source-controls-grid"><ul class="nav_list"><li><a href="#" data-onclick="removeSource('402', [&quot;501&quot;, &quot;502&quot;], '6000000000000000001')">Delete</a></li></ul></td>
</tr></table></div>"""

MATCHES_PAGE = """<html><body>
<a href="/list/matches?collection=relatives&amp;direction=desc&amp;order=value_add">Matches (36)</a>
<a href="/list/requested_merges?collection=relatives&amp;direction=desc&amp;order=value_add">Requested Merges (0)</a>
<table><tr id="match-row-319" class="highlight_hover profile-decoration match-grid">
<td class="photo-area-grid"><a href="/search/matches/319"></a></td>
<td class="name-area-grid"><div class="area-title">Name:</div><p class="mbn"><a href="/people/Ida-Schmidt/319" class="strong">Ida Schmidt</a> Ida Schmidt has new matches</p></td>
<td class="relationship-area-grid"> Your great aunt </td>
<td class="manager-area-grid"><div class="area-title">Manager:</div><a href="/people/Me/111" data-profile-id="111">Me</a></td>
<td class="update-on-area-grid"><div class="area-title">Updated On:</div> Today </td>
<td class="buttons-area-grid"><span class="match-buttons" data-match-total="3">
<a href="/search/matches?id=319&amp;src=profile" class="match-button tree-match no-match " data-count="0"></a>
<a href="/fwd/myheritage?profile_id=319&amp;match_type=record" class="match-button record-match " data-count="1"></a>
<a href="/fwd/myheritage?profile_id=319&amp;match_type=smart" class="match-button smart-match " data-count="2"></a>
<div class="value-summary shown matches"> Adds <strong>birth date</strong> and <strong>death date</strong>. </div></span></td>
</tr></table>
<a href="/list/matches?page=2">2</a><a href="/list/matches?page=2">Next »</a>
</body></html>"""

ABOUT_PAGE = """<div><form action="/profile/edit_about_me/100" class="edit_form" id="edit_form" method="post">
<input type="hidden" name="authenticity_token" value="tok123">
<textarea name="page_profile[detail_strings][en-US][about_me]">Old text.</textarea>
<input type="hidden" name="page_profile[detail_strings][en-US][old_about_me]" value="Old text.">
<input type="hidden" name="locked_fields" value=""><input type="hidden" name="unlocked_fields" value="">
</form></div>"""

CITE_FACTS_FORM = """<div><form id="form_cite_source">
<input id="id" name="id" type="hidden" value="402">
<input id="source_id" name="source_id" type="hidden" value="6000000000000000001">
<input name="lightbox" type="hidden" value="true">
<input name="union_ids" type="hidden" value="[&quot;900&quot;]">
<input name="profile_ids" type="hidden" value="[&quot;402&quot;]">
<input name="authenticity_token" type="hidden" value="tok123">
<input type="checkbox" name="fact_names[Date of Birth][402]" value="1" checked>
<input type="checkbox" name="fact_names[Date of Death][402]" value="1">
<input type="checkbox" name="fact_names[First Name][402]" value="1">
<input type="checkbox" name="fact_names[Date of Marriage][900]" value="1">
<input type="hidden" name="already_added_locales" value="en-US">
<input type="text" name="source_citation[First-Name][402][en-US][value]" value="">
<input type="text" name="source_citation[Date-of-Birth][402][value]" value="Oct 12 1921">
<input type="text" name="source_citation[Date-of-Death][402][value]" value="">
<input type="text" name="source_citation[Date-of-Death][402][note]" value="">
<input type="text" name="source_citation[Date-of-Marriage][900][value]" value="">
<input name="class_and_id" type="hidden" value="profile-402">
<a href="#" id="submit_cite_button" data-onclick="docLightbox.submitCite('form_cite_source', true)">Save</a>
</form></div>"""

DELETABLE_RELATIONSHIPS = """<div id='deletable_relationships'><div id="cycles_list"><div class="inner">
<div class="hd"><h2>Otto is connected to your tree in 2 ways.</h2></div><div class="bd">
<ul class="remove_list">
<li id='800_child'><label><span class="flt_r"><input type='checkbox' name='remove_connection_800'></span>
Parents: Karl Schmidt <span class='quiet small'>(1876 - 1959)</span> &amp; Anna (Weber) Schmidt <span class='quiet small'>(1884 - 1948)</span></label></li>
<li id='900_partner'><label><span class="flt_r"><input type='checkbox' name='remove_connection_900'></span>
Wife: Erna Schmidt <span class='quiet small'>(1922 - 2014)</span></label></li>
</ul></div>
<div class="ft"><input id='submitRemoveConnections' type='submit' value='Remove' disabled></div></div></div></div>"""
