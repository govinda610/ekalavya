function solution(meetings) {
    const byStart = [...meetings].sort((a, b) => a[0] - b[0]);
    let total = 0;
    let covered = 0;
    for (const [start, end] of byStart) {
        total += Math.max(0, end - Math.max(start, covered));
        covered = Math.max(covered, end);
    }
    return total;
}
