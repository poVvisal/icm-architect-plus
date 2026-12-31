#!/usr/bin/env node
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SKILL_NAME = "icm-architect-plus";
const PAYLOAD = [
  "SKILL.md",
  "references",
  "assets",
  "scripts",
  "LICENSE",
  "README.md",
  "FORK.md",
];

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pkgRoot = path.resolve(__dirname, "..");

function printHelp() {
  console.log(`Install the ${SKILL_NAME} Agent Skill.

Usage:
  npx github:poVvisal/${SKILL_NAME} [options]
  npx ${SKILL_NAME} [options]

Options:
  -l, --local         Install into ./.agents/skills/${SKILL_NAME} (project-local)
      --claude        Install into ~/.claude/skills/${SKILL_NAME}
      --gemini        Install into ~/.gemini/skills/${SKILL_NAME}
      --all           Install into all detected agent home directories under ~
      --target <dir>  Install into a custom skills directory
  -f, --force         Overwrite an existing installation
  -h, --help          Show this help message

Default (no target flags): ~/.agents/skills/${SKILL_NAME}
`);
}

function parseArgs(argv) {
  const opts = {
    local: false,
    claude: false,
    gemini: false,
    all: false,
    target: null,
    force: false,
    help: false,
  };

  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "-h" || arg === "--help") {
      opts.help = true;
    } else if (arg === "-l" || arg === "--local") {
      opts.local = true;
    } else if (arg === "--claude") {
      opts.claude = true;
    } else if (arg === "--gemini") {
      opts.gemini = true;
    } else if (arg === "--all") {
      opts.all = true;
    } else if (arg === "-f" || arg === "--force") {
      opts.force = true;
    } else if (arg === "--target") {
      const next = argv[i + 1];
      if (!next || next.startsWith("-")) {
        console.error("Error: --target requires a directory path.");
        process.exit(2);
      }
      opts.target = next;
      i += 1;
    } else {
      console.error(`Error: unknown option '${arg}'. Run with --help for usage.`);
      process.exit(2);
    }
  }
  return opts;
}

function resolveDestinations(opts) {
  const home = os.homedir();
  const dests = [];

  if (opts.local) {
    dests.push(path.resolve(process.cwd(), ".agents", "skills", SKILL_NAME));
  }
  if (opts.claude) {
    dests.push(path.join(home, ".claude", "skills", SKILL_NAME));
  }
  if (opts.gemini) {
    dests.push(path.join(home, ".gemini", "skills", SKILL_NAME));
  }
  if (opts.all) {
    const agentHomes = [".agents", ".claude", ".gemini", ".hermes", ".cursor"];
    let matched = false;
    for (const dirName of agentHomes) {
      const base = path.join(home, dirName);
      if (fs.existsSync(base)) {
        dests.push(path.join(base, "skills", SKILL_NAME));
        matched = true;
      }
    }
    if (!matched) {
      dests.push(path.join(home, ".agents", "skills", SKILL_NAME));
    }
  }
  if (opts.target) {
    const resolved = path.resolve(opts.target);
    const dest =
      path.basename(resolved) === SKILL_NAME
        ? resolved
        : path.join(resolved, SKILL_NAME);
    dests.push(dest);
  }
  if (dests.length === 0) {
    dests.push(path.join(home, ".agents", "skills", SKILL_NAME));
  }

  return [...new Set(dests)];
}

function shouldCopy(srcPath) {
  const name = path.basename(srcPath);
  if (name === "__pycache__" || name.endsWith(".pyc")) {
    return false;
  }
  return true;
}

function installTo(dest, force) {
  if (fs.existsSync(dest)) {
    if (!force) {
      console.error(
        `Already exists: ${dest}\nRe-run with --force to update/overwrite.`
      );
      return false;
    }
    fs.rmSync(dest, { recursive: true, force: true });
  }

  fs.mkdirSync(dest, { recursive: true });
  for (const entry of PAYLOAD) {
    const src = path.join(pkgRoot, entry);
    if (!fs.existsSync(src)) {
      continue;
    }
    const dst = path.join(dest, entry);
    fs.cpSync(src, dst, { recursive: true, filter: shouldCopy });
  }
  console.log(`Installed ${SKILL_NAME} -> ${dest}`);
  return true;
}

const opts = parseArgs(process.argv.slice(2));
if (opts.help) {
  printHelp();
  process.exit(0);
}

const destinations = resolveDestinations(opts);
let ok = true;
for (const dest of destinations) {
  if (!installTo(dest, opts.force)) {
    ok = false;
  }
}
process.exit(ok ? 0 : 1);
