function solution(rows, cols, commands) {
    const moves = [[0, 1], [1, 0], [0, -1], [-1, 0]];
    let facing = 0;
    let r = 0;
    let c = 0;
    // Text keys: r * cols + c could pass 2^53.
    const seen = new Set(["0,0"]);
    for (const command of commands) {
        if (command === "F") {
            const y = r + moves[facing][0];
            const x = c + moves[facing][1];
            if (y >= 0 && y < rows && x >= 0 && x < cols) {
                r = y;
                c = x;
                seen.add(`${r},${c}`);
            }
        } else {
            facing = (facing + (command === "R" ? 1 : 3)) % 4;
        }
    }
    return seen.size;
}
