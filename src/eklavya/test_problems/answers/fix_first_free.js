function solution(times, t) {
    // Everything before low is too early; everything from high on is late enough.
    let low = 0;
    let high = times.length;
    while (low < high) {
        const mid = (low + high) >> 1;
        if (times[mid] < t) low = mid + 1;
        else high = mid;
    }
    return low;
}
