function solution(requests) {
    const byEnd = [...requests].sort((a, b) => a[1] - b[1]);
    const ends = [0];
    const best = [0]; // best[i]: most money using the first i bookings by end
    for (const [start, end, price] of byEnd) {
        let low = 0;
        let high = ends.length;
        while (low < high) {
            const mid = (low + high) >> 1;
            if (ends[mid] <= start) low = mid + 1;
            else high = mid;
        }
        ends.push(end);
        best.push(Math.max(best[best.length - 1], best[low - 1] + price));
    }
    return best[best.length - 1];
}
