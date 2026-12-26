const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const source = fs.readFileSync("frontend/app.js", "utf8");
const handlers = source.slice(source.indexOf('document.getElementById("addYoutube").addEventListener'),
  source.indexOf('document.getElementById("refreshSummary").addEventListener'));

function setup() {
  const nodes = {};
  for (const id of ["addYoutube", "youtubeInput", "youtubeBox", "youtubeTranscript", "youtubeNoTranscript", "websiteInput", "websiteBox",
                    "scrapeWebsite", "crawlWebsite", "sourceList", "youtubeExtractionStatus"]) {
    const classes = new Set();
    nodes[id] = {
      value: "https://example.com/test", disabled: false, attributes: {},
      classList: { add: (name) => classes.add(name), remove: (name) => classes.delete(name),
                   contains: (name) => classes.has(name) },
      addEventListener(name, callback) { this[name] = callback; },
      setAttribute(name, value) { this.attributes[name] = value; },
      focus() {}, prepend() {}, reportValidity() { return true; },
    };
  }
  nodes.youtubeInput.value = "https://www.youtube.com/watch?v=example";
  nodes.youtubeTranscript.checked = true;
  let resolve, reject, reloads = 0;
  const requests = [];
  const extractions = [];
  const toasts = [];
  const pending = new Promise((success, failure) => { resolve = success; reject = failure; });
  const context = vm.createContext({
    document: { getElementById: (id) => nodes[id], createElement: () => ({}) },
    FormData, notebookId: "test", showToast: (message) => toasts.push(message),
    loadNotebook: async () => { reloads++; },
    apiRequest: (path, options) => { requests.push({ path, options }); return pending; },
    extractWithProgress: async (sourceId, status) => { extractions.push({ sourceId, status }); },
  });
  vm.runInContext(handlers, context);
  return { nodes, context, resolve, reject, requests, extractions, toasts, reloads: () => reloads };
}

(async () => {
  for (const kind of ["youtube", "scrape", "crawl"]) {
    for (const fail of [false, true]) {
      const fixture = setup();
      const { nodes, context } = fixture;
      const youtube = kind === "youtube";
      const button = nodes[youtube ? "addYoutube" : kind === "scrape" ? "scrapeWebsite" : "crawlWebsite"];
      const box = nodes[youtube ? "youtubeBox" : "websiteBox"];
      const input = nodes[youtube ? "youtubeInput" : "websiteInput"];
      if (youtube && fail) nodes.youtubeTranscript.checked = false;
      const run = () => youtube ? button.click({ currentTarget: button })
        : context.ingestWebsite(kind === "scrape" ? "/ingest/scrape" : "/ingest/website", button);
      const task = run();
      assert.equal(box.classList.contains("loading"), true);
      assert.equal(button.classList.contains("loading"), true);
      assert.equal(box.attributes["aria-busy"], "true");
      assert.equal(button.disabled, true);
      assert.equal(input.disabled, true);
      await run();
      assert.equal(fixture.requests.length, 1, "Duplicate ingestion must not start");
      if (youtube) {
        const { path, options } = fixture.requests[0];
        assert.equal(path, "/sources/prepared/youtube");
        assert.equal(options.method, "POST");
        assert.equal(options.body.get("url"), input.value);
        assert.equal(options.body.get("notebook_id"), "test");
        assert.equal(options.body.get("transcript"), String(!fail));
        assert.equal(nodes.youtubeTranscript.disabled, true);
        assert.equal(nodes.youtubeNoTranscript.disabled, true);
        assert.equal(nodes.youtubeExtractionStatus.hidden, false);
      }
      if (fail) fixture.reject(new Error("Test failure"));
      else fixture.resolve({ source_id: "test" });
      await task;
      assert.equal(box.classList.contains("loading"), false);
      assert.equal(button.classList.contains("loading"), false);
      assert.equal(box.attributes["aria-busy"], "false");
      assert.equal(button.disabled, false);
      assert.equal(input.disabled, false);
      if (youtube) {
        assert.equal(nodes.youtubeTranscript.disabled, false);
        assert.equal(nodes.youtubeNoTranscript.disabled, false);
        assert.equal(nodes.youtubeExtractionStatus.hidden, true);
        assert.equal(fixture.extractions.length, fail ? 0 : 1);
        assert.equal(fixture.reloads(), fail ? 0 : 1);
        assert.equal(input.value, fail ? "https://www.youtube.com/watch?v=example" : "");
        if (fail) {
          assert.match(fixture.toasts[0], /YouTube ingestion failed/);
        } else {
          assert.equal(fixture.extractions[0].sourceId, "test");
          assert.equal(fixture.extractions[0].status, nodes.youtubeExtractionStatus);
        }
      } else {
        assert.equal(nodes.scrapeWebsite.disabled, false);
        assert.equal(nodes.crawlWebsite.disabled, false);
      }
    }
  }
  console.log("YouTube, scrape, and crawl loading states pass for success, failure, and duplicate clicks");
})().catch((error) => { console.error(error); process.exitCode = 1; });
