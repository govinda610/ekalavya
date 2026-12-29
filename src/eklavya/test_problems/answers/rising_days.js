function solution(orders) {
    let best = 0;
    let run = 0;
    for (let i = 0; i < orders.length; i++) {
        run = i > 0 && orders[i] > orders[i - 1] ? run + 1 : 1;
        best = Math.max(best, run);
    }
    return best;
}
