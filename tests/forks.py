"""A Python program run to its end in a process of its own, as subprocess.run runs it, without paying for its imports each time: a process that
has them loaded is up once for a run of the tests, and each program is a fork of it, given the arguments, the folder and the environment it
would have been started with. For a program whose start is not what the test is about."""
import atexit
import json
import os
import select
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

# argv as python's own command line has it: a script, -c TEXT or -m MODULE after its one-letter flags
LOADED = """import importlib, json, os, runpy, sys, traceback, warnings
for name in sys.argv[1:]:
    importlib.import_module(name)
for line in sys.stdin:
    ask, code = json.loads(line), 1
    if pid := os.fork():
        os.waitpid(pid, 0)
        continue
    if os.fork():                                  # gone at once, so the program is nobody's here to wait for
        os._exit(0)
    done = os.open(ask["done"], os.O_WRONLY)       # held to the program's end, however it comes
    for fd, name in enumerate((os.devnull, ask["done"] + ".out", ask["done"] + ".err")):
        os.dup2(os.open(name, os.O_RDWR | os.O_CREAT, 0o600), fd)
    os.chdir(ask["cwd"])
    os.environ.clear()
    os.environ.update(ask["env"])
    words = ask["argv"][1:]
    while words[0] in ("-B", "-P"):
        words.pop(0)
    how, sys.argv, own = words[0], words[words[0] in ("-c", "-m"):], "-P" not in ask["argv"][1:3]
    try:
        if how == "-c":
            text, sys.argv[0] = sys.argv[0], "-c"
            sys.path[0:0] = [""] * own
            exec(compile(text, "<string>", "exec"), {"__name__": "__main__"})
        elif how == "-m":
            sys.path[0:0] = [ask["cwd"]] * own
            warnings.simplefilter("ignore", RuntimeWarning)        # that the module is loaded here already
            runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
        else:
            sys.path[0:0] = [os.path.dirname(how)] * own
            runpy.run_path(how, run_name="__main__")
        code = 0
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else int(e.code is not None)
        print(e.code, file=sys.stderr) if isinstance(e.code, str) else None
    except BaseException:
        traceback.print_exc()
    sys.stdout.flush()
    sys.stderr.flush()
    os.write(done, b"%d" % code)
    os._exit(code)
"""


class Forks:
    """Programs forked from one process that has the modules `loaded`; it is started with the first and ends with the tests."""

    def __init__(self, *loaded: str):
        self.loaded, self.lock, self.p = loaded, threading.Lock(), None

    def _ask(self, line: str) -> subprocess.Popen:
        with self.lock:
            if self.p is None:
                self.p = subprocess.Popen([sys.executable, "-B", "-P", "-c", LOADED, *self.loaded], stdin=subprocess.PIPE, text=True, cwd="/",
                                          env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])})     # this checkout's package
                atexit.register(self.close, os.getpid())
            self.p.stdin.write(line + "\n")
            self.p.stdin.flush()
            return self.p

    def close(self, mine: int) -> None:
        if os.getpid() == mine:                    # never as a forked child of the tests ends
            self.p.kill()
            self.p.wait()

    def run(self, argv: list[str], cwd=None, env=None) -> subprocess.CompletedProcess:
        """`argv` run to its end, what it said beside its exit code; -9 for one that ended with no code of its own."""
        with tempfile.TemporaryDirectory() as d:
            os.mkfifo(done := f"{d}/done")
            ended = os.open(done, os.O_RDONLY | os.O_NONBLOCK)
            p = self._ask(json.dumps({"argv": argv, "cwd": str(cwd or os.getcwd()), "env": dict(os.environ if env is None else env), "done": done}))
            while not select.select([ended], [], [], 5)[0]:
                assert p.poll() is None, f"the process that {argv[:4]} is forked from has ended"
            os.set_blocking(ended, True)
            with open(ended) as f:
                code = f.read()
            return subprocess.CompletedProcess(argv, int(code or -9), Path(f"{done}.out").read_text(), Path(f"{done}.err").read_text())
