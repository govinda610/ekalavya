function solution(values, k) {
    let total = 0;
    for (let i = 0; i < k; i++) total += values[i];
    const out = [total / k];
    for (let i = k; i < values.length; i++) {
        total += values[i] - values[i - k];
        out.push(total / k);
    }
    return out;
}
