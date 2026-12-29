function solution(votes) {
    const count = new Map();
    let best = "";
    for (const name of votes) {
        count.set(name, (count.get(name) ?? 0) + 1);
        if (count.get(name) > (count.get(best) ?? 0)) best = name;
    }
    return best;
}
