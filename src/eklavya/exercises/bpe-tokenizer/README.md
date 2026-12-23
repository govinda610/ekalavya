# A tokenizer that learns its own words

Byte-pair encoding: start with single bytes, and again and again turn the most frequent neighbouring pair into a new token. Every language model you have used reads text this way.

## Your job

Write `Tokenizer` in `src/bpe/tokenizer.py`. Run the tests with **Run tests**.

## Rules

1. Tokens 0 to 255 are the bytes of the UTF-8 text. `train(text, merges)` learns up to `merges` new tokens: 256, 257 ...
2. Each round counts all neighbouring pairs in the current sequence (in `aaa` the pair `aa` counts twice), takes the most frequent, and replaces it from left to right (`aaa` becomes `X a`). A tie goes to the smaller pair, compared as numbers. Training stops when no pair occurs at least twice.
3. `merges` is the list of learned pairs, in order.
4. `encode(text)` applies the learned merges: always the one that was learned earliest among those possible, everywhere, until none is possible.
5. `decode(ids)` gives the text back. Bytes that are not valid UTF-8 become `�`. An unknown id raises `ValueError`.
6. `special` tokens, such as `<|end|>`, get the ids after the merges when they are added with `add_special(name)`. `encode` turns them into their one id and never merges across them; if one is part of another, the longest that fits wins.
7. Training 20 000 characters with 50 merges takes no more than a few seconds.
