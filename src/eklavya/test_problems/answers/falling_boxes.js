function solution(room) {
    const rows = room.length;
    const cols = room[0].length;
    const out = room.map((row) => Array.from(row, (c) => (c === "#" ? "#" : ".")));
    for (let c = 0; c < cols; c++) {
        let free = rows - 1;
        for (let r = rows - 1; r >= 0; r--) {
            if (room[r][c] === "#") {
                free = r - 1;
            } else if (room[r][c] === "o") {
                out[free][c] = "o";
                free--;
            }
        }
    }
    return out.map((row) => row.join(""));
}
