# Contributing

```bash
git clone https://github.com/govinda610/ekalavya.git && cd ekalavya
uv sync --all-extras
uv run pytest                                # offline, no key needed
uvx ruff check src tests
```

- For anything bigger than a small fix, open an issue first.
- A bug fix needs a test that fails without it.
- Keep changes small and explain them in plain words. AI help is fine if you understand every line.
- Teaching rules live in `src/eklavya/prompts.py`; anything that must be reliable (grading, ratings, reviews) is plain Python in `tools.py`.
