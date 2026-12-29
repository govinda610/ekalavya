function solution(values, k) {
    const out = [];
    for (let i = 0; i < values.length - k; i++) {
        let total = 0;
        for (const x of values.slice(i, i + k)) {
            total += x;
        }
        out.push(Math.floor(total / k));
    }
    return out;
}
