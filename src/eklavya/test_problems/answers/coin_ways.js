function solution(values, price) {
    const best = new Array(price + 1).fill(Infinity);
    best[0] = 0;
    for (const v of values) {
        for (let p = v; p <= price; p++) {
            best[p] = Math.min(best[p], best[p - v] + 1);
        }
    }
    return best[price] === Infinity ? -1 : best[price];
}
