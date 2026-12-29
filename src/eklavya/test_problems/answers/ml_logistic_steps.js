function solution(rows, y, rate, steps) {
    const n = rows.length;
    let weights = new Array(rows[0].length).fill(0);
    let bias = 0;
    for (let step = 0; step < steps; step++) {
        const errors = rows.map((row, i) => {
            const z = row.reduce((sum, v, j) => sum + weights[j] * v, bias);
            return 1 / (1 + Math.exp(-z)) - y[i];
        });
        weights = weights.map((w, j) => {
            const gradient = errors.reduce((sum, e, i) => sum + e * rows[i][j], 0) / n;
            return w - rate * gradient;
        });
        bias -= (rate * errors.reduce((sum, e) => sum + e, 0)) / n;
    }
    return [...weights, bias];
}
