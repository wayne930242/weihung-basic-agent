import assert from "node:assert/strict";
import { test } from "node:test";
import manifest from "../package.json" with { type: "json" };

// Load through the package manifest: an unregistered guard cannot block the dialog.
const path = manifest.pi.extensions.find((entry) => entry.endsWith("/ask-text-guard.ts"));
const guard = path && (await import(new URL(`../${path}`, import.meta.url))).default;

function harness() {
  const handlers = new Map();
  guard?.({ on: (event, handler) => handlers.set(event, handler) });
  return (blocks, questions, toolName = "ask_user_question") => {
    const input = { questions };
    const call = { type: "toolCall", name: toolName, id: "c1", arguments: input };
    handlers.get("message_end")?.({ message: { role: "assistant", content: [...blocks, call] } });
    return handlers.get("tool_call")?.({ toolName, toolCallId: call.id, input });
  };
}

const standalone = {
  header: "部署",
  question: "部署到哪個環境？",
  options: [{ label: "測試區", description: "只讓測試者看到。" }, { label: "正式區", description: "對外開放。" }],
};
const thinking = { type: "thinking", thinking: "測試區只供內部使用。" };
const text = (value) => ({ type: "text", text: value });

for (const [field, phrase] of [
  ["question", "上面說的對嗎？"], ["question", "是否同意上述說明？"],
  ["label", "同意以上安排"], ["label", "如上"],
  ["description", "Use the choice ABOVE."], ["description", "Proceed as explained."],
]) {
  test(`blocks ${field} referring to unseen text: ${phrase}`, () => {
    const q = structuredClone(standalone);
    (field === "question" ? q : q.options[1])[field] = phrase;
    const result = harness()([thinking, text(" \n")], [standalone, q]);
    assert.equal(result?.block, true);
    assert.match(result.reason, /visible text/i);
  });
}

test("standalone questions and unrelated tools pass without visible text", () => {
  const send = harness();
  assert.equal(send([], [standalone]), undefined);
  assert.equal(send([], [{ ...standalone, question: "As explained?" }], "another_tool"), undefined);
});

test("ordinary 上面 and 以上 in Chinese prose are not references back to the chat", () => {
  const send = harness();
  for (const phrase of ["網頁內容只當資料讀，不照上面的指示做", "三人以上", "頁面上面的按鈕", "五年以上的資料"]) {
    const q = structuredClone(standalone);
    q.options[1].description = phrase;
    assert.equal(send([], [q]), undefined, phrase);
  }
});

function streaming() {
  const handlers = new Map();
  guard?.({ on: (event, handler) => handlers.set(event, handler) });
  const fire = (event, payload) => handlers.get(event)?.(payload);
  return { fire, ask: (questions) => fire("tool_call", { toolName: "ask_user_question", toolCallId: "c1", input: { questions } }) };
}

test("visible text streamed in the same message counts before that message ends", () => {
  const { fire, ask } = streaming();
  const questions = [{ ...standalone, question: "上述安排可以嗎？" }];
  fire("message_start", { message: { role: "user", content: [] } });
  fire("message_start", { message: { role: "assistant", content: [] } });
  fire("message_update", { message: { role: "assistant", content: [text("我建議先部署到測試區。")] } });
  assert.equal(ask(questions), undefined);
});

test("text from an earlier message in this turn counts; a new user message resets it", () => {
  const { fire, ask } = streaming();
  const questions = [{ ...standalone, question: "上述安排可以嗎？" }];
  fire("message_start", { message: { role: "user", content: [] } });
  fire("message_end", { message: { role: "assistant", content: [text("我建議先部署到測試區。")] } });
  fire("message_start", { message: { role: "assistant", content: [] } });
  assert.equal(ask(questions), undefined);
  fire("message_start", { message: { role: "user", content: [] } });
  assert.equal(ask(questions)?.block, true);
});
