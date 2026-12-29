function solution(moves, goal) {
    const seen = new Map([[0, 1]]); // running total -> times reached
    let total = 0;
    let found = 0;
    for (const move of moves) {
        total += move;
        found += seen.get(total - goal) ?? 0;
        seen.set(total, (seen.get(total) ?? 0) + 1);
    }
    return found;
}
