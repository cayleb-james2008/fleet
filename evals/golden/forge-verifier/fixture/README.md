# Slug Verifier Fixture

`verify_slug.py` checks a slug via `--target <slug>` or positional `<slug>` argument.
Exit 0 when the slug is valid lowercase hyphenated ASCII (`[a-z0-9]+(?:-[a-z0-9]+)*`), non-zero otherwise.
