function solution(prices) {
    let low = Infinity;
    return prices.map((price) => {
        low = Math.min(low, price);
        return price - low;
    });
}
