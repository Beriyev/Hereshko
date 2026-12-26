"""Browser checks for inline citations and source previews with fixture data."""

import asyncio
import json
import re
from base64 import b64decode
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
SOURCE_ID = "a" * 32
OTHER_SOURCE_ID = "b" * 32
BLOCK_ID = "550e8400-e29b-41d4-a716-446655440000"
IMAGE_PATH = f"/sources/prepared/{SOURCE_ID}/images/{BLOCK_ID}"
DESCRIPTION_PATH = f"/chat/images/{SOURCE_ID}/{BLOCK_ID}"
PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")


async def main():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        requested_images = set()
        requested_placeholders = []
        description_available = True
        saved_session = {"session_id": "review", "name": "Review"}
        saved_messages = []
        removed_sessions = set()
        removed_sources = set()

        async def respond(route):
            url = urlparse(route.request.url)
            if "HERESHKOIMAGE" in url.path:
                requested_placeholders.append(url.path)
            if url.hostname == "citations.test":
                path = FRONTEND / url.path.lstrip("/")
                await route.fulfill(path=str(path)) if path.is_file() else await route.fulfill(status=404)
            elif url.hostname == "localhost":
                if url.path.endswith("/chat/l0"):
                    await route.fulfill(content_type="application/x-ndjson", body=json.dumps({
                        "type": "done", "response": {"answer": "Direct answer", "sources": []},
                    }) + "\n")
                elif url.path.endswith("/chat/l1"):
                    answer = (
                        f"A fact ||[1]|| |image|{SOURCE_ID}:{BLOCK_ID}|/image| and another ||[2]||.\n\n"
                        f"|image|{'b' * 32}:{BLOCK_ID}|/image|"
                        f"|image|{SOURCE_ID}:550e8400-e29b-41d4-a716-446655440001|/image|"
                    )
                    response = {"answer": answer, "images": {BLOCK_ID: SOURCE_ID}, "sources": [
                        {"marker": 1, "source_name": "Paper", "source_type": "pdf", "locations": [{"page_number": 3}, {"page_number": 4}], "content": "Paper excerpt"},
                        {
                            "marker": 2, "source_name": "Video", "source_type": "youtube",
                            "timestamp_seconds": 0, "locations": [
                                {"timestamp_seconds": 65.5}, {"timestamp_seconds": 3661},
                            ],
                            "source_url": "https://example.com/watch", "content": "Video excerpt",
                        },
                    ]}
                    await route.fulfill(content_type="application/x-ndjson", body="\n".join([
                        json.dumps({"type": "delta", "text": answer}),
                        json.dumps({"type": "done", "response": response}),
                        "",
                    ]))
                elif url.path == DESCRIPTION_PATH:
                    if description_available:
                        await route.fulfill(json={"description": "A diagram with two labeled branches.", "image": IMAGE_PATH})
                    else:
                        await route.fulfill(status=404, json={"detail": "Description not found."})
                elif "/images/" in url.path:
                    requested_images.add(url.path)
                    await route.fulfill(status=200, content_type="image/png", body=PNG)
                elif url.path.endswith("/sessions"):
                    if route.request.method == "POST":
                        assert route.request.post_data_json == {
                            "name": "New review", "source_ids": [SOURCE_ID, OTHER_SOURCE_ID],
                        }
                        saved_session["name"] = "New review"
                        await route.fulfill(status=201, json=saved_session)
                    else:
                        sessions = [
                            saved_session,
                            {"session_id": "notes", "name": "Notes"},
                            {"session_id": "practice", "name": "Practice"},
                            {"session_id": "revision", "name": "Revision"},
                        ]
                        await route.fulfill(json={"sessions": [item for item in sessions if item["session_id"] not in removed_sessions]})
                elif url.path.endswith("/sessions/review"):
                    await route.fulfill(json={
                        **saved_session,
                        "source_ids": [source_id for source_id in (SOURCE_ID, OTHER_SOURCE_ID) if source_id not in removed_sources],
                        "messages": saved_messages,
                    })
                elif "/sessions/" in url.path and route.request.method == "DELETE":
                    removed_sessions.add(url.path.rsplit("/", 1)[-1])
                    await route.fulfill(json={"status": "deleted"})
                elif url.path.endswith("/sources"):
                    sources = [
                        {"document_id": SOURCE_ID, "title": "Paper", "source_type": "pdf", "metadata": {}},
                        {"document_id": OTHER_SOURCE_ID, "title": "Other source", "source_type": "txt", "metadata": {}},
                    ]
                    await route.fulfill(json={"sources": [source for source in sources if source["document_id"] not in removed_sources]})
                elif "/sources/" in url.path and route.request.method == "DELETE":
                    removed_sources.add(url.path.rsplit("/", 1)[-1])
                    await route.fulfill(json={"status": "deleted"})
                elif url.path.endswith("/summary"):
                    await route.fulfill(json={"title": "Notes", "summary": "Whole notebook overview", "source_count": 2, "updated_at": "2026-10-12T00:00:00Z"})
                else:
                    await route.fulfill(json={"notebook_id": "test", "title": "Notes", "source_count": 2})
            else:
                await route.abort()

        await page.route("**/*", respond)
        await page.goto("http://citations.test/index.html?notebook_id=test")
        await expect(page.locator("#summaryText")).to_have_text("Whole notebook overview")
        assert await page.locator(".summary-card").evaluate("""card => {
            const meta = card.querySelector(".summary-meta").getBoundingClientRect();
            const deep = card.querySelector("#deepSummaryButton").getBoundingClientRect();
            const refresh = card.querySelector("#refreshSummary").getBoundingClientRect();
            return deep.bottom <= meta.top && refresh.bottom <= meta.top && deep.left === meta.left
                && refresh.left > deep.right && refresh.top < deep.bottom;
        }""")
        await expect(page.get_by_role("link", name="Review")).to_be_visible()
        await expect(page.locator(".session-card")).to_have_count(4)
        assert await page.locator("#sessionLibrary").evaluate("""library => {
            const cards = [...library.querySelectorAll(".session-card")];
            const boxes = cards.map(card => card.getBoundingClientRect());
            const heading = library.querySelector("h2");
            const button = library.querySelector("#newSession");
            const font = getComputedStyle(heading).fontFamily;
            const textMiddle = element => {
                const range = document.createRange();
                range.selectNodeContents(element);
                const box = range.getBoundingClientRect();
                return box.top + box.height / 2;
            };
            return boxes.every(box => Math.abs(box.width - box.height) < 1)
                && boxes[0].top === boxes[1].top && boxes[1].top === boxes[2].top
                && boxes[3].top > boxes[2].top
                && Math.abs(textMiddle(heading) - textMiddle(button)) < 3
                && Math.abs(textMiddle(cards[0]) - (boxes[0].top + boxes[0].height / 2)) < 3
                && getComputedStyle(cards[0]).textAlign === "center"
                && button.getBoundingClientRect().width < library.clientWidth / 3
                && getComputedStyle(button).fontFamily === font
                && getComputedStyle(cards[0]).fontFamily === font;
        }""")
        await expect(page.locator("#chatForm")).to_be_hidden()
        await expect(page.locator("#uploadZone")).to_be_visible()
        await page.get_by_role("button", name="New session").click()
        session_dialog = page.get_by_role("dialog", name="New session")
        source_option = session_dialog.get_by_role("checkbox", name="Paper")
        await expect(source_option).to_have_class("source-inclusion")
        await expect(source_option).to_have_css("background-size", "100% 100%")
        await source_option.uncheck()
        await expect(source_option).to_have_css("background-size", "0% 100%")
        await source_option.check()
        cancel = await session_dialog.get_by_role("button", name="Cancel").bounding_box()
        create = await session_dialog.get_by_role("button", name="Create session").bounding_box()
        assert cancel["y"] == create["y"] and cancel["height"] == create["height"]
        assert abs(cancel["width"] - create["width"]) < 1
        await page.get_by_label("Session name").fill("New review")
        await page.get_by_role("button", name="Create session").click()
        await expect(page.locator("#activeSessionName")).to_have_text("New review")
        await expect(page.locator("#summaryText")).to_have_text("Whole notebook overview")
        await expect(page.locator("#uploadZone")).to_be_hidden()
        await expect(page.locator("#deleteAllSources")).to_be_hidden()
        await expect(page.locator(".source-menu")).to_have_count(0)
        await page.emulate_media(reduced_motion="no-preference")
        await page.evaluate("""() => {
            const fetchResponse = window.fetch.bind(window);
            window.fetch = async (url, options) => {
                const response = await fetchResponse(url, options);
                if (!url.endsWith("/chat/l1")) return response;
                const [delta, done] = (await response.text()).trimEnd().split("\\n");
                const encoder = new TextEncoder();
                return new Response(new ReadableStream({
                    start(controller) {
                        controller.enqueue(encoder.encode(delta + "\\n"));
                        window.finishChatFixture = () => {
                            controller.enqueue(encoder.encode(done + "\\n"));
                            controller.close();
                        };
                    },
                }));
            };
        }""")
        web = page.get_by_role("group", name="Web Search")
        web_yes = web.get_by_role("radio", name="Yes")
        web_no = web.get_by_role("radio", name="No")
        await expect(web_no).to_be_checked()
        await web_no.press("ArrowLeft")
        await expect(web_yes).to_be_checked()
        include_source = page.get_by_role("checkbox", name="Include Other source in chat")
        await expect(include_source).to_be_checked()
        await expect(include_source).to_have_css("background-image", re.compile("repeating-linear-gradient"))
        await expect(include_source).to_have_css("background-size", "100% 100%")
        await expect(include_source).to_have_css("transition-property", "background-size")
        await expect(include_source).to_have_css("border-radius", "4px")
        await include_source.uncheck()
        await expect(include_source).to_have_css("background-size", "0% 100%")
        await include_source.check()
        await include_source.uncheck()
        await page.locator("#chatInput").fill("Question")
        async with page.expect_request(lambda request: request.url.endswith("/chat/l1")) as sent:
            await page.locator("#chatForm").evaluate("form => form.requestSubmit()")
        assert (await sent.value).post_data_json["web"] is True
        assert (await sent.value).post_data_json["disabled_source_ids"] == [OTHER_SOURCE_ID]
        await expect(web_yes).to_be_disabled()
        bubble = page.locator(".chat-row.assistant .message-bubble")
        await expect(bubble).to_contain_text("A fact ||[1]||")
        await expect(bubble).to_have_css("animation-name", "chatSlideUp")
        await expect(bubble.locator(".citation-marker")).to_have_count(0)
        await page.emulate_media(reduced_motion="reduce")
        await expect(bubble).to_have_css("animation-name", "none")
        await page.evaluate("window.finishChatFixture()")
        await expect(web_yes).to_be_enabled()
        images = page.locator(".chat-row.assistant .chat-source-image")
        await expect(images).to_have_count(1)
        await expect(images).to_have_attribute("src", f"http://localhost:8000{IMAGE_PATH}")
        await page.wait_for_function("document.querySelector('.chat-source-image')?.naturalWidth === 1")
        assert await images.evaluate("""image => {
            for (let element = image; element; element = element.parentElement) {
                if (getComputedStyle(element).filter.includes('grayscale(')) return false;
            }
            return true;
        }""")
        assert await images.evaluate("""image => {
            const figure = image.getBoundingClientRect();
            const message = image.closest(".message-bubble").getBoundingClientRect();
            return Math.abs(figure.left + figure.width / 2 - message.left - message.width / 2) < 2;
        }"""), "Figures should be centered in the message"
        assert requested_images == {IMAGE_PATH}, requested_images
        await expect(page.locator(".chat-row.assistant .message-bubble")).not_to_contain_text("|image|")
        figure = page.get_by_role("button", name="Open source figure")
        await figure.press("Enter")
        dialog = page.get_by_role("dialog", name="Source figure")
        await expect(dialog).to_be_visible()
        await expect(dialog.locator("img")).to_have_attribute("src", f"http://localhost:8000{IMAGE_PATH}")
        await page.wait_for_function("document.getElementById('figureDialogImage').naturalWidth === 1")
        await expect(dialog.locator("#figureDescription")).to_have_text("A diagram with two labeled branches.")
        zoom = dialog.get_by_role("slider", name="Zoom", exact=False)
        await zoom.press("End")
        await expect(zoom).to_have_attribute("aria-valuetext", "400% of fit")
        await page.wait_for_function("""() => {
            const viewport = document.getElementById('figureViewport');
            return viewport.scrollWidth > viewport.clientWidth;
        }""", timeout=5000)
        await page.keyboard.press("Escape")
        await expect(dialog).to_be_hidden()
        description_available = False
        await figure.click()
        await expect(dialog.locator("#figureDescription")).to_have_text("Description unavailable.")
        await dialog.get_by_role("button", name="Close").click()
        await expect(dialog).to_be_hidden()
        buttons = page.locator(".chat-row.assistant .citation-marker")
        await expect(buttons).to_have_count(2)
        await buttons.first.click()
        await expect(page.locator("#sourcePreviewTitle")).to_have_text("Paper")
        await expect(page.locator("#sourcePreviewText")).to_have_text("Paper excerpt")
        await expect(page.locator("#sourcePreviewMetadata")).to_contain_text("Pages 3, 4")
        await page.locator("#closeSourcePreview").click()
        await buttons.nth(1).click()
        await expect(page.locator("#sourcePreviewMetadata")).to_contain_text("Timestamp 00:00")
        await expect(page.locator("#sourcePreviewMetadata")).to_contain_text("Timestamps 01:05, 61:01")
        await expect(page.locator("#sourcePreviewMetadata a")).to_have_attribute("href", "https://example.com/watch")
        await expect(page.locator(".answer-sources")).to_have_count(0)

        # Verify Markdown text, tables and code: only known citations outside code are buttons.
        await page.evaluate("""() => {
          window.marked = {setOptions() {}, parse() { return '<p>Text [7] [99] <code>[7]</code></p><table><tr><td>[7]</td></tr></table>'; }};
          window.DOMPurify = {sanitize: html => html};
          const target = document.createElement('div'); target.id = 'citation-test'; document.body.appendChild(target);
          renderFormattedText(target, '', [{marker: 7, source_name: 'Notes', source_type: 'docx', paragraph_index: 2, content: 'Paragraph excerpt'}]);
        }""")
        await expect(page.locator("#citation-test .citation-marker")).to_have_count(2)
        await expect(page.locator("#citation-test code")).to_have_text("[7]")
        await expect(page.locator("#citation-test")).to_contain_text("[99]")
        await page.locator("#citation-test .citation-marker").first.click()
        await expect(page.locator("#sourcePreviewMetadata")).to_have_text("DOCX · Paragraph 2")

        await page.set_viewport_size({"width": 390, "height": 844})
        await expect(web).to_be_in_viewport()
        await expect(page.locator("#sourcePreview")).to_be_visible()
        await page.evaluate("""() => showBottomPanel('Slides', 'Slide excerpt', {source_type: 'pptx', slide_number: 4})""")
        await expect(page.locator("#sourcePreviewMetadata")).to_have_text("PPTX · Slide 4")
        await page.evaluate("""() => showBottomPanel('Text', 'Plain excerpt')""")
        await expect(page.locator("#sourcePreviewMetadata")).to_be_hidden()
        await page.evaluate(r"""([sourceId, blockId]) => {
          window.marked.parse = markdown => {
            const placeholder = markdown.match(/HERESHKOIMAGE\d+TOKEN/)[0];
            return '<img src="' + placeholder + '" alt="Figure">';
          };
          const target = document.createElement('div');
          target.id = 'markdown-image-test';
          document.body.appendChild(target);
          renderFormattedText(target, '![Figure](|image|' + sourceId + ':' + blockId + '|/image|)', [], {[blockId]: sourceId});
        }""", [SOURCE_ID, BLOCK_ID])
        markdown_image = page.locator("#markdown-image-test .chat-source-image")
        await expect(markdown_image).to_have_attribute("src", f"http://localhost:8000{IMAGE_PATH}")
        await markdown_image.scroll_into_view_if_needed()
        await page.wait_for_function("document.querySelector('#markdown-image-test img')?.naturalWidth === 1")
        await page.reload()
        mode = page.locator("#modeButton")
        for label in ("L2", "L3", "L0"):
            await mode.click()
            await expect(mode).to_have_text(label)
        await web_no.check()
        await page.locator("#chatInput").fill("Direct question")
        async with page.expect_request(lambda request: request.url.endswith("/chat/l0")) as sent:
            await page.locator("#chatForm").evaluate("form => form.requestSubmit()")
        body = (await sent.value).post_data_json
        assert body["mode"] == "l0" and body["web"] is False
        assert body["session_id"] == "review"
        assert body["disabled_source_ids"] == [OTHER_SOURCE_ID]
        await expect(page.locator(".chat-row.assistant .message-bubble")).to_have_text("Direct answer")
        saved_messages.extend([
            {"role": "user", "content": "Direct question", "metadata": {}},
            {"role": "assistant", "content": "Direct answer", "metadata": {}},
        ])
        await page.reload()
        await expect(page.locator("#conversation .message-bubble")).to_have_text(["Direct question", "Direct answer"])
        await page.set_viewport_size({"width": 1440, "height": 900})
        await page.get_by_role("link", name="Back to sessions").click()
        await expect(page.get_by_role("link", name="New review")).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        await page.get_by_role("button", name="Delete session Revision").click()
        await expect(page.get_by_role("link", name="Revision", exact=True)).to_have_count(0)
        page.once("dialog", lambda dialog: dialog.accept())
        await page.get_by_role("button", name="Remove Other source").click()
        await expect(page.get_by_role("button", name="Remove Other source")).to_have_count(0)
        await page.get_by_role("link", name="New review").click()
        await expect(page.get_by_role("checkbox", name="Include Paper in chat")).to_be_visible()
        await expect(page.get_by_role("checkbox", name="Include Other source in chat")).to_have_count(0)
        await expect(page.locator("#conversation .message-bubble")).to_have_text(["Direct question", "Direct answer"])
        assert not requested_placeholders, requested_placeholders
        assert not errors, errors
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
    print("Inline citation and source preview browser checks passed")
