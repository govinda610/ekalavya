function solution(n) {
    let steps = 0;
    while (n > 9) {
        let product = 1;
        for (const digit of String(n)) {
            product *= Number(digit) || 1;
        }
        n = product;
        steps++;
    }
    return steps;
}
