import pytest
from helpers import make_pdf
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def open_coverage(page, scope="KMIT"):
    page.locator("#scope").select_option(scope)
    page.get_by_role("link", name="Coverage").click()
    page.get_by_role("button", name="Run review").click()
    expect(page.locator("#coverage-body tbody tr")).to_have_count(16)


def test_review_is_recorded_filtered_and_exported(app):
    open_coverage(app)
    app.get_by_role("button", name="Review Attendance Policy").click()
    dialog = app.get_by_role("dialog", name="Attendance Policy")
    dialog.get_by_label("Verified").check()
    dialog.get_by_label("Note (optional)").fill("Read in full")
    dialog.get_by_label("Reviewer (optional)").fill("Asha")
    dialog.get_by_role("button", name="Save review").click()
    expect(dialog).to_be_hidden()
    expect(app.get_by_role("button", name="Change review of Attendance Policy")).to_be_focused()
    expect(app.locator("#coverage-sub")).to_contain_text("1 of 16")
    app.get_by_role("button", name="Awaiting review").click()
    expect(app.locator("tbody tr")).to_have_count(15)
    app.reload()
    app.locator("#coverage-body tbody tr").first.wait_for()
    expect(app.locator("#coverage-sub")).to_contain_text("1 of 16")
    for kind in ("DOCX", "PDF", "CSV"):
        with app.expect_download() as download:
            app.get_by_role("button", name=kind, exact=True).click()
        assert download.value.suggested_filename == f"evidence_pack.{kind.lower()}"


def test_missing_evidence_cannot_be_verified(app):
    open_coverage(app)
    app.get_by_role("button", name="Review Library Resources").click()
    dialog = app.get_by_role("dialog", name="Library Resources")
    expect(dialog.get_by_label("Verified")).to_be_disabled()
    expect(dialog.get_by_label("Needs follow-up")).to_be_enabled()


def test_leaving_during_a_coverage_run_does_not_lose_it(app):
    app.evaluate("""() => { const real = fetch;
        window.fetch = async (path, options) => { const response = await real(path, options);
            if (options?.method === 'POST') await new Promise((r) => setTimeout(r, 800)); return response; }; }""")
    app.get_by_role("link", name="Coverage").click()
    app.get_by_role("button", name="Run review").click()
    app.get_by_role("link", name="Corpus").click()
    app.get_by_role("link", name="Coverage").click()
    expect(app.locator("#coverage-body")).to_contain_text("for 16 criteria")
    expect(app.locator("#coverage-body tbody tr")).to_have_count(16)


def test_added_pdfs_are_indexed_and_bad_files_reported(app, tmp_path):
    good = make_pdf(tmp_path / "Hostel.pdf", [["The hostel closes at ten in the evening every day."]])
    bad = tmp_path / "fake.pdf"
    bad.write_bytes(b"not a pdf")
    app.get_by_role("link", name="Corpus").click()
    app.get_by_role("button", name="Add PDFs").click()
    dialog = app.get_by_role("dialog", name="Add PDFs")
    dialog.get_by_label("Files").set_input_files([good, bad])
    dialog.get_by_label("Institution").select_option("KMIT")
    dialog.get_by_role("button", name="Add to corpus").click()
    expect(dialog.get_by_role("listitem")).to_have_count(2)
    expect(dialog.get_by_role("listitem").first).to_contain_text("Added")
    expect(dialog.get_by_role("listitem").last).to_contain_text("not a readable PDF")
    dialog.get_by_role("button", name="Done").click()
    app.get_by_label("Find a file or institution").fill("hostel")
    expect(app.locator("tr.doc")).to_have_count(1)


def test_every_view_is_one_tap_away_on_a_phone(app):
    app.set_viewport_size({"width": 375, "height": 800})
    for name in ("Coverage", "Corpus", "Evaluation", "Ask"):
        app.get_by_role("link", name=name, exact=True).click()
        expect(app.get_by_role("link", name=name, exact=True)).to_have_attribute("aria-current", "page")
    expect(app.locator("#scope")).to_be_visible()


def test_reviewing_a_criterion_shows_its_page_beside_the_form(app):
    app.set_viewport_size({"width": 1440, "height": 900})
    open_coverage(app)
    app.get_by_role("button", name="Review Attendance Policy").click()
    expect(app.locator("#viewer.docked").get_by_role("img", name="page 1")).to_be_visible()
    app.keyboard.press("Escape")  # closes the form first, then the page
    expect(app.locator("#review")).to_be_hidden()
    expect(app.locator("#viewer")).to_be_visible()
    app.keyboard.press("Escape")
    expect(app.locator("#viewer")).to_be_hidden()


@pytest.mark.parametrize("width", [320, 375, 768, 1024, 1280, 1920])
def test_no_view_scrolls_sideways(app, docs, width):
    make_pdf(docs / "kmec_archive" / "kmit" / ("very_long_policy_name_" * 6 + ".pdf"), [["A minimum attendance of 75% is mandatory in this annexure."]])
    app.set_viewport_size({"width": width, "height": 800})
    app.evaluate("document.documentElement.style.cssText = '--ui: Verdana, DejaVu Sans'")  # wide fallback fonts

    def fits():
        assert app.evaluate("document.documentElement.scrollWidth <= window.innerWidth && document.querySelector('main').scrollWidth <= document.querySelector('main').clientWidth")
        wide = "[...document.querySelectorAll('.view:not([hidden]) .stack, dialog[open]')].filter((e) => e.scrollWidth > e.clientWidth + 1).length"
        assert app.evaluate(wide) == 0
    app.evaluate("location.hash = '#ask?q=What+minimum+attendance+is+mandatory%3F'")
    app.locator(".passage").first.wait_for()
    fits()
    app.locator(".passage [data-open]").first.click()
    app.locator("#viewer-img").wait_for()
    fits()
    app.keyboard.press("Escape")
    app.evaluate("location.hash = '#coverage'")
    app.locator("#coverage-btn").click()
    app.locator("tbody tr").first.wait_for()
    fits()
    app.locator("[data-review]").first.click()
    fits()
    app.keyboard.press("Escape")
    app.evaluate("location.hash = '#corpus'")
    app.locator("#corpus-body tbody tr").first.wait_for()
    fits()
