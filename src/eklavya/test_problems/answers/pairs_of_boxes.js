function solution(weights, size) {
    const seen = new Map(); // remainder -> boxes so far
    let pairs = 0;
    for (const weight of weights) {
        const remainder = weight % size;
        pairs += seen.get((size - remainder) % size) ?? 0;
        seen.set(remainder, (seen.get(remainder) ?? 0) + 1);
    }
    return pairs;
}
