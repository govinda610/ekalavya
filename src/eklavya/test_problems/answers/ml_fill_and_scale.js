function solution(column) {
    const known = column.filter((v) => v !== "?").map(Number).sort((a, b) => a - b);
    const n = known.length;
    const median = (known[Math.floor((n - 1) / 2)] + known[Math.floor(n / 2)]) / 2;
    const values = column.map((v) => (v === "?" ? median : Number(v)));
    const mean = values.reduce((sum, v) => sum + v, 0) / values.length;
    const sd = Math.sqrt(values.reduce((sum, v) => sum + (v - mean) ** 2, 0) / values.length);
    // Rounding can leave a tiny non-zero sd for a constant column.
    return values.map((v) => (sd < 1e-9 ? 0 : (v - mean) / sd));
}
