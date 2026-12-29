function solution(rows, cols, bookings) {
    // Array.from makes a new row each time; fill() would repeat one row.
    const plan = Array.from({ length: rows }, () => new Array(cols).fill(0));
    for (const [r, c] of bookings) {
        if (r >= 0 && r < rows && c >= 0 && c < cols) plan[r][c]++;
    }
    return plan;
}
