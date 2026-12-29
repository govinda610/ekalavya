function solution(plan) {
    const rows = plan.length;
    const cols = plan[0].length;
    const distance = plan.map((row) => Array.from(row, (tile) => (tile === "E" ? 0 : -1)));
    const queue = [];
    let unreached = 0;
    for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
            if (plan[r][c] === "E") queue.push([r, c]);
            else if (plan[r][c] === ".") unreached++;
        }
    }
    let worst = 0;
    // Breadth-first from all exits at once; head avoids the slow shift().
    for (let head = 0; head < queue.length; head++) {
        const [r, c] = queue[head];
        for (const [y, x] of [[r + 1, c], [r - 1, c], [r, c + 1], [r, c - 1]]) {
            if (y < 0 || y >= rows || x < 0 || x >= cols) continue;
            if (plan[y][x] === "#" || distance[y][x] >= 0) continue;
            distance[y][x] = worst = distance[r][c] + 1;
            unreached--;
            queue.push([y, x]);
        }
    }
    return unreached === 0 ? worst : -1;
}
