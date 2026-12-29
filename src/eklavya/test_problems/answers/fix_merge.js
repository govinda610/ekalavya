function solution(a, b) {
    const out = [];
    let i = 0;
    let j = 0;
    while (i < a.length || j < b.length) {
        const takeA = j >= b.length || (i < a.length && a[i] <= b[j]);
        const value = takeA ? a[i++] : b[j++];
        if (!out.length || out[out.length - 1] !== value) out.push(value);
    }
    return out;
}
