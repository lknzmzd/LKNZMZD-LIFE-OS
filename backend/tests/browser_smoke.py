"""Run against the local compiled UI and disposable CI database after backup seed."""
from playwright.sync_api import sync_playwright, expect
from backend.tests.backup_smoke import EMAIL, PASSWORD, ORIGIN


def main():
    with sync_playwright() as p:
        browser=p.chromium.launch()
        page=browser.new_page(viewport={"width":1280,"height":850})
        page.goto(ORIGIN)
        page.get_by_label("Email",exact=True).fill(EMAIL)
        page.get_by_label("Password",exact=True).fill(PASSWORD)
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Personal finance",exact=True,level=2)).to_be_visible(timeout=20000)
        page.get_by_label("Month",exact=True).fill("2026-02")
        expect(page.get_by_role("heading",name="Add transaction",exact=True)).to_be_visible(timeout=15000)
        form=page.locator("#transaction-form")
        form.get_by_label("Date",exact=True).fill("2026-02-10")
        form.get_by_label("Amount (EUR)",exact=True).fill("12.34")
        form.get_by_label("Note",exact=True).fill("browser smoke grocery")
        form.get_by_role("button",name="Add transaction",exact=True).click()
        expect(page.get_by_role("row").filter(has_text="browser smoke grocery")).to_be_visible(timeout=15000)
        page.reload()
        expect(page.get_by_role("heading",name="Personal finance",exact=True,level=2)).to_be_visible(timeout=15000)
        page.get_by_label("Month",exact=True).fill("2026-02")
        expect(page.get_by_role("row").filter(has_text="browser smoke grocery")).to_be_visible(timeout=15000)
        page.get_by_label("Currency",exact=True).select_option("PLN")
        expect(page.get_by_text("No transactions match.",exact=True)).to_be_visible(timeout=15000)
        page.get_by_label("Currency",exact=True).select_option("EUR")
        expect(page.get_by_role("row").filter(has_text="browser smoke grocery")).to_be_visible(timeout=15000)
        page.set_viewport_size({"width":390,"height":844})
        expect(page.get_by_role("heading",name="Personal finance",exact=True,level=2)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2"), "Mobile page overflow: " + str(page.evaluate("""() => [...document.querySelectorAll('body *')].filter(el=>el.getBoundingClientRect().right>innerWidth+2 && !el.closest('.finance-scroll')).slice(0,15).map(el=>[el.tagName,el.className,Math.round(el.getBoundingClientRect().right)])"""))
        page.get_by_role("button",name="Sign out",exact=True).click()
        expect(page.get_by_role("heading",name="Owner sign in",exact=True)).to_be_visible(timeout=15000)
        expect(page.get_by_role("heading",name="Personal finance",exact=True,level=2)).to_have_count(0)
        browser.close()
    print("Chromium login, transaction persistence, currency isolation, mobile and logout passed")


if __name__=="__main__":
    main()
