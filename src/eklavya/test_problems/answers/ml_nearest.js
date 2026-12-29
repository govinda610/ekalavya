function solution(points, labels, queries, k) {
    return queries.map((query) => {
        const near = points
            .map((point, i) => ({ i, distance: point.reduce((sum, v, d) => sum + (v - query[d]) ** 2, 0) }))
            .sort((a, b) => a.distance - b.distance || a.i - b.i)
            .slice(0, k);
        const votes = new Map();
        for (const { i } of near) votes.set(labels[i], (votes.get(labels[i]) ?? 0) + 1);
        const [winner] = [...votes].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0];
        return winner;
    });
}
