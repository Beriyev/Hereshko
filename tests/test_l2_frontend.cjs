const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.textContent = "";
    this.style = { setProperty() {} };
    this.classList = { add() {}, remove() {} };
  }
  append(...children) { this.children.push(...children); }
  appendChild(child) { this.children.push(child); }
  prepend(child) { this.children.unshift(child); }
  setAttribute() {}
}

const source = fs.readFileSync("frontend/app.js", "utf8");
const functions = source.slice(source.indexOf("function createL2Panel("), source.indexOf("async function submitPrompt("));
const context = vm.createContext({
  document: { createElement: (tag) => new Element(tag) },
  scrollToLatest() {},
  TextDecoder,
  apiBaseUrl: "http://test",
});
vm.runInContext(functions, context);

async function panelTest() {
  const row = new Element("div");
  const panel = context.createL2Panel(row);
  await panel.update({ type: "planned", questions: ["First topic", "Second topic", "Third topic"] });
  const research = row.children[0];
  const [first, second, third] = research.children[1].children;
  await panel.update({ type: "retrieving", index: 0 });
  assert.equal(first.children[1].textContent, "Searching…");
  assert.equal(second.children[1].textContent, "Waiting");
  await panel.update({ type: "retrieved", index: 0, chunk_count: 3 });
  await panel.update({ type: "retrieved", index: 1, chunk_count: 0 });
  panel.fail("Search interrupted");
  assert.equal(first.children[1].textContent, "Matches found");
  assert.equal(second.children[1].textContent, "No matches");
  assert.equal(third.children[1].textContent, "Not completed");
  await panel.update({ type: "synthesizing" });
  assert.match(research.children[0].textContent, /Preparing final answer/);
  await panel.update({ type: "done" });
  assert.equal(research.open, false);
}

async function streamTest(mode, events) {
  const bytes = new TextEncoder().encode(events.map((event) => JSON.stringify(event)).join("\n") + "\n");
  let offset = 0;
  const received = [];
  const deltas = [];
  const reasoning = [];
  context.fetch = async (url) => {
    assert.equal(url, `http://test/chat/${mode}`);
    return new Response(new ReadableStream({
      pull(controller) {
        if (offset === bytes.length) controller.close();
        else controller.enqueue(bytes.slice(offset, ++offset));
      },
    }));
  };
  const panel = mode === "l2" ? { update: (event) => received.push(event.type) } : null;
  const result = await context.requestChatStream({ mode }, panel, (text) => {
    assert.ok(!received.includes("done"), "Text should arrive before the final event");
    deltas.push(text);
  }, (text) => {
    assert.deepEqual(deltas, [], "Thinking should be delivered before the answer in this stream");
    reasoning.push(text);
  });
  return { result, received, deltas, reasoning };
}

async function previewTest() {
  const frames = [];
  const writes = [];
  const motion = { matches: false };
  context.window = { matchMedia: () => motion };
  context.wait = () => new Promise((resolve) => frames.push(resolve));
  const preview = context.createChatPreview((text) => writes.push(text));
  const text = "😊 café arrives in one chunk.";
  preview.append(text);
  assert.ok(writes[0].startsWith("😊"));
  assert.ok(writes[0].length < text.length, "A large chunk should begin appearing immediately");
  const finished = preview.finish();
  while (frames.length) {
    frames.shift()();
    await new Promise(setImmediate);
  }
  await finished;
  assert.ok(writes.length > 1 && writes.length <= 6);
  assert.equal(writes.join(""), text);

  preview.append("More text that should be cleared.");
  const partial = writes.join("");
  preview.clear();
  frames.shift()();
  await preview.finish();
  assert.equal(writes.join(""), partial);

  motion.matches = true;
  preview.append(text);
  assert.equal(writes.at(-1), text);
  assert.equal(frames.length, 0);
}

(async () => {
  await panelTest();
  await previewTest();
  const final = { answer: "Final café answer [1]", sources: [{ marker: 1 }], images: {} };
  for (const mode of ["l1", "l2"]) {
    const { result, received, deltas, reasoning } = await streamTest(mode, [
      { type: "reasoning_delta", text: "$x" },
      { type: "reasoning_delta", text: "^2$" },
      ...(mode === "l2" ? [{ type: "planned", questions: ["Unicode café?"] }] : []),
      { type: "delta", text: "café " },
      { type: "delta", text: "answer" },
      { type: "done", response: final },
    ]);
    assert.deepEqual(JSON.parse(JSON.stringify(result)), final);
    assert.deepEqual(reasoning, ["$x", "^2$"]);
    assert.deepEqual(deltas, ["café ", "answer"]);
    assert.deepEqual(received, mode === "l2" ? ["planned", "done"] : []);
    await assert.rejects(streamTest(mode, [{ type: "error", message: "Test failure" }]), /Test failure/);
    await assert.rejects(streamTest(mode, [{ type: "planning" }]), /ended before the final answer/);
  }
  console.log("L1 and L2 streaming, fragmented UTF-8, final responses, progress, and errors passed");
})().catch((error) => { console.error(error); process.exitCode = 1; });
