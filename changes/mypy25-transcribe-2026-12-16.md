### mypy25-transcribe-2026-12-16 (nothing a person notices: the box's type check is green again)

- Types only: nothing Yerk AI does changes. A recording heard in windows pairs a later window's speaker letters with the
  earlier window's by the seconds they speak at once, and those seconds now add up in a defaultdict of floats, no longer
  a Counter: mypy 2.5.0, which a fresh install of the dev group now gets, types a Counter's counts as int and refused the
  float added to one, so every pull request's `box-ci/mypy` read red on main's own line (the 2.4.0 that uv.lock pins let it by).
