function solution(n, changes) {
    const diff = new Array(n + 1).fill(0);
    for (const [first, last, amount] of changes) {
        diff[first] += amount;
        diff[last + 1] -= amount;
    }
    let price = 0;
    return diff.slice(0, n).map((step) => (price += step));
}
