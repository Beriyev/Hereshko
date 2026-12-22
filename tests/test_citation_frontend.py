"""Browser checks for inline citations and source previews with fixture data."""

import asyncio
import json
from base64 import b64decode
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import async_playwright, expect

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
SOURCE_ID = "a" * 32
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
                        {"marker": 2, "source_name": "Video", "source_type": "youtube", "timestamp_seconds": 0, "source_url": "https://example.com/watch", "content": "Video excerpt"},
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
                elif url.path.endswith("/sources"):
                    await route.fulfill(json={"sources": []})
                elif url.path.endswith("/summary"):
                    await route.fulfill(json={"title": "Notes", "summary": "Notes", "source_count": 0, "updated_at": "2026-10-12T00:00:00Z"})
                else:
                    await route.fulfill(json={"notebook_id": "test", "title": "Notes", "source_count": 0})
            else:
                await route.abort()

        await page.route("**/*", respond)
        await page.goto("http://citations.test/index.html?notebook_id=test")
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
        await page.locator("#chatInput").fill("Question")
        async with page.expect_request(lambda request: request.url.endswith("/chat/l1")) as sent:
            await page.locator("#chatForm").evaluate("form => form.requestSubmit()")
        assert (await sent.value).post_data_json["web"] is True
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
        await expect(page.locator("#sourcePreviewMetadata")).to_contain_text("Timestamp 0:00")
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
        await expect(page.locator(".chat-row.assistant .message-bubble")).to_have_text("Direct answer")
        assert not requested_placeholders, requested_placeholders
        assert not errors, errors
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
    print("Inline citation and source preview browser checks passed")
