function solution(rows, cols, bookings) {
    const plan = Array(rows).fill(Array(cols).fill(0));
    for (const [r, c] of bookings) {
        if (r <= rows && c <= cols) {
            plan[r][c] += 1;
        }
    }
    return plan;
}
