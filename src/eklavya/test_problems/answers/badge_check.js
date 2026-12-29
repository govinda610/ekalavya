function solution(code) {
    // The pattern fixes the length and the kind of every position.
    if (!/^[A-Z]{2}[0-9]{6}$/.test(code)) return false;
    let sum = 0;
    for (let i = 2; i < 7; i++) sum += Number(code[i]);
    return sum % 10 === Number(code[7]);
}
