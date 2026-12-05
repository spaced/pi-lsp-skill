/**
 * lsp-autodiagnostics
 *
 * After every successful `edit`/`write` of a supported code file, runs the
 * LSP skill's `lsp_cli.py diagnostics <file>` and appends any errors/warnings
 * to the tool result. The model sees type errors in the same turn it made the
 * edit — no skill loading, no remembering to check.
 *
 * Behavior:
 * - Warm daemon: ~50-200 ms. Cold start pays the server boot cost (the same
 *   cost as using the skill manually).
 * - Hard 15 s cap per check: if the check is not done, the tool result is
 *   returned unmodified. This extension never blocks the agent.
 * - Silent when clean, and silent on any failure (missing server, unsupported
 *   file, timeout) — diagnostics are a bonus here, not a gate.
 * - Parallel edits of the same file share one in-flight check.
 */
import { spawn } from "node:child_process";
import * as path from "node:path";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const CHECK_TIMEOUT_MS = 15_000;

// Mirrors EXT_TO_LANGUAGE in the LSP skill's config.py
const SUPPORTED_EXTENSIONS = new Set([
	".ts", ".tsx", ".js", ".jsx", ".mts", ".mjs", ".cts", ".cjs",
	".rs", ".py", ".go", ".java",
	".c", ".h", ".cpp", ".cc", ".hpp", ".cs",
	".rb", ".kt", ".kts", ".scala", ".ex", ".exs", ".lua",
	".sh", ".bash", ".zsh", ".swift", ".zig",
	".json", ".html", ".htm", ".css", ".vue", ".php",
]);

const CLI = path.join(__dirname, "..", "skills", "lsp", "scripts", "lsp_cli.py");

export default function (pi: ExtensionAPI) {
	const inflight = new Map<string, Promise<string | null>>();

	/** Run diagnostics for a file; resolve null when there is nothing to report. */
	function runCheck(absPath: string, signal?: AbortSignal): Promise<string | null> {
		const existing = inflight.get(absPath);
		if (existing) return existing;

		const p = new Promise<string | null>((resolve) => {
			let child: ReturnType<typeof spawn>;
			try {
				child = spawn("python3", [CLI, "diagnostics", absPath], {
					cwd: process.cwd(),
					stdio: ["ignore", "pipe", "pipe"],
				});
			} catch {
				resolve(null);
				return;
			}
			let out = "";
			let settled = false;
			const finish = (value: string | null) => {
				if (settled) return;
				settled = true;
				clearTimeout(timer);
				signal?.removeEventListener("abort", onAbort);
				resolve(value);
			};
			const onAbort = () => {
				child.kill("SIGKILL");
				finish(null);
			};
			const timer = setTimeout(() => {
				child.kill("SIGKILL");
				finish(null);
			}, CHECK_TIMEOUT_MS);
			signal?.addEventListener("abort", onAbort, { once: true });

			child.stdout.on("data", (d: Buffer) => { out += d.toString(); });
			child.on("error", () => finish(null));
			child.on("close", (code) => {
				if (code !== 0) return finish(null); // no server, unreadable file, ...
				// keep errors (1) and warnings (2); drop info/hints to stay quiet
				const lines = out
					.split("\n")
					.filter((l) => {
						const m = /^(\d+:\d+-\d+:\d+)\s+(\d+)\s+/.exec(l);
						return m !== null && Number(m[2]) <= 2;
					});
				if (lines.length === 0) return finish(null);
				finish(`[lsp] ${lines.length} diagnostic${lines.length > 1 ? "s" : ""} in the file you just edited:\n${lines.join("\n")}`);
			});
		});

		inflight.set(absPath, p);
		void p.then(
			() => inflight.delete(absPath),
			() => inflight.delete(absPath),
		);
		return p;
	}

	pi.on("tool_result", async (event, ctx) => {
		if (event.isError) return;
		if (event.toolName !== "edit" && event.toolName !== "write") return;

		const filePath = (event.input as { path?: string } | undefined)?.path;
		if (!filePath) return;
		if (!SUPPORTED_EXTENSIONS.has(path.extname(filePath).toLowerCase())) return;
		if (filePath.includes("/node_modules/") || filePath.includes("/.git/")) return;

		const absPath = path.isAbsolute(filePath) ? filePath : path.resolve(process.cwd(), filePath);
		const note = await runCheck(absPath, ctx.signal);
		if (!note) return;

		return {
			content: [
				...(Array.isArray(event.content) ? event.content : []),
				{ type: "text" as const, text: note },
			],
		};
	});
}