function solution(truth, predicted) {
    const real = new Map();
    const said = new Map();
    const hits = new Map();
    const add = (counts, key) => counts.set(key, (counts.get(key) ?? 0) + 1);
    truth.forEach((t, i) => {
        add(real, t);
        add(said, predicted[i]);
        if (t === predicted[i]) add(hits, t);
    });
    const classes = new Set([...real.keys(), ...said.keys()]);
    let total = 0;
    for (const c of classes) {
        // F1 simplifies to 2 * hits / (real + predicted).
        total += (2 * (hits.get(c) ?? 0)) / ((real.get(c) ?? 0) + (said.get(c) ?? 0));
    }
    return total / classes.size;
}
