"""Checks that what asyncio says of a task left pending on a loop that was stopped, as the garbage collector takes it, is said in no test
after the one that made the loop, and in that test as it always was: conftest's loops_over, which is around every test, this one too. An
exception nobody read is still said after its test. No clock is waited for: the task sleeps for an hour nobody gives it."""
import asyncio
import gc
import threading
import weakref

import conftest


def left(name: str) -> weakref.ref:
    """A task named `name` left asleep on a loop of its own that ran in a thread and was stopped, as a card's edit is by a test that
    ends inside the second between two edits; nothing but the loop and the task's own set holds it. What says whether it is still there."""
    loop, later = asyncio.new_event_loop(), set()
    (thread := threading.Thread(target=loop.run_forever, daemon=True)).start()

    async def apart() -> weakref.ref:
        later.add(task := asyncio.ensure_future(asyncio.sleep(3600)))
        task.set_name(name)
        task.add_done_callback(later.discard)
        return weakref.ref(task)
    there = asyncio.run_coroutine_threadsafe(apart(), loop).result(30)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(30)
    assert not thread.is_alive() and not loop.is_running() and not there().done()
    return there


def test_a_task_left_pending_on_a_stopped_loop_is_said_in_its_own_test_and_in_none_after_it(request, caplog):
    def said(name: str) -> list[tuple[str, str, str]]:
        return [(r.name, r.levelname, r.getMessage().partition("\n")[0]) for r in caplog.records if f"name='{name}'" in r.getMessage()]
    assert "loops_over" in request.fixturenames                          # around this test as around every other
    with conftest.loops_quiet():                                         # a test that came and went before this one
        before = left("left-by-a-test-before")
    mine = left("left-by-this-test")
    gc.collect()
    assert before() is None and mine() is None                           # both were taken, each still pending
    assert said("left-by-a-test-before") == []
    assert said("left-by-this-test") == [("asyncio", "ERROR", "Task was destroyed but it is pending!")]


def test_what_else_a_loop_says_after_its_test_goes_to_the_handler_it_had_and_a_loop_made_after_the_test_is_as_python_makes_it(caplog):
    heard, real = [], asyncio.BaseEventLoop.__init__
    with conftest.loops_quiet():
        (own := asyncio.new_event_loop()).set_exception_handler(lambda loop, context: heard.append(context["message"]))
        plain = asyncio.new_event_loop()
        assert asyncio.BaseEventLoop.__init__ is not real
    assert asyncio.BaseEventLoop.__init__ is real
    try:
        for loop in (own, plain):
            for message in ("a transport broke", conftest.LATE, "Task exception was never retrieved"):
                loop.call_exception_handler({"message": message})
    finally:
        own.close()
        plain.close()
    said = ["a transport broke", "Task exception was never retrieved"]    # an error nobody read is its only trace: never held back
    assert heard == said and [(r.name, r.levelname, r.getMessage()) for r in caplog.records] == [("asyncio", "ERROR", m) for m in said]
