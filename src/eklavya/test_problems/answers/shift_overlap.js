function solution(shifts, need) {
    const short = [];
    for (let i = 0; i + 1 < shifts.length; i++) {
        const [start, end] = shifts[i];
        const [nextStart, nextEnd] = shifts[i + 1];
        const shared = Math.min(end, nextEnd) - Math.max(start, nextStart);
        if (shared < need) short.push(i);
    }
    return short;
}
