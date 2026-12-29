function solution(points, centres, rounds) {
    const squaredDistance = (a, b) => a.reduce((sum, v, d) => sum + (v - b[d]) ** 2, 0);
    for (let round = 0; round < rounds; round++) {
        const sums = centres.map((c) => new Array(c.length).fill(0));
        const counts = new Array(centres.length).fill(0);
        for (const point of points) {
            let nearest = 0;
            for (let i = 1; i < centres.length; i++) {
                if (squaredDistance(point, centres[i]) < squaredDistance(point, centres[nearest])) nearest = i;
            }
            counts[nearest]++;
            point.forEach((v, d) => (sums[nearest][d] += v));
        }
        const moved = centres.map((c, i) => (counts[i] ? sums[i].map((s) => s / counts[i]) : c));
        const still = moved.every((c, i) => c.every((v, d) => v === centres[i][d]));
        if (still) break;
        centres = moved;
    }
    return centres;
}
