function solution(kinds, k) {
    const count = new Map(); // kind -> dishes of it in the window
    let left = 0;
    let best = 0;
    for (let right = 0; right < kinds.length; right++) {
        count.set(kinds[right], (count.get(kinds[right]) ?? 0) + 1);
        while (count.size > k) {
            const kind = kinds[left++];
            count.set(kind, count.get(kind) - 1);
            if (count.get(kind) === 0) count.delete(kind);
        }
        best = Math.max(best, right - left + 1);
    }
    return best;
}
