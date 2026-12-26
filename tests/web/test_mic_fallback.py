"""Ask microphone in a real headless browser, with a fake SpeechRecognition.

Needs Playwright plus a Chromium browser (Chrome, Edge or Playwright's own); skipped without them.
"""
from __future__ import annotations

import functools
import http.server
import json
import threading
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

WEB = Path(__file__).resolve().parents[2] / "web"
NOTE = "Voice needs Chrome or Edge, or Granite Speech installed"
SPOKEN = "buy headphones under 3000"

FAKE_SPEECH = """
window.__starts = [];
window.webkitSpeechRecognition = window.SpeechRecognition = function () {
  var rec = this;
  rec.start = function () {
    window.__starts.push(rec.lang);
    if (window.__hold) { window.__rec = rec; return; }
    setTimeout(function () {
      if (window.__speechError) rec.onerror({ error: window.__speechError });
      else if (!window.__silent) rec.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: %s }], { isFinal: true })] });
      rec.onend();
    }, 20);
  };
  rec.stop = function () { window.__stops = (window.__stops || 0) + 1; rec.onend(); };
};
""" % json.dumps(SPOKEN)
NO_SPEECH = "delete window.SpeechRecognition; delete window.webkitSpeechRecognition;" \
            "window.SpeechRecognition = window.webkitSpeechRecognition = undefined;"
BRAVE = FAKE_SPEECH + "navigator.brave = { isBrave: function () { return Promise.resolve(true); } };"


class _Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def base_url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Handler, directory=str(WEB)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        args = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"]
        for channel in ("chrome", "msedge", None):
            try:
                instance = p.chromium.launch(channel=channel, args=args)
                break
            except sync_api.Error:
                continue
        else:
            pytest.skip("no Chromium browser installed")
        yield instance
        instance.close()


@pytest.fixture
def ask(browser, base_url):
    """ask(granite=..., speech=...) opens the Ask screen. granite: True, False, "error" or "hang"."""
    contexts = []

    def open_page(granite=False, speech=FAKE_SPEECH, transcribe=None):
        context = browser.new_context(permissions=["microphone"])
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.js_errors = []
        page.on("pageerror", lambda exc: page.js_errors.append(str(exc)))
        page.add_init_script(speech + "sessionStorage.setItem('dwarapala_demo_pin', '1234');")
        reply = {
            "hang": "new Promise(function () {})",
            "error": "Promise.reject(new Error('offline'))",
        }.get(granite, "Promise.resolve({ status: 200, data: { configured: %s } })" % json.dumps(granite is True))
        mock = (WEB / "mock.js").read_text(encoding="utf-8") + """
          (function () { var real = window.DWARAPALA_MOCK.request;
            window.DWARAPALA_MOCK.request = function (method, path) {
              return path === "/demo/speech" ? %s : real.apply(window.DWARAPALA_MOCK, arguments); }; })();""" % reply
        page.route("**/mock.js", lambda route: route.fulfill(body=mock, content_type="text/javascript; charset=utf-8"))
        if transcribe:
            page.route("**/demo/speech/transcribe*", lambda route: route.fulfill(
                status=transcribe[0], content_type="application/json", body=json.dumps(transcribe[1])))
        page.goto(base_url + "/index.html?mock=1#ask")
        return page

    yield open_page
    for context in contexts:
        context.close()


def wait_text(page, selector, text):
    sync_api.expect(page.locator(selector)).to_contain_text(text)


@pytest.mark.parametrize("granite", [False, "error", "hang"])
def test_one_click_uses_browser_speech_without_granite(ask, granite):
    page = ask(granite=granite)
    page.click("#ask-mic-btn")
    sync_api.expect(page.locator("#ask-input")).to_have_value(SPOKEN)
    assert page.evaluate("window.__starts") == ["en-IN"]
    assert not page.is_visible("#ask-browser-mic")  # no second button to find
    assert not page.is_visible("#ask-mic-note")
    assert page.js_errors == []


def test_kannada_uses_browser_speech_in_one_click_even_with_granite(ask):
    page = ask(granite=True)
    wait_text(page, "#ask-voice-hint", "Granite Speech")
    page.select_option("#ask-voice-lang", "kn")
    page.click("#ask-mic-btn")
    sync_api.expect(page.locator("#ask-input")).to_have_value(SPOKEN)
    assert page.evaluate("window.__starts") == ["kn-IN"]


def record_with_granite(page):
    wait_text(page, "#ask-voice-hint", "Granite Speech")
    page.click("#ask-mic-btn")
    wait_text(page, "#ask-mic-btn", "Stop recording")
    page.wait_for_timeout(700)
    page.click("#ask-mic-btn")


def test_granite_is_first_choice_when_it_works(ask):
    page = ask(granite=True, transcribe=(200, {"text": "granite heard this"}))
    record_with_granite(page)
    sync_api.expect(page.locator("#ask-input")).to_have_value("granite heard this")
    assert page.evaluate("window.__starts") == []


@pytest.mark.parametrize("status", [429, 502, 503])
def test_granite_failure_continues_with_browser_speech(ask, status):
    page = ask(granite=True, transcribe=(status, {"detail": "Granite Speech failed"}))
    record_with_granite(page)
    sync_api.expect(page.locator("#ask-input")).to_have_value(SPOKEN)
    assert page.evaluate("window.__starts") == ["en-IN"]


@pytest.mark.parametrize("speech", [NO_SPEECH, BRAVE], ids=["firefox", "brave"])
def test_note_next_to_the_button_when_no_voice_engine(ask, speech):
    page = ask(granite=False, speech=speech)
    sync_api.expect(page.locator("#ask-mic-note")).to_have_text(NOTE)
    assert page.is_disabled("#ask-mic-btn")
    assert page.evaluate("document.getElementById('ask-mic-btn').nextElementSibling.id") == "ask-mic-note"


def test_granite_works_without_browser_speech(ask):
    page = ask(granite=True, speech=NO_SPEECH, transcribe=(200, {"text": "granite heard this"}))
    record_with_granite(page)
    sync_api.expect(page.locator("#ask-input")).to_have_value("granite heard this")
    assert not page.is_visible("#ask-mic-note")


def test_blocked_speech_service_shows_the_note(ask):
    page = ask(speech=FAKE_SPEECH + "window.__speechError = 'service-not-allowed';")
    page.click("#ask-mic-btn")
    sync_api.expect(page.locator("#ask-mic-note")).to_have_text(NOTE)


def test_second_click_stops_listening(ask):
    page = ask(speech=FAKE_SPEECH + "window.__hold = true;")
    page.click("#ask-mic-btn")
    wait_text(page, "#ask-voice-hint", "Listening")
    page.click("#ask-mic-btn")
    assert page.evaluate("[window.__starts.length, window.__stops]") == [1, 1]
    sync_api.expect(page.locator("#ask-voice-hint")).not_to_contain_text("Listening")
