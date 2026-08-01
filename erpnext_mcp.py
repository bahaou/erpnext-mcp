
import os
from pathlib import Path
import json
import requests
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

# ---------------------------------------------------------------------------
# CONFIG - loaded from a .env file sitting next to this script (works no
# matter what directory a systemd service or cron job runs it from)
# ---------------------------------------------------------------------------
ENV_PATH = Path(__file__).resolve().parent / ".env"
load_dotenv(dotenv_path=ENV_PATH)

ERPNEXT_URL = os.environ.get("ERPNEXT_URL", "http://localhost:8000").rstrip("/")
API_KEY = os.environ.get("ERPNEXT_API_KEY", "")
API_SECRET = os.environ.get("ERPNEXT_API_SECRET", "")
PORT = int(os.environ.get("MCP_PORT", "8010"))
LOG_LEVEL = os.environ.get("MCP_LOG_LEVEL", "INFO")

# The MCP SDK rejects requests whose Host header doesn't match an allow-list
# (DNS-rebinding protection) - by default that's only localhost, which is why
# an ngrok/public URL gets "Invalid Host header". Set ALLOWED_HOSTS in .env to
# your ngrok domain (e.g. "abc123.ngrok-free.app") once you know it, or leave
# it as "*" for a quick demo where the tunnel URL keeps changing.
ALLOWED_HOSTS = os.environ.get("ALLOWED_HOSTS", "*")
_hosts = [h.strip() for h in ALLOWED_HOSTS.split(",") if h.strip()]

transport_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=_hosts != ["*"],
    allowed_hosts=_hosts,
    allowed_origins=_hosts,
)

HEADERS = {
    "Authorization": f"token {API_KEY}:{API_SECRET}",
    "Content-Type": "application/json",
}

mcp = FastMCP("erpnext-mcp", transport_security=transport_security)


def _call_report(report_name: str, filters: dict) -> dict:
    """Run any ERPNext query report via the frappe.desk.query_report.run API."""
    url = f"{ERPNEXT_URL}/api/method/frappe.desk.query_report.run"
    resp = requests.post(
        url,
        headers=HEADERS,
        json={"report_name": report_name, "filters": filters},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json().get("message", {})


@mcp.tool()
def get_companies() -> list:
    """List company names available on this ERPNext site (needed for the company filter)."""
    url = f"{ERPNEXT_URL}/api/resource/Company"
    resp = requests.get(url, headers=HEADERS, params={"fields": '["name"]', "limit_page_length": 0}, timeout=30)
    resp.raise_for_status()
    return [d["name"] for d in resp.json().get("data", [])]

@mcp.tool()
def get_item_groups() -> list[str]:
    """
    List all Item Group names available on this ERPNext site
    (needed for the item_group filter in reports like Stock Balance).
    """
    url = f"{ERPNEXT_URL}/api/resource/Item Group"
    resp = requests.get(
        url,
        headers=HEADERS,
        params={
            "fields": '["name"]',
            "filters": '[["is_group", "=", 0]]',
            "limit_page_length": 0,
        },
        timeout=30,
    )
    resp.raise_for_status()
    return [d["name"] for d in resp.json().get("data", [])]


@mcp.tool()
def get_warehouses(company: str = None) -> list[str]:
    """
    List all Warehouse names available on this ERPNext site
    (needed for the warehouse filter in reports like Stock Balance).

    Args:
        company: Exact company name to filter warehouses belonging to
                 that company only (optional — omit to list all warehouses)
    """
    filters = [["is_group", "=", 0]]
    if company:
        filters.append(["company", "=", company])

    url = f"{ERPNEXT_URL}/api/resource/Warehouse"
    resp = requests.get(
        url,
        headers=HEADERS,
        params={
            "fields": '["name"]',
            "filters": json.dumps(filters),
            "limit_page_length": 0,
        },
        timeout=30,
    )
    resp.raise_for_status()
    return [d["name"] for d in resp.json().get("data", [])]



@mcp.tool()
def get_stock_balance(
    company: str,
    from_date: str,
    to_date: str,
    warehouse: str = None,
    item_code: str = None,
    item_group: str = None,
    include_uom: str = None,
    show_variant_attributes: bool = False,
    include_zero_stock_items: bool = True,
) -> dict:
    """
    Run ERPNext's Stock Balance report and return the raw result
    (columns + rows), exactly matching what you'd see in the ERPNext UI.

    Args:
        company: Exact company name as it exists in ERPNext (use get_companies to check)
        from_date: Start date, format YYYY-MM-DD
        to_date: End date, format YYYY-MM-DD (usually "today" for current balance)
        warehouse: Exact warehouse name to filter by a single warehouse (optional)
        item_code: Exact item code to filter to a single item (optional)
        item_group: Exact item group name to filter by item group (optional)
        include_uom: UOM code to show quantities in an alternate UOM (optional)
        show_variant_attributes: If True, include variant attribute columns for variant items
        include_zero_stock_items: If True, include items with zero balance qty
    """
    filters = {
        "company": company,
        "from_date": from_date,
        "to_date": to_date,
    }

    if warehouse:
        filters["warehouse"] = warehouse
    if item_code:
        filters["item_code"] = item_code
    if item_group:
        filters["item_group"] = item_group
    if include_uom:
        filters["include_uom"] = include_uom
    if show_variant_attributes:
        filters["show_variant_attributes"] = 1
    filters["include_zero_stock_items"] = 1

    return _call_report("Stock Balance", filters)

@mcp.tool()
def get_sales_analytics(
    from_date: str,
    to_date: str,
    company: str,
    based_on: str = "Customer",
    doc_type: str = "Sales Invoice",
    range_type: str = "Monthly",
    value_quantity: str = "Value",
) -> dict:
    """
    Run ERPNext's Sales Analytics report and return the raw result
    (columns + rows), exactly matching what you'd see in the ERPNext UI.

    Args:
        from_date: Start date, format YYYY-MM-DD
        to_date: End date, format YYYY-MM-DD
        company: Exact company name as it exists in ERPNext (use get_companies to check)
        based_on: One of "Customer", "Customer Group", "Territory", "Item", "Item Group", "Project"
        doc_type: One of "Sales Order", "Sales Invoice", "Delivery Note"
        range_type: One of "Weekly", "Monthly", "Quarterly", "Yearly"
        value_quantity: "Value" (amounts) or "Quantity" (units sold)
    """
    filters = {
        "company": company,
        "from_date": from_date,
        "to_date": to_date,
        "tree_type": based_on,
        "doc_type": doc_type,
        "range": range_type,
        "value_quantity": value_quantity,
    }
    return _call_report("Sales Analytics", filters)


if __name__ == "__main__":
    if not API_KEY or not API_SECRET:
        print("WARNING: ERPNEXT_API_KEY / ERPNEXT_API_SECRET not set. Set them before running.")
    print(f"Starting MCP server on port {PORT}, targeting ERPNext at {ERPNEXT_URL}")
    mcp.settings.port = PORT
    mcp.settings.host = "0.0.0.0"
    mcp.run(transport="streamable-http")
