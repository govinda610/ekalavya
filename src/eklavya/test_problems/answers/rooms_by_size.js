function solution(plan) {
    const rows = plan.length;
    const cols = plan[0].length;
    const seen = plan.map(() => new Array(cols).fill(false));
    const sizes = [];
    // An explicit stack: recursion would overflow on a large room.
    const stack = [];
    const visit = (r, c) => {
        if (r < 0 || r >= rows || c < 0 || c >= cols) return;
        if (plan[r][c] !== "." || seen[r][c]) return;
        seen[r][c] = true;
        stack.push([r, c]);
    };
    for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
            visit(r, c);
            let size = 0;
            while (stack.length) {
                const [y, x] = stack.pop();
                size++;
                visit(y + 1, x);
                visit(y - 1, x);
                visit(y, x + 1);
                visit(y, x - 1);
            }
            if (size) sizes.push(size);
        }
    }
    return sizes.sort((a, b) => b - a);
}
