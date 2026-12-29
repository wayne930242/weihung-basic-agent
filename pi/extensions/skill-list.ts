import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

// A File header gives either a shared template or the exact location (aliases and standalone markdown).
function fileHeader(path: string, name: string): string {
  for (const sep of ["/", "\\"]) {
    const tail = `${sep}${name}${sep}SKILL.md`;
    if (path.endsWith(tail)) return `${path.slice(0, -tail.length)}${sep}{name}${sep}SKILL.md`;
  }
  return path;
}

function unquote(text: string): string {
  return text.replaceAll("&apos;", "'").replaceAll("&quot;", '"');
}

function compact(section: string): string {
  const header = /^<skills>\n[^<]+\n<available_skills>\n/.exec(section)?.[0];
  const end = "</available_skills>\n</skills>";
  if (!header || !section.endsWith(end)) return section;

  // Consume every row at its exact position. If pi changes even one, send the original list intact.
  const row = /  <skill>\n    <name>([^<:\r\n]+)<\/name>\n    <description>([^<]*)<\/description>\n    <location>([^<\r\n]+)<\/location>\n  <\/skill>\n/y;
  row.lastIndex = header.length;
  const lines = ["Each File applies to the skills below it until the next File. Replace {name} with the skill name."];
  let previous: string | undefined;
  while (row.lastIndex < section.length - end.length) {
    const match = row.exec(section);
    if (!match) return section;
    const [, name, description, location] = match;
    if (location.includes("{name}") || /&(?:lt|gt);/.test(location)) return section;
    const file = fileHeader(unquote(location).replaceAll("&amp;", "&"), name);
    if (file !== previous) lines.push(`File: ${file}`);
    previous = file;
    lines.push(`- ${name}: ${unquote(description).replace(/\r\n?|\n/g, " ")}`);
  }
  return previous ? header + lines.join("\n") + "\n" + end : section;
}

export default function skillList(pi: ExtensionAPI, env: NodeJS.ProcessEnv = process.env): void {
  if (env.PI_COMPACT_SKILLS === "0") return;
  // Project only the request, after layer discovery and child-tools filtering. The transcript and
  // ctx.getSystemPrompt() keep pi's XML for pi-evals and straw-boss; no forced prompt or extra patch.
  pi.on("context_with_system", ({ messages }) => ({
    messages: messages.map(message => {
      if (message.role !== "system" || !message.sections?.skills) return message;
      const skills = compact(message.sections.skills);
      return skills === message.sections.skills ? message : { ...message, sections: { ...message.sections, skills } };
    }),
  }));
}
