function solution(times, t) {
    let low = 0, high = times.length - 1;
    while (low < high) {
        const mid = Math.floor((low + high) / 2);
        if (times[mid] <= t) {
            low = mid;
        } else {
            high = mid - 1;
        }
    }
    return low;
}
