#!/usr/bin/env python3
"""Test chrome_order_lookup.py (tab Tra cuu Order trong Dashboard):
- Tim domain co 2 order -> tra ve du 2 order, dung Order ID / so tien /
  trang thai; bo loc Search that su loc (dong khong khop bi an).
- Domain khong co order -> [] + loi ro rang (khong crash).
- Trang Orders khong co o loc tu khoa -> van tim duoc bang cach doc
  toan bo bang roi loc theo domain (duong du phong).
- Trang khong co bang Orders -> [] + loi ro rang (khong crash).
Dung mock HTML + page.route nhu test_autorenew.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import chrome_order_lookup as ol
from playwright.sync_api import sync_playwright

EXE = "/home/hatch/.cache/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell"
ORDERS_URL = "https://ap.www.namecheap.com/profile/billing/orders"

ORDERS_HTML = """<html><body>
<h1>Orders</h1>
<div class="filter">
  <input type="text" placeholder="Search by keyword" id="kw">
  <button id="searchBtn">Search</button>
</div>
<table>
<tr><th>Order ID</th><th>Date</th><th>Product</th><th>Duration</th><th>Amount</th><th>Status</th></tr>
<tr><td><a href="#">221196366</a></td><td>Dec 1, 2026</td><td>testb.com - Domain Registration</td><td>1 year</td><td>$9.98</td><td>Completed</td></tr>
<tr><td><a href="#">221196367</a></td><td>Nov 15, 2025</td><td>testb.com - Domain Renewal</td><td>1 year</td><td>$10.98</td><td>Completed</td></tr>
<tr><td><a href="#">221100001</a></td><td>Oct 3, 2026</td><td>other.com - Domain Registration</td><td>1 year</td><td>$9.98</td><td>Completed</td></tr>
</table>
<script>
document.getElementById('searchBtn').addEventListener('click', () => {
  const kw = document.getElementById('kw').value.toLowerCase();
  document.querySelectorAll('table tr').forEach((tr, i) => {
    if (i === 0) return;
    tr.style.display = tr.innerText.toLowerCase().includes(kw) ? '' : 'none';
  });
});
</script>
</body></html>"""

NO_FILTER_HTML = """<html><body>
<h1>Orders</h1>
<table>
<tr><th>Order ID</th><th>Date</th><th>Product</th><th>Duration</th><th>Amount</th><th>Status</th></tr>
<tr><td><a href="#">221196366</a></td><td>Dec 1, 2026</td><td>testb.com - Domain Registration</td><td>1 year</td><td>$9.98</td><td>Completed</td></tr>
<tr><td><a href="#">221196367</a></td><td>Nov 15, 2025</td><td>testb.com - Domain Renewal</td><td>1 year</td><td>$10.98</td><td>Completed</td></tr>
<tr><td><a href="#">221100001</a></td><td>Oct 3, 2026</td><td>other.com - Domain Registration</td><td>1 year</td><td>$9.98</td><td>Completed</td></tr>
</table>
</body></html>"""

NO_TABLE_HTML = """<html><body>
<h1>Orders</h1>
<p>No orders found.</p>
</body></html>"""


def mock_page(p, html):
    page = p.new_page()
    page.route("**://ap.www.namecheap.com/**",
               lambda route: route.fulfill(status=200, content_type="text/html", body=html))
    return page


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=EXE,
                                    args=["--no-sandbox"])

        print("TEST A: domain co 2 order -> tra ve du 2, dung Order ID.", flush=True)
        page = mock_page(browser, ORDERS_HTML)
        orders, err = ol.lookup_orders(page, "testb.com")
        assert err == "", err
        assert len(orders) == 2, orders
        assert orders[0]["order_id"] == "221196366", orders
        assert orders[1]["order_id"] == "221196367", orders
        assert orders[0]["amount"] == "$9.98" and orders[0]["status"] == "Completed", orders
        assert orders[1]["product"].lower().startswith("testb.com"), orders
        hidden = page.evaluate("() => [...document.querySelectorAll('table tr')].slice(1).filter(tr => tr.style.display === 'none').length")
        assert hidden == 1, "bo loc Search phai an dong other.com"
        print("  OK: 2 order + bo loc an dong khong khop.", flush=True)
        page.close()

        print("TEST B: domain khong co order -> [] + loi ro rang.", flush=True)
        page = mock_page(browser, ORDERS_HTML)
        orders, err = ol.lookup_orders(page, "khongco.com")
        assert orders == [], orders
        assert "khongco.com" in err, err
        print("  OK: khong crash, bao dung ten domain.", flush=True)
        page.close()

        print("TEST C: trang khong co o loc -> van tim bang doc bang + loc tay.", flush=True)
        page = mock_page(browser, NO_FILTER_HTML)
        orders, err = ol.lookup_orders(page, "testb.com")
        assert err == "", err
        assert [o["order_id"] for o in orders] == ["221196366", "221196367"], orders
        print("  OK: du phong doc toan bang van dung.", flush=True)
        page.close()

        print("TEST D: trang khong co bang Orders -> [] + loi ro rang.", flush=True)
        page = mock_page(browser, NO_TABLE_HTML)
        orders, err = ol.lookup_orders(page, "testb.com")
        assert orders == [], orders
        assert "testb.com" in err, err
        print("  OK: khong crash.", flush=True)
        page.close()

        print("TEST E: tim nhieu domain 1 phien -> du order tung domain, dung thu tu.", flush=True)
        page = mock_page(browser, ORDERS_HTML)
        orders, errors = ol.lookup_orders_many(page, ["testb.com", "other.com", "khongco.com"])
        assert [(o["domain"], o["order_id"]) for o in orders] == [
            ("testb.com", "221196366"), ("testb.com", "221196367"),
            ("other.com", "221100001")], orders
        assert list(errors) == ["khongco.com"], errors
        assert "khongco.com" in errors["khongco.com"], errors
        print("  OK: 3 order / 3 domain (2 + 1 + 0), co gan domain.", flush=True)
        page.close()

        browser.close()
    print("ALL ORDER LOOKUP TESTS PASSED")


if __name__ == "__main__":
    main()
