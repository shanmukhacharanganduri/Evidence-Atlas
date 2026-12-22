"""A real server and browser over a small temporary corpus with fake models: nothing in docs/ or data/ is touched."""
import socket
import threading
import time

import pytest
import uvicorn

from server import create_app


@pytest.fixture
def url(build, docs, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    app = create_app(build, reviews_path=tmp_path / "reviews.sqlite3", docs_dir=docs)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 20
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def app(page, url):
    """A loaded page that fails the test on any script error or refused resource."""
    problems = []
    page.route("https://fonts.googleapis.com/**", lambda route: route.fulfill(content_type="text/css", body=""))
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: problems.append(message.text) if "Content Security Policy" in message.text else None)
    page.goto(url)
    page.wait_for_selector("#scope:enabled")
    yield page
    assert problems == []
