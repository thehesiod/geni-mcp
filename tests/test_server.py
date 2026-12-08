from geni_mcp_server import server


async def test_server_imports_and_registers_tools() -> None:
    names = {t.name for t in await server.mcp.list_tools()}
    assert {"get_profile", "update_profile_basics", "update_about", "cite_source_facts", "add_source_document",
            "list_inconsistencies", "list_merge_issues", "remove_relationships"} <= names
