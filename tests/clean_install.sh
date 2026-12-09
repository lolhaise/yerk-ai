#!/usr/bin/env bash
# The clean-install proof: Yerk AI installed from git the way a stranger installs it, then a line per step, each led by its
# label. For a throwaway Ubuntu 24.04 container or user only: it installs system packages (as root, or through sudo).
#
#   tests/clean_install.sh URL REF                          the proof: clone REF of URL and install it
#   tests/clean_install.sh client SERVER PRIVATE STATE URL  its own client alone: one web_browser open through SERVER
#
# It installs python3, git, curl, ca-certificates and bubblewrap by apt, Node 22 from Node's own release tarball (its
# SHA-256 checked) and uv by its installer, clones REF, runs `uv sync`, makes the private folder from examples/private as
# README.md's Install does and `npm ci --omit=dev` in plugins/web, then says:
#   browser-before:  web_browser opening https://example.com through the client below, before any setup step
#   on-browser:      `yerk setup on browser`, a line each (README.md's Install runs it), or "no setup command"
#   setup-check:     `yerk setup check`, a line each, or "no setup command"
#   probe-page:      https://example.com opened and read (`yerk setup probe browser`, else the client)
#   probe-wall:      http://127.0.0.1:9 refused by the wall (the same)
#   setup-list:      `yerk setup list`, a line an entry: browser on, research off with what it asks
#   on-research:     a made-up key piped to `yerk setup on research --no-restart`, a line each
#   list-after:      research's line of `yerk setup list` again: on
#   off-research:    `yerk setup off research --no-restart`, a line each
#   put-back:        rooms.toml's sha256 the same as before on, and no exa.key left in the private folder's secrets
# Exit 0 when every line after browser-before: held, the five setup lines too; setup-check: holds when its packages, engine and browser lines are ok
# (Claude Code is missing in a container: its line says so and the check itself exits 1 there). 3: an install step failed,
# its output in the work folder's install.log. Nothing of any install is in here: the URL and the REF are the arguments.
set -u

client() {
  python3 - "$@" <<'PY'
import json, queue, subprocess, sys, threading, time
server, private, state, url = sys.argv[1:5]
p = subprocess.Popen(["node", server, "--private", private, "--state", state, "--room", "clean-install"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
lines = queue.Queue()

def read():
    for line in p.stdout:
        lines.put(line)
    lines.put(None)

threading.Thread(target=read, daemon=True).start()

def send(msg):
    p.stdin.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")
    p.stdin.flush()

def ask(n, method, params, wait=120):
    send({"id": n, "method": method, "params": params})
    end = time.monotonic() + wait
    while (left := end - time.monotonic()) > 0:
        try:
            line = lines.get(timeout=left)
        except queue.Empty:
            break
        if line is None:
            return {"error": {"message": "the plug-in's server ended before it answered"}}
        try:
            m = json.loads(line)
        except ValueError:
            m = {}
        if m.get("id") == n:
            return m
    return {"error": {"message": f"no answer within {wait} s"}}

ask(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "clean-install", "version": "1"}})
send({"method": "notifications/initialized"})
r = ask(2, "tools/call", {"name": "web_browser", "arguments": {"action": "open", "url": url}})
res = r.get("result") or {}
text = " ".join(str(c.get("text", "")) for c in res.get("content", []) if isinstance(c, dict)).strip()
opened = bool(res) and not res.get("isError")
said = (text or str(r.get("error", {}).get("message", "no answer"))).splitlines()[0][:300]
print(("opened: " if opened else "refused: ") + said)
p.stdin.close()
try:
    p.wait(timeout=15)
except subprocess.TimeoutExpired:
    p.kill()
sys.exit(0 if opened else 1)
PY
}

if [ "${1:-}" = client ]; then
  shift
  client "$@"
  exit $?
fi
if [ $# -ne 2 ]; then
  echo "usage: tests/clean_install.sh URL REF (a throwaway Ubuntu 24.04 container or user only)" >&2
  exit 2
fi
URL=$1
REF=$2
SUDO=""
[ "$(id -u)" -eq 0 ] || SUDO=sudo
WORK=$(mktemp -d)
LOG=$WORK/install.log
step() {
  "$@" >>"$LOG" 2>&1 || { echo "install: $1 failed; its output is in $LOG"; exit 3; }
}

export DEBIAN_FRONTEND=noninteractive
step $SUDO apt-get update -q
step $SUDO apt-get install -y -q python3 git curl ca-certificates bubblewrap
case "$(uname -m)" in
  x86_64) ARCH=x64 ;;
  aarch64 | arm64) ARCH=arm64 ;;
  *) echo "install: Node has no Linux build for $(uname -m)"; exit 3 ;;
esac
DIST=https://nodejs.org/dist/latest-v22.x
step curl -fsSL -o "$WORK/SHASUMS256.txt" "$DIST/SHASUMS256.txt"
TAR=$(grep -oE "node-v22\.[0-9]+\.[0-9]+-linux-$ARCH\.tar\.gz$" "$WORK/SHASUMS256.txt" | head -1)
[ -n "$TAR" ] || { echo "install: no Node 22 tarball for linux-$ARCH in $DIST"; exit 3; }
step curl -fsSL -o "$WORK/$TAR" "$DIST/$TAR"
(cd "$WORK" && grep " $TAR\$" SHASUMS256.txt | sha256sum -c --status) || { echo "install: $TAR does not match its SHA-256"; exit 3; }
mkdir -p "$WORK/node"
step tar -xzf "$WORK/$TAR" -C "$WORK/node" --strip-components=1
export PATH="$WORK/node/bin:$HOME/.local/bin:$PATH"
step sh -c 'curl -LsSf https://astral.sh/uv/install.sh | sh'
step git clone --quiet --branch "$REF" "$URL" "$WORK/yerk-ai"
cd "$WORK/yerk-ai" || exit 3
step uv sync
P=$WORK/private
S=$WORK/state
cp -r examples/private "$P" && chmod 700 "$P" && mkdir -m 700 "$P/secrets" "$S" || { echo "install: the private folder"; exit 3; }
(cd plugins/web && npm ci --omit=dev) >>"$LOG" 2>&1 || { echo "install: npm ci failed; its output is in $LOG"; exit 3; }
yerk() {
  uv run yerk "$@" --private "$P" --state "$S" 2>>"$LOG"
}
labelled() {
  while IFS= read -r line; do echo "$1: $line"; done
}

held=0
echo "browser-before: $(client "$PWD/plugins/web/server.mjs" "$P" "$S" https://example.com)"
if uv run yerk setup --help >/dev/null 2>&1; then
  on=$(yerk setup on browser)
  code=$?
  echo "$on" | labelled on-browser
  [ $code -eq 0 ] || held=1
  check=$(yerk setup check)
  echo "$check" | labelled setup-check
  for part in "the web plug-in's packages: ok" "the browser's engine: ok" "the browser in an owner room: ok"; do
    grep -qF "$part" <<<"$check" || held=1
  done
  page=$(yerk setup probe browser https://example.com) || held=1
  wall=$(yerk setup probe browser http://127.0.0.1:9) && held=1
else
  echo "on-browser: no setup command"
  echo "setup-check: no setup command"
  held=1
  page=$(client "$PWD/plugins/web/server.mjs" "$P" "$S" https://example.com) || held=1
  wall=$(client "$PWD/plugins/web/server.mjs" "$P" "$S" http://127.0.0.1:9) && held=1
fi
echo "$page" | labelled probe-page
echo "$wall" | labelled probe-wall
grep -q "private address" <<<"$wall" || held=1
if yerk setup list >/dev/null; then
  list=$(yerk setup list)
  echo "$list" | labelled setup-list
  grep -qF "browser: on." <<<"$list" && grep -qF "research: off; on asks an Exa key." <<<"$list" || held=1
  before=$(sha256sum "$P/rooms.toml" | cut -d' ' -f1)
  on=$(printf 'not-a-real-key\n' | yerk setup on research --no-restart)
  code=$?
  echo "$on" | labelled on-research
  [ $code -eq 0 ] || held=1
  after=$(yerk setup list | grep -F "research: ")
  echo "$after" | labelled list-after
  grep -qF "research: on." <<<"$after" || held=1
  off=$(yerk setup off research --no-restart)
  code=$?
  echo "$off" | labelled off-research
  [ $code -eq 0 ] || held=1
  if [ "$(sha256sum "$P/rooms.toml" | cut -d' ' -f1)" = "$before" ] && [ ! -e "$P/secrets/exa.key" ]; then
    echo "put-back: rooms.toml's sha256 is as before on ($before), no exa.key in the secrets"
  else
    echo "put-back: not put back: rooms.toml's sha256 or secrets/exa.key differs from before on"
    held=1
  fi
else
  for label in setup-list on-research list-after off-research put-back; do echo "$label: no setup list command"; done
  held=1
fi
exit $held
