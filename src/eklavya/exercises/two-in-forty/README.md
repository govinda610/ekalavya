# Two problems in forty minutes

The standard no-AI coding round: two problems, forty minutes, and the first has a twist. The candidate who reported it matched it to a problem they knew, missed the twist, and lost fifteen minutes. Say the approach aloud, write it, then run your own small cases before the tests.

## Problem 1: `longest_path(root)`

A tree node has `value`, `left` and `right`. Return the largest number of **nodes** on a path between any two nodes; the path does not have to pass through the root. An empty tree gives 0. Then the twist: `longest_path(root, same=True)` only counts paths on which all nodes have the same value. Trees can be 50 000 nodes deep.

## Problem 2: `longest_valid(text)`

Return `(start, length)` of the longest piece of `text` that is a correct bracket sequence. `text` consists of `(` and `)`. If there are several, the first one; if there is none, `(0, 0)`. It has to be linear.

Both go into `src/pair/problems.py`. Run the tests with **Run tests**.
