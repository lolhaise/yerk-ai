// The thread one page is read in (extract.js inThread). It says when it has begun: what fails before that is a thread
// that could not start, and what fails after it is the page. A server that was up before an update starts this file as
// the update left it, so what the two say to each other stays as it is.
import { parentPort, workerData } from "node:worker_threads";
import { extractHtmlRegex, readPage } from "./extract.js";

parentPort.postMessage({ begun: true });
const { html, opts, plain } = workerData;
parentPort.postMessage({ read: plain ? extractHtmlRegex(html, opts.extractMode) : await readPage(html, opts) });
