import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e
QUESTION = "What minimum attendance is mandatory?"


def ask(page, question=QUESTION):
    page.get_by_label("Ask a question about the records").fill(question)
    page.get_by_role("button", name="Ask", exact=True).click()


def test_answer_opens_the_cited_page_with_the_statement_marked(app):
    app.locator("#scope").select_option("KMIT")
    ask(app)
    expect(app.locator(".answer-text")).to_contain_text("75%")
    app.get_by_role("button", name="Open cited page").click()
    viewer = app.get_by_role("dialog")
    expect(viewer.get_by_role("img", name="page 1")).to_be_visible()
    expect(viewer).to_contain_text("The cited sentence is highlighted.")
    app.keyboard.press("ArrowRight")
    expect(viewer.get_by_role("img", name="page 2")).to_be_visible()
    expect(viewer.get_by_role("button", name="Next page")).to_be_disabled()
    viewer.get_by_label("Page number").fill("7")
    viewer.get_by_label("Page number").press("Enter")
    expect(app.locator("#toast")).to_contain_text("from 1 to 2")
    app.keyboard.press("Escape")
    expect(viewer).to_be_hidden()


def test_cited_page_opens_beside_the_answer_on_wide_screens(app):
    app.set_viewport_size({"width": 1440, "height": 900})
    app.locator("#scope").select_option("KMIT")
    ask(app)
    reader = app.get_by_role("dialog")
    expect(reader.get_by_role("img", name="page 1")).to_be_visible()
    expect(app.get_by_role("button", name="Open cited page")).to_have_attribute("aria-current", "true")
    ask(app, "Which department owns the Novalux asteroid laboratory?")  # the page behind an old answer must not stay
    expect(reader).to_be_hidden()


def test_reader_covers_the_page_on_small_screens_and_follows_a_resize(app):
    app.set_viewport_size({"width": 1000, "height": 800})
    ask(app)
    expect(app.locator(".answer-text")).to_be_visible()
    expect(app.get_by_role("dialog")).to_be_hidden()  # nothing covers the answer until it is asked for
    app.get_by_role("button", name="Open cited page").click()
    expect(app.locator("#viewer:modal")).to_be_visible()
    app.set_viewport_size({"width": 1440, "height": 900})
    expect(app.locator("#viewer.docked")).to_be_visible()
    expect(app.locator("#viewer:modal")).to_have_count(0)
    app.keyboard.press("Escape")
    expect(app.get_by_role("dialog")).to_be_hidden()


def test_start_page_questions_and_institutions_work(app):
    app.locator("#institutions").get_by_role("button", name="NGIT").click()
    expect(app.locator("#scope")).to_have_value("NGIT")
    app.get_by_role("button", name="What attendance percentage is mandatory?").click()
    expect(app.locator(".answer-text")).to_contain_text("65%")


def test_answers_have_links_and_work_with_browser_history(app, url):
    app.locator("#scope").select_option("NGIT")
    ask(app)
    expect(app.locator(".answer-text")).to_contain_text("65%")
    link = app.url
    ask(app, "Which department owns the Novalux asteroid laboratory?")
    expect(app.get_by_role("heading", name="The records do not answer this")).to_be_visible()
    app.go_back()
    expect(app.locator(".answer-text")).to_contain_text("65%")
    app.get_by_role("link", name="Corpus").click()
    app.get_by_role("link", name="Ask").click()
    expect(app.locator(".answer-text")).to_contain_text("65%")  # changing view keeps the answer
    app.evaluate("localStorage.clear()")
    app.goto("about:blank")
    app.goto(link)
    expect(app.locator(".answer-text")).to_contain_text("65%")
    expect(app.locator("#scope")).to_have_value("NGIT")


def test_recent_questions_can_be_repeated_and_cleared(app):
    ask(app)
    expect(app.locator(".answer-text")).to_be_visible()
    app.get_by_role("button", name="New question").click()
    expect(app.locator(".answer-text")).to_have_count(0)
    recent = app.get_by_role("region", name="Recent questions")
    recent.get_by_role("link", name=QUESTION).click()
    expect(app.locator(".answer-text")).to_be_visible()
    app.get_by_role("button", name="New question").click()
    recent.get_by_role("button", name="Clear list").click()
    expect(recent).to_be_hidden()


def test_empty_question_and_server_failure_are_explained(app):
    ask(app, "  ")
    expect(app.get_by_role("alert").filter(has_text="Enter a question")).to_be_visible()
    app.route("**/api/ask", lambda route: route.abort())
    ask(app)
    expect(app.locator("#result")).to_contain_text("could not be reached")
    app.unroute("**/api/ask")
    ask(app)  # the same question can be retried
    expect(app.locator(".answer-text")).to_be_visible()


def test_a_newer_question_replaces_a_slow_one(app):
    app.evaluate("""() => { const real = fetch; let first = true;
        window.fetch = async (path, options) => { const slow = String(path).includes('/api/ask') && first; if (slow) first = false;
            const response = await real(path, options); if (slow) await new Promise((r) => setTimeout(r, 700)); return response; }; }""")
    ask(app)
    app.evaluate("location.hash = '#ask?q=Which+department+owns+the+Novalux+asteroid+laboratory%3F'")
    expect(app.get_by_role("heading", name="The records do not answer this")).to_be_visible()
    app.wait_for_timeout(1000)
    expect(app.get_by_role("heading", name="The records do not answer this")).to_be_visible()


def test_keyboard_shortcuts_and_skip_link(app):
    app.goto(re.sub("#.*", "", app.url) + "#corpus")
    expect(app.get_by_role("heading", name="Corpus")).to_be_visible()
    app.locator(".skip").focus()
    app.keyboard.press("Enter")
    expect(app.locator("#main")).to_be_focused()
    expect(app.get_by_role("heading", name="Corpus")).to_be_visible()  # skipping must not change the view
    app.keyboard.press("/")
    expect(app.get_by_label("Ask a question about the records")).to_be_focused()
