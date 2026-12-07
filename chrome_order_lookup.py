#!/usr/bin/env python3
"""
Tra cuu Order ID theo ten domain tren Namecheap BANG CHROME.

Tai sao phai dung Chrome (khong dung API): API Namecheap KHONG co
endpoint lich su order — OrderID chi tra ve trong response cua lenh
tao/gia han domain (domains.create / domains.renew), khong tra cuu
duoc order cu theo domain. Lich su order chi co tren web: tai khoan
Namecheap -> Profile -> Billing -> History -> Orders, o do co bo loc
go tu khoa (ten domain) de tim. Tool nay mo trang Orders tren Chrome,
go ten domain vao bo loc, bam Search, doc Order ID cua cac dong ket qua.

Thuoc ve Domain Dashboard — chay tu tab "Tra cuu Order" trong Dashboard.

Cach chay (Dashboard goi san, khong can go tay):
    python3 chrome_order_lookup.py --prepare-nc [--profile-dir "Profile 2"]
    python3 chrome_order_lookup.py --domain example.com [--profile-dir "Profile 2"]
    python3 chrome_order_lookup.py --domains-file domains.txt [--profile-dir "Profile 2"]

- --prepare-nc: chi mo tab trang Orders de dang nhap truoc.
- --domain: ten domain can tim (1 domain / 1 lan chay).
- --profile-dir: ho so Chrome can dung, vd 'Default' hay 'Profile 2'
  (mac dinh: ho so dung gan nhat). Tool copy ho so sang thu muc rieng
  chrome-profile-tool/ de giu dang nhap giua cac lan chay — thu muc nay
  chua cookie nen TUYET DOI khong commit len git (da co trong .gitignore).
- Bao cao CSV ghi vao reports/order_lookup_<ngay_gio>.csv, moi order
  1 dong: domain, order_id, date, product, duration, amount, status.
  Khong tim thay order nao thi ghi 1 dong voi order_id rong + error.
"""
import argparse
import csv
import re
import sys
import time
from datetime import datetime
from pathlib import Path

# Tai dung ha tang Chrome cua tool auto-renew: mo Chrome tu profile,
# cho dang nhap, ghi log, ghi bao cao. (chrome_autorenew.py nam cung
# thu muc Dashboard; import no chi chay phan khoi tao module, khong
# chay main() cua no.)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chrome_autorenew as cs

log = cs.log
ORDERS_URL = "https://ap.www.namecheap.com/profile/billing/orders"


def _first_visible(loc):
    """Phan tu dau tien dang HIEN THI trong locator (bo qua cac ban sao
    an trong menu/dropdown) — giong _first_visible_now ben auto-renew."""
    try:
        for el in loc.all()[:20]:
            try:
                if el.is_visible():
                    return el
            except Exception:
                continue
    except Exception:
        pass
    return None


def _find_filter_input(page):
    """Tim o nhap tu khoa cua bo loc tren trang Orders. Thu nhieu cach vi
    Namecheap co the doi placeholder/nhan: placeholder chua search/filter/
    keyword/product, hoac textbox co ten search/filter, hoac o input nam
    trong khu vuc Filter."""
    strategies = [
        ("placeholder search", lambda: page.locator("input[placeholder*='earch' i]")),
        ("placeholder filter", lambda: page.locator("input[placeholder*='ilter' i]")),
        ("placeholder keyword", lambda: page.locator("input[placeholder*='eyword' i]")),
        ("placeholder product", lambda: page.locator("input[placeholder*='roduct' i]")),
        ("textbox search", lambda: page.get_by_role("textbox", name=re.compile("search|filter|keyword", re.I))),
        ("input trong form filter", lambda: page.locator("form input[type='text'], form input:not([type])")),
    ]
    for name, make in strategies:
        try:
            el = _first_visible(make())
            if el is not None:
                log(f"  tim thay o loc ({name}).")
                return el
        except Exception:
            continue
    return None


def _click_search(page, filter_input):
    """Bam nut Search (neu co), khong thi Enter trong o loc."""
    btn = _first_visible(page.get_by_role("button", name=re.compile("^search$", re.I)))
    if btn is not None:
        btn.click()
        return True
    try:
        filter_input.press("Enter")
        return True
    except Exception:
        return False


def _col_index(headers, wants):
    """Vi tri cot co tieu de chua 1 trong cac tu khoa (khong phan biet
    hoa/thuong); -1 neu khong co cot nao khop."""
    for i, h in enumerate(headers):
        hl = h.lower()
        if any(w in hl for w in wants):
            return i
    return -1


def _parse_orders_table(page, domain):
    """Doc bang Orders tren trang: tra ve list dict {order_id, date,
    product, duration, amount, status}. Chi doc dong dang HIEN THI (sau
    khi loc, cac dong khong khop bi an di). Cot xac dinh theo tieu de;
    neu khong nhan duoc tieu de thi doan theo vi tri mac dinh cua trang
    Orders (Order ID | Date | Product | Duration | Amount | Status)."""
    orders = []
    tables = page.locator("table").all()
    log(f"  trang Orders co {len(tables)} bang.")
    for ti, table in enumerate(tables):
        try:
            rows = table.locator("tr").all()
        except Exception:
            continue
        if len(rows) < 2:
            continue
        header_cells = rows[0].locator("th, td").all()
        headers = [(c.inner_text().strip() if c else "") for c in header_cells]
        if not any("order" in h.lower() for h in headers):
            continue
        log(f"  bang {ti}: tieu de = {headers}")
        i_id = _col_index(headers, ["order"])
        i_date = _col_index(headers, ["date"])
        i_prod = _col_index(headers, ["product", "item", "service"])
        i_dur = _col_index(headers, ["duration", "term", "period"])
        i_amt = _col_index(headers, ["amount", "total", "price", "charged"])
        i_st = _col_index(headers, ["status"])
        ncols = len(headers)
        for row in rows[1:]:
            try:
                if not row.is_visible():
                    continue
                cells = row.locator("td").all()
                if not cells:
                    continue
                texts = [(c.inner_text().strip() if c else "") for c in cells]

                def at(i, default=""):
                    return texts[i] if 0 <= i < len(texts) else default

                order_id = ""
                if i_id >= 0:
                    m = re.search(r"\d{6,}", at(i_id))
                    order_id = m.group(0) if m else at(i_id)
                else:
                    m = re.search(r"\d{6,}", texts[0])
                    order_id = m.group(0) if m else ""
                product = at(i_prod, texts[1] if len(texts) > 1 else "")
                if domain.lower() not in product.lower():
                    continue
                orders.append({
                    "order_id": order_id,
                    "date": at(i_date),
                    "product": product,
                    "duration": at(i_dur),
                    "amount": at(i_amt),
                    "status": at(i_st),
                })
            except Exception:
                continue
        if orders:
            return orders
        # Bang co tieu de Orders nhung khong dong nao chua domain: co the
        # bo loc chua chay — van tra ve [] de ham goi ghi che do chan doan.
        return []
    return orders


def _log_orders_diagnosis(page, domain):
    """Ghi chan doan khi khong doc duoc order nao: trang dang o dau, co
    nhung chu gi — de user chup/paste log la biet vi sao (sai URL trang
    Orders, doi giao dien, hay that su khong co order)."""
    try:
        log(f"  [chan doan] URL hien tai: {page.url}")
        log(f"  [chan doan] tieu de tab: {page.title()}")
        body = page.locator("body").inner_text()[:500].replace("\n", " | ")
        log(f"  [chan doan] noi dung trang: {body}")
    except Exception as e:
        log(f"  [chan doan] khong doc duoc trang: {e}")


def lookup_orders_many(page, domains):
    """Tim lan luot nhieu domain trong cung 1 phien Chrome. Moi domain
    goi lookup_orders (mo lai trang Orders tu dau — reset bo loc, khoi
    trang thai loc cu anh huong domain sau; cham hon chut nhung chac).
    Tra ve (all_orders, errors): errors la dict domain -> loi (rong neu
    tim thay it nhat 1 order)."""
    all_orders, errors = [], {}
    for d in domains:
        log(f"=== {d} ===")
        orders, err = lookup_orders(page, d)
        if orders:
            for o in orders:
                o["domain"] = d
            all_orders.extend(orders)
        else:
            errors[d] = err
    return all_orders, errors


def lookup_orders(page, domain):
    """Mo trang Orders, loc theo ten domain, doc cac order tim thay.
    Tra ve (orders, error): orders la list dict, error la chuoi rong neu
    chay tot (ke ca khong co order nao — do la ket qua that, khong phai
    loi), khac rong neu khong mo/doc duoc trang."""
    cs.ensure_logged_in(page, "Namecheap", ORDERS_URL,
                        ["Orders", "Order History", "Billing"])
    cs._show(page)
    page.wait_for_timeout(2000)
    filt = _find_filter_input(page)
    if filt is not None:
        try:
            filt.fill(domain)
            log(f"  da go '{domain}' vao bo loc, dang bam Search…")
            _click_search(page, filt)
            page.wait_for_timeout(3000)
        except Exception as e:
            log(f"  go bo loc loi: {e} — doc toan bo bang roi loc theo domain.")
    else:
        log("  khong thay o loc tu khoa tren trang Orders — doc toan bo "
            "bang roi loc theo ten domain.")
    orders = _parse_orders_table(page, domain)
    if orders:
        log(f"  tim thay {len(orders)} order cho {domain}: "
            + ", ".join(o["order_id"] for o in orders))
        return orders, ""
    _log_orders_diagnosis(page, domain)
    return [], f"khong tim thay order nao cho {domain} (xem chan doan trong log)"


def _launch_browser(args, profile, profile_dir_name, chrome_exe):
    """Mo Chrome giong chrome_autorenew.main(): noi CDP neu Chrome dang
    mo san, khong thi mo tu ban copy profile tool. Tra ve
    (playwright, browser, context, cdp_mode)."""
    p = cs.sync_playwright().start()
    browser = None
    context = None
    cdp_mode = False
    if cs.cdp_alive(args.cdp_port):
        log(f"Noi vao Chrome dang mo qua CDP port {args.cdp_port}...")
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{args.cdp_port}")
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        cdp_mode = True
    else:
        if cs.chrome_already_running():
            log("Chrome cua ban dang mo san — khong sao, tool dung ban copy")
            log("profile nen khong can dong Chrome.")
        profile_copy = cs.get_tool_profile_dir(profile, profile_dir_name,
                                              fresh=args.fresh_profile)
        use_dir = profile_copy or profile
        if profile_copy:
            log("Chrome chua bat cong debug — tool se mo Chrome tu profile tool da luu.")
        else:
            log("Khong copy duoc profile — thu mo Chrome bang profile that.")
            log("(Neu bao 'profile dang duoc dung', hay dong het Chrome roi chay lai.)")
        try:
            kwargs = dict(user_data_dir=use_dir, headless=False,
                          chromium_sandbox=True,
                          ignore_default_args=["--enable-automation"],
                          args=["--no-first-run"],
                          viewport={"width": 1280, "height": 900},
                          ignore_https_errors=True)
            if chrome_exe:
                kwargs["executable_path"] = chrome_exe
            else:
                kwargs["channel"] = "chrome"
            context = p.chromium.launch_persistent_context(**kwargs)
        except Exception as e:
            log(f"LOI mo Chrome: {e}")
            p.stop()
            sys.exit(2)
    for _ in range(20):
        if context.pages:
            break
        time.sleep(0.5)
    log("Chrome dang mo %d tab: %s" % (len(context.pages),
        ", ".join(pg.url[:60] for pg in context.pages[:5]) or "(chua co tab nao)"))
    return p, browser, context, cdp_mode


def main():
    ap = argparse.ArgumentParser(description="Tra cuu Order ID theo ten domain tren Namecheap bang Chrome (mo trang Orders, loc theo domain)")
    ap.add_argument("--domain")
    ap.add_argument("--domains-file", help="File txt, moi dong 1 domain (tim nhieu domain trong 1 phien Chrome)")
    ap.add_argument("--cdp-port", type=int, default=cs.CDP_PORT)
    ap.add_argument("--profile", help="Duong dan profile Chrome (mac dinh tu tim)")
    ap.add_argument("--profile-dir", help="Ho so Chrome can dung, vd 'Default' hay 'Profile 2' (mac dinh: ho so dung gan nhat)")
    ap.add_argument("--chrome-path", help="Duong dan chrome.exe")
    ap.add_argument("--keep-open", action="store_true", help="Chay xong khong dong Chrome")
    ap.add_argument("--fresh-profile", action="store_true",
                    help="Xoa profile tool roi copy lai tu dau (dang xuat het / lam moi)")
    ap.add_argument("--reset-profile", action="store_true",
                    help="Chi xoa profile tool da luu (dang xuat het) roi thoat, khong chay gi")
    ap.add_argument("--prepare-nc", action="store_true",
                    help="Nut 1 (tab Tra cuu Order): chi mo tab trang Orders de dang nhap truoc")
    args = ap.parse_args()

    profile = args.profile or str(cs.default_profile_dir())
    chrome_exe = args.chrome_path or cs.default_chrome_exe()
    profiles, last_used = cs.list_chrome_profiles(profile)
    if args.profile_dir:
        profile_dir_name = args.profile_dir
    elif last_used:
        profile_dir_name = last_used
    else:
        profile_dir_name = "Default"
    log(f"Order lookup tool — ban {cs.tool_version()} (kiem tra ma nay khop voi ban moi nhat tren git chua)")
    if args.reset_profile:
        import shutil
        dest = cs.tool_profile_dir(profile_dir_name)
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
            log(f"Da xoa profile tool: {dest} (dang xuat het).")
            log("Chay lai lan sau tool se copy moi tu ho so Chrome that.")
        else:
            log(f"Chua co profile tool nao de xoa ({dest}).")
        sys.exit(0)
    if args.prepare_nc:
        sys.exit(cs.prepare_login_chrome(args, profile, profile_dir_name,
                                        chrome_exe, urls=[ORDERS_URL]))

    domains = []
    if args.domain:
        domains = [args.domain.strip().lower()]
    elif args.domains_file:
        domains = [l.strip().lower() for l in Path(args.domains_file).read_text(encoding="utf-8").splitlines()
                   if l.strip() and not l.strip().startswith("#")]
    domains = [d for d in dict.fromkeys(domains) if d and "." in d]
    if not domains:
        ap.error("can --domain hoac --domains-file")
    if cs.sync_playwright is None:
        print("Thieu playwright. Chay:  pip install playwright  &&  playwright install chromium")
        sys.exit(1)

    display = dict(profiles).get(profile_dir_name, profile_dir_name)
    log(f"Profile Chrome: {profile}")
    if profiles:
        log(f"Ho so dung: {display} ({profile_dir_name}) — co {len(profiles)} ho so: "
            + ", ".join(f"{n} ({d})" for d, n in profiles))
    log(f"Chrome: {chrome_exe or '(dung channel chrome cua Playwright)'}")
    log(f"Tim order cho {len(domains)} domain: {', '.join(domains)}")

    p, browser, context, cdp_mode = _launch_browser(args, profile,
                                                    profile_dir_name, chrome_exe)
    orders, errors = [], {}
    try:
        if context.pages and context.pages[0].url == "about:blank":
            page = context.pages[0]
        else:
            page = context.new_page()
        log("Da mo tab Namecheap (trang Orders).")
        log("Da noi vao Chrome, dang kiem tra dang nhap Namecheap...")
        orders, errors = lookup_orders_many(page, domains)
    finally:
        if not args.keep_open and not cdp_mode:
            try:
                context.close()
            except Exception:
                pass
        elif cdp_mode:
            try:
                browser.close()  # chi ngat ket noi, khong dong Chrome cua ban
            except Exception:
                pass
        try:
            p.stop()
        except Exception:
            pass

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = cs.REPORTS_DIR / f"order_lookup_{ts}.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["domain", "order_id", "date",
                                         "product", "duration", "amount",
                                         "status", "error"])
        w.writeheader()
        for o in orders:
            w.writerow({"domain": o["domain"], "order_id": o["order_id"],
                        "date": o["date"], "product": o["product"],
                        "duration": o["duration"], "amount": o["amount"],
                        "status": o["status"], "error": ""})
        for d, err in errors.items():
            w.writerow({"domain": d, "order_id": "", "date": "",
                        "product": "", "duration": "", "amount": "",
                        "status": "", "error": err})
    if orders:
        log(f"\nXong: tim thay {len(orders)} order cho {len(domains)} domain. Bao cao: {out}")
        for o in orders:
            log(f" - {o['domain']} — Order {o['order_id']}: {o['product']} | {o['date']} | "
                f"{o['amount']} | {o['status']}")
    else:
        log(f"\nXong: khong tim thay order nao cho {len(domains)} domain. Bao cao: {out}")
    for d, err in errors.items():
        log(f" {d}: khong tim thay order — {err}")


if __name__ == "__main__":
    main()
