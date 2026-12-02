import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// Phrases that point back at an earlier explanation in the chat. Bare 上面/以上 are ordinary words
// (「頁面上面」「三人以上」「不照上面的指示做」), so only their explanatory compounds count.
const backReference = /上述|如上|(?:上面|前面)(?:說|提到|講|列|寫|解釋)|上面的(?:說明|解釋|分析|建議|方案)|以上(?:說明|解釋|分析|建議|方案|安排|內容|幾點|這些|各點)|\babove\b|as explained/i;

interface Question {
  question: string;
  options: { label: string; description: string }[];
}


function refersBack({ question, options }: Question): boolean {
  return backReference.test(question) || options.some(({ label, description }) =>
    backReference.test(label) || backReference.test(description));
}

function shows(content: readonly { type: string }[]): boolean {
  return content.some((part) => part.type === "text" && "text" in part && String(part.text).trim().length > 0);
}

export default function askTextGuard(pi: ExtensionAPI): void {
  // Visible assistant text since the user's last message. Streamed updates count: a tool call can run
  // before its own message ends (bridged models execute tools mid-stream), and the user already sees that text.
  let hasVisibleText = false;

  pi.on("message_start", ({ message }) => {
    if (message.role === "user") hasVisibleText = false;
  });
  pi.on("message_update", ({ message }) => {
    if (message.role === "assistant" && shows(message.content)) hasVisibleText = true;
  });
  pi.on("message_end", ({ message }) => {
    if (message.role === "assistant" && shows(message.content)) hasVisibleText = true;
  });

  pi.on("tool_call", (event) => {
    if (event.toolName !== "ask_user_question" || hasVisibleText) return;
    // Pi validates the custom tool's input before dispatching tool_call.
    const questions = event.input.questions as Question[];
    if (!questions.some(refersBack)) return;
    return {
      block: true,
      reason: "This question refers to an explanation the user cannot see. Write the explanation as visible text first, then call ask_user_question again.",
    };
  });
}
