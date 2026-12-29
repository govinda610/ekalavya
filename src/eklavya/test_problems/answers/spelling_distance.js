function solution(typed, meant) {
    const m = meant.length;
    let twoBack = null;
    let previous = Array.from({ length: m + 1 }, (_, j) => j);
    for (let i = 1; i <= typed.length; i++) {
        const row = new Array(m + 1).fill(0);
        row[0] = i;
        for (let j = 1; j <= m; j++) {
            let cost =
                typed[i - 1] === meant[j - 1]
                    ? previous[j - 1]
                    : 1 + Math.min(previous[j - 1], previous[j], row[j - 1]);
            if (i > 1 && j > 1 && typed[i - 1] === meant[j - 2] && typed[i - 2] === meant[j - 1]) {
                cost = Math.min(cost, twoBack[j - 2] + 1);
            }
            row[j] = cost;
        }
        twoBack = previous;
        previous = row;
    }
    return previous[m];
}
