import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { findPackageJSON } from "node:module";
import { tmpdir } from "node:os";
import { delimiter, dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export const root = new URL("../../", import.meta.url);
const manifest = JSON.parse(readFileSync(new URL("package.json", root), "utf8"));
const extensions = manifest.pi.extensions.filter((p) => p.endsWith("compaction.ts"))
  .map((p) => fileURLToPath(new URL(p, root)));

// Resolve the installed host and its own pi-ai, even in a worktree without node_modules.
const cli = process.env.PATH.split(delimiter).map((dir) => join(dir, "pi")).find(existsSync);
export const sdk = findPackageJSON("@earendil-works/pi-coding-agent", cli ? realpathSync(cli) : import.meta.url);

function loadPackage(manifest) {
  const { main } = JSON.parse(readFileSync(manifest, "utf8"));
  return import(pathToFileURL(join(dirname(manifest), main)));
}

export async function offlineSession(t, provider, beforeCompact = () => {}, options = {}) {
  const home = mkdtempSync(join(tmpdir(), "pi-idle-compaction-"));
  const agentDir = join(home, ".pi/agent");
  const env = { HOME: home, PI_CODING_AGENT_DIR: agentDir, PI_OFFLINE: "1" };
  for (const [name, value] of Object.entries(env)) {
    const before = process.env[name];
    process.env[name] = value;
    t.after(() => {
      if (before === undefined) delete process.env[name];
      else process.env[name] = before;
    });
  }
  t.after(() => rmSync(home, { recursive: true, force: true }));
  const network = t.mock.method(globalThis, "fetch", () => { throw new Error("Unexpected network request"); });
  t.after(() => assert.equal(network.mock.callCount(), 0));
  const {
    createAgentSession, DefaultResourceLoader, ModelRuntime, SessionManager, SettingsManager, VERSION,
  } = await loadPackage(sdk);
  const {
    fauxAssistantMessage, fauxProvider, InMemoryCredentialStore,
  } = await loadPackage(findPackageJSON("@earendil-works/pi-ai", sdk));
  t.diagnostic(`pi ${VERSION}, offline`);

  const id = options.model?.id ?? "gpt-6.3-astra";
  const faux = fauxProvider({ provider, models: [
    { id, contextWindow: 272_000, reasoning: true, ...options.model }, ...(options.peers ?? []),
  ] });
  faux.getModel().headers = { "X-Local": "override" };
  // Exercise request-time routing without loading credentials from disk.
  faux.provider.auth.apiKey.resolve = async () => ({
    auth: { apiKey: "offline", headers: { "X-Route": "fixture" }, baseUrl: "https://offline.invalid" },
  });
  const modelRuntime = await ModelRuntime.create({
    credentials: new InMemoryCredentialStore(), modelsPath: null, refreshOnCreate: false,
  });
  modelRuntime.registerNativeProvider(faux.provider);
  const background = {};
  for (const [name, models] of Object.entries(options.providers ?? {})) {
    const side = fauxProvider({ provider: name, models });
    modelRuntime.registerNativeProvider(side.provider);
    background[name] = side;
  }
  if (options.providers) await modelRuntime.refresh({ allowNetwork: false });
  const configure = (value, dir = agentDir) => {
    mkdirSync(dir, { recursive: true });
    writeFileSync(join(dir, "astra-compaction.json"), JSON.stringify(value));
  };
  if (options.config) configure(options.config);
  if (options.project) configure(options.project, join(home, ".pi"));
  const settingsManager = SettingsManager.inMemory({
    compaction: { enabled: options.enabled ?? true, modelOverrides: { [`${provider}/${id}`]: { reserveTokens: options.reserve ?? 27_200 } } },
    cacheWarming: "off", retry: { enabled: !!options.retry, maxRetries: 1, baseDelayMs: 1,
      provider: { timeoutMs: 1234, maxRetries: 2, maxRetryDelayMs: 3456 } },
    websocketConnectTimeoutMs: 2345,
  });
  const resourceLoader = new DefaultResourceLoader({
    cwd: home, agentDir, settingsManager,
    noExtensions: true, noSkills: true, noPromptTemplates: true, noThemes: true, noContextFiles: true,
    additionalExtensionPaths: extensions,
    extensionFactories: [(pi) => {
      pi.on("session_before_compact", beforeCompact);
      options.setup?.(pi);
    }],
    // Exercise an earlier extension filtering the preparation before Basic sees it.
    extensionsOverride: (base) => ({ ...base, extensions: [...base.extensions].sort((a, b) =>
      Number(extensions.includes(a.path)) - Number(extensions.includes(b.path))) }),
  });
  await resourceLoader.reload();
  assert.deepEqual(resourceLoader.getExtensions().errors, []);
  const { session } = await createAgentSession({
    cwd: home, agentDir, settingsManager, resourceLoader, modelRuntime, model: faux.getModel(), thinkingLevel: "high",
    sessionManager: SessionManager.create(home, join(home, "sessions")), noTools: true,
  });
  t.after(async () => {
    try { await session.extensionRunner.emit({ type: "session_shutdown", reason: "quit" }); }
    finally { session.dispose(); }
  });
  if (!options.retry) t.mock.timers.enable({ apis: ["setTimeout"] });
  const errors = [];
  await session.bindExtensions({ onError: (error) => errors.push(error) });
  t.after(() => assert.deepEqual(errors, []));
  const branch = () => session.sessionManager.getBranch();
  const summaries = () => branch().filter((entry) => entry.type === "compaction");
  return { session, faux, reply: fauxAssistantMessage, branch, summaries, background, configure };
}
