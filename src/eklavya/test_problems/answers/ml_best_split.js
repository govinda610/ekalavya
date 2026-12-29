function solution(x, y) {
    const n = x.length;
    const order = x.map((_, i) => i).sort((a, b) => x[a] - x[b]);
    const left = new Array(10).fill(0);
    const right = new Array(10).fill(0);
    for (const label of y) right[label]++;
    const squares = (counts) => counts.reduce((sum, c) => sum + c * c, 0);

    let best = [];
    for (let k = 1; k < n; k++) {
        const i = order[k - 1];
        left[y[i]]++;
        right[y[i]]--;
        if (x[order[k]] === x[i]) continue;
        const value = (k - squares(left) / k + (n - k) - squares(right) / (n - k)) / n;
        if (!best.length || value < best[1] - 1e-9) best = [x[i], value];
    }
    return best;
}
