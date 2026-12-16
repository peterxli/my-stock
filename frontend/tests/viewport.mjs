import { execFileSync } from "node:child_process";
import { mkdirSync, copyFileSync } from "node:fs";
import { setTimeout as wait } from "node:timers/promises";
const page = process.argv[2];
const command = (cmd, ...args) =>
  execFileSync(
    process.env.ORCA_CLI_COMMAND || "orca",
    [cmd, "--page", page, ...args],
    { encoding: "utf8" },
  ).trim();
const evaluate = (expr) =>
  JSON.parse(command("eval", "--expression", expr, "--json")).result.result;
const base = "http://127.0.0.1:46173/";
if (!evaluate("location.href").includes(base))
  throw Error("请使用本地预览专用标签页");
mkdirSync("coverage/evidence", { recursive: true });
for (const width of [1440, 375]) {
  command(
    "viewport",
    "--width",
    String(width),
    "--height",
    width === 375 ? "812" : "900",
    ...(width === 375 ? ["--mobile"] : []),
  );
  for (const theme of ["light", "dark"]) {
    for (const path of [
      "",
      "screener",
      "alerts",
      "portfolio",
      "settings",
      "stock/600010",
      "portfolio/600001",
    ]) {
      command("goto", "--url", base + path);
      await wait(200);
      if (
        evaluate(
          "document.documentElement.classList.contains('dark')?'dark':'light'",
        ) !== theme
      ) {
        command("click", "--selector", "header [aria-label]");
        await wait(200);
      }
      const state = JSON.parse(
        evaluate(
          "[innerWidth,document.documentElement.scrollWidth,document.documentElement.classList.contains('dark'),document.querySelector('main').innerText.length,document.querySelectorAll('canvas').length,document.querySelectorAll('dialog[open]').length]",
        ),
      );
      const consoleText = command("console");
      console.log(width, theme, path || "home", state, consoleText);
      if (
        state[0] !== width ||
        state[1] !== width ||
        state[2] !== (theme === "dark") ||
        state[3] < 40 ||
        (path.startsWith("stock/") && !state[4]) ||
        (path.startsWith("portfolio/") && !state[5]) ||
        consoleText !== "No console entries"
      )
        throw Error("页面检查失败");
      const file = command("screenshot").match(/saved to (.*\.png)/)[1];
      copyFileSync(
        file,
        "coverage/evidence/" +
          [width, theme, path.replace("/", "-") || "home"].join("-") +
          ".png",
      );
    }
  }
}
