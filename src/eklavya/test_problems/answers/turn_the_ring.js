function solution(grid, k) {
    const rows = grid.length;
    const cols = grid[0].length;
    const ring = [];
    for (let c = 0; c < cols; c++) ring.push([0, c]);
    for (let r = 1; r < rows; r++) ring.push([r, cols - 1]);
    for (let c = cols - 2; c >= 0; c--) ring.push([rows - 1, c]);
    for (let r = rows - 2; r > 0; r--) ring.push([r, 0]);

    const out = grid.map((row) => [...row]);
    ring.forEach(([r, c], i) => {
        const [y, x] = ring[(i + k) % ring.length];
        out[y][x] = grid[r][c];
    });
    return out;
}
