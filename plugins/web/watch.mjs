// The web watch's command line, what `yerk web-watch` runs: node watch.mjs QUESTION [--query TEXT] [--site HOST]...
// [--days N] [--line P] [--show]. lib/watch.mjs holds every rule; this writes its out to stdout and its err to stderr and
// exits with its code. It needs none of the plug-in's packages.
import { webWatch } from "./lib/watch.mjs";

let r;
try {
  r = await webWatch(process.argv.slice(2));
} catch (err) {
  r = { code: 1, out: "", err: `web-watch: ${String(err?.message ?? err).split("\n")[0].slice(0, 200)}\n` };
}
process.stdout.write(r.out);
process.stderr.write(r.err);
process.exitCode = r.code;
